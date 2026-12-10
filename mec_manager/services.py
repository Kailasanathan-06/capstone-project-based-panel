"""
MEC Manager - core business services.

Registration, pairing-code validation, secure heartbeat handling and the
online/offline detection logic. The online/offline state is derived from the
last heartbeat timestamp plus a configurable timeout (never a single missed
heartbeat).
"""

import hashlib
import secrets
import logging

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone
from datetime import timedelta

from .models import MECAgent, PairingCode, Heartbeat, generate_device_id
from tasks.models import Task

logger = logging.getLogger(__name__)


def get_heartbeat_timeout():
    return getattr(settings, "HEARTBEAT_TIMEOUT_SECONDS", 30)


def is_connected_mec(agent, now=None, timeout_seconds=None):
    """True only for a MEC paired via the EXE + pairing code, approved by the
    server, online, not revoked, and with a fresh heartbeat. Everything else
    (pending / offline / stale / revoked / fabricated) is not a connected MEC
    server and must not appear as one in the Digital Twin or any page."""
    if agent is None:
        return False
    if not (agent.is_approved and agent.is_online and not agent.is_revoked):
        return False
    if not agent.last_seen:
        return False
    timeout = timeout_seconds or get_heartbeat_timeout()
    now = now or timezone.now()
    return (now - agent.last_seen).total_seconds() <= timeout


def connected_mec_queryset(timeout_seconds=None):
    """Queryset of connected MEC servers only (see is_connected_mec)."""
    timeout = timeout_seconds or get_heartbeat_timeout()
    cutoff = timezone.now() - timedelta(seconds=timeout)
    return (
        MECAgent.objects.filter(
            is_approved=True,
            is_online=True,
            is_revoked=False,
            last_seen__isnull=False,
            last_seen__gte=cutoff,
        )
        .order_by("device_id")
    )


def refresh_mec_status(timeout_seconds=None, commit=True):
    """
    Mark MECs OFFLINE when no heartbeat was received within the timeout.
    A MEC keeps its ONLINE status until `timeout_seconds` elapse without a beat.
    """
    timeout = timeout_seconds or get_heartbeat_timeout()
    cutoff = timezone.now() - timedelta(seconds=timeout)
    stale = MECAgent.objects.filter(last_seen__lt=cutoff, is_online=True)
    count = 0
    for agent in stale:
        if commit:
            agent.is_online = False
            agent.save(update_fields=["is_online", "last_seen"])
        count += 1
    return count


def pairing_code_expiry(code_obj):
    """Effective expiry: stored expires_at, else created_at + TTL (legacy rows)."""
    if code_obj.expires_at:
        return code_obj.expires_at
    ttl = getattr(settings, "PAIRING_CODE_TTL_MINUTES", 15)
    return code_obj.created_at + timedelta(minutes=int(ttl))


def validate_pairing_code(pairing_code):
    """Return the PairingCode object if valid, unused and unexpired, else None."""
    if not pairing_code:
        return None
    try:
        code_obj = PairingCode.objects.get(code=pairing_code.strip().upper(), is_used=False)
    except PairingCode.DoesNotExist:
        return None
    if timezone.now() > pairing_code_expiry(code_obj):
        return None
    return code_obj


def active_pairing_code(ttl_minutes=None):
    """Return an unused, *unexpired* pairing code for display, creating one if needed.

    The dashboard and connection bundle must never show a code that the
    registration endpoint will reject as expired. Previously the newest
    unused code was displayed regardless of expiry, which produced the
    confusing "Invalid, expired or already-used pairing code" failure after
    the 15-minute TTL elapsed. Expired unused codes are skipped (and a fresh
    code is generated) instead.
    """
    now = timezone.now()
    for candidate in PairingCode.objects.filter(is_used=False).order_by("-created_at"):
        if pairing_code_expiry(candidate) > now:
            return candidate
    return PairingCode.generate_new(ttl_minutes)


def _challenge_cache_key(challenge_id: str) -> str:
    return "mec_pairing_challenge:" + hashlib.sha256(challenge_id.encode()).hexdigest()


def issue_pairing_challenge(request_ip=None):
    """Issue a single-use pairing challenge bound to the requesting IP.

    The registration request must present this challenge; it is consumed on
    first use (success or failure) and expires after the configured TTL.
    Note: uses Django's configured cache - use a shared cache backend in
    multi-process deployments so challenges are visible to all workers.
    """
    challenge_id = secrets.token_urlsafe(32)
    ttl = int(getattr(settings, "PAIRING_CHALLENGE_TTL_SECONDS", 300))
    cache.set(_challenge_cache_key(challenge_id), {"ip": request_ip or ""}, ttl)
    return challenge_id, ttl


def consume_pairing_challenge(challenge_id, request_ip=None) -> bool:
    """Validate (and always consume) a pairing challenge for this IP."""
    if not challenge_id:
        return False
    key = _challenge_cache_key(challenge_id)
    entry = cache.get(key)
    cache.delete(key)  # single-use, whatever the outcome
    if not entry:
        return False
    return (entry.get("ip") or "") == (request_ip or "")


def _pairing_fail_key(request_ip) -> str:
    return "mec_pairing_fail:" + (request_ip or "unknown")


def pairing_rate_limited(request_ip) -> bool:
    """True when this IP has exhausted pairing attempts in the lockout window."""
    limit = int(getattr(settings, "MEC_PAIRING_MAX_FAILURES", 5))
    return int(cache.get(_pairing_fail_key(request_ip), 0) or 0) >= limit


def record_pairing_failure(request_ip):
    key = _pairing_fail_key(request_ip)
    window = int(getattr(settings, "MEC_PAIRING_LOCKOUT_SECONDS", 600))
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, window)


def clear_pairing_failures(request_ip):
    cache.delete(_pairing_fail_key(request_ip))


def register_mec(pairing_code, system_name="", server_url="", agent_version="1.0.0", ip=None, challenge_id=None):
    """
    Register a brand new MEC device.

    - `pairing_code` authorizes the registration (one-time use, expiring).
    - A fresh single-use pairing challenge (bound to the caller IP) is
      required unless MEC_PAIRING_CHALLENGE_REQUIRED is disabled.
    - The server assigns a unique device ID (MEC-XXX).
    - A secure random auth token is generated and returned to the device.
    - A Django user account is created for the device.

    The pairing code is validated and consumed inside a single database
    transaction with a row lock where the backend supports it. The code is
    only marked used after the device row is written, so a failed/invalid
    attempt never burns a code and partial device/user rows are rolled back.

    Returns (agent, auth_token, error) - error is None on success.
    """
    if getattr(settings, "MEC_PAIRING_CHALLENGE_REQUIRED", True):
        if not consume_pairing_challenge(challenge_id, ip):
            return None, None, "Invalid or expired pairing challenge"
    elif challenge_id:
        consume_pairing_challenge(challenge_id, ip)

    normalized = (pairing_code or "").strip().upper()
    if not normalized:
        return None, None, "Invalid, expired or already-used pairing code"

    from django.contrib.auth.models import User

    now = timezone.now()
    with transaction.atomic():
        # Row-level lock where supported (MySQL/PostgreSQL). SQLite serialises
        # writers, so the same single-consumer guarantee still holds.
        try:
            code = (
                PairingCode.objects.select_for_update()
                .get(code=normalized, is_used=False)
            )
        except PairingCode.DoesNotExist:
            return None, None, "Invalid, expired or already-used pairing code"

        if now > pairing_code_expiry(code):
            return None, None, "Invalid, expired or already-used pairing code"

        agent = None
        for attempt in range(5):
            candidate = MECAgent(
                device_id=generate_device_id(),
                system_name=system_name or "MEC-System",
                auth_token=secrets.token_urlsafe(32),
                server_url=server_url or "http://127.0.0.1:8000",
                agent_version=agent_version,
                last_known_ip=ip,
                is_online=True,
                is_approved=False,
                approved_at=None,
                last_seen=now,
                last_heartbeat=now,
            )
            try:
                # Savepoint so a rare device-id/token collision can be retried
                # without poisoning the outer registration transaction.
                with transaction.atomic():
                    user, _ = User.objects.get_or_create(
                        username=candidate.device_id,
                        defaults={
                            "email": f"{candidate.device_id}@mec.local",
                            "is_active": True,
                        },
                    )
                    candidate.user = user
                    candidate.save()
                agent = candidate
                break
            except IntegrityError:
                # Extremely unlikely device-id/token collision; pick again.
                if attempt == 4:
                    raise

        code.is_used = True
        code.used_by = agent.device_id
        code.used_at = now
        code.save(update_fields=["is_used", "used_by", "used_at"])

    return agent, agent.auth_token, None


def approve_mec(device_id):
    """Server-side approval. Returns the agent, or None when not found."""
    try:
        agent = MECAgent.objects.get(device_id=device_id)
    except MECAgent.DoesNotExist:
        return None
    agent.is_approved = True
    agent.approved_at = timezone.now()
    agent.rejected_at = None
    agent.save(update_fields=["is_approved", "approved_at", "rejected_at"])
    return agent


def reject_mec(device_id):
    """Reject a pending device: it leaves the approval queue (REJECTED)."""
    try:
        agent = MECAgent.objects.get(device_id=device_id)
    except MECAgent.DoesNotExist:
        return None
    agent.is_approved = False
    agent.approved_at = None
    agent.rejected_at = timezone.now()
    agent.is_online = False
    agent.save(update_fields=["is_approved", "approved_at", "rejected_at", "is_online"])
    requeue_orphaned_tasks()
    return agent


def authenticate_agent(device_id, auth_token, request_ip=None):
    """Validate a device's credentials. Returns the agent or None."""
    try:
        agent = MECAgent.objects.get(device_id=device_id)
    except MECAgent.DoesNotExist:
        return None
    if agent.is_revoked:
        return None
    if not secrets.compare_digest(agent.auth_token, auth_token):
        return None
    if request_ip and agent.last_known_ip != request_ip:
        agent.last_known_ip = request_ip
    return agent


def process_heartbeat(device_id, auth_token, payload, request_ip=None):
    """
    Handle a heartbeat from an authenticated MEC.

    Updates online state, telemetry and stores a Heartbeat record.
    Returns (agent, heartbeat_record) or (None, None) on auth failure.
    """
    agent = authenticate_agent(device_id, auth_token, request_ip)
    if not agent:
        return None, None

    now = timezone.now()
    is_online = str(payload.get("status", "ONLINE")).upper() == "ONLINE"

    agent.is_online = is_online
    agent.last_heartbeat = now
    agent.last_seen = now
    agent.hostname = payload.get("hostname", agent.hostname)
    agent.operating_system = payload.get("os_info", agent.operating_system)
    agent.agent_version = payload.get("agent_version", agent.agent_version)
    if payload.get("server_url"):
        agent.server_url = payload.get("server_url")
    agent.save()

    beat = Heartbeat.objects.create(
        mec=agent,
        timestamp=now,
        cpu_usage=float(payload.get("cpu_usage", 0.0)),
        ram_usage=float(payload.get("ram_usage", 0.0)),
        disk_usage=float(payload.get("disk_usage", 0.0)),
        available_storage=float(payload.get("available_storage", 0.0)),
        current_task=payload.get("current_task", ""),
        status="ONLINE" if is_online else "OFFLINE",
        hostname=payload.get("hostname", ""),
        os_info=payload.get("os_info", ""),
        cpu_info=payload.get("cpu_info", ""),
        storage_info=payload.get("storage_info", ""),
        processor_info=payload.get("processor_info", ""),
        task_count=int(payload.get("task_count", 0)),
        network_latency=float(payload.get("network_latency", 0.0)),
        energy_estimate=float(payload.get("energy_estimate", 0.0)),
    )
    return agent, beat


def requeue_orphaned_tasks():
    """Release tasks assigned to MECs that are now offline/revoked."""
    count = 0
    for task in Task.objects.filter(status__in=["ASSIGNED", "RUNNING"], assigned_mec__isnull=False):
        if task.requeue_if_offline():
            count += 1
    return count


def ensure_default_connected_mec():
    """Return the first genuinely connected MEC, or None.

    A connected MEC only exists when another system ran the Edge Agent EXE,
    registered with a pairing code, was approved by the server and keeps
    sending fresh heartbeats. Nothing is fabricated here any more: no fake
    MEC-001, no forced approval, no invented heartbeat.
    """
    refresh_mec_status()
    return connected_mec_queryset().first()
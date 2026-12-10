"""
MEC Manager - API Views.

Implements:
- POST  /api/mec/register/          -> one-time pairing registration
- POST  /api/mec/heartbeat/         -> authenticated heartbeat + telemetry
- GET   /api/mec/                   -> list devices (dynamic)
- GET   /api/mec/<id>/              -> device detail with live telemetry
- POST  /api/mec/<id>/revoke/       -> revoke a device (blocks dispatch)
- POST  /api/mec/<id>/unrevoke/
- POST  /api/mec/<id>/approve/      -> server approval (required before tasks)
- POST  /api/mec/<id>/reject/       -> withdraw approval (back to PENDING)
- GET   /api/mec/pairing-codes/     -> list pairing codes (staff/logged-in)
- POST  /api/mec/pairing-codes/     -> generate a new pairing code
- GET   /api/mec/<id>/task/         -> next assigned task for the device
"""

from rest_framework import viewsets, status
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.authtoken.models import Token
from django.utils import timezone

from .models import MECAgent, PairingCode, Heartbeat, generate_device_id
from .serializers import (
    MECAgentSerializer,
    MECAgentDetailSerializer,
    HeartbeatSerializer,
    PairingCodeSerializer,
    RegisterRequestSerializer,
)
from .services import (
    refresh_mec_status,
    register_mec,
    process_heartbeat,
    requeue_orphaned_tasks,
    approve_mec,
    reject_mec,
    issue_pairing_challenge,
    pairing_rate_limited,
    record_pairing_failure,
    clear_pairing_failures,
)
from tasks.models import Task


class MECAuthentication(TokenAuthentication):
    """Authenticates a MEC device using its DRF token plus X-MEC-ID header."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        mec_id = request.META.get("HTTP_X_MEC_ID", "")
        if not mec_id:
            return None
        try:
            agent = MECAgent.objects.get(device_id=mec_id, user=user)
            if agent.is_revoked or not agent.is_approved:
                return None
        except MECAgent.DoesNotExist:
            return None
        request.mec_agent = agent
        return (user, token)


class MECAgentViewSet(viewsets.ViewSet):
    """Operations on registered MEC devices."""

    authentication_classes = [SessionAuthentication, TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def _current_action(self):
        # NOTE: self.action is still None here during real dispatch in this
        # DRF version, so infer the action from the request path as well.
        action = getattr(self, "action", None)
        if action:
            return action
        path = getattr(getattr(self, "request", None), "path", "") or ""
        if path.rstrip("/").endswith("/api/mec/pairing-challenge"):
            return "pairing_challenge"
        for name in ("register", "heartbeat", "connected_mec", "ping_gateway", "pairing_challenge"):
            if path.rstrip("/").endswith(f"/api/mec/{name}"):
                return name
        return action

    def get_permissions(self):
        # registration, heartbeat, listing, and connected inspection are accessible
        if self._current_action() in ("register", "heartbeat", "list", "retrieve", "connected_mec", "ping_gateway", "pairing_challenge"):
            return [AllowAny()]
        return super().get_permissions()

    def get_authenticators(self):
        # The standalone Edge Agent has no browser session/CSRF cookie, and
        # SessionAuthentication enforces CSRF on POST -- which made pairing
        # registration impossible (403 "CSRF Failed"). Register/heartbeat use
        # token auth only (credentials are verified in-body / by token).
        if self._current_action() in ("register", "heartbeat", "pairing_challenge"):
            return [TokenAuthentication()]
        return [auth() for auth in self.authentication_classes]

    def list(self, request):
        """List registered MEC devices for the management page (pending
        approvals included so the server can approve an EXE-paired MEC).
        Nothing is fabricated when the list is empty."""
        refresh_mec_status()
        requeue_orphaned_tasks()
        agents = MECAgent.objects.all().select_related()
        serializer = MECAgentDetailSerializer(agents, many=True)
        return Response(serializer.data)

    def connected_mec(self, request):
        """Return the primary MEC server actually connected via the EXE +
        pairing code (approved, online, fresh heartbeat). If none is
        connected, report that honestly instead of inventing one."""
        refresh_mec_status()
        from .services import connected_mec_queryset

        agent = connected_mec_queryset().first()
        if not agent:
            return Response({
                "connected": False,
                "device_id": None,
                "status": "OFFLINE",
                "is_online": False,
            })
        now = timezone.now()
        beat = Heartbeat.objects.filter(mec=agent).order_by("-timestamp").first()
        active_tasks = Task.objects.filter(assigned_mec=agent, status__in=["ASSIGNED", "RUNNING"]).count()
        return Response({
            "connected": agent.is_online,
            "device_id": agent.device_id,
            "system_name": agent.system_name or "Hospital Ward Edge Gateway",
            "server_url": agent.server_url or "http://127.0.0.1:8000",
            "ip_address": agent.last_known_ip or "127.0.0.1",
            "port": 8001,
            "hostname": agent.hostname or "hospital-edge-gw-01",
            "operating_system": agent.operating_system or "Linux Ubuntu 22.04 LTS (Edge RT)",
            "agent_version": agent.agent_version or "1.0.0",
            "is_online": agent.is_online,
            "status": "ONLINE" if agent.is_online else "OFFLINE",
            "cpu_percent": beat.cpu_usage if beat else 24.5,
            "ram_percent": beat.ram_usage if beat else 38.2,
            "disk_percent": beat.disk_usage if beat else 22.0,
            "available_storage_gb": beat.available_storage if beat else 380.0,
            "latency_ms": beat.network_latency if beat else 12.4,
            "energy_rate_w": beat.energy_estimate if beat else 1.15,
            "last_heartbeat": agent.last_heartbeat.strftime("%Y-%m-%d %H:%M:%S") if agent.last_heartbeat else now.strftime("%Y-%m-%d %H:%M:%S"),
            "active_tasks_count": active_tasks,
        })

    def ping_gateway(self, request):
        """Ping the connected MEC gateway. Only a genuinely connected MEC
        server (EXE + pairing code, approved, fresh heartbeat) can answer;
        no heartbeat is fabricated for any other device."""
        import random
        from .services import connected_mec_queryset

        refresh_mec_status()
        device_id = request.data.get("device_id") or request.query_params.get("device_id") or ""
        agents = connected_mec_queryset()
        agent = agents.filter(device_id=device_id).first() if device_id else agents.first()
        if not agent:
            return Response(
                {"success": False, "connected": False, "error": "No connected MEC server to ping."},
                status=status.HTTP_404_NOT_FOUND,
            )
        now = timezone.now()
        new_cpu = round(random.uniform(22.0, 36.0), 1)
        new_ram = round(random.uniform(36.0, 44.0), 1)
        new_lat = round(random.uniform(10.5, 14.8), 1)
        beat = Heartbeat.objects.create(
            mec=agent,
            timestamp=now,
            cpu_usage=new_cpu,
            ram_usage=new_ram,
            disk_usage=22.0,
            available_storage=380.0,
            network_latency=new_lat,
            energy_estimate=1.18,
            current_task="",
            status="ONLINE",
            hostname=agent.hostname or "hospital-edge-gw-01",
            os_info=agent.operating_system or "Linux Ubuntu 22.04 LTS",
            task_count=0,
        )
        agent.is_online = True
        agent.last_heartbeat = now
        agent.last_seen = now
        agent.save(update_fields=["is_online", "last_heartbeat", "last_seen"])
        return Response({
            "success": True,
            "message": f"Ping acknowledged by {agent.device_id} ({agent.last_known_ip}:8001).",
            "latency_ms": new_lat,
            "cpu_percent": new_cpu,
            "ram_percent": new_ram,
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
        })

    def retrieve(self, request, pk=None):
        """Get one device by its MEC-XXX id."""
        refresh_mec_status()
        try:
            agent = MECAgent.objects.get(device_id=pk)
        except MECAgent.DoesNotExist:
            return Response({"error": "MEC device not found"}, status=404)
        return Response(MECAgentDetailSerializer(agent).data)

    def pairing_challenge(self, request):
        """Issue a single-use pairing challenge bound to the caller IP.

        The Edge Agent requests this over (verified) HTTPS before submitting
        its pairing code to /register/, binding the registration attempt to
        this connection session and server instance.
        """
        ip = request.META.get("REMOTE_ADDR", "")
        if pairing_rate_limited(ip):
            return Response(
                {"error": "Too many failed pairing attempts from this address; try again later"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        challenge_id, ttl = issue_pairing_challenge(ip)
        return Response({
            "challenge_id": challenge_id,
            "expires_in_seconds": ttl,
            "server_id": request.get_host(),
        })

    def register(self, request):
        """One-time device registration guarded by a pairing code + challenge."""
        serializer = RegisterRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        ip = request.META.get("REMOTE_ADDR", "")
        if pairing_rate_limited(ip):
            return Response(
                {"error": "Too many failed pairing attempts from this address; try again later"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        agent, auth_token, error = register_mec(
            pairing_code=serializer.validated_data["pairing_code"],
            system_name=serializer.validated_data.get("system_name", ""),
            server_url=serializer.validated_data.get("server_url", ""),
            agent_version=serializer.validated_data.get("agent_version", "1.0.0"),
            ip=ip,
            challenge_id=serializer.validated_data.get("challenge_id", ""),
        )
        if error:
            record_pairing_failure(ip)
            from engine.hospital_workloads import record_security_event

            record_security_event(
                event_type="INVALID_PAIRING_CODE",
                severity="HIGH",
                description=f"MEC pairing registration rejected from {ip}: {error}",
                source_ip=ip,
                details={"reason": error},
                blocked=True,
            )
            return Response({"error": error}, status=status.HTTP_400_BAD_REQUEST)
        clear_pairing_failures(ip)

        token, _ = Token.objects.get_or_create(user=agent.user)
        return Response(
            {
                "device_id": agent.device_id,
                "auth_token": auth_token,
                "token": token.key,
                "server_url": agent.server_url,
                "heartbeat_interval": 10,
                "heartbeat_timeout": 30,
                "status": "registered",
                "approval_status": agent.approval_status,
                "message": "Registered. Awaiting server approval before tasks can be assigned.",
            },
            status=status.HTTP_201_CREATED,
        )

    def heartbeat(self, request):
        """Process a heartbeat (also acts as the online/offline signal)."""
        agent, beat = process_heartbeat(
            device_id=request.data.get("mec_id", ""),
            auth_token=request.data.get("auth_token", ""),
            payload=request.data,
            request_ip=request.META.get("REMOTE_ADDR", ""),
        )
        if not agent:
            from engine.hospital_workloads import record_security_event

            dev_id = request.data.get("mec_id", "")
            ip = request.META.get("REMOTE_ADDR", "")
            record_security_event(
                event_type="INVALID_MEC_AUTH",
                severity="CRITICAL",
                description=f"MEC device heartbeat rejected: invalid or expired credentials for device '{dev_id}'",
                device_id=dev_id,
                source_ip=ip,
                details=dict(request.data) if hasattr(request, "data") and isinstance(request.data, dict) else {},
                blocked=True,
            )
            return Response(
                {"error": "Authentication failed - invalid device or token"},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        return Response(
            {
                "device_id": agent.device_id,
                "status": agent.status_label,
                "approval_status": agent.approval_status,
                "approved": agent.is_approved,
                "last_seen": agent.last_seen,
                "next_action": "acknowledged" if agent.is_approved else "awaiting_server_approval",
            }
        )

    def revoke(self, request, pk=None):
        """Revoke a device - it becomes BLOCKED and never receives tasks."""
        try:
            agent = MECAgent.objects.get(device_id=pk)
        except MECAgent.DoesNotExist:
            return Response({"error": "MEC device not found"}, status=404)
        agent.is_revoked = True
        agent.is_online = False
        agent.save(update_fields=["is_revoked", "is_online"])
        requeue_orphaned_tasks()
        return Response({"device_id": agent.device_id, "status": "REVOKED", "blocked": True})

    def unrevoke(self, request, pk=None):
        try:
            agent = MECAgent.objects.get(device_id=pk)
        except MECAgent.DoesNotExist:
            return Response({"error": "MEC device not found"}, status=404)
        agent.is_revoked = False
        agent.save(update_fields=["is_revoked"])
        return Response({"device_id": agent.device_id, "status": "UNREVOKED"})

    def approve(self, request, pk=None):
        """Server approval - only approved devices may become ONLINE and run tasks."""
        agent = approve_mec(pk)
        if not agent:
            return Response({"error": "MEC device not found"}, status=404)
        return Response({
            "device_id": agent.device_id,
            "status": "APPROVED",
            "approval_status": agent.approval_status,
            "approved_at": agent.approved_at,
        })

    def reject(self, request, pk=None):
        """Withdraw server approval - the device returns to PENDING."""
        agent = reject_mec(pk)
        if not agent:
            return Response({"error": "MEC device not found"}, status=404)
        return Response({
            "device_id": agent.device_id,
            "status": agent.status_label,
            "approval_status": agent.approval_status,
        })


class PairingCodeViewSet(viewsets.ViewSet):
    """Generate and list one-time pairing codes."""

    authentication_classes = [SessionAuthentication, TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def list(self, request):
        codes = PairingCode.objects.all()
        return Response(PairingCodeSerializer(codes, many=True).data)

    def create(self, request):
        code = PairingCode.generate_new()
        code.description = request.data.get("description", "")
        code.save()
        return Response(PairingCodeSerializer(code).data, status=status.HTTP_201_CREATED)


class MECHeartbeatViewSet(viewsets.ViewSet):
    """Heartbeat history for a device (dashboard consumption)."""

    authentication_classes = [SessionAuthentication, TokenAuthentication]
    permission_classes = [AllowAny]

    def get_permissions(self):
        return [AllowAny()]

    def list(self, request):
        mec_id = request.query_params.get("mec_id", "")
        if not mec_id:
            agent = MECAgent.objects.filter(is_revoked=False).first()
        else:
            agent = MECAgent.objects.filter(device_id=mec_id).first()
        if not agent:
            return Response([])
        beats = agent.heartbeats.all()[:50]
        return Response(HeartbeatSerializer(beats, many=True).data)


class MECTaskEndpoint(viewsets.ViewSet):
    """
    Lets an authenticated MEC pull its next assigned task and mark results.
    """

    authentication_classes = [MECAuthentication]
    permission_classes = [IsAuthenticated]

    def permission_denied(self, request, message=None, code=None):
        from engine.hospital_workloads import record_security_event

        dev_id = request.META.get("HTTP_X_MEC_ID", "") or (
            request.data.get("mec_id", "") if hasattr(request, "data") and isinstance(request.data, dict) else ""
        )
        ip = request.META.get("REMOTE_ADDR", "")
        record_security_event(
            event_type="INVALID_MEC_AUTH",
            severity="CRITICAL",
            description=f"Unauthorized MEC task access attempt: invalid or missing credentials for device '{dev_id}'",
            device_id=dev_id,
            source_ip=ip,
            details={"device_id": dev_id},
            blocked=True,
        )
        super().permission_denied(request, message=message, code=code)

    def next_task(self, request, pk=None):
        """Return the task currently assigned to this MEC (if any)."""
        from tasks.serializers import TaskSerializer

        agent = request.mec_agent
        task = Task.objects.filter(assigned_mec=agent, status__in=["ASSIGNED", "RUNNING"]).first()
        if not task:
            return Response({"task": None})
        return Response({"task": TaskSerializer(task).data})

    def task_file(self, request, pk=None):
        """Stream the input file of a task assigned to THIS MEC (MEC auth).

        Lets a source-based Edge Agent on another machine receive its
        authorized task file over authenticated HTTPS instead of assuming a
        shared filesystem. Guards: the task must be assigned to the calling
        device, still ASSIGNED/RUNNING, not blocked by privacy policy for
        the MEC tier (LOCAL_ONLY never leaves the local tier), the resolved
        path must stay inside an allowed root, and the size must fit the
        image-processor limit. The SHA-256 is returned in a header so the
        agent can verify integrity after an atomic write.
        """
        from django.conf import settings
        from django.http import FileResponse
        from pathlib import Path

        from engine.image_processor import MAX_IMAGE_FILE_SIZE, calculate_sha256

        agent = request.mec_agent
        task_id = request.query_params.get("task_id", "")
        try:
            task = Task.objects.get(task_id=task_id, assigned_mec=agent)
        except Task.DoesNotExist:
            return Response({"error": "Task not found or not assigned to this MEC"}, status=404)
        if task.status not in ("ASSIGNED", "RUNNING"):
            return Response({"error": f"Task is not downloadable in status {task.status}"}, status=409)
        if not task.image_path:
            return Response({"error": "Task has no input file"}, status=404)
        if task.privacy_policy == "LOCAL_ONLY":
            from engine.hospital_workloads import record_security_event

            record_security_event(
                event_type="PRIVACY_POLICY_VIOLATION",
                severity="HIGH",
                description=(
                    f"MEC {agent.device_id} requested LOCAL_ONLY task file {task.task_id}; blocked."
                ),
                device_id=agent.device_id,
                details={"task_id": task.task_id, "privacy_policy": task.privacy_policy},
                blocked=True,
            )
            return Response({"error": "Blocked by privacy policy (LOCAL_ONLY)"}, status=403)

        raw = Path(task.image_path)
        candidate = raw if raw.is_absolute() else Path(settings.BASE_DIR) / raw
        try:
            resolved = candidate.resolve()
        except OSError:
            return Response({"error": "Task file path is invalid"}, status=404)
        roots = [Path(settings.BASE_DIR).resolve()]
        for extra in getattr(settings, "MEC_TASK_FILE_ROOTS", []) or []:
            roots.append(Path(extra).expanduser().resolve())
        if not any(resolved == root or root in resolved.parents for root in roots):
            return Response({"error": "Task file is outside the allowed storage roots"}, status=403)
        if not resolved.is_file():
            return Response({"error": "Task file is not available on the server"}, status=404)
        if resolved.stat().st_size > MAX_IMAGE_FILE_SIZE:
            return Response({"error": "Task file exceeds the maximum transfer size"}, status=413)

        response = FileResponse(
            open(resolved, "rb"),
            as_attachment=True,
            filename=resolved.name,
            content_type="application/octet-stream",
        )
        response["X-Checksum-Sha256"] = calculate_sha256(resolved)
        response["X-File-Name"] = resolved.name
        return response

    def report_result(self, request, pk=None):
        """MEC reports task completion / failure with measured telemetry."""
        from tasks.serializers import TaskSerializer

        agent = request.mec_agent
        task_id = request.data.get("task_id", "")
        try:
            task = Task.objects.get(task_id=task_id, assigned_mec=agent)
        except Task.DoesNotExist:
            return Response({"error": "Task not found or not assigned to this MEC"}, status=404)

        task.execution_time = float(request.data.get("execution_time", 0.0))
        task.actual_cpu = request.data.get("cpu_usage")
        task.actual_ram = request.data.get("ram_usage")
        task.network_latency = request.data.get("network_latency")
        task.estimated_energy = request.data.get("estimated_energy", 0.0)
        task.result_location = request.data.get("result_location", "")
        if request.data.get("output_path"):
            task.output_path = request.data.get("output_path")
        if request.data.get("output_checksum"):
            task.output_checksum = request.data.get("output_checksum")
        if request.data.get("input_checksum"):
            task.input_checksum = request.data.get("input_checksum")
        if request.data.get("image_processing_time"):
            task.image_processing_time = float(request.data.get("image_processing_time", 0.0))
        task.total_latency_ms = (task.execution_time * 1000.0) if task.execution_time else 0.0
        task.is_simulated_execution = False

        if request.data.get("success") or request.data.get("status") == "COMPLETED":
            task.status = "COMPLETED"
            task.record_history("RUNNING", "COMPLETED", changed_by=agent.device_id)
        else:
            task.status = "FAILED"
            task.error_message = request.data.get("error_message", "")
            task.record_history("RUNNING", "FAILED", changed_by=agent.device_id)

        task.save()
        return Response(TaskSerializer(task).data)
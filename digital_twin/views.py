import csv
import io
from datetime import datetime, timezone
from django.http import HttpResponse

from rest_framework import viewsets, status
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.authentication import SessionAuthentication, TokenAuthentication

from engine.digital_twin import DigitalTwin
from engine.scheduler import Scheduler
from engine.storage_simulator import StorageSimulator
from engine.security_monitor import SecurityMonitor
from mec_manager.services import refresh_mec_status
from tasks.services import run_ga_dispatch, build_task_dict
from datasets.models import MedicalDatasetSample
from tasks.models import Task


class DigitalTwinViewSet(viewsets.ViewSet):
    """Digital Twin state and interaction endpoints."""

    authentication_classes = [SessionAuthentication, TokenAuthentication]
    permission_classes = [AllowAny]

    def list(self, request):
        refresh_mec_status()
        twin = DigitalTwin()
        snapshot = twin.snapshot()
        snapshot["online_mecs"] = sum(
            1 for r in snapshot["resources"] if r["resource_id"].startswith("MEC-") and r["availability"]
        )
        snapshot["offline_mecs"] = len(
            [r for r in snapshot["resources"] if r["resource_id"].startswith("MEC-") and not r["availability"]]
        )
        return Response(snapshot)

    def resources(self, request):
        refresh_mec_status()
        return Response(DigitalTwin().states())

    def attack(self, request):
        """Simulate an attack on a virtual resource (never affects real hosts)."""
        resource_id = request.data.get("resource_id")
        attack_type = request.data.get("attack_type", "DDoS")
        severity = float(request.data.get("severity", 0.5))
        twin = DigitalTwin()
        result = twin.apply_attack(resource_id, attack_type, severity)
        if not result.get("applied"):
            return Response(result, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)

    def mitigate(self, request):
        """Quarantine a virtual resource (simulated)."""
        resource_id = request.data.get("resource_id")
        twin = DigitalTwin()
        result = twin.quarantine(resource_id)
        if not result:
            return Response({"error": "Resource not found"}, status=404)
        return Response(result)

    def unquarantine(self, request):
        resource_id = request.data.get("resource_id")
        twin = DigitalTwin()
        result = twin.unquarantine(resource_id)
        if not result:
            return Response({"error": "Resource not found"}, status=404)
        return Response(result)

    def schedule(self, request):
        """Run the GA scheduler against queued tasks (DB-backed)."""
        result = run_ga_dispatch(
            population=int(request.data.get("population", 40)),
            generations=int(request.data.get("generations", 30)),
        )
        return Response(result)

    def storage_status(self, request):
        """Virtual storage lab status (simulation)."""
        sim = StorageSimulator()
        return Response(sim.status())

    def storage_attack(self, request):
        """Simulate an attack on virtual storage (never touches real disks)."""
        sim = StorageSimulator()
        storage_id = str(request.data.get("storage_id", "STORAGE-A")).upper()
        severity = min(1.0, max(0.0, float(request.data.get("severity", 0.5))))
        result = sim.attack(storage_id, severity)
        return Response(result)

    def storage_recover(self, request):
        sim = StorageSimulator()
        storage_id = str(request.data.get("storage_id", "STORAGE-A")).upper()
        stor = sim.storages.get(storage_id)
        if not stor:
            return Response({"ok": False, "message": "Unknown storage target"}, status=400)
        result = stor.recover()
        result["ok"] = True
        return Response(result)

    def security(self, request):
        """Live security posture built from the real digital twin + DB."""
        refresh_mec_status()
        twin = DigitalTwin()
        from engine.attack_simulator import AttackSimulator

        monitor = SecurityMonitor()
        overview = monitor.overview(twin, AttackSimulator(twin))
        states = twin.states()
        risk = max((s.get("security_risk", 0) for s in states), default=0.0)
        enriched = []
        for s in states:
            s = dict(s)
            s["risk_label"] = (
                "CRITICAL" if risk >= 0.8 else "HIGH" if risk >= 0.6 else "MEDIUM" if risk >= 0.3 else "LOW"
            )
            enriched.append(s)

        alerts = list(monitor.get_alerts(limit=50))
        try:
            from datasets.models import SecurityAuditEvent
            for ev in SecurityAuditEvent.objects.order_by("-timestamp")[:50]:
                alerts.append({
                    "timestamp": ev.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                    "kind": ev.event_type,
                    "severity": ev.severity.lower(),
                    "resource": ev.task_id or ev.source_ip or "STORAGE",
                    "message": f"[{ev.event_type}] {ev.description} (Blocked: {ev.blocked})",
                })
            alerts.sort(key=lambda x: str(x.get("timestamp", "")), reverse=True)
        except Exception:
            pass

        return Response(
            {
                "overview": overview,
                "threat_level": monitor.threat_level(twin),
                "max_risk": round(risk, 3),
                "alerts": alerts,
                "resources": enriched,
            }
        )

    def scene(self, request):
        """Read-only topology snapshot assembled from existing SecureDT records."""
        import hashlib
        import json
        import posixpath

        from django.conf import settings
        from django.db.models import Count
        from django.utils import timezone

        from datasets.models import (
            DatasetAnalysisReport,
            DatasetInventoryItem,
            DatasetStorageReplica,
            DatasetUpload,
            SecurityAuditEvent,
            StorageDestination,
        )
        from engine.policy_engine import PolicyEngine
        from mec_manager.models import MECAgent
        from tasks.models import SchedulingDecision, Task

        refresh_mec_status()
        twin = DigitalTwin()
        states = twin.states()
        state_by_id = {r["resource_id"]: r for r in states}
        timeout = getattr(settings, "HEARTBEAT_TIMEOUT_SECONDS", 30)

        resources = []
        for r in states:
            resources.append(
                {
                    "resource_id": r["resource_id"],
                    "resource_type": r["resource_type"],
                    "status": r["status"],
                    "is_online": bool(r["is_online"]),
                    "availability": bool(r["availability"]),
                    "is_stale": bool(r["is_stale"]),
                    "is_simulated": bool(r["is_simulated"]),
                    "telemetry_mode": r["telemetry_mode"],
                    "freshness_seconds": round(r["freshness_seconds"], 1),
                    "cpu_utilization": round(r["cpu_utilization"], 3),
                    "memory_utilization": round(r["memory_utilization"], 3),
                    "network_latency_ms": round(r["network_latency_ms"], 1),
                    "security_risk": round(r["security_risk"], 3),
                    "active_tasks": r["active_tasks"],
                }
            )

        active_counts = {}
        for row in Task.objects.filter(status__in=["ASSIGNED", "RUNNING"]).values_list(
            "assigned_node", flat=True
        ):
            if row:
                active_counts[row] = active_counts.get(row, 0) + 1

        from mec_manager.services import connected_mec_queryset

        mecs = []
        for agent in connected_mec_queryset():
            rid = agent.device_id.upper()
            res = state_by_id.get(rid)
            if res:
                freshness = res["freshness_seconds"]
                stale = res["is_stale"]
            else:
                freshness = (
                    (timezone.now() - agent.last_seen).total_seconds()
                    if agent.last_seen
                    else None
                )
                stale = freshness is None or freshness > timeout

            if agent.is_revoked or not agent.is_online or stale:
                connection = "OFFLINE"
            elif not agent.is_approved:
                connection = "CONNECTING"
            else:
                connection = "CONNECTED"

            mecs.append(
                {
                    "device_id": agent.device_id,
                    "connection_state": connection,
                    "eligible": connection == "CONNECTED" and bool(agent.is_approved),
                    "heartbeat_freshness_seconds": round(freshness, 1)
                    if freshness is not None
                    else None,
                    "telemetry_mode": res["telemetry_mode"] if res else "UNKNOWN",
                    "cpu_utilization": res["cpu_utilization"] if res else None,
                    "memory_utilization": res["memory_utilization"] if res else None,
                    "active_tasks": active_counts.get(rid, 0),
                }
            )

        destination_rows = {
            d.destination_id: d for d in StorageDestination.objects.all()
        }
        replica_counts = {
            row["storage_destination__destination_id"]: row["count"]
            for row in DatasetStorageReplica.objects.values(
                "storage_destination__destination_id"
            ).annotate(count=Count("id"))
        }
        inventory_counts = {
            row["selected_destination"]: row["count"]
            for row in DatasetInventoryItem.objects.exclude(
                selected_destination="UNASSIGNED"
            )
            .values("selected_destination")
            .annotate(count=Count("id"))
        }
        tier_task_counts = {
            row["assigned_tier"]: row["count"]
            for row in Task.objects.filter(status__in=["ASSIGNED", "RUNNING"])
            .exclude(assigned_tier="")
            .values("assigned_tier")
            .annotate(count=Count("id"))
        }
        tiers = []
        for key, dest in destination_rows.items():
            tiers.append(
                {
                    "destination_id": key,
                    "destination_type": dest.destination_type,
                    "name": dest.name,
                    "is_emulator": bool(dest.is_emulator),
                    "privacy_tier_allowed": dest.privacy_tier_allowed,
                    "capacity_bytes": dest.capacity_bytes,
                    "used_bytes": dest.used_bytes,
                }
            )

        item_by_name = {}
        for item in DatasetInventoryItem.objects.all().only(
            "relative_path", "privacy_policy", "declared_source"
        ):
            item_by_name[posixpath.basename(item.relative_path)] = item

        known_sources = {r["resource_id"] for r in states} | set(destination_rows)
        transfer_states = {
            "PENDING": "WAITING",
            "COPYING": "TRANSFERRING",
            "VERIFIED": "COMPLETED",
            "FAILED": "FAILED",
            "BLOCKED_BY_POLICY": "BLOCKED",
            "UNAVAILABLE": "FAILED",
        }
        transfers = []
        replicas = DatasetStorageReplica.objects.select_related(
            "storage_destination"
        ).order_by("-created_at")[:12]
        for replica in replicas:
            item = item_by_name.get(posixpath.basename(replica.relative_key))
            policy = item.privacy_policy if item else "UNKNOWN"
            declared = (item.declared_source or "").upper() if item else ""
            source_known = declared in known_sources
            suffix = ""
            if item and getattr(item, "format", ""):
                candidate = "".join(
                    c for c in item.format.lower() if c.isalnum()
                )[:5]
                suffix = f".{candidate}" if candidate else ""
            digest = hashlib.sha256(replica.replica_id.encode("utf-8")).hexdigest()[
                :8
            ].upper()
            transfers.append(
                {
                    "transfer_id": f"DATA-{digest}",
                    "label": f"DATA-{digest}{suffix}",
                    "source": declared if source_known else "SOURCE NOT RECORDED",
                    "source_known": source_known,
                    "destination": replica.storage_destination.destination_id,
                    "state": transfer_states.get(
                        replica.replication_status, "WAITING"
                    ),
                    "privacy_policy": policy,
                    "recorded_at": replica.created_at.isoformat(),
                }
            )

        tasks = []
        for task in Task.objects.order_by("-created_at")[:20]:
            tasks.append(
                {
                    "task_id": task.task_id,
                    "status": task.status,
                    "privacy_policy": task.privacy_policy,
                    "assigned_node": task.assigned_node
                    or (task.assigned_mec.device_id if task.assigned_mec else ""),
                    "assigned_tier": task.assigned_tier,
                    "recorded_at": task.created_at.isoformat(),
                }
            )

        decisions = []
        for decision in SchedulingDecision.objects.order_by("-timestamp")[:6]:
            objective = {}
            try:
                parsed = json.loads(decision.objective_scores or "{}")
                if isinstance(parsed, dict):
                    objective = {
                        k: round(float(v), 4)
                        for k, v in parsed.items()
                        if isinstance(v, (int, float)) and not isinstance(v, bool)
                    }
            except (ValueError, TypeError):
                objective = {}
            try:
                rejected = json.loads(decision.rejected_candidates or "[]")
            except (ValueError, TypeError):
                rejected = []
            decisions.append(
                {
                    "task_id": decision.task.task_id,
                    "algorithm": decision.algorithm,
                    "selected_resource": decision.selected_resource,
                    "selected_tier": decision.selected_tier,
                    "objective_scores": objective,
                    "rejected_count": len(rejected) if hasattr(rejected, "__len__") else 0,
                    "recorded_at": decision.timestamp.isoformat(),
                }
            )

        policies = {}
        for policy in ["LOCAL_ONLY", "TRUSTED_EDGE", "CLOUD_ALLOWED"]:
            probe = {
                "privacy_policy": policy,
                "operation": "normalize_clahe",
                "memory_mb": 256,
            }
            eligible = PolicyEngine.get_eligible_resources(probe, states)
            policies[policy] = {
                "allowed_tiers": sorted(
                    {r["resource_type"].upper() for r in eligible}
                ),
                "eligible_resources": [r["resource_id"] for r in eligible],
            }

        events = []
        for event in SecurityAuditEvent.objects.order_by("-timestamp")[:12]:
            events.append(
                {
                    "event_id": event.event_id,
                    "event_type": event.event_type,
                    "severity": event.severity,
                    "blocked": bool(event.blocked),
                    "verdict": "BLOCKED" if event.blocked else "RECORDED",
                    "task_id": event.task_id,
                    "device_id": event.device_id,
                    "recorded_at": event.timestamp.isoformat(),
                }
            )

        latest_upload_row = DatasetUpload.objects.order_by("-uploaded_at").first()
        latest_report_row = DatasetAnalysisReport.objects.order_by("-created_at").first()
        latest_upload = None
        if latest_upload_row:
            latest_upload = {
                "upload_id": latest_upload_row.upload_id,
                "status": latest_upload_row.status,
                "execution_mode": latest_upload_row.execution_mode,
                "total_files_count": latest_upload_row.total_files_count,
                "total_uncompressed_bytes": latest_upload_row.total_uncompressed_bytes,
                "uploaded_at": latest_upload_row.uploaded_at.isoformat()
                if latest_upload_row.uploaded_at
                else None,
            }
        latest_analysis = None
        if latest_report_row:
            latest_analysis = {
                "report_id": latest_report_row.report_id,
                "created_at": latest_report_row.created_at.isoformat()
                if latest_report_row.created_at
                else None,
                "analysis_duration_ms": round(latest_report_row.analysis_duration_ms, 1),
                "scheduling_duration_ms": round(latest_report_row.scheduling_duration_ms, 1),
                "has_inventory": bool(latest_report_row.inventory_json),
                "has_allocation": bool(latest_report_row.allocation_json),
            }

        has_validation_failure = any(
            e["event_type"] == "ZIP_VALIDATION_ERROR" for e in events
        )
        has_policy_violation = any(
            e["event_type"] == "PRIVACY_POLICY_VIOLATION" for e in events
        )
        completed_tasks = sum(1 for t in tasks if t["status"] in ("COMPLETED", "SUCCEEDED"))
        connected_mecs = sum(
            1 for m in mecs if m["connection_state"] == "CONNECTED"
        )
        server = {
            "id": "CENTRAL",
            "label": "SecureDT Central Server",
            "status": "ONLINE",
            "registered_mecs": len(mecs),
            "connected_mecs": connected_mecs,
            "active_tasks": len(active_counts),
            "active_transfers": sum(
                1
                for t in transfers
                if t["state"] in ("TRANSFERRING", "WAITING")
            ),
        }
        capabilities = {
            "encryption_confirmed": False,
            "policy_enforcement": True,
            "ga_scheduler": True,
            "heartbeat_timeout_seconds": timeout,
            "transfer_progress_available": False,
        }

        def stage(step, stage_id, title, source, destination, status, detail, data_source):
            return {
                "step": step,
                "id": stage_id,
                "title": title,
                "source": source,
                "destination": destination,
                "status": status,
                "detail": detail,
                "data_source": data_source,
            }

        workflow_stages = [
            stage(1, "infrastructure", "Infrastructure Overview", "CENTRAL", "CENTRAL",
                  "AVAILABLE", f"{connected_mecs} connected MEC server(s) (EXE + pairing code, approved, online).", "BACKEND"),
            stage(2, "dataset_source", "Dataset Source Selection", "CLIENT", "CENTRAL",
                  "AVAILABLE" if latest_upload else "PENDING",
                  f"Latest sanitized upload record: {latest_upload['upload_id']}" if latest_upload
                  else "No dataset upload record yet.", "BACKEND"),
            stage(3, "zip_upload", "ZIP Upload", "CLIENT", "CENTRAL",
                  "AVAILABLE" if latest_upload else "PENDING",
                  f"Latest upload status: {latest_upload['status']} ({latest_upload['execution_mode']})"
                  if latest_upload else "No upload status is recorded yet.", "BACKEND"),
            stage(4, "zip_validation", "Archive Validation", "CENTRAL", "CENTRAL",
                  "BLOCKED" if has_validation_failure else "AVAILABLE" if latest_upload else "PENDING",
                  "A recorded ZIP validation error exists." if has_validation_failure
                  else "Validation is enforced; no recorded failure in recent events."
                  if latest_upload else "No validation result is recorded yet.", "BACKEND"),
            stage(5, "dataset_analysis", "Dataset Analysis", "CENTRAL", "CENTRAL",
                  "AVAILABLE" if latest_analysis else "PENDING",
                  f"Latest report {latest_analysis['report_id']} is available."
                  if latest_analysis else "No analysis report is recorded yet.", "BACKEND"),
            stage(6, "privacy_policy", "Privacy Policy Check", "CENTRAL", "CENTRAL",
                  "AVAILABLE",
                  f"{len(policies)} policies available; "
                  f"{'a policy violation is recorded' if has_policy_violation else 'no recent policy violation recorded'}.",
                  "BACKEND"),
            stage(7, "resource_monitoring", "Digital Twin Resource State", "CENTRAL", "LOCAL",
                  "AVAILABLE", f"{len(resources)} resources report digital-twin state.", "BACKEND"),
            stage(8, "ga_scheduling", "Genetic Algorithm Scheduling", "CENTRAL", "CENTRAL",
                  "AVAILABLE" if decisions else "BACKEND_CAPABILITY",
                  f"{len(decisions)} recorded benchmark decision(s)." if decisions
                  else "GA service is available; normal dispatch decisions are not persisted.", "BACKEND"),
            stage(9, "resource_selection", "Resource Selection", "CENTRAL",
                  decisions[0]["selected_resource"] if decisions else "CENTRAL",
                  "AVAILABLE" if decisions else "PENDING",
                  f"Latest recorded selection: {decisions[0]['selected_resource']}" if decisions
                  else "No recorded selection is available.", "BACKEND"),
            stage(10, "file_transfer", "Data Transfer", "LOCAL", "MEC_STORAGE",
                   "AVAILABLE" if transfers else "PENDING",
                   f"{len(transfers)} recorded transfer state(s)." if transfers
                   else "No replica transfer record is available.", "BACKEND"),
            stage(11, "task_processing", "Task Processing", "CENTRAL", "LOCAL",
                   "AVAILABLE" if tasks else "PENDING",
                   f"{len(tasks)} task record(s); {completed_tasks} complete.", "BACKEND"),
            stage(12, "result_delivery", "Result Delivery", "LOCAL", "CENTRAL",
                   "AVAILABLE" if completed_tasks else "PENDING",
                   f"{completed_tasks} completed task record(s)." if completed_tasks
                   else "No completed task is recorded yet.", "BACKEND"),
            stage(13, "storage_allocation", "Storage Allocation", "CENTRAL", "MEC_STORAGE",
                   "AVAILABLE", f"{len(tiers)} storage tier(s) are configured.", "BACKEND"),
            stage(14, "task_completion", "Task Completion", "CENTRAL", "LOCAL",
                   "AVAILABLE" if completed_tasks else "PENDING",
                   f"{completed_tasks} task(s) reached a completed state." if completed_tasks
                   else "No confirmed task completion is recorded.", "BACKEND"),
            stage(15, "security_audit", "Security Audit Summary", "ATTACKER", "CENTRAL",
                   "AVAILABLE" if events else "PENDING",
                   f"{len(events)} recent audit event(s)." if events
                   else "No recent audit event is recorded.", "BACKEND"),
        ]
        workflow = {
            "live_mode_available": bool(latest_upload or tasks or events),
            "latest_upload": latest_upload,
            "latest_analysis": latest_analysis,
            "stages": workflow_stages,
        }
        security_layers = [
            {
                "id": "upload_validation",
                "label": "Upload Validation",
                "status": "ENFORCED",
                "evidence": "ZIP readability, corruption, path-traversal, executable-extension and archive-size checks.",
            },
            {
                "id": "authentication_authorization",
                "label": "Authentication & Authorization",
                "status": "PARTIAL",
                "evidence": "MEC task and result endpoints require agent authentication; several dashboard APIs are AllowAny.",
            },
            {
                "id": "privacy_aware_scheduling",
                "label": "Privacy-Aware Scheduling",
                "status": "ENFORCED",
                "evidence": "Policy engine screens eligible resources and replication blocks policy violations.",
            },
            {
                "id": "resource_trust_availability",
                "label": "Resource Trust & Availability",
                "status": "ENFORCED",
                "evidence": "MEC approval, revocation and heartbeat staleness determine eligibility.",
            },
            {
                "id": "security_audit",
                "label": "Security Audit",
                "status": "ENFORCED",
                "evidence": "Persistent audit records exist for validation, policy, authentication and task events.",
            },
            {
                "id": "data_protection",
                "label": "Data Protection",
                "status": "POLICY_ONLY",
                "evidence": "Transport encryption is not confirmed; the shield is a policy visualization only.",
            },
        ]
        simulation_catalog = [
            {
                "id": "UNAUTHORIZED_TASK_SUBMISSION",
                "label": "Unauthorized Task Submission",
                "target": "CENTRAL",
                "backend_evidence": "UNAUTHORIZED_TASK_SUBMISSION audit event type exists.",
            },
            {
                "id": "INVALID_MEC_AUTH",
                "label": "Invalid MEC Credentials",
                "target": "MEC",
                "backend_evidence": "INVALID_MEC_AUTH audit event type exists.",
            },
            {
                "id": "ZIP_VALIDATION_ERROR",
                "label": "Invalid ZIP Archive",
                "target": "CENTRAL",
                "backend_evidence": "Archive validation errors are recorded in audit events.",
            },
            {
                "id": "PRIVACY_POLICY_VIOLATION",
                "label": "Privacy Policy Violation",
                "target": "CLOUD",
                "backend_evidence": "Policy engine blocks ineligible destinations.",
            },
            {
                "id": "OFFLINE_MEC_RESOURCE",
                "label": "Offline MEC Resource",
                "target": "MEC",
                "backend_evidence": "Heartbeat staleness and approval state mark MEC resources offline.",
            },
            {
                "id": "TASK_QUEUE_ACCESS",
                "label": "Unauthorized Queue Access",
                "target": "CENTRAL",
                "backend_evidence": "Task queue access control is not confirmed.",
            },
            {
                "id": "REPEATED_SUSPICIOUS_REQUESTS",
                "label": "Repeated Suspicious Requests",
                "target": "CENTRAL",
                "backend_evidence": "Bounded visualization only; no real requests are generated.",
            },
            {
                "id": "TRANSFER_INTERRUPTION",
                "label": "Transfer Interruption",
                "target": "MEC_STORAGE",
                "backend_evidence": "Replica states record FAILED and UNAVAILABLE outcomes.",
            },
        ]
        client_devices = [
            {
                "client_id": "CLIENT-LOCAL",
                "label": "Dataset Submission Client",
                "client_type": "WEB_UPLOAD_CLIENT",
                "is_simulated": False,
                "note": "Logical client represented by the existing web upload interface.",
            }
        ]

        def clean_number(value, default=None):
            try:
                number = float(value)
            except (TypeError, ValueError):
                return default
            if number != number or number in (float("inf"), float("-inf")):
                return default
            return number

        def non_negative_int(value):
            number = clean_number(value)
            if number is None:
                return None
            return max(0, int(number))

        def safe_percent(used, capacity):
            if used is None or capacity is None or capacity <= 0:
                return None
            return round(min(100.0, used * 100.0 / capacity), 1)

        def telemetry_for(resource_id, fallback):
            res = state_by_id.get(resource_id)
            if not res:
                return {
                    "status": "UNKNOWN",
                    "telemetry_mode": fallback,
                    "is_simulated": False,
                    "is_stale": False,
                    "freshness_seconds": None,
                    "cpu_utilization": None,
                    "memory_utilization": None,
                    "network_latency_ms": None,
                    "active_tasks": 0,
                }
            return {
                "status": res["status"],
                "telemetry_mode": res["telemetry_mode"],
                "is_simulated": bool(res["is_simulated"]),
                "is_stale": bool(res["is_stale"]),
                "freshness_seconds": round(res["freshness_seconds"], 1),
                "cpu_utilization": round(res["cpu_utilization"], 3),
                "memory_utilization": round(res["memory_utilization"], 3),
                "network_latency_ms": round(res["network_latency_ms"], 1),
                "active_tasks": res["active_tasks"],
            }

        def storage_detail(node_id, destination_id, label, node_kind, status, resource_id=None):
            dest = destination_rows.get(destination_id)
            used = non_negative_int(dest.used_bytes) if dest else None
            capacity = non_negative_int(dest.capacity_bytes) if dest else None
            free = (
                max(0, capacity - used)
                if used is not None and capacity is not None
                else None
            )
            telemetry = telemetry_for(
                resource_id,
                "SIMULATED_CLOUD" if dest and dest.is_emulator else "CONFIGURED_STORAGE",
            )
            simulated = bool(dest and dest.is_emulator) or bool(telemetry["is_simulated"])
            note = (
                "CLOUD is an emulator; storage figures are SIMULATED STORAGE DATA."
                if simulated
                else "Storage figures are read from configured backend records."
            )
            return {
                "device_id": node_id,
                "label": label,
                "device_type": "STORAGE_TIER",
                "node_kind": node_kind,
                "status": status,
                "telemetry_mode": telemetry["telemetry_mode"],
                "is_simulated": simulated,
                "is_emulator": bool(dest.is_emulator) if dest else False,
                "is_stale": telemetry["is_stale"],
                "freshness_seconds": telemetry["freshness_seconds"],
                "cpu_utilization": telemetry["cpu_utilization"],
                "memory_utilization": telemetry["memory_utilization"],
                "network_latency_ms": telemetry["network_latency_ms"],
                "privacy_tier_allowed": dest.privacy_tier_allowed if dest else "Not available",
                "capacity_bytes": capacity,
                "used_bytes": used,
                "free_bytes": free,
                "utilization_percent": safe_percent(used, capacity),
                "replica_count": replica_counts.get(destination_id, 0),
                "inventory_item_count": inventory_counts.get(destination_id, 0),
                "assigned_task_count": tier_task_counts.get(destination_id, 0),
                "details_note": note,
            }

        device_details = {
            "CENTRAL": {
                "device_id": "CENTRAL",
                "label": server["label"],
                "device_type": "CONTROL_PLANE",
                "node_kind": "central",
                "status": server["status"],
                "telemetry_mode": "BACKEND_SNAPSHOT",
                "is_simulated": False,
                "registered_mecs": server["registered_mecs"],
                "connected_mecs": server["connected_mecs"],
                "active_tasks": server["active_tasks"],
                "active_transfers": server["active_transfers"],
                "policy_enforcement": capabilities["policy_enforcement"],
                "encryption_confirmed": capabilities["encryption_confirmed"],
                "details_note": "Protection policy visualization only; no transport encryption is confirmed by the application.",
            },
            "LOCAL": storage_detail(
                "LOCAL", "LOCAL_STORAGE", "Local Workstation", "local", "ONLINE", "LOCAL"
            ),
            "CLOUD": storage_detail(
                "CLOUD",
                "CLOUD_STORAGE",
                "Cloud Storage Tier",
                "cloud",
                "ONLINE",
                "CLOUD",
            ),
            "MEC_STORAGE": storage_detail(
                "MEC_STORAGE", "MEC_STORAGE", "MEC Storage Tier", "edge-store", "ONLINE"
            ),
        }
        for mec in mecs:
            rid = mec["device_id"]
            res = state_by_id.get(rid.upper())
            device_details[rid] = {
                "device_id": rid,
                "label": rid,
                "device_type": "EDGE_AGENT",
                "node_kind": "mec",
                "status": mec["connection_state"],
                "telemetry_mode": mec["telemetry_mode"],
                "is_simulated": False,
                "is_stale": bool(res and res["is_stale"]),
                "freshness_seconds": mec["heartbeat_freshness_seconds"],
                "cpu_utilization": mec["cpu_utilization"],
                "memory_utilization": mec["memory_utilization"],
                "network_latency_ms": res["network_latency_ms"] if res else None,
                "active_tasks": mec["active_tasks"],
                "shared_storage_tier_id": "MEC_STORAGE",
                "storage_is_shared": True,
                "details_note": "Storage is reported at the shared MEC_STORAGE tier, not for this individual agent.",
            }
        device_details["ATTACKER"] = {
            "device_id": "ATTACKER",
            "label": "Simulated Attacker",
            "device_type": "SIMULATION",
            "node_kind": "attacker",
            "status": "SIMULATED",
            "telemetry_mode": "LOCAL_SIMULATION",
            "is_simulated": True,
            "details_note": "This node exists only for labeled defensive attack simulations; no real host is represented.",
        }

        return Response(
            {
                "mode": "live",
                "generated_at": timezone.now().isoformat(),
                "server": server,
                "resources": resources,
                "mec_devices": mecs,
                "tiers": tiers,
                "transfers": transfers,
                "tasks": tasks,
                "scheduling": {
                    "decisions": decisions,
                    "decision_source": "recorded SchedulingDecision records",
                },
                "security_events": events,
                "policies": policies,
                "capabilities": capabilities,
                "device_details": device_details,
                "workflow": workflow,
                "security_layers": security_layers,
                "simulation_catalog": simulation_catalog,
                "client_devices": client_devices,
            }
        )

    def hover_details(self, request):
        """Read-only, dataset-scoped hover information for every 3D object.

        Every value comes from existing SecureDT records (MEC agents and
        heartbeats, storage destinations, inventory/replica rows, tasks and
        audit events). Missing telemetry is reported as ``Unknown``; nothing
        is invented. Secrets, checksums, credentials and filesystem paths are
        never included.
        """
        import json
        import platform
        from collections import Counter
        from pathlib import Path

        from django.db.models import Count, Sum
        from django.utils import timezone

        from datasets.models import (
            DatasetAnalysisReport,
            DatasetInventoryItem,
            DatasetStorageReplica,
            DatasetUpload,
            FileTransferRecord,
            ManagedDataset,
            SecurityAuditEvent,
            StorageDestination,
        )
        from mec_manager.services import is_connected_mec, refresh_mec_status
        from mec_manager.models import MECAgent

        def _fb(value):
            if value is None:
                return "Unknown"
            try:
                number = float(value)
            except (TypeError, ValueError):
                return "Unknown"
            if number < 0:
                return "Unknown"
            for unit in ("B", "KB", "MB", "GB", "TB"):
                if number < 1024 or unit == "TB":
                    return f"{number:.0f} {unit}" if unit == "B" else f"{number:.1f} {unit}"
                number /= 1024
            return "Unknown"

        def _iso(value):
            return value.isoformat() if value else None

        def _rows(*pairs):
            return [[str(k), "Unknown" if v in (None, "") else v] for k, v in pairs]

        def _sec(title, rows):
            return {"title": title, "rows": rows}

        def _safe_rel(value):
            text = str(value or "").replace("\\", "/").strip()
            parts = [p for p in text.split("/") if p not in ("", ".", "..")]
            return "/".join(parts)

        def _base(value):
            return _safe_rel(value).rsplit("/", 1)[-1] or "Unknown"

        refresh_mec_status()
        generated_at = timezone.now()
        twin_states = DigitalTwin().states()
        state_by_id = {r["resource_id"]: r for r in twin_states}
        timeout = 30
        try:
            from django.conf import settings as _dj_settings

            timeout = getattr(_dj_settings, "HEARTBEAT_TIMEOUT_SECONDS", 30)
        except Exception:
            pass

        # ------------------------------------------------------------------
        # Resolve the selected dataset (upload_id / report_id / dataset_id).
        # No parameter -> no dataset is assumed (never default to "latest").
        # ------------------------------------------------------------------
        upload_id = str(request.query_params.get("upload_id") or request.query_params.get("dataset_id") or "").strip()
        report_id = str(request.query_params.get("report_id") or "").strip()
        upload = None
        report = None
        managed = None
        if report_id:
            report = DatasetAnalysisReport.objects.filter(report_id=report_id).select_related("upload").first()
            if report:
                upload = report.upload
        if upload is None and upload_id:
            upload = DatasetUpload.objects.filter(upload_id=upload_id).first()
            if upload:
                report = DatasetAnalysisReport.objects.filter(upload=upload).first()
        if upload is None and report is None and upload_id:
            candidate = ManagedDataset.objects.filter(dataset_id=upload_id).first()
            if candidate is not None and request.user.is_authenticated and (
                request.user.is_staff or candidate.owner_id == request.user.id
            ):
                managed = candidate

        inventory = []
        if managed is not None:
            from datasets.views_pages import _managed_inventory

            inventory = _managed_inventory(managed)
        elif upload is not None:
            parsed = []
            if report is not None and report.inventory_json:
                try:
                    raw = json.loads(report.inventory_json)
                    if isinstance(raw, list):
                        parsed = raw
                except (ValueError, TypeError):
                    parsed = []
            if parsed:
                for item in parsed:
                    inventory.append({
                        "file_name": _base(item.get("file_name") or item.get("relative_path")),
                        "relative_path": _safe_rel(item.get("relative_path") or item.get("file_name")),
                        "size": max(0, int(item.get("size") or 0)),
                        "format": (item.get("format") or "UNKNOWN").upper(),
                        "category": item.get("category") or "UNCLASSIFIED",
                        "privacy_policy": item.get("privacy_policy") or "UNKNOWN",
                        "selected_destination": item.get("selected_destination") or "UNASSIGNED",
                        "status": item.get("status") or "UNKNOWN",
                    })
            else:
                for item in DatasetInventoryItem.objects.filter(upload=upload).order_by("relative_path"):
                    inventory.append({
                        "file_name": _base(item.file_name),
                        "relative_path": _safe_rel(item.relative_path),
                        "size": max(0, int(item.file_size or 0)),
                        "format": (item.format or "UNKNOWN").upper(),
                        "category": item.detected_category or "UNCLASSIFIED",
                        "privacy_policy": item.privacy_policy or "UNKNOWN",
                        "selected_destination": item.selected_destination or "UNASSIGNED",
                        "status": item.status or "UNKNOWN",
                    })

        # Partition grouping mirrors _dataset_partitions (top-level folder).
        partition_by_folder = {}
        tier_partitions = {}
        for index, folder in enumerate(sorted({_safe_rel(i["relative_path"]).split("/")[0] or "ROOT" if "/" in _safe_rel(i["relative_path"]) else "ROOT" for i in inventory}), start=1):
            partition_by_folder[folder] = f"P-{index:02d}"
        for item in inventory:
            rel = _safe_rel(item["relative_path"])
            folder = rel.split("/")[0] if "/" in rel else "ROOT"
            item["partition_id"] = partition_by_folder.get(folder, "Unknown")
            tier_partitions.setdefault(item["selected_destination"], set()).add(item["partition_id"])

        destinations = {d.destination_id: d for d in StorageDestination.objects.all()}
        selected_alloc = {}
        for tier_id in sorted(set(destinations) | {i["selected_destination"] for i in inventory}):
            files = [i for i in inventory if i["selected_destination"] == tier_id]
            stored = [i for i in files if i["status"] in ("STORED_AND_VERIFIED", "VERIFIED")]
            selected_alloc[tier_id] = {
                "assigned_files": len(files),
                "assigned_bytes": sum(i["size"] for i in files),
                "stored_files": len(stored),
                "stored_bytes": sum(i["size"] for i in stored),
                "partitions": sorted(tier_partitions.get(tier_id, [])),
                "formats": [name for name, _c in Counter(i["format"] for i in files).most_common(5)],
            }
        stored_total = sum(v["stored_files"] for v in selected_alloc.values())

        selected_dataset = None
        if managed is not None:
            selected_dataset = {
                "dataset_id": managed.dataset_id,
                "upload_id": managed.dataset_id,
                "report_id": managed.dataset_id,
                "dataset_name": managed.name,
                "file_name": managed.original_zip_name or "Unknown",
                "status": managed.status,
                "analysis_status": "MANAGED_STORAGE",
                "execution_mode": "EXECUTION",
                "total_files": managed.total_files or len(inventory),
                "total_size_bytes": managed.total_bytes or sum(i["size"] for i in inventory),
                "partition_count": len(partition_by_folder),
                "pending_allocation": stored_total == 0,
                "updated_at": _iso(managed.updated_at),
            }
        elif upload is not None:
            selected_dataset = {
                "dataset_id": upload.upload_id,
                "upload_id": upload.upload_id,
                "report_id": report.report_id if report else None,
                "dataset_name": Path(upload.file_name).stem or upload.file_name,
                "file_name": upload.file_name,
                "status": upload.status,
                "analysis_status": "COMPLETED" if report else upload.status,
                "execution_mode": upload.execution_mode,
                "total_files": upload.total_files_count or len(inventory),
                "total_size_bytes": upload.total_uncompressed_bytes or sum(i["size"] for i in inventory),
                "partition_count": len(partition_by_folder),
                "pending_allocation": stored_total == 0,
                "updated_at": _iso(upload.uploaded_at),
            }

        # Transfers for the selected dataset (same ids the inspect API mints).
        transfer_states = {
            "SIMULATED": "PROPOSED", "RECOMMENDED": "PROPOSED", "VERIFIED": "COMPLETED",
            "STORED_AND_VERIFIED": "COMPLETED", "UNASSIGNED": "BLOCKED",
            "BLOCKED_BY_POLICY": "BLOCKED", "FAILED": "FAILED", "PROPOSED": "PROPOSED",
            "COMPLETED": "COMPLETED", "BLOCKED": "BLOCKED",
        }
        managed_records = {}
        if managed is not None:
            for record in FileTransferRecord.objects.filter(dataset=managed).order_by("-started_at"):
                if record.file_id and record.file_id not in managed_records:
                    managed_records[record.file_id] = record
        transfers = []
        if selected_dataset is not None:
            id_prefix = (report.report_id if report else selected_dataset["upload_id"]) or ""
            recorded_at = _iso(report.created_at) if report else selected_dataset["updated_at"]
            for index, item in enumerate(inventory, start=1):
                entry = {
                    "transfer_id": f"{id_prefix}-FILE-{index:03d}",
                    "label": item["file_name"],
                    "file_name": item["file_name"],
                    "format": item["format"],
                    "size_bytes": item["size"],
                    "source": "CENTRAL",
                    "destination": item["selected_destination"],
                    "state": transfer_states.get(item["status"], "PROPOSED"),
                    "privacy_policy": item["privacy_policy"],
                    "partition_id": item["partition_id"],
                    "dataset_id": selected_dataset["dataset_id"],
                    "recorded_at": recorded_at,
                    "started_at": None,
                    "completed_at": None,
                }
                if managed is not None:
                    mf = next((f for f in managed.files.all() if _safe_rel(f.relative_path) == item["relative_path"]), None)
                    if mf is not None:
                        entry["partition_id"] = mf.partition.partition_id if mf.partition_id else item["partition_id"]
                        rec = managed_records.get(mf.pk)
                        if rec is not None:
                            entry["transfer_id"] = rec.transfer_id
                            entry["source"] = rec.source_tier or "CENTRAL"
                            entry["destination"] = rec.destination_tier or item["selected_destination"]
                            entry["state"] = rec.status or entry["state"]
                            entry["started_at"] = _iso(rec.started_at)
                            entry["completed_at"] = _iso(rec.completed_at)
                            entry["recorded_at"] = _iso(rec.started_at)
                transfers.append(entry)

        # ------------------------------------------------------------------
        # Overall (all-dataset) tier aggregates from persisted rows only.
        # ------------------------------------------------------------------
        tier_inventory = {}
        for row in (
            DatasetInventoryItem.objects.exclude(selected_destination="UNASSIGNED")
            .values("selected_destination")
            .annotate(count=Count("id"), total=Sum("file_size"))
        ):
            tier_inventory[row["selected_destination"]] = row
        tier_formats = {}
        tier_folders = {}
        tier_dataset_names = {}
        for tier_id in destinations:
            tier_formats[tier_id] = [
                r["format"] for r in DatasetInventoryItem.objects.filter(selected_destination=tier_id)
                .values("format").annotate(c=Count("id")).order_by("-c")[:5] if r["format"]
            ]
            folders = Counter()
            for rel in DatasetInventoryItem.objects.filter(selected_destination=tier_id).values_list("relative_path", flat=True)[:500]:
                clean = _safe_rel(rel)
                folders[clean.split("/")[0] if "/" in clean else "ROOT"] += 1
            tier_folders[tier_id] = [name for name, _c in folders.most_common(5)]
            names = []
            for fname in DatasetInventoryItem.objects.filter(selected_destination=tier_id).values_list("upload__file_name", flat=True).distinct()[:8]:
                stem = Path(fname or "").stem
                if stem and stem not in names:
                    names.append(stem)
            tier_dataset_names[tier_id] = names
        replica_counts = {
            r["storage_destination__destination_id"]: r["count"]
            for r in DatasetStorageReplica.objects.values("storage_destination__destination_id").annotate(count=Count("id"))
        }
        replica_datasets = {
            r["storage_destination__destination_id"]: r["count"]
            for r in DatasetStorageReplica.objects.values("storage_destination__destination_id").annotate(count=Count("dataset_id", distinct=True))
        }
        replica_failures = {
            r["storage_destination__destination_id"]: r["count"]
            for r in DatasetStorageReplica.objects.filter(replication_status__in=["FAILED", "UNAVAILABLE"])
            .values("storage_destination__destination_id").annotate(count=Count("id"))
        }
        replica_latest = {}
        for replica in DatasetStorageReplica.objects.order_by("-created_at")[:50]:
            dest_id = replica.storage_destination.destination_id
            if dest_id not in replica_latest:
                replica_latest[dest_id] = replica.created_at

        task_counts = Counter(Task.objects.values_list("status", flat=True))
        pending_tasks = task_counts.get("PENDING", 0) + task_counts.get("QUEUED", 0)
        completed_tasks = task_counts.get("COMPLETED", 0) + task_counts.get("SUCCEEDED", 0)
        agents = list(MECAgent.objects.order_by("device_id"))
        connected_agents = [a for a in agents if is_connected_mec(a)]
        active_transfer_count = (
            FileTransferRecord.objects.filter(status__in=["PENDING", "COPYING", "RUNNING", "TRANSFERRING", "QUEUED"]).count()
            + DatasetStorageReplica.objects.filter(replication_status="COPYING").count()
        )
        hostile = platform.node() or None
        host_os = f"{platform.system()} {platform.release()}".strip() or None
        latest_event = SecurityAuditEvent.objects.order_by("-timestamp").first()

        def tier_entry(node_key, dest_id, badge_kind_fallback="online"):
            dest = destinations.get(dest_id)
            alloc = selected_alloc.get(dest_id, {})
            overall = tier_inventory.get(dest_id, {})
            capacity = int(dest.capacity_bytes) if dest and dest.capacity_bytes else None
            used = int(dest.used_bytes) if dest else None
            free = max(0, capacity - used) if capacity is not None and used is not None else None
            util = round(used * 100.0 / capacity, 1) if capacity and used is not None else None
            is_emulator = bool(dest and dest.is_emulator)
            if dest is None:
                badge, kind = "NOT CONFIGURED", "offline"
            elif dest_id == "MEC_STORAGE" and not connected_agents:
                badge, kind = "CONFIGURED — NO CONNECTED MEC", "pending"
            elif not dest.is_active:
                badge, kind = "OFFLINE", "offline"
            elif is_emulator:
                badge, kind = "ONLINE (EMULATOR)", "pending"
            else:
                badge, kind = "ONLINE", "online"
            stored_rows = [
                ["Datasets With Replicas", replica_datasets.get(dest_id, 0)],
                ["Inventory-Assigned Files (all uploads)", overall.get("count", 0)],
                ["Inventory-Assigned Bytes (all uploads)", _fb(overall.get("total")) if overall.get("total") is not None else "Unknown"],
                ["Storage Replicas Recorded", replica_counts.get(dest_id, 0)],
                ["File Types (top recorded)", ", ".join(tier_formats.get(dest_id, [])) or "Unknown"],
                ["Folder Names (top recorded)", ", ".join(tier_folders.get(dest_id, [])) or "Unknown"],
                ["Dataset Names (recent recorded)", ", ".join(tier_dataset_names.get(dest_id, [])) or "Unknown"],
                ["Last Replica Recorded", _iso(replica_latest.get(dest_id))],
            ]
            if selected_dataset is not None:
                stored_rows += [
                    ["Selected Dataset", selected_dataset["dataset_name"]],
                    ["Assigned Files (selected dataset)", alloc.get("assigned_files", 0)],
                    ["Verified Stored Files (selected dataset)", alloc.get("stored_files", 0)],
                    ["Assigned Bytes (selected dataset)", _fb(alloc.get("assigned_bytes"))],
                    ["Verified Stored Bytes (selected dataset)", _fb(alloc.get("stored_bytes"))],
                    ["Assigned Partition IDs", ", ".join(alloc.get("partitions", [])) or "None recorded"],
                    ["Selected-Dataset File Types", ", ".join(alloc.get("formats", [])) or "Unknown"],
                ]
            sections = [
                _sec("STORAGE IDENTITY", _rows(
                    ("Storage Name", dest.name if dest else dest_id),
                    ("Storage ID", dest_id),
                    ("System Name", hostile if dest_id == "LOCAL_STORAGE" else (dest.name if dest else dest_id)),
                    ("Storage Type", (dest.destination_type if dest else "Unknown") + (" (EMULATOR)" if is_emulator else "")),
                    ("Hostname", hostile if dest_id == "LOCAL_STORAGE" else "Unknown"),
                    ("Connection Type", "Local cloud emulator" if is_emulator else "Configured backend storage destination"),
                    ("Status", badge),
                )),
                _sec("STORAGE CAPACITY", _rows(
                    ("Total Capacity", _fb(capacity)),
                    ("Used Capacity (backend record)", _fb(used)),
                    ("Available Capacity", _fb(free)),
                    ("Utilization", f"{util}%" if util is not None else "Unknown"),
                )),
                _sec("ACTUAL DATA STORED", stored_rows),
            ]
            if dest_id == "CLOUD_STORAGE":
                sections.append(_sec("CLOUD / SYNC", _rows(
                    ("Provider / Emulator", dest.name if dest else "Unknown"),
                    ("Kind", "LOCAL CLOUD EMULATOR — not separate physical cloud infrastructure" if is_emulator else "Configured cloud destination"),
                    ("Synchronization Status", "Unknown — no synchronization record is stored"),
                    ("Last Upload (replica record)", _iso(replica_latest.get(dest_id))),
                    ("Recorded Upload Errors", replica_failures.get(dest_id, 0)),
                )))
            if selected_dataset is not None:
                sections.append(_sec("CURRENT DATASET", _rows(
                    ("Dataset", selected_dataset["dataset_name"]),
                    ("Dataset ID", selected_dataset["dataset_id"]),
                    ("Assigned Partition IDs", ", ".join(alloc.get("partitions", [])) or "None recorded"),
                    ("Stored File Count (verified)", alloc.get("stored_files", 0)),
                    ("Storage Timestamp", selected_dataset["updated_at"]),
                )))
            return {
                "object_type": "storage",
                "resource_id": dest_id,
                "title": (dest.name if dest else dest_id),
                "badge": badge,
                "badge_kind": kind,
                "is_emulator": is_emulator,
                "is_stale": False,
                "sections": sections,
            }

        resources = {}
        resources["CENTRAL"] = {
            "object_type": "central-server",
            "resource_id": "CENTRAL",
            "title": "SecureDT Central Server",
            "badge": "ONLINE",
            "badge_kind": "online",
            "is_stale": False,
            "sections": [
                _sec("SYSTEM INFORMATION", _rows(
                    ("System Name", "SecureDT Central Server"),
                    ("System ID", "CENTRAL"),
                    ("System Type", "CONTROL_PLANE"),
                    ("Hostname", hostile),
                    ("Operating System", host_os),
                    ("Backend Connection Status", "ONLINE — this API responded"),
                    ("Server Availability", "ONLINE"),
                    ("Last Backend Response", _iso(generated_at)),
                    ("Registered Resource Count", len(twin_states)),
                    ("Registered MEC Agents", len(agents)),
                )),
                _sec("DATASET INFORMATION", _rows(
                    ("Selected Dataset", selected_dataset["dataset_name"] if selected_dataset else "None selected"),
                    ("Dataset ID", selected_dataset["dataset_id"] if selected_dataset else "Unknown"),
                    ("Total Files", selected_dataset["total_files"] if selected_dataset else "Unknown"),
                    ("Total Size", _fb(selected_dataset["total_size_bytes"]) if selected_dataset else "Unknown"),
                    ("Pending Tasks (all recorded)", pending_tasks),
                    ("Completed Tasks (all recorded)", completed_tasks),
                )),
                _sec("NETWORK INFORMATION", _rows(
                    ("Connected Local Storage", "LOCAL_STORAGE" if destinations.get("LOCAL_STORAGE") else "Unknown"),
                    ("Connected MEC Devices", len(connected_agents)),
                    ("Connected Cloud Resource", destinations["CLOUD_STORAGE"].name if destinations.get("CLOUD_STORAGE") else "Unknown"),
                    ("Active Connections", sum(1 for s in twin_states if s.get("is_online"))),
                    ("Active Transfers", active_transfer_count),
                )),
            ],
        }
        resources["LOCAL"] = tier_entry("LOCAL", "LOCAL_STORAGE")
        resources["MEC_STORAGE"] = tier_entry("MEC_STORAGE", "MEC_STORAGE")
        resources["CLOUD"] = tier_entry("CLOUD", "CLOUD_STORAGE")

        mec_alloc = selected_alloc.get("MEC_STORAGE", {})
        for agent in agents:
            beat = agent.heartbeats.order_by("-timestamp").first()
            connected = is_connected_mec(agent)
            freshness = None
            if agent.last_seen:
                freshness = round((generated_at - agent.last_seen).total_seconds(), 1)
            stale = freshness is None or freshness > timeout
            emulator = "emulat" in f"{agent.system_name} {agent.agent_version}".lower()
            if agent.is_revoked:
                badge, kind = "OFFLINE — REVOKED", "offline"
            elif connected:
                badge, kind = "ONLINE", "online"
            elif agent.is_online and not stale and agent.is_approved:
                badge, kind = "ONLINE", "online"
            elif not agent.is_approved:
                badge, kind = "PENDING APPROVAL", "pending"
            else:
                badge, kind = "OFFLINE — LAST KNOWN TELEMETRY", "offline"
            if emulator and connected:
                badge = "ONLINE — MEC EMULATOR"
            pending_for_agent = Task.objects.filter(
                assigned_mec=agent, status__in=["PENDING", "QUEUED", "ASSIGNED", "RUNNING", "ACTIVE"]
            ).count()
            hostname = (beat.hostname if beat and beat.hostname else None) or agent.hostname or None
            os_info = (beat.os_info if beat and beat.os_info else None) or agent.operating_system or None
            resources[agent.device_id] = {
                "object_type": "mec-device",
                "resource_id": agent.device_id,
                "title": agent.device_id + (" — MEC EMULATOR" if emulator else ""),
                "badge": badge,
                "badge_kind": kind,
                "is_emulator": emulator,
                "is_stale": bool(stale and not connected),
                "sections": [
                    _sec("DEVICE INFORMATION", _rows(
                        ("MEC Device ID", agent.device_id),
                        ("System Name", agent.system_name or "Unknown"),
                        ("Hostname", hostname),
                        ("Operating System", os_info),
                        ("Device Type", "MEC EMULATOR" if emulator else "EDGE_AGENT"),
                        ("Connection Type", "Edge Agent heartbeat (paired EXE)" if connected or agent.is_approved else "Not connected"),
                        ("Agent Version", agent.agent_version or "Unknown"),
                        ("Device Status", badge),
                    )),
                    _sec("RESOURCE INFORMATION", _rows(
                        ("CPU Utilization", f"{beat.cpu_usage}%" if beat else "Unknown"),
                        ("Memory Utilization", f"{beat.ram_usage}%" if beat else "Unknown"),
                        ("Network Latency", f"{beat.network_latency} ms" if beat and beat.network_latency else "Unknown"),
                        ("Shared Storage Tier", "MEC_STORAGE"),
                        ("Per-Device Storage", "Unknown — storage is tracked at the shared MEC_STORAGE tier"),
                        ("Resource Health", "UNKNOWN" if not beat else ("ONLINE" if connected else "LAST KNOWN (stale)")),
                        ("Last Heartbeat", _iso(agent.last_heartbeat or agent.last_seen)),
                        ("Heartbeat Freshness", f"{freshness} s" if freshness is not None else "Unknown"),
                        ("Telemetry", "LAST KNOWN TELEMETRY — agent offline" if not connected else "Live heartbeat telemetry"),
                    )),
                    _sec("STORED DATA (shared MEC tier)", _rows(
                        ("Selected Dataset", selected_dataset["dataset_name"] if selected_dataset else "None selected"),
                        ("Assigned Files (MEC tier)", mec_alloc.get("assigned_files", 0) if selected_dataset else "Unknown"),
                        ("Verified Stored Files (MEC tier)", mec_alloc.get("stored_files", 0) if selected_dataset else "Unknown"),
                        ("Per-Device Stored Files", "Unknown — not tracked per device"),
                    )),
                    _sec("CONNECTION INFORMATION", _rows(
                        ("Central Server Connection", "CONNECTED" if connected else badge),
                        ("Active Tasks", Task.objects.filter(assigned_mec=agent, status__in=["ASSIGNED", "RUNNING"]).count()),
                        ("Pending Tasks", pending_for_agent),
                        ("Active Transfers (selected dataset, MEC tier)",
                         sum(1 for t in transfers if t["destination"] == "MEC_STORAGE" and t["state"] in ("TRANSFERRING", "COPYING", "RUNNING")) if selected_dataset else "Unknown"),
                    )),
                ],
            }

        resources["CLIENT-LOCAL"] = {
            "object_type": "client-device",
            "resource_id": "CLIENT-LOCAL",
            "title": "Dataset Submission Client",
            "badge": "WEB CLIENT",
            "badge_kind": "online",
            "is_stale": False,
            "sections": [
                _sec("DEVICE INFORMATION", _rows(
                    ("Client ID", "CLIENT-LOCAL"),
                    ("Type", "WEB_UPLOAD_CLIENT"),
                    ("Connection", "Browser upload interface (this session)"),
                    ("Assigned MEC", "NOT RECORDED"),
                )),
            ],
        }
        resources["ATTACKER"] = {
            "object_type": "attacker",
            "resource_id": "ATTACKER",
            "title": "Simulated Attacker Module",
            "badge": "SIMULATED ATTACK — NOT REAL NETWORK ACTIVITY",
            "badge_kind": "error",
            "is_stale": False,
            "sections": [
                _sec("SIMULATION MODULE", _rows(
                    ("Module Name", "Simulated Attacker"),
                    ("Simulation Status", "SIMULATED"),
                    ("Selected Target", "Unknown — set by the Attacker Simulation panel"),
                    ("Attack Scenario", "Unknown — set by the Attacker Simulation panel"),
                    ("Event ID", "Unknown"),
                    ("Detection Status", "Policy/audit records only; no live detection telemetry"),
                    ("Defensive Response", "Quarantine is available in the simulation panel"),
                    ("Isolation Status", "Unknown — depends on recorded defense action"),
                    ("Latest Audit Event", (f"{latest_event.event_type} · {_iso(latest_event.timestamp)}" if latest_event else "Unknown")),
                    ("Scope", "SIMULATED ATTACK — NOT REAL NETWORK ACTIVITY"),
                )),
            ],
        }
        resources["SECURITY_BOUNDARY"] = {
            "object_type": "security-boundary",
            "resource_id": "SECURITY_BOUNDARY",
            "title": "Trusted Security Boundary",
            "badge": "POLICY VISUALIZATION",
            "badge_kind": "pending",
            "is_stale": False,
            "sections": [
                _sec("SECURITY BOUNDARY", _rows(
                    ("Boundary Name", "Trusted Security Boundary"),
                    ("Protected Resource Group", "CENTRAL, LOCAL_STORAGE, MEC_STORAGE, CLOUD_STORAGE"),
                    ("Applicable Privacy Policies", "LOCAL_ONLY, TRUSTED_EDGE, CLOUD_ALLOWED"),
                    ("Validation Status", "Policy enforcement recorded by the backend"),
                    ("Mechanisms Actually Implemented", "ZIP validation, privacy-policy enforcement, MEC approval + heartbeat checks, security audit logging"),
                    ("Encryption", "NOT VERIFIED"),
                    ("Last Security Audit Event", (f"{latest_event.event_type} · {_iso(latest_event.timestamp)}" if latest_event else "Unknown")),
                    ("Meaning", "Visual policy boundary only — it does not imply transport encryption"),
                )),
            ],
        }

        # Connections between rendered endpoints.
        node_label = {
            "CENTRAL": "SecureDT Central Server",
            "LOCAL": destinations.get("LOCAL_STORAGE").name if destinations.get("LOCAL_STORAGE") else "LOCAL_STORAGE",
            "MEC_STORAGE": destinations.get("MEC_STORAGE").name if destinations.get("MEC_STORAGE") else "MEC_STORAGE",
            "CLOUD": destinations.get("CLOUD_STORAGE").name if destinations.get("CLOUD_STORAGE") else "CLOUD_STORAGE",
            "CLIENT-LOCAL": "Dataset Submission Client",
        }
        node_dest = {"LOCAL": "LOCAL_STORAGE", "MEC_STORAGE": "MEC_STORAGE", "CLOUD": "CLOUD_STORAGE"}
        endpoint_status = {
            "CENTRAL": ("ONLINE", _iso(generated_at), None),
            "LOCAL": ("ONLINE" if destinations.get("LOCAL_STORAGE") and destinations["LOCAL_STORAGE"].is_active else "OFFLINE",
                      None, state_by_id.get("LOCAL", {}).get("network_latency_ms")),
            "MEC_STORAGE": ("ONLINE" if connected_agents else "CONFIGURED — NO CONNECTED MEC", None, None),
            "CLOUD": ("ONLINE" if destinations.get("CLOUD_STORAGE") else "OFFLINE", None,
                      state_by_id.get("CLOUD", {}).get("network_latency_ms")),
            "CLIENT-LOCAL": ("ONLINE", None, None),
        }
        for agent in agents:
            beat = agent.heartbeats.order_by("-timestamp").first()
            endpoint_status[agent.device_id] = (
                "ONLINE" if is_connected_mec(agent) else "OFFLINE",
                _iso(agent.last_heartbeat or agent.last_seen),
                (beat.network_latency if beat and beat.network_latency else None),
            )
            node_label[agent.device_id] = agent.device_id

        connections = {}

        def add_connection(source, destination):
            s_status, s_beat, s_lat = endpoint_status.get(source, ("Unknown", None, None))
            d_status = endpoint_status.get(destination, ("Unknown", None, None))[0]
            d_beat = endpoint_status.get(destination, ("Unknown", None, None))[1]
            d_lat = endpoint_status.get(destination, ("Unknown", None, None))[2]
            status = "ONLINE" if s_status.startswith("ONLINE") and d_status.startswith("ONLINE") else (d_status if source == "CENTRAL" else "OFFLINE")
            dest_tier = node_dest.get(destination) or ("MEC_STORAGE" if str(destination).startswith("MEC-") else None)
            matching = [t for t in transfers if t["destination"] == dest_tier] if dest_tier and source == "CENTRAL" else []
            active = [t for t in matching if t["state"] in ("TRANSFERRING", "COPYING", "RUNNING")]
            rows = [
                ["Connection ID", f"CONN-{source}-{destination}"],
                ["Source System", node_label.get(source, source)],
                ["Destination System", node_label.get(destination, destination)],
                ["Source Resource ID", node_dest.get(source, source)],
                ["Destination Resource ID", node_dest.get(destination, destination)],
                ["Connection Type", "TOPOLOGY LINK"],
                ["Connection Status", status],
                ["Last Heartbeat", d_beat or s_beat or "Unknown"],
                ["Network Latency", f"{d_lat} ms" if d_lat is not None else (f"{s_lat} ms" if s_lat is not None else "Unknown")],
                ["Transfer Direction", f"{node_label.get(source, source)} → {node_label.get(destination, destination)}"],
                ["Associated Dataset ID", selected_dataset["dataset_id"] if selected_dataset else "Unknown"],
            ]
            if active:
                rows += [
                    ["Active Transfer", active[0]["label"]],
                    ["Transfer Status", active[0]["state"]],
                ]
            else:
                rows.append(["Active Transfer Status", "TOPOLOGY LINK — NO ACTIVE TRANSFER"])
                if matching:
                    rows.append(["Recorded Transfers (selected dataset)", len(matching)])
            connections[f"{source}->{destination}"] = {
                "connection_id": f"CONN-{source}-{destination}",
                "source": source,
                "destination": destination,
                "source_label": node_label.get(source, source),
                "destination_label": node_label.get(destination, destination),
                "status": status,
                "kind": "active" if active else "online" if status == "ONLINE" else "offline",
                "sections": [_sec("NETWORK CONNECTION", rows)],
            }

        for target in ("LOCAL", "MEC_STORAGE", "CLOUD", "CLIENT-LOCAL"):
            add_connection("CENTRAL", target)
        for agent in agents:
            add_connection("CENTRAL", agent.device_id)
            add_connection(agent.device_id, "MEC_STORAGE")

        resource_filter = str(request.query_params.get("resource_id") or "").strip().upper()
        if resource_filter:
            if resource_filter not in resources:
                return Response({"error": "Unknown resource_id"}, status=status.HTTP_404_NOT_FOUND)
            resources = {resource_filter: resources[resource_filter]}

        return Response({
            "mode": "live",
            "generated_at": _iso(generated_at),
            "heartbeat_timeout_seconds": timeout,
            "selected_dataset": selected_dataset,
            "resources": resources,
            "connections": connections,
            "transfers": transfers,
            "capabilities": {
                "encryption_confirmed": False,
                "transfer_progress_available": False,
            },
        })

    def _allocation_payload(self, request):
        """Read-only, dataset-scoped three-tier allocation for the Digital Twin.

        Files are grouped by the destination recorded in the backend
        (``StoragePlacement`` for managed datasets, ``DatasetInventoryItem`` /
        report inventory for uploads). No dataset parameter -> no dataset is
        assumed and every tier reports an empty file list. Absolute paths,
        checksums, tokens and IPs are never returned; only safe relative
        storage keys are included.
        """
        import json
        import platform
        from pathlib import Path

        from django.utils import timezone

        from datasets.models import (
            DatasetAnalysisReport,
            DatasetInventoryItem,
            DatasetUpload,
            FileTransferRecord,
            ManagedDataset,
            StorageDestination,
        )
        from engine.storage_manager import ensure_storage_destinations_initialized
        from mec_manager.models import MECAgent
        from mec_manager.services import is_connected_mec, refresh_mec_status
        from tasks.models import SchedulingDecision

        def _safe_rel(value):
            text = str(value or "").replace("\\", "/").strip()
            parts = [p for p in text.split("/") if p not in ("", ".", "..")]
            return "/".join(parts)

        def _base(value):
            return _safe_rel(value).rsplit("/", 1)[-1] or "Unknown"

        def _iso(value):
            return value.isoformat() if value else None

        def _int(value):
            try:
                return max(0, int(value or 0))
            except (TypeError, ValueError):
                return 0

        refresh_mec_status()
        try:
            ensure_storage_destinations_initialized()
        except Exception:
            pass
        generated_at = timezone.now()
        timeout = 30
        try:
            from django.conf import settings as _dj_settings

            timeout = getattr(_dj_settings, "HEARTBEAT_TIMEOUT_SECONDS", 30)
        except Exception:
            pass

        session_obj = None
        _session_id_param = str(request.query_params.get("session_id") or "").strip()
        if _session_id_param:
            from datasets.models import UploadSession as _UploadSession

            session_obj = _UploadSession.objects.filter(session_id=_session_id_param).first()
        upload_id = str(
            request.query_params.get("upload_id")
            or request.query_params.get("dataset_id")
            or ""
        ).strip()
        if session_obj is not None:
            if session_obj.upload_id and not upload_id:
                upload_id = session_obj.upload.upload_id
        report_id = str(request.query_params.get("report_id") or "").strip()
        upload = None
        report = None
        managed = None
        if report_id:
            report = (
                DatasetAnalysisReport.objects.filter(report_id=report_id)
                .select_related("upload")
                .first()
            )
            if report:
                upload = report.upload
        if upload is None and upload_id:
            upload = DatasetUpload.objects.filter(upload_id=upload_id).first()
            if upload and report is None:
                report = DatasetAnalysisReport.objects.filter(upload=upload).first()
        if upload is None and report is None and upload_id:
            candidate = ManagedDataset.objects.filter(dataset_id=upload_id).first()
            if candidate is not None and request.user.is_authenticated and (
                request.user.is_staff or candidate.owner_id == request.user.id
            ):
                managed = candidate
        if managed is None and report is None and report_id:
            candidate = ManagedDataset.objects.filter(dataset_id=report_id).first()
            if candidate is not None and request.user.is_authenticated and (
                request.user.is_staff or candidate.owner_id == request.user.id
            ):
                managed = candidate
        if managed is None and session_obj is not None and session_obj.managed_dataset_id:
            candidate = session_obj.managed_dataset
            if request.user.is_authenticated and (
                request.user.is_staff or candidate.owner_id == request.user.id
            ):
                managed = candidate

        destinations = {d.destination_id: d for d in StorageDestination.objects.all()}
        tier_meta = {
            "LOCAL_STORAGE": ("LOCAL", "LOCAL"),
            "MEC_STORAGE": ("MEC", "EDGE / MEC"),
            "CLOUD_STORAGE": ("CLOUD", "CLOUD"),
        }

        files = []
        transfers = []
        scheduling_files = []
        dataset_payload = None

        if managed is not None:
            dataset_payload = {
                "dataset_id": managed.dataset_id,
                "upload_id": managed.dataset_id,
                "report_id": managed.dataset_id,
                "dataset_name": managed.name,
                "file_name": managed.original_zip_name or "Unknown",
                "status": managed.status,
                "analysis_status": "MANAGED_STORAGE",
                "execution_mode": "EXECUTION",
                "privacy_policy": managed.privacy_policy or "Unknown",
                "total_files_recorded": managed.total_files or 0,
                "total_bytes_recorded": managed.total_bytes or 0,
                "original_zip_bytes": None,
                "extracted_bytes": managed.total_bytes or 0,
                "created_at": _iso(managed.created_at),
                "updated_at": _iso(managed.updated_at),
                "is_managed": True,
            }
            placements_by_file = {}
            for placement in managed.placements.select_related(
                "file", "destination", "partition"
            ):
                placements_by_file.setdefault(placement.file_id, []).append(placement)
            transfer_by_file = {}
            for record in FileTransferRecord.objects.filter(dataset=managed).order_by(
                "-started_at"
            ):
                if record.file_id and record.file_id not in transfer_by_file:
                    transfer_by_file[record.file_id] = record

            folders = sorted(
                {
                    (_safe_rel(f.relative_path).split("/")[0] if "/" in _safe_rel(f.relative_path) else "ROOT")
                    for f in managed.files.all()
                }
            )
            folder_partition = {name: f"P-{i:02d}" for i, name in enumerate(folders, start=1)}

            for managed_file in managed.files.select_related("partition").order_by("relative_path"):
                rel = _safe_rel(managed_file.relative_path)
                folder = rel.split("/")[0] if "/" in rel else "ROOT"
                file_placements = placements_by_file.get(managed_file.pk, [])
                stored = [p for p in file_placements if p.status == "STORED"]
                chosen = stored[0] if stored else (file_placements[0] if file_placements else None)
                if chosen is not None:
                    dest = chosen.destination
                    dest_id = dest.destination_id
                    status = chosen.status
                    integrity = chosen.validation_status or "PENDING"
                    storage_key = _safe_rel(chosen.relative_key)
                    placed_at = _iso(chosen.placed_at)
                    partition_id = (
                        chosen.partition.partition_id
                        if chosen.partition_id
                        else (
                            managed_file.partition.partition_id
                            if managed_file.partition_id
                            else folder_partition.get(folder, "Unknown")
                        )
                    )
                else:
                    dest = None
                    dest_id = "UNASSIGNED"
                    status = "PROPOSED"
                    integrity = "PENDING"
                    storage_key = ""
                    placed_at = None
                    partition_id = (
                        managed_file.partition.partition_id
                        if managed_file.partition_id
                        else folder_partition.get(folder, "Unknown")
                    )
                fmt = (
                    managed_file.file_format
                    or Path(rel).suffix.lstrip(".")
                    or "UNKNOWN"
                ).upper()
                rec = transfer_by_file.get(managed_file.pk)
                entry = {
                    "file_id": managed_file.file_id,
                    "file_name": managed_file.original_filename or _base(rel),
                    "relative_path": rel,
                    "folder_path": "/".join(rel.split("/")[:-1]) if "/" in rel else "",
                    "format": fmt,
                    "category": managed_file.detected_category or "UNCLASSIFIED",
                    "size_bytes": _int(managed_file.size_bytes),
                    "privacy_policy": managed_file.privacy_policy or "Unknown",
                    "partition_id": partition_id,
                    "destination_id": dest_id,
                    "destination_type": dest.destination_type if dest else "UNASSIGNED",
                    "destination_name": dest.name if dest else "Unknown",
                    "tier_key": tier_meta.get(dest_id, ("UNASSIGNED", "UNASSIGNED"))[0] if dest else "UNASSIGNED",
                    "storage_type": tier_meta.get(dest_id, ("", "UNASSIGNED"))[1] if dest else "UNASSIGNED",
                    "status": status,
                    "placement_status": status,
                    "integrity_status": integrity,
                    "storage_key": storage_key or "Unknown",
                    "placed_at": placed_at,
                    "transfer_id": rec.transfer_id if rec else None,
                    "transfer_status": rec.status if rec else None,
                    "failure_reason": (chosen.validation_detail if chosen is not None and status in ("FAILED", "BLOCKED", "MISSING") else "") or "",
                }
                files.append(entry)
                allowed = {
                    "LOCAL_ONLY": ["LOCAL_STORAGE"],
                    "TRUSTED_EDGE": ["LOCAL_STORAGE", "MEC_STORAGE"],
                    "CLOUD_ALLOWED": ["LOCAL_STORAGE", "MEC_STORAGE", "CLOUD_STORAGE"],
                }.get(managed_file.privacy_policy or "", ["LOCAL_STORAGE"])
                scheduling_files.append(
                    {
                        "file_name": entry["file_name"],
                        "privacy_policy": entry["privacy_policy"],
                        "candidate_resources": allowed,
                        "selected_destination": dest_id,
                        "rejected_candidates": sorted(
                            {"LOCAL_STORAGE", "MEC_STORAGE", "CLOUD_STORAGE"} - set(allowed)
                        ),
                        "decision_source": "Managed three-tier storage placement record",
                        "result": "COMPLETED" if status == "STORED" and integrity == "VERIFIED" else status,
                    }
                )
                if rec is not None:
                    transfers.append(
                        {
                            "transfer_id": rec.transfer_id,
                            "label": entry["file_name"],
                            "file_name": entry["file_name"],
                            "source": rec.source_tier or "CENTRAL",
                            "destination": rec.destination_tier or dest_id,
                            "state": rec.status,
                            "privacy_policy": entry["privacy_policy"],
                            "partition_id": partition_id,
                            "dataset_id": managed.dataset_id,
                            "started_at": _iso(rec.started_at),
                            "completed_at": _iso(rec.completed_at),
                            "bytes_transferred": _int(rec.bytes_transferred),
                            "is_recorded": True,
                        }
                    )
        elif upload is not None:
            inventory = []
            if report is not None and report.inventory_json:
                try:
                    raw = json.loads(report.inventory_json)
                    if isinstance(raw, list):
                        inventory = raw
                except (ValueError, TypeError):
                    inventory = []
            rows = []
            if inventory:
                for item in inventory:
                    rows.append(
                        {
                            "file_name": _base(item.get("file_name") or item.get("relative_path")),
                            "relative_path": _safe_rel(item.get("relative_path") or item.get("file_name")),
                            "size": _int(item.get("size")),
                            "format": (item.get("format") or "UNKNOWN").upper(),
                            "category": item.get("category") or "UNCLASSIFIED",
                            "privacy_policy": item.get("privacy_policy") or "UNKNOWN",
                            "selected_destination": item.get("selected_destination") or "UNASSIGNED",
                            "status": item.get("status") or "UNKNOWN",
                            "local_eligible": item.get("local_eligible"),
                            "mec_eligible": item.get("mec_eligible"),
                            "cloud_eligible": item.get("cloud_eligible"),
                            "decision_rationale": item.get("decision_rationale") or "",
                            "error_message": item.get("error_message") or "",
                        }
                    )
            else:
                for item in DatasetInventoryItem.objects.filter(upload=upload).order_by("relative_path"):
                    rows.append(
                        {
                            "file_name": _base(item.file_name),
                            "relative_path": _safe_rel(item.relative_path),
                            "size": _int(item.file_size),
                            "format": (item.format or "UNKNOWN").upper(),
                            "category": item.detected_category or "UNCLASSIFIED",
                            "privacy_policy": item.privacy_policy or "UNKNOWN",
                            "selected_destination": item.selected_destination or "UNASSIGNED",
                            "status": item.status or "UNKNOWN",
                            "local_eligible": item.local_eligible,
                            "mec_eligible": item.mec_eligible,
                            "cloud_eligible": item.cloud_eligible,
                            "decision_rationale": item.decision_rationale or "",
                            "error_message": item.error_message or "",
                        }
                    )
            dataset_payload = {
                "dataset_id": upload.upload_id,
                "upload_id": upload.upload_id,
                "report_id": report.report_id if report else None,
                "dataset_name": Path(upload.file_name).stem or upload.file_name,
                "file_name": upload.file_name,
                "status": upload.status,
                "analysis_status": "COMPLETED" if report else upload.status,
                "execution_mode": upload.execution_mode,
                "privacy_policy": "Unknown",
                "total_files_recorded": upload.total_files_count or len(rows),
                "total_bytes_recorded": upload.total_uncompressed_bytes or 0,
                "original_zip_bytes": _int(upload.file_size) or None,
                "extracted_bytes": upload.total_uncompressed_bytes or sum(r["size"] for r in rows),
                "created_at": _iso(upload.uploaded_at),
                "updated_at": _iso(upload.uploaded_at),
                "is_managed": False,
            }
            folders = sorted(
                {
                    (r["relative_path"].split("/")[0] if "/" in r["relative_path"] else "ROOT")
                    for r in rows
                }
            )
            folder_partition = {name: f"P-{i:02d}" for i, name in enumerate(folders, start=1)}
            state_map = {
                "STORED_AND_VERIFIED": "STORED",
                "VERIFIED": "STORED",
                "RECOMMENDED": "PROPOSED",
                "SIMULATED": "PROPOSED",
                "BLOCKED_BY_POLICY": "BLOCKED",
                "FAILED": "FAILED",
                "UNASSIGNED": "BLOCKED",
            }
            for index, row in enumerate(rows, start=1):
                rel = row["relative_path"]
                folder = rel.split("/")[0] if "/" in rel else "ROOT"
                dest_id = row["selected_destination"]
                dest = destinations.get(dest_id)
                status = state_map.get(row["status"], row["status"])
                entry = {
                    "file_id": None,
                    "file_name": row["file_name"],
                    "relative_path": rel,
                    "folder_path": "/".join(rel.split("/")[:-1]) if "/" in rel else "",
                    "format": row["format"],
                    "category": row["category"],
                    "size_bytes": row["size"],
                    "privacy_policy": row["privacy_policy"],
                    "partition_id": folder_partition.get(folder, "Unknown"),
                    "destination_id": dest_id,
                    "destination_type": dest.destination_type if dest else "UNASSIGNED",
                    "destination_name": dest.name if dest else "Unknown",
                    "tier_key": tier_meta.get(dest_id, ("UNASSIGNED", "UNASSIGNED"))[0] if dest else "UNASSIGNED",
                    "storage_type": tier_meta.get(dest_id, ("", "UNASSIGNED"))[1] if dest else "UNASSIGNED",
                    "status": status,
                    "placement_status": row["status"],
                    "integrity_status": "VERIFIED" if status == "STORED" else "PENDING",
                    "storage_key": "Unknown",
                    "placed_at": _iso(report.created_at) if report and status == "STORED" else None,
                    "transfer_id": f"{(report.report_id if report else upload.upload_id)}-FILE-{index:03d}",
                    "transfer_status": state_map.get(row["status"], "PROPOSED"),
                    "failure_reason": row.get("error_message") or "",
                }
                files.append(entry)
                candidates = []
                if row.get("local_eligible"):
                    candidates.append("LOCAL_STORAGE")
                if row.get("mec_eligible"):
                    candidates.append("MEC_STORAGE")
                if row.get("cloud_eligible"):
                    candidates.append("CLOUD_STORAGE")
                if not candidates:
                    candidates = {
                        "LOCAL_ONLY": ["LOCAL_STORAGE"],
                        "TRUSTED_EDGE": ["LOCAL_STORAGE", "MEC_STORAGE"],
                        "CLOUD_ALLOWED": ["LOCAL_STORAGE", "MEC_STORAGE", "CLOUD_STORAGE"],
                    }.get(row["privacy_policy"], [])
                scheduling_files.append(
                    {
                        "file_name": entry["file_name"],
                        "privacy_policy": row["privacy_policy"],
                        "candidate_resources": candidates,
                        "selected_destination": dest_id,
                        "rejected_candidates": sorted(
                            {"LOCAL_STORAGE", "MEC_STORAGE", "CLOUD_STORAGE"} - set(candidates)
                        ),
                        "decision_source": "Dataset inventory scheduling record",
                        "decision_rationale": row.get("decision_rationale") or "",
                        "result": entry["transfer_status"],
                    }
                )
                transfers.append(
                    {
                        "transfer_id": entry["transfer_id"],
                        "label": entry["file_name"],
                        "file_name": entry["file_name"],
                        "source": "CENTRAL",
                        "destination": dest_id,
                        "state": entry["transfer_status"],
                        "privacy_policy": row["privacy_policy"],
                        "partition_id": entry["partition_id"],
                        "dataset_id": upload.upload_id,
                        "started_at": None,
                        "completed_at": entry["placed_at"],
                        "bytes_transferred": row["size"] if status == "STORED" else 0,
                        "is_recorded": upload.execution_mode == "EXECUTION",
                    }
                )

        tiers = {}
        for dest_id, (tier_key, storage_type) in tier_meta.items():
            dest = destinations.get(dest_id)
            tier_files = [f for f in files if f["destination_id"] == dest_id]
            capacity = _int(dest.capacity_bytes) if dest else 0
            used = _int(dest.used_bytes) if dest else 0
            tiers[dest_id] = {
                "destination_id": dest_id,
                "tier_key": tier_key,
                "storage_type": storage_type,
                "name": dest.name if dest else "Unknown",
                "system_name": dest.name if dest else "Unknown",
                "resource_id": dest_id,
                "destination_type": dest.destination_type if dest else tier_key,
                "is_emulator": bool(dest.is_emulator) if dest else False,
                "is_active": bool(dest.is_active) if dest else False,
                "privacy_tier_allowed": dest.privacy_tier_allowed if dest else "Unknown",
                "capacity_bytes": capacity or None,
                "used_bytes": used if dest else None,
                "free_bytes": max(0, capacity - used) if dest and capacity else None,
                "utilization_percent": round(used * 100.0 / capacity, 1) if dest and capacity else None,
                "hostname": platform.node() or None if tier_key == "LOCAL" else None,
                "connection_type": "LOCAL_FILESYSTEM" if tier_key == "LOCAL" else "Unknown",
                "connection_status": "ONLINE" if dest and dest.is_active else "Unknown",
                "sync_status": "Unknown",
                "provider": (
                    dest.name
                    if dest
                    else "Unknown"
                ),
                "files": tier_files,
                "assigned_file_count": len(tier_files),
                "stored_file_count": sum(1 for f in tier_files if f["status"] == "STORED"),
                "dataset_bytes": sum(f["size_bytes"] for f in tier_files),
                "partitions": sorted({f["partition_id"] for f in tier_files if f["partition_id"]}),
                "formats": sorted({f["format"] for f in tier_files if f["format"]}),
                "empty": len(tier_files) == 0,
            }
        if tiers.get("CLOUD_STORAGE"):
            tiers["CLOUD_STORAGE"]["provider"] = (
                "LOCAL CLOUD EMULATOR" if tiers["CLOUD_STORAGE"]["is_emulator"] else tiers["CLOUD_STORAGE"]["name"]
            )
        if tiers.get("MEC_STORAGE") and tiers["MEC_STORAGE"]["is_emulator"]:
            tiers["MEC_STORAGE"]["name"] = tiers["MEC_STORAGE"]["name"] + " — MEC EMULATOR" if "EMULATOR" not in tiers["MEC_STORAGE"]["name"].upper() else tiers["MEC_STORAGE"]["name"]

        mec_devices = []
        for agent in MECAgent.objects.order_by("device_id"):
            beat = agent.heartbeats.order_by("-timestamp").first() if hasattr(agent, "heartbeats") else None
            connected = False
            try:
                connected = bool(is_connected_mec(agent))
            except Exception:
                connected = False
            freshness = None
            if agent.last_seen:
                freshness = round((generated_at - agent.last_seen).total_seconds(), 1)
            stale = freshness is None or freshness > timeout
            emulator = "emulat" in f"{agent.system_name} {agent.agent_version}".lower()
            if agent.is_revoked:
                conn = "OFFLINE"
            elif connected:
                conn = "ONLINE"
            elif not agent.is_approved:
                conn = "PENDING APPROVAL"
            else:
                conn = "OFFLINE"
            mec_devices.append(
                {
                    "device_id": agent.device_id,
                    "resource_id": agent.device_id,
                    "name": agent.system_name or agent.device_id,
                    "system_name": agent.system_name or "Unknown",
                    "hostname": (beat.hostname if beat and beat.hostname else "") or agent.hostname or None,
                    "operating_system": (beat.os_info if beat and beat.os_info else "") or agent.operating_system or None,
                    "agent_version": agent.agent_version or None,
                    "connection_state": conn,
                    "is_online": bool(agent.is_online),
                    "is_connected": connected,
                    "is_approved": bool(agent.is_approved),
                    "is_revoked": bool(agent.is_revoked),
                    "is_stale": bool(stale and not connected),
                    "is_emulator": emulator,
                    "cpu_utilization": beat.cpu_usage if beat else None,
                    "ram_utilization": beat.ram_usage if beat else None,
                    "memory_utilization": beat.ram_usage if beat else None,
                    "network_latency_ms": beat.network_latency if beat else None,
                    "available_storage_gb": beat.available_storage if beat else None,
                    "last_heartbeat": _iso(beat.timestamp) if beat else _iso(agent.last_heartbeat or agent.last_seen),
                    "heartbeat_freshness_seconds": freshness,
                }
            )

        decisions = []
        try:
            for decision in SchedulingDecision.objects.order_by("-timestamp")[:10]:
                objective = {}
                try:
                    parsed = json.loads(decision.objective_scores or "{}")
                    if isinstance(parsed, dict):
                        objective = {
                            k: round(float(v), 4)
                            for k, v in parsed.items()
                            if isinstance(v, (int, float)) and not isinstance(v, bool)
                        }
                except (ValueError, TypeError):
                    objective = {}
                decisions.append(
                    {
                        "task_id": decision.task.task_id,
                        "algorithm": decision.algorithm,
                        "selected_resource": decision.selected_resource,
                        "selected_tier": decision.selected_tier,
                        "objective_scores": objective,
                        "recorded_at": _iso(decision.timestamp),
                    }
                )
        except Exception:
            decisions = []

        unassigned = [f for f in files if f["destination_id"] == "UNASSIGNED"]

        if session_obj is None:
            try:
                from datasets.models import UploadSession as _UploadSession2

                if upload is not None:
                    session_obj = _UploadSession2.objects.filter(upload=upload).first()
                elif managed is not None:
                    session_obj = _UploadSession2.objects.filter(managed_dataset=managed).first()
            except Exception:
                session_obj = None

        def _live_status(f):
            ts = f.get("transfer_status")
            st = f.get("status")
            integ = f.get("integrity_status")
            if ts == "COMPLETED":
                return "VERIFIED" if integ == "VERIFIED" else "STORED"
            if ts == "FAILED":
                return "FAILED"
            if ts == "PENDING":
                return "QUEUED"
            if ts in ("COPYING", "TRANSFERRING"):
                return "TRANSFERRING"
            if st == "STORED":
                return "VERIFIED" if integ == "VERIFIED" else "STORED"
            if st == "FAILED":
                return "FAILED"
            if st == "BLOCKED":
                return "BLOCKED"
            return "SCHEDULED"

        session_id_value = session_obj.session_id if session_obj else None
        live_transfers = []
        for _f in files:
            live_transfers.append(
                {
                    "transfer_id": _f.get("transfer_id") or "Unknown",
                    "session_id": session_id_value,
                    "dataset_id": dataset_payload.get("dataset_id") if dataset_payload else None,
                    "file_name": _f.get("file_name"),
                    "relative_path": _f.get("relative_path"),
                    "format": _f.get("format"),
                    "category": _f.get("category"),
                    "size_bytes": _f.get("size_bytes"),
                    "source_resource_id": "CENTRAL",
                    "source_tier": "CENTRAL_SERVER",
                    "destination_resource_id": _f.get("destination_id"),
                    "destination_tier": _f.get("destination_id"),
                    "destination_type": _f.get("destination_type"),
                    "partition_id": _f.get("partition_id"),
                    "privacy_policy": _f.get("privacy_policy"),
                    "status": _live_status(_f),
                    "placement_status": _f.get("placement_status"),
                    "integrity_status": _f.get("integrity_status"),
                    "storage_key": _f.get("storage_key"),
                    "started_at": None,
                    "completed_at": _f.get("placed_at"),
                    "failure_reason": _f.get("failure_reason") or "",
                }
            )
        _stored = sum(1 for x in live_transfers if x["status"] in ("STORED", "VERIFIED"))
        _verified = sum(1 for x in live_transfers if x["status"] == "VERIFIED")
        _failed = sum(1 for x in live_transfers if x["status"] == "FAILED")
        _blocked = sum(1 for x in live_transfers if x["status"] == "BLOCKED")
        _pending = sum(1 for x in live_transfers if x["status"] in ("QUEUED", "SCHEDULED", "TRANSFERRING", "VALIDATING"))
        _is_simulation = bool(dataset_payload and dataset_payload.get("execution_mode") == "SIMULATION")
        if dataset_payload is None:
            _result = "NO DATASET SELECTED"
        elif _is_simulation:
            _result = "SCHEDULED (SIMULATION - NO FILES STORED)"
        elif _failed and not _stored:
            _result = "FAILED"
        elif _failed or _blocked:
            _result = "PARTIAL"
        elif _verified and _pending == 0 and files:
            _result = "COMPLETED"
        elif _stored:
            _result = "PARTIAL"
        else:
            _result = "PROCESSING"
        per_tier_summary = {}
        for _dest_id, _tier in tiers.items():
            _tf = _tier.get("files") or []
            per_tier_summary[_dest_id] = {
                "name": _tier.get("name"),
                "storage_type": _tier.get("storage_type"),
                "is_emulator": _tier.get("is_emulator"),
                "assigned_files": len(_tf),
                "stored_files": sum(1 for x in _tf if x.get("status") == "STORED"),
                "dataset_bytes": _tier.get("dataset_bytes"),
                "result": "NO DATA ALLOCATED" if not _tf else "FILES RECORDED",
            }
        summary = {
            "processing_result": _result,
            "extracted_files": len(files),
            "assigned_files": sum(1 for x in live_transfers if x["destination_resource_id"] != "UNASSIGNED"),
            "stored_files": _stored,
            "verified_files": _verified,
            "failed_files": _failed,
            "blocked_files": _blocked,
            "pending_files": _pending,
            "per_tier": per_tier_summary,
        }

        return {
            "mode": "live",
            "generated_at": _iso(generated_at),
            "session": session_obj.to_dict() if session_obj else None,
            "dataset": dataset_payload,
            "tiers": tiers,
            "mec_devices": mec_devices,
            "files": files,
            "live_transfers": live_transfers,
            "summary": summary,
            "unassigned_files": unassigned,
            "transfers": transfers,
            "scheduling": {
                "files": scheduling_files,
                "decisions": decisions,
                "decision_source": "Recorded placement / inventory scheduling records",
            },
            "capabilities": {
                "encryption_confirmed": False,
                "transfer_progress_available": False,
            },
        }

    def allocation_details(self, request):
        return Response(self._allocation_payload(request))

    def _with_session_param(self, request, session_id):
        if session_id:
            try:
                params = request._request.GET.copy()
                params["session_id"] = session_id
                request._request.GET = params
            except Exception:
                pass
        return request

    def session_live(self, request, session_id=None):
        return Response(self._allocation_payload(self._with_session_param(request, session_id)))

    def session_report_csv(self, request, session_id=None):
        payload = self._allocation_payload(self._with_session_param(request, session_id))
        output = io.StringIO()
        writer = csv.writer(output)
        session = payload.get("session") or {}
        summary = payload.get("summary") or {}
        writer.writerow(["SecureDT Upload Session Report"])
        writer.writerow(["Session ID", session.get("session_id") or session_id or "Unknown"])
        writer.writerow(["Dataset", (payload.get("dataset") or {}).get("dataset_name") or "Unknown"])
        writer.writerow(["Original ZIP", session.get("original_zip_name") or "Unknown"])
        writer.writerow(["Execution Mode", session.get("execution_mode") or "Unknown"])
        writer.writerow(["Processing Result", summary.get("processing_result") or "Unknown"])
        writer.writerow(["Extracted Files", summary.get("extracted_files", 0)])
        writer.writerow(["Assigned Files", summary.get("assigned_files", 0)])
        writer.writerow(["Stored Files", summary.get("stored_files", 0)])
        writer.writerow(["Verified Files", summary.get("verified_files", 0)])
        writer.writerow(["Failed Files", summary.get("failed_files", 0)])
        writer.writerow([])
        writer.writerow([
            "Transfer ID", "Session ID", "Dataset ID", "Filename", "Relative Path", "File Type",
            "Size (bytes)", "Source", "Destination Resource", "Destination Tier", "Partition ID",
            "Privacy Policy", "Status", "Integrity", "Storage Key", "Completed At", "Failure Reason",
        ])
        for row in payload.get("live_transfers") or []:
            writer.writerow([
                row.get("transfer_id") or "", row.get("session_id") or "", row.get("dataset_id") or "",
                row.get("file_name") or "", row.get("relative_path") or "", row.get("format") or "",
                row.get("size_bytes") or 0, row.get("source_resource_id") or "",
                row.get("destination_resource_id") or "", row.get("destination_tier") or "",
                row.get("partition_id") or "", row.get("privacy_policy") or "", row.get("status") or "",
                row.get("integrity_status") or "", row.get("storage_key") or "",
                row.get("completed_at") or "", row.get("failure_reason") or "",
            ])
        response = HttpResponse(output.getvalue(), content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{session_id or "session"}-report.csv"'
        return response

    def _generate_benchmark_tasks(self, count=12, seed=42):
        """Generate deterministic medical-image benchmark workload using MedMNIST PneumoniaMNIST samples."""
        import random
        rng = random.Random(seed)
        samples = list(MedicalDatasetSample.objects.all()[:count])

        policies = ["LOCAL_ONLY", "TRUSTED_EDGE", "CLOUD_ALLOWED"]
        tasks = []
        for i in range(count):
            sample = samples[i % len(samples)] if samples else None
            policy = policies[i % 3]

            if policy == "LOCAL_ONLY":
                privacy_sens = 0.90
                sec_sens = 0.70
                data_size = 1.2
                cpu_giga = 0.8
                deadline = 350
                op = "normalize_clahe"
            elif policy == "TRUSTED_EDGE":
                privacy_sens = 0.50
                sec_sens = 0.40
                data_size = 0.8
                cpu_giga = 0.5
                deadline = 280
                op = "normalize_clahe"
            else:  # CLOUD_ALLOWED
                privacy_sens = 0.15
                sec_sens = 0.20
                data_size = 0.5
                cpu_giga = 0.3
                deadline = 420
                op = "grayscale_resize"

            task_id = f"EXP-{1001 + i}"
            sample_id = sample.sample_id if sample else f"SYN-MED-{1000 + i}"
            image_path = sample.image_file_path if sample else ""

            tasks.append({
                "task_id": task_id,
                "name": f"PneumoniaMNIST-{policy}-{i+1}",
                "dataset_sample_id": sample_id,
                "image_path": image_path,
                "operation": op,
                "target_resolution": 224,
                "data_size_mb": data_size,
                "cpu_cycles_giga": cpu_giga,
                "memory_mb": 256,
                "deadline_ms": deadline,
                "privacy_policy": policy,
                "privacy_sensitivity": privacy_sens,
                "security_sensitivity": sec_sens,
            })
        return tasks

    def compare(self, request):
        """
        Compare Proposed Genetic Algorithm vs Baselines (Round Robin, First Fit, Random, Greedy, Privacy Aware).
        Evaluates on identical workload respecting privacy policies and online resource constraints.
        """
        refresh_mec_status()
        twin = DigitalTwin()

        # Handle parameters from query params or POST json body
        data = request.data if request.method == "POST" else request.query_params
        try:
            tasks_count = max(3, min(100, int(data.get("tasks_count", 12))))
        except (ValueError, TypeError):
            tasks_count = 12

        try:
            population = max(10, min(200, int(data.get("population", 40))))
        except (ValueError, TypeError):
            population = 40

        try:
            generations = max(5, min(150, int(data.get("generations", 30))))
        except (ValueError, TypeError):
            generations = 30

        try:
            seed = int(data.get("seed", 42))
        except (ValueError, TypeError):
            seed = 42

        use_queued = str(data.get("use_queued", "false")).lower() in ("true", "1")

        if use_queued:
            queued_tasks = list(Task.objects.filter(status__in=["PENDING", "QUEUED"]).order_by("priority", "created_at"))
            if queued_tasks:
                tasks = [build_task_dict(t) for t in queued_tasks[:tasks_count]]
            else:
                tasks = self._generate_benchmark_tasks(count=tasks_count, seed=seed)
        else:
            tasks = self._generate_benchmark_tasks(count=tasks_count, seed=seed)

        scheduler = Scheduler(twin, seed=seed)
        all_results = scheduler.run_all_baselines(
            tasks,
            ga_population=population,
            ga_generations=generations,
            seed=seed,
        )

        # Build clean summary
        summary = {
            "metadata": {
                "tasks_count": len(tasks),
                "population": population,
                "generations": generations,
                "seed": seed,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "available_resources": [r["resource_id"] for r in twin.states() if r.get("availability", True)],
            },
            "algorithms": all_results,
            "tasks": tasks,
        }
        return Response(summary)

    def export_experiments_csv(self, request):
        """Export comprehensive scheduler comparison metrics as downloadable CSV."""
        refresh_mec_status()
        twin = DigitalTwin()

        data = request.data if request.method == "POST" else request.query_params
        try:
            tasks_count = max(3, min(100, int(data.get("tasks_count", 12))))
        except (ValueError, TypeError):
            tasks_count = 12
        try:
            population = max(10, min(200, int(data.get("population", 40))))
        except (ValueError, TypeError):
            population = 40
        try:
            generations = max(5, min(150, int(data.get("generations", 30))))
        except (ValueError, TypeError):
            generations = 30
        try:
            seed = int(data.get("seed", 42))
        except (ValueError, TypeError):
            seed = 42

        tasks = self._generate_benchmark_tasks(count=tasks_count, seed=seed)
        scheduler = Scheduler(twin, seed=seed)
        all_results = scheduler.run_all_baselines(
            tasks,
            ga_population=population,
            ga_generations=generations,
            seed=seed,
        )

        output = io.StringIO()
        writer = csv.writer(output)

        # Header for algorithm-level benchmark comparison
        writer.writerow([
            "Algorithm",
            "Avg_Latency_ms",
            "Median_Latency_ms",
            "P95_Latency_ms",
            "Deadline_Success_Rate",
            "Deadline_Miss_Rate",
            "Total_Energy_J",
            "Avg_Energy_J",
            "Privacy_Score",
            "Security_Score",
            "Policy_Violations",
            "Policy_Compliance_Rate",
            "Tasks_Count",
            "Random_Seed",
            "Timestamp"
        ])

        now_ts = datetime.now(timezone.utc).isoformat()
        for algo_name, data_item in all_results.items():
            m = data_item["metrics"]
            writer.writerow([
                algo_name,
                m.get("avg_latency_ms", 0.0),
                m.get("median_latency_ms", 0.0),
                m.get("p95_latency_ms", 0.0),
                m.get("deadline_success", 0.0),
                m.get("deadline_miss_rate", 0.0),
                m.get("total_energy_j", 0.0),
                m.get("avg_energy_j", 0.0),
                m.get("privacy_score", 0.0),
                m.get("security_score", 0.0),
                m.get("policy_violations", 0),
                m.get("policy_compliance_rate", 1.0),
                len(tasks),
                seed,
                now_ts
            ])

        # Blank line and second table: per-task assignment breakdown
        writer.writerow([])
        writer.writerow(["Task_ID", "Privacy_Policy", "Algorithm", "Assigned_Resource", "Operation"])
        for i, t in enumerate(tasks):
            tid = t.get("task_id", f"T-{i}")
            pol = t.get("privacy_policy", "TRUSTED_EDGE")
            op = t.get("operation", "normalize_clahe")
            for algo_name, data_item in all_results.items():
                assigned_rid = data_item["assignments"][i] if i < len(data_item["assignments"]) else "N/A"
                writer.writerow([tid, pol, algo_name, assigned_rid, op])

        response = HttpResponse(output.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="secure_dt_scheduling_benchmarks_seed_{seed}.csv"'
        return response
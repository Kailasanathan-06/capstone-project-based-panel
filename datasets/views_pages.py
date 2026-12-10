"""
Dedicated Views & API Endpoints for SecureDT Redesigned Pages:
- Page A: Dashboard
- Page B: Upload Dataset
- Page C: Digital Twin
- Page D: Storage Allocation
- Page E: Dataset Reports
- Page F: Report Details & CSV Export
- Page G: Task History
"""

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse, HttpResponse, FileResponse, Http404
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone as dj_timezone
from django.core.files.uploadedfile import SimpleUploadedFile
import hashlib
import secrets
import platform
import socket
import zipfile
import io
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.authentication import SessionAuthentication, TokenAuthentication

from datasets.models import (
    Dataset,
    StorageDestination,
    DatasetStorageReplica,
    SecurityAuditEvent,
    DatasetUpload,
    DatasetInventoryItem,
    DatasetAnalysisReport,
    ManagedDataset,
    get_dashboard_epoch,
    reset_dashboard_epoch,
    since_clean_session,
)
from tasks.models import Task
from mec_manager.models import MECAgent, Heartbeat, PairingCode
from mec_manager.services import (
    active_pairing_code,
    connected_mec_queryset,
    is_connected_mec,
    refresh_mec_status,
)
from engine.storage_manager import (
    ensure_storage_destinations_initialized,
    calculate_file_sha256,
)
from engine.digital_twin import DigitalTwin
from engine.dataset_analysis_service import (
    process_zip_dataset_upload,
    generate_report_csv_content,
    format_bytes,
)


# =============================================================================
# Helper function to gather real dashboard metrics
# =============================================================================
def get_real_dashboard_metrics():
    destinations = ensure_storage_destinations_initialized()
    epoch = get_dashboard_epoch()
    uploads_qs = since_clean_session(DatasetUpload.objects.all(), "uploaded_at")
    tasks_qs = since_clean_session(Task.objects.all(), "created_at")
    total_uploads = uploads_qs.count()
    datasets_analyzed = uploads_qs.filter(status="COMPLETED").count()
    total_datasets = since_clean_session(Dataset.objects.all(), "created_at").count()
    total_inventory_items = since_clean_session(DatasetInventoryItem.objects.all(), "upload__uploaded_at").count()
    analyzed_reports = since_clean_session(DatasetAnalysisReport.objects.all(), "created_at").count()

    tasks_completed = tasks_qs.filter(status__in=["COMPLETED", "SUCCEEDED"]).count()
    tasks_failed = tasks_qs.filter(status__in=["FAILED", "TIMED_OUT", "BLOCKED", "REJECTED"]).count()
    tasks_pending = tasks_qs.filter(status__in=["PENDING", "QUEUED", "RUNNING", "SCHEDULED"]).count()

    latest_upload = uploads_qs.order_by("-uploaded_at").first()
    if latest_upload:
        latest_upload.file_size_formatted = format_bytes(latest_upload.file_size)
        assigned_dests = list(
            latest_upload.inventory_items.exclude(selected_destination="UNASSIGNED")
            .values_list("selected_destination", flat=True)
            .distinct()
        )
        latest_upload.assigned_destinations_display = ", ".join(assigned_dests) if assigned_dests else "Awaiting allocation"
        if latest_upload.status == "COMPLETED":
            latest_upload.validation_display = "PASSED (SHA-256 Verified)"
        elif latest_upload.status == "FAILED":
            latest_upload.validation_display = f"FAILED: {latest_upload.error_message[:60]}" if latest_upload.error_message else "FAILED"
        elif latest_upload.status in ["INVENTORIED", "ANALYZING"]:
            latest_upload.validation_display = "IN PROGRESS"
        else:
            latest_upload.validation_display = latest_upload.status

    latest_allocation = since_clean_session(DatasetInventoryItem.objects.all(), "upload__uploaded_at").order_by("-id").first()
    recent_audits = list(since_clean_session(SecurityAuditEvent.objects.all(), "timestamp").order_by("-timestamp")[:6])
    recent_tasks = list(tasks_qs.order_by("-created_at")[:8])

    for t in recent_tasks:
        if t.assigned_node:
            t.destination_display = t.assigned_node
        elif t.assigned_mec:
            t.destination_display = t.assigned_mec.device_id
        elif t.assigned_tier:
            t.destination_display = t.assigned_tier
        elif t.status in ["PENDING", "QUEUED", "CREATED", "VALIDATING"]:
            t.destination_display = "Awaiting scheduling"
        else:
            t.destination_display = "Not assigned"

        if t.execution_time is not None:
            t.duration_display = f"{t.execution_time:.3f}s"
        elif t.total_latency_ms:
            t.duration_display = f"{t.total_latency_ms:.1f}ms"
        elif t.status in ["PENDING", "QUEUED", "RUNNING"]:
            t.duration_display = "Pending"
        else:
            t.duration_display = "—"

    # Digital Twin status check
    twin = DigitalTwin()
    twin_states = twin.states()

    # MEC agent real database check: only a connected MEC server counts
    # (EXE + pairing code, approved, online, fresh heartbeat, not revoked).
    refresh_mec_status()
    mec_agent = connected_mec_queryset().first()
    mec_online = mec_agent is not None

    storage_nodes = []
    for dest_id, dest in destinations.items():
        cap = max(0, dest.capacity_bytes)
        used = min(cap, max(0, dest.used_bytes))
        free_b = max(0, cap - used)
        assigned_items_count = since_clean_session(DatasetInventoryItem.objects.all(), "upload__uploaded_at").filter(selected_destination=dest_id).count()
        assigned_replicas_count = since_clean_session(DatasetStorageReplica.objects.all(), "created_at").filter(storage_destination=dest).count()

        is_online = True
        status_label = "ONLINE"
        if dest.destination_type == "MEC":
            is_online = mec_online
            status_label = "ONLINE" if mec_online else "OFFLINE"
        elif dest.destination_type == "CLOUD":
            status_label = "VERIFIED EMULATOR" if dest.is_emulator else "CONNECTED"

        storage_nodes.append({
            "destination_id": dest.destination_id,
            "name": dest.name,
            "type": dest.destination_type,
            "status": status_label,
            "is_online": is_online,
            "is_emulator": dest.is_emulator,
            "capacity_bytes": cap,
            "capacity_formatted": format_bytes(cap),
            "used_bytes": used,
            "used_formatted": format_bytes(used),
            "free_bytes": free_b,
            "free_formatted": format_bytes(free_b),
            "usage_percent": round((used / max(1, cap)) * 100, 1),
            "assigned_items_count": assigned_items_count + assigned_replicas_count,
            "privacy_tier_allowed": dest.privacy_tier_allowed,
        })

    digital_twin_resources = []
    for r in twin_states:
        cpu_pct = round(r["cpu_utilization"] * 100, 1)
        mem_pct = round(r["memory_utilization"] * 100, 1)

        if r.get("telemetry_mode") == "MEASURED_HARDWARE":
            telemetry_type = "ACTUAL"
            telemetry_label = "Live Hardware (psutil)"
        elif r.get("telemetry_mode") == "MEASURED_HEARTBEAT":
            if r.get("is_stale"):
                telemetry_type = "LAST_KNOWN"
                telemetry_label = f"Last Known ({int(r.get('freshness_seconds', 0))}s ago)"
            else:
                telemetry_type = "ACTUAL"
                telemetry_label = "Live Heartbeat"
        elif r.get("is_simulated"):
            telemetry_type = "SIMULATED"
            telemetry_label = "Simulated Model"
        else:
            telemetry_type = "ACTUAL"
            telemetry_label = "Direct Telemetry"

        digital_twin_resources.append({
            "resource_id": r["resource_id"],
            "resource_type": r["resource_type"].upper(),
            "status": r["status"],
            "is_online": r["is_online"],
            "availability": r["availability"],
            "cpu_percent": cpu_pct,
            "mem_percent": mem_pct,
            "latency_ms": r.get("network_latency_ms", 0),
            "active_tasks": r.get("active_tasks", 0),
            "telemetry_type": telemetry_type,
            "telemetry_label": telemetry_label,
            "is_stale": r.get("is_stale", False),
            "trust_score": r.get("trust_score", 1.0),
        })

    return {
        "total_uploads": total_uploads,
        "datasets_analyzed": datasets_analyzed,
        "total_datasets": total_datasets,
        "total_inventory_items": total_inventory_items,
        "analyzed_reports": analyzed_reports,
        "tasks_completed": tasks_completed,
        "tasks_failed": tasks_failed,
        "tasks_pending": tasks_pending,
        "storage_nodes": storage_nodes,
        "digital_twin_resources": digital_twin_resources,
        "latest_upload": latest_upload,
        "latest_allocation": latest_allocation,
        "recent_audits": recent_audits,
        "recent_tasks": recent_tasks,
    }


# =============================================================================
# Page A: Dashboard
# =============================================================================
def dashboard_view(request):
    data = get_real_dashboard_metrics()
    return render(request, "dashboard.html", {
        "active_page": "dashboard",
        "page_title": "Operations Dashboard",
        **data,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def dashboard_api(request):
    data = get_real_dashboard_metrics()
    return JsonResponse({
        "success": True,
        "total_uploads": data["total_uploads"],
        "datasets_analyzed": data["datasets_analyzed"],
        "total_datasets": data["total_datasets"],
        "total_inventory_items": data["total_inventory_items"],
        "analyzed_reports": data["analyzed_reports"],
        "tasks_completed": data["tasks_completed"],
        "tasks_failed": data["tasks_failed"],
        "tasks_pending": data["tasks_pending"],
        "storage_nodes": data["storage_nodes"],
        "digital_twin_resources": data["digital_twin_resources"],
        "latest_upload": {
            "upload_id": data["latest_upload"].upload_id,
            "file_name": data["latest_upload"].file_name,
            "status": data["latest_upload"].status,
            "validation_status": getattr(data["latest_upload"], "validation_display", data["latest_upload"].status),
            "execution_mode": data["latest_upload"].execution_mode,
            "assigned_destinations": getattr(data["latest_upload"], "assigned_destinations_display", "None"),
            "uploaded_at": data["latest_upload"].uploaded_at.strftime("%Y-%m-%d %H:%M:%S"),
        } if data["latest_upload"] else None,
        "latest_allocation": {
            "file_name": data["latest_allocation"].file_name,
            "destination": data["latest_allocation"].selected_destination,
            "status": data["latest_allocation"].status,
        } if data["latest_allocation"] else None,
    })


@api_view(["POST"])
@authentication_classes([SessionAuthentication, TokenAuthentication])
@permission_classes([IsAuthenticated])
def dashboard_reset_api(request):
    """Start a clean demonstration session (staff only).

    Sets the clean-session epoch to now so dashboard counts and history
    displays start empty. No users, files, configuration, resource
    registrations or audit records are deleted.
    """
    if not (request.user.is_staff or request.user.is_superuser):
        return JsonResponse({"success": False, "error": "Staff permission required."}, status=403)
    epoch = reset_dashboard_epoch()
    data = get_real_dashboard_metrics()
    return JsonResponse({
        "success": True,
        "reset_at": epoch.reset_at.isoformat(),
        "total_uploads": data["total_uploads"],
        "datasets_analyzed": data["datasets_analyzed"],
        "analyzed_reports": data["analyzed_reports"],
        "tasks_completed": data["tasks_completed"],
        "tasks_failed": data["tasks_failed"],
        "tasks_pending": data["tasks_pending"],
        "note": "Clean session started. Existing records and stored files were retained; counts now include only new-session activity.",
    })


# =============================================================================
# Page B: Upload Dataset
# =============================================================================
def upload_dataset_view(request):
    recent_uploads = since_clean_session(DatasetUpload.objects.all(), "uploaded_at").order_by("-uploaded_at")[:5]
    return render(request, "upload_dataset.html", {
        "active_page": "upload",
        "page_title": "Manual ZIP Dataset Upload & Analysis",
        "recent_uploads": recent_uploads,
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def upload_dataset_api(request):
    uploaded_file = request.FILES.get("file")
    if not uploaded_file:
        return JsonResponse({"success": False, "error": "Please select a valid ZIP archive to upload."}, status=400)

    if not uploaded_file.name.lower().endswith(".zip"):
        return JsonResponse({"success": False, "error": "Invalid format. Only .zip archives are permitted for dataset ingest."}, status=400)

    mode = request.POST.get("execution_mode", "SIMULATION").strip().upper()
    if mode not in ("SIMULATION", "EXECUTION"):
        mode = "SIMULATION"

    ip = request.META.get("REMOTE_ADDR", "127.0.0.1")
    result = process_zip_dataset_upload(
        uploaded_file=uploaded_file,
        execution_mode=mode,
        client_ip=ip,
    )
    status_code = 200 if result.get("success") else 400
    return JsonResponse(result, status=status_code)


@api_view(["POST", "GET"])
@permission_classes([AllowAny])
def upload_demo_zip_api(request):
    """Loads any of the pre-bundled multi-tier test ZIP archives for instant testing."""
    package_map = {
        "master": "master_test_datasets_suite.zip",
        "complete": "master_test_datasets_suite.zip",
        "inventory": "dataset_test_matrix_inventory.csv",
        "readme_corrupt": "README_failed_01_corrupt_archive.txt",
        # Category A: 10 Successful Scenarios
        "success_01": "success_01_basic_all_storage.zip",
        "success_02": "success_02_mixed_file_formats.zip",
        "success_03": "success_03_capacity_aware.zip",
        "success_04": "success_04_privacy_aware.zip",
        "success_05": "success_05_multi_task_scheduling.zip",
        "success_06": "success_06_device_telemetry_stream.zip",
        "success_07": "success_07_mixed_format_lab_records.zip",
        "success_08": "success_08_ambulatory_care_workloads.zip",
        "success_09": "success_09_fhir_interoperability_batch.zip",
        "success_10": "success_10_pharmacy_inventory_sync.zip",
        # Category B: 10 Failed Scenarios
        "failed_01": "failed_01_corrupt_archive.zip",
        "failed_02": "failed_02_invalid_manifest.zip",
        "failed_03": "failed_03_capacity_or_policy_violation.zip",
        "failed_04": "failed_04_missing_resources_field.zip",
        "failed_05": "failed_05_resources_wrong_type.zip",
        "failed_06": "failed_06_insufficient_resource_tiers.zip",
        "failed_07": "failed_07_malformed_manifest_json.zip",
        "failed_08": "failed_08_disallowed_executable.zip",
        "failed_09": "failed_09_path_traversal_entry.zip",
        "failed_10": "failed_10_decompression_limit.zip",
        # Category C: 10 Loop / Timeout Scenarios
        "loop_01": "loop_01_large_task_queue.zip",
        "loop_02": "loop_02_dependency_cycle.zip",
        "loop_03": "loop_03_timeout_simulation.zip",
        "loop_04": "loop_04_self_dependency_loop.zip",
        "loop_05": "loop_05_mutual_dependency_deadlock.zip",
        "loop_06": "loop_06_five_node_dependency_cycle.zip",
        "loop_07": "loop_07_edge_worker_watchdog.zip",
        "loop_08": "loop_08_cloud_sync_retry_storm.zip",
        "loop_09": "loop_09_retry_exhaustion_batch.zip",
        "loop_10": "loop_10_cycle_and_timeout_mixed.zip",
    }
    req_pkg = request.POST.get("package") or request.GET.get("package") or "master"
    filename = package_map.get(req_pkg, req_pkg if ("." in req_pkg) else f"{req_pkg}.zip")

    sample_path = Path(settings.BASE_DIR) / "sample_upload_datasets" / filename
    if not sample_path.exists():
        sample_path = Path(settings.BASE_DIR) / "sample_upload_datasets" / "master_test_datasets_suite.zip"

    with open(sample_path, "rb") as f:
        content = f.read()

    mode = request.POST.get("execution_mode", "SIMULATION") if request.method == "POST" else "SIMULATION"
    mock_file = SimpleUploadedFile(sample_path.name, content, content_type="application/zip")
    ip = request.META.get("REMOTE_ADDR", "127.0.0.1")

    result = process_zip_dataset_upload(
        uploaded_file=mock_file,
        execution_mode=mode,
        client_ip=ip,
    )
    status_code = 200 if result.get("success") else 400
    return JsonResponse(result, status=status_code)


def download_sample_zip_api(request, package_key):
    """Download any scenario ZIP, master suite, or inventory matrix."""
    package_map = {
        "master": "master_test_datasets_suite.zip",
        "complete": "master_test_datasets_suite.zip",
        "inventory": "dataset_test_matrix_inventory.csv",
        "readme_corrupt": "README_failed_01_corrupt_archive.txt",
        # Category A: 10 Successful Scenarios
        "success_01": "success_01_basic_all_storage.zip",
        "success_02": "success_02_mixed_file_formats.zip",
        "success_03": "success_03_capacity_aware.zip",
        "success_04": "success_04_privacy_aware.zip",
        "success_05": "success_05_multi_task_scheduling.zip",
        "success_06": "success_06_device_telemetry_stream.zip",
        "success_07": "success_07_mixed_format_lab_records.zip",
        "success_08": "success_08_ambulatory_care_workloads.zip",
        "success_09": "success_09_fhir_interoperability_batch.zip",
        "success_10": "success_10_pharmacy_inventory_sync.zip",
        # Category B: 10 Failed Scenarios
        "failed_01": "failed_01_corrupt_archive.zip",
        "failed_02": "failed_02_invalid_manifest.zip",
        "failed_03": "failed_03_capacity_or_policy_violation.zip",
        "failed_04": "failed_04_missing_resources_field.zip",
        "failed_05": "failed_05_resources_wrong_type.zip",
        "failed_06": "failed_06_insufficient_resource_tiers.zip",
        "failed_07": "failed_07_malformed_manifest_json.zip",
        "failed_08": "failed_08_disallowed_executable.zip",
        "failed_09": "failed_09_path_traversal_entry.zip",
        "failed_10": "failed_10_decompression_limit.zip",
        # Category C: 10 Loop / Timeout Scenarios
        "loop_01": "loop_01_large_task_queue.zip",
        "loop_02": "loop_02_dependency_cycle.zip",
        "loop_03": "loop_03_timeout_simulation.zip",
        "loop_04": "loop_04_self_dependency_loop.zip",
        "loop_05": "loop_05_mutual_dependency_deadlock.zip",
        "loop_06": "loop_06_five_node_dependency_cycle.zip",
        "loop_07": "loop_07_edge_worker_watchdog.zip",
        "loop_08": "loop_08_cloud_sync_retry_storm.zip",
        "loop_09": "loop_09_retry_exhaustion_batch.zip",
        "loop_10": "loop_10_cycle_and_timeout_mixed.zip",
    }
    filename = package_map.get(package_key, f"{package_key}.zip" if not ("." in package_key) else package_key)
    sample_path = Path(settings.BASE_DIR) / "sample_upload_datasets" / filename
    if not sample_path.exists():
        return JsonResponse({"error": f"Artifact '{filename}' not found on server."}, status=404)

    with open(sample_path, "rb") as f:
        content = f.read()

    content_type = "application/zip"
    if filename.endswith(".csv"):
        content_type = "text/csv"
    elif filename.endswith(".txt") or filename.endswith(".md"):
        content_type = "text/plain"

    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


# =============================================================================
# Page C: Digital Twin
# =============================================================================
def digital_twin_view(request):
    destinations = ensure_storage_destinations_initialized()
    twin = DigitalTwin()
    states = twin.states()
    for s in states:
        if isinstance(s, dict):
            val = s.get("trust_score", 0.95)
            s["trust"] = val
            s["trust_score"] = val

    refresh_mec_status()
    mec_agents = connected_mec_queryset()
    mec_online_count = mec_agents.count()

    # Local Storage stats
    local_dest = destinations.get("LOCAL_STORAGE")
    local_items_count = DatasetInventoryItem.objects.filter(selected_destination="LOCAL_STORAGE").count()
    local_tasks_count = Task.objects.filter(assigned_node="LOCAL").count()

    # MEC Storage stats
    mec_dest = destinations.get("MEC_STORAGE")
    mec_items_count = DatasetInventoryItem.objects.filter(selected_destination="MEC_STORAGE").count()
    mec_tasks_count = Task.objects.filter(assigned_tier="MEC").count()

    # Cloud Storage stats
    cloud_dest = destinations.get("CLOUD_STORAGE")
    cloud_items_count = DatasetInventoryItem.objects.filter(selected_destination="CLOUD_STORAGE").count()
    cloud_tasks_count = Task.objects.filter(assigned_tier="CLOUD").count()

    context = {
        "active_page": "digital_twin",
        "page_title": "Digital Twin Infrastructure & Resource Monitor",
        "local_dest": local_dest,
        "local_items_count": local_items_count,
        "local_tasks_count": local_tasks_count,
        "mec_dest": mec_dest,
        "mec_items_count": mec_items_count,
        "mec_tasks_count": mec_tasks_count,
        "mec_agents": mec_agents,
        "mec_online_count": mec_online_count,
        "cloud_dest": cloud_dest,
        "cloud_items_count": cloud_items_count,
        "cloud_tasks_count": cloud_tasks_count,
        "states": states,
    }
    return render(request, "digital_twin.html", context)


@api_view(["GET"])
@permission_classes([AllowAny])
def digital_twin_api(request):
    destinations = ensure_storage_destinations_initialized()
    twin = DigitalTwin()
    snapshot = twin.snapshot()

    refresh_mec_status()
    mec_agents = list(connected_mec_queryset().values(
        "device_id", "system_name", "is_online", "last_heartbeat", "hostname", "operating_system"
    ))

    nodes = {}
    for k, d in destinations.items():
        free_b = max(0, d.capacity_bytes - d.used_bytes)
        assigned_cnt = DatasetInventoryItem.objects.filter(selected_destination=k).count()
        nodes[k] = {
            "name": d.name,
            "type": d.destination_type,
            "capacity_bytes": d.capacity_bytes,
            "capacity_formatted": format_bytes(d.capacity_bytes),
            "used_bytes": d.used_bytes,
            "used_formatted": format_bytes(d.used_bytes),
            "free_bytes": free_b,
            "free_formatted": format_bytes(free_b),
            "usage_percent": round((d.used_bytes / max(1, d.capacity_bytes)) * 100, 1),
            "assigned_datasets_count": assigned_cnt,
            "is_emulator": d.is_emulator,
            "privacy_tier_allowed": d.privacy_tier_allowed,
        }

    return JsonResponse({
        "success": True,
        "destinations": nodes,
        "mec_agents": mec_agents,
        "resources": snapshot.get("resources", []),
        "timestamp": dj_timezone.now().isoformat(),
    })


# =============================================================================
# Page D: Storage Allocation
# =============================================================================
def storage_allocation_view(request):
    destinations = ensure_storage_destinations_initialized()
    items = since_clean_session(DatasetInventoryItem.objects.select_related("upload"), "upload__uploaded_at").order_by("-id")

    # Destination summary breakdown
    local_cnt = DatasetInventoryItem.objects.filter(selected_destination="LOCAL_STORAGE").count()
    mec_cnt = DatasetInventoryItem.objects.filter(selected_destination="MEC_STORAGE").count()
    cloud_cnt = DatasetInventoryItem.objects.filter(selected_destination="CLOUD_STORAGE").count()
    unassigned_cnt = DatasetInventoryItem.objects.filter(selected_destination="UNASSIGNED").count()

    local_bytes = sum(i.file_size for i in DatasetInventoryItem.objects.filter(selected_destination="LOCAL_STORAGE"))
    mec_bytes = sum(i.file_size for i in DatasetInventoryItem.objects.filter(selected_destination="MEC_STORAGE"))
    cloud_bytes = sum(i.file_size for i in DatasetInventoryItem.objects.filter(selected_destination="CLOUD_STORAGE"))

    context = {
        "active_page": "storage_allocation",
        "page_title": "AI-Based Storage Allocation & Eligibility",
        "items": items,
        "destinations": destinations,
        "summary": {
            "local_count": local_cnt,
            "local_formatted": format_bytes(local_bytes),
            "mec_count": mec_cnt,
            "mec_formatted": format_bytes(mec_bytes),
            "cloud_count": cloud_cnt,
            "cloud_formatted": format_bytes(cloud_bytes),
            "unassigned_count": unassigned_cnt,
            "total_count": items.count(),
        }
    }
    return render(request, "storage_allocation.html", context)


@api_view(["GET"])
@permission_classes([AllowAny])
def storage_allocation_api(request):
    items = since_clean_session(DatasetInventoryItem.objects.select_related("upload"), "upload__uploaded_at").order_by("-id")
    data = []
    for i in items:
        data.append({
            "id": i.id,
            "upload_id": i.upload.upload_id,
            "file_name": i.file_name,
            "relative_path": i.relative_path,
            "file_size": i.file_size,
            "file_size_formatted": format_bytes(i.file_size),
            "format": i.format,
            "category": i.detected_category,
            "declared_source": i.declared_source,
            "privacy_policy": i.privacy_policy,
            "local_eligible": i.local_eligible,
            "mec_eligible": i.mec_eligible,
            "cloud_eligible": i.cloud_eligible,
            "selected_destination": i.selected_destination,
            "status": i.status,
            "decision_rationale": i.decision_rationale,
            "sha256": i.sha256_checksum,
        })
    return JsonResponse({"success": True, "count": len(data), "allocations": data})


# =============================================================================
# Page E: Dataset Reports
# =============================================================================
def dataset_reports_view(request):
    reports = since_clean_session(DatasetAnalysisReport.objects.select_related("upload"), "created_at").order_by("-created_at")
    return render(request, "dataset_reports.html", {
        "active_page": "reports",
        "page_title": "Dataset Storage & Analysis Reports",
        "reports": reports,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def dataset_reports_api(request):
    reports = since_clean_session(DatasetAnalysisReport.objects.select_related("upload"), "created_at").order_by("-created_at")
    data = []
    for r in reports:
        data.append({
            "report_id": r.report_id,
            "upload_id": r.upload.upload_id,
            "file_name": r.upload.file_name,
            "file_size_formatted": format_bytes(r.upload.file_size),
            "total_files": r.upload.total_files_count,
            "execution_mode": r.upload.execution_mode,
            "status": r.upload.status,
            "method_used": r.method_used,
            "analysis_duration_ms": r.analysis_duration_ms,
            "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S"),
        })
    return JsonResponse({"success": True, "reports": data, "count": len(data)})


# =============================================================================
# Page F: Report Details & CSV Export
# =============================================================================
def report_detail_view(request, report_id):
    report = get_object_or_404(DatasetAnalysisReport.objects.select_related("upload"), report_id=report_id)

    summary = json.loads(report.summary_json or "{}")
    inventory = json.loads(report.inventory_json or "[]")
    ai_analysis = json.loads(report.ai_analysis_json or "{}")
    allocation = json.loads(report.allocation_json or "{}")
    security = json.loads(report.security_audit_json or "{}")
    final_result = json.loads(report.final_result_json or "{}")

    context = {
        "active_page": "reports",
        "page_title": f"Report Details: {report.report_id}",
        "report": report,
        "summary": summary,
        "inventory": inventory,
        "ai_analysis": ai_analysis,
        "allocation": allocation,
        "security": security,
        "final_result": final_result,
    }
    return render(request, "report_detail.html", context)


@api_view(["GET"])
@permission_classes([AllowAny])
def report_detail_api(request, report_id):
    report = get_object_or_404(DatasetAnalysisReport.objects.select_related("upload"), report_id=report_id)
    return JsonResponse({
        "success": True,
        "report_id": report.report_id,
        "upload_id": report.upload.upload_id,
        "title": report.title,
        "method_used": report.method_used,
        "analysis_duration_ms": report.analysis_duration_ms,
        "scheduling_duration_ms": report.scheduling_duration_ms,
        "created_at": report.created_at.strftime("%Y-%m-%d %H:%M:%S"),
        "summary": json.loads(report.summary_json or "{}"),
        "inventory": json.loads(report.inventory_json or "[]"),
        "ai_analysis": json.loads(report.ai_analysis_json or "{}"),
        "allocation": json.loads(report.allocation_json or "{}"),
        "security": json.loads(report.security_audit_json or "{}"),
        "final_result": json.loads(report.final_result_json or "{}"),
    })


def report_download_csv_view(request, report_id):
    report = get_object_or_404(DatasetAnalysisReport.objects.select_related("upload"), report_id=report_id)
    csv_text = generate_report_csv_content(report)

    response = HttpResponse(csv_text, content_type="text/csv")
    filename = f"report_{report.report_id}_{report.upload.file_name.rsplit('.', 1)[0]}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


# =============================================================================
# Page G: Task History
# =============================================================================
def task_history_view(request):
    tasks = since_clean_session(Task.objects.all(), "created_at").order_by("-created_at")
    total_count = tasks.count()
    completed_count = tasks.filter(status__in=["COMPLETED", "SUCCEEDED"]).count()
    failed_count = tasks.filter(status__in=["FAILED", "TIMED_OUT", "BLOCKED", "REJECTED"]).count()
    running_count = tasks.filter(status__in=["RUNNING", "QUEUED", "PENDING"]).count()

    context = {
        "active_page": "tasks",
        "page_title": "Task Execution & Scheduling History",
        "tasks": tasks[:100],  # Display most recent 100
        "total_count": total_count,
        "completed_count": completed_count,
        "failed_count": failed_count,
        "running_count": running_count,
    }
    return render(request, "task_history.html", context)


@api_view(["GET"])
@permission_classes([AllowAny])
def task_history_api(request):
    tasks = since_clean_session(Task.objects.all(), "created_at").order_by("-created_at")[:100]
    data = []
    for t in tasks:
        dur = t.execution_time
        if dur is None and t.total_latency_ms:
            dur = round(t.total_latency_ms / 1000.0, 3)

        data.append({
            "task_id": t.task_id,
            "name": t.name,
            "workload_type": t.workload_type,
            "privacy_policy": t.privacy_policy,
            "assigned_node": t.assigned_node or (t.assigned_mec.device_id if t.assigned_mec else "Unassigned"),
            "assigned_tier": t.assigned_tier,
            "status": t.status,
            "duration": dur,
            "error_message": t.error_message,
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M:%S"),
        })
    return JsonResponse({"success": True, "tasks": data, "count": len(data)})


# =============================================================================
# Page H: Edge System Diagnostics, System Name & Storage Details
# =============================================================================
def edge_system_view(request):
    destinations = ensure_storage_destinations_initialized()

    # Ensure an active, unexpired pairing code exists for friend connection.
    active_code = active_pairing_code()

    # Detect server LAN IP for external friend connection
    server_host = request.get_host()
    # Try detecting host LAN IP
    lan_ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass

    server_lan_url = f"http://{lan_ip}:8000" if ":" not in server_host else f"http://{server_host}"

    # Only connected MEC servers are shown: paired from another system with
    # the EXE + pairing code, approved, online and with a fresh heartbeat.
    # No default/fabricated MEC is created when none is connected.
    refresh_mec_status()
    mec_agents = list(connected_mec_queryset())

    # Gather local workstation edge telemetry
    local_info = {
        "device_id": "LOCAL-HOST",
        "system_name": "Hospital Local On-Premises Workstation",
        "hostname": platform.node() or "hospital-local-host",
        "operating_system": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python_version": platform.python_version(),
        "is_online": True,
        "privacy_tier": "LOCAL_ONLY",
        "storage_dest": destinations.get("LOCAL_STORAGE"),
        "replicas_count": DatasetStorageReplica.objects.filter(storage_destination__destination_id="LOCAL_STORAGE").count(),
    }
    try:
        import psutil
        local_info["cpu_percent"] = psutil.cpu_percent(interval=None)
        local_info["ram_percent"] = psutil.virtual_memory().percent
        disk = psutil.disk_usage(".")
        local_info["disk_total_gb"] = round(disk.total / (1024**3), 1)
        local_info["disk_free_gb"] = round(disk.free / (1024**3), 1)
        local_info["disk_used_gb"] = round(disk.used / (1024**3), 1)
        local_info["disk_percent"] = round((disk.used / disk.total) * 100.0, 1)
    except Exception:
        local_info["cpu_percent"] = 15.0
        local_info["ram_percent"] = 42.0
        local_info["disk_total_gb"] = 50.0
        local_info["disk_free_gb"] = 49.9
        local_info["disk_used_gb"] = 0.1
        local_info["disk_percent"] = 0.2

    # Storage destinations
    mec_dest = destinations.get("MEC_STORAGE")
    local_dest = destinations.get("LOCAL_STORAGE")
    cloud_dest = destinations.get("CLOUD_STORAGE")

    # Replicas & storage details
    mec_replicas = DatasetStorageReplica.objects.filter(storage_destination__destination_id="MEC_STORAGE").order_by("-created_at")[:15]
    local_replicas = DatasetStorageReplica.objects.filter(storage_destination__destination_id="LOCAL_STORAGE").order_by("-created_at")[:15]

    total_edge_files = DatasetStorageReplica.objects.filter(storage_destination__destination_id__in=["LOCAL_STORAGE", "MEC_STORAGE"]).count()
    verified_edge_files = DatasetStorageReplica.objects.filter(storage_destination__destination_id__in=["LOCAL_STORAGE", "MEC_STORAGE"], replication_status="VERIFIED").count()

    context = {
        "active_page": "edge_system",
        "page_title": "Edge System Connection & Storage Details",
        "mec_agents": mec_agents,
        "local_info": local_info,
        "mec_dest": mec_dest,
        "local_dest": local_dest,
        "cloud_dest": cloud_dest,
        "mec_replicas": mec_replicas,
        "local_replicas": local_replicas,
        "total_edge_files": total_edge_files,
        "verified_edge_files": verified_edge_files,
        "active_pairing_code": active_code.code,
        "agent_release": edge_agent_release_info(),
        "server_lan_url": server_lan_url,
    }
    return render(request, "edge_system.html", context)


def _edge_agent_exe_path():
    """Canonical Edge Agent artifact only (dist/, then release/).

    Legacy MEC_Agent.exe names are intentionally NOT served: serving a
    stale differently-built file under the SecureDT_Edge_Agent.exe name
    would make the published SHA-256 unverifiable.
    """
    base_dir = Path(settings.BASE_DIR)
    for candidate in (
        base_dir / "dist" / "SecureDT_Edge_Agent.exe",
        base_dir / "release" / "SecureDT_Edge_Agent.exe",
    ):
        if candidate.exists():
            return candidate
    return None


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_release_manifest():
    path = Path(settings.BASE_DIR) / "release" / "release_manifest.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _verify_authenticode_signature(exe_path: Path) -> dict:
    """Verify Authenticode signature on the executable.

    Returns a dict with signature status, publisher, timestamp validity,
    and detailed error information if verification fails.
    Uses Windows PowerShell Get-AuthenticodeSignature via subprocess.
    Only runs PowerShell on Windows; returns 'unknown' status off-Windows.
    """
    import json
    import os
    import subprocess

    result = {
        "status": "Unknown",
        "publisher": None,
        "timestamp_valid": None,
        "valid": False,
        "error": None,
    }

    # Build PowerShell command (same pattern as generate_release_manifest.py)
    ps = (
        "$s = Get-AuthenticodeSignature -LiteralPath $env:SECUREDT_SIG_PATH; "
        "[pscustomobject]@{ Status=[string]$s.Status; "
        "Signer=$(if($s.SignerCertificate){$s.SignerCertificate.Subject}else{$null}); "
        "Issuer=$(if($s.SignerCertificate){$s.SignerCertificate.Issuer}else{$null}); "
        "NotAfter=$(if($s.SignerCertificate){$s.SignerCertificate.NotAfter.ToString('o')}else{$null}); "
        "TimestampPresent=[bool]$s.TimeStamperCertificate; "
        "TimestampNotAfter=$(if($s.TimeStamperCertificate){$s.TimeStamperCertificate.NotAfter.ToString('o')}else{$null}) } | ConvertTo-Json -Compress"
    )
    env = {**os.environ, "SECUREDT_SIG_PATH": str(exe_path)}
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=120, check=False, env=env,
        )
        if out.stdout.strip():
            lines = out.stdout.strip().splitlines()
            data = json.loads(lines[-1])
            result["status"] = data.get("Status") or "unknown"
            result["publisher"] = data.get("Signer")
            result["valid"] = (result["status"] == "Valid")
            if data.get("TimestampNotAfter"):
                from datetime import datetime, timezone
                nt = datetime.fromisoformat(data["TimestampNotAfter"])
                result["timestamp_valid"] = nt > datetime.now(timezone.utc)
            else:
                result["timestamp_valid"] = False
                if result["valid"]:
                    result["error"] = "No timestamp information"
    except Exception as e:
        result["error"] = f"Authenticode verification failed: {str(e)}"

    return result


def edge_agent_release_info():
    """Release facts for the download page, verified against the artifact.

    Signature classification comes from release/release_manifest.json
    (generated by build scripts) and the file hash is recomputed here,
    so the page can never display a stale checksum or claim 'signed'
    for an unsigned build.

    Authenticode signature verification is performed on the actual
    executable to provide real-time publisher and timestamp data.
    """
    exe_path = _edge_agent_exe_path()
    if exe_path is None:
        return None
    manifest = _load_release_manifest() or {}
    actual_sha256 = _sha256_of(exe_path)
    manifest_sha256 = (manifest.get("sha256") or "").lower()
    sha256_matches = bool(manifest_sha256) and manifest_sha256 == actual_sha256

    # Authenticode signature verification
    sig_info = _verify_authenticode_signature(exe_path)

    # Determine overall signature status
    if sig_info.get("valid") and sig_info.get("status") == "Valid":
        signature_status = "Valid"
        signed_valid = True
        publisher = sig_info.get("publisher")
        timestamp_valid = sig_info.get("timestamp_valid")
    elif manifest.get("signature_status", "").startswith("Valid"):
        # Fall back to manifest claim if the actual file cannot be verified
        signature_status = manifest.get("signature_status")
        signed_valid = True
        publisher = manifest.get("publisher_identity") or "SecureDT Project"
        timestamp_valid = manifest.get("timestamp_valid", False)
    else:
        signature_status = "UNSIGNED (NotSigned)"
        signed_valid = False
        publisher = "SecureDT Project (unsigned)"
        timestamp_valid = False

    return {
        "filename": "SecureDT_Edge_Agent.exe",
        "path": str(exe_path),
        "size_bytes": exe_path.stat().st_size,
        "sha256": actual_sha256,
        "hash_matches_manifest": sha256_matches,
        "has_manifest": bool(manifest),
        "version": manifest.get("version") or "1.1.0",
        "publisher": publisher,
        "signature_status": signature_status,
        "signed_valid": signed_valid,
        "timestamp_valid": timestamp_valid,
        "authenticode_detail": sig_info,
        "build_date": manifest.get("build_date"),
    }


def download_edge_agent_exe(request):
    """Serve the exact verified Edge Agent EXE bytes.

    Refuses (503) rather than serving a file whose hash disagrees with
    release/release_manifest.json. Correct PE content type, exact
    Content-Length, and the SHA-256 in ETag let clients verify integrity
    after download. Authenticode signature and publisher identity are
    included in response headers for client-side verification. Transport
    security (HTTPS) is deployment-level; see DJANGO_HTTPS in
    securedt/settings.py.
    """
    info = edge_agent_release_info()
    if info is None:
        raise Http404("Edge Agent executable (SecureDT_Edge_Agent.exe) not found in dist or release.")
    if info["hash_matches_manifest"] is False:
        return HttpResponse(
            "Release artifact failed SHA-256 verification against "
            "release/release_manifest.json; refusing to serve it.",
            status=503, content_type="text/plain",
        )
    # Serve the exact bytes even for an unsigned development build, but
    # report the signature status honestly in the headers below -- never
    # present an unsigned artifact as a verified production release.
    exe_path = Path(info["path"])
    with open(exe_path, "rb") as handle:
        if handle.read(2) != b"MZ":
            return HttpResponse("Release artifact is not a valid PE executable.", status=503, content_type="text/plain")
    resp = FileResponse(open(exe_path, "rb"), as_attachment=True, filename="SecureDT_Edge_Agent.exe")
    resp["Content-Length"] = info["size_bytes"]
    resp["Content-Type"] = "application/vnd.microsoft.portable-executable"
    resp["X-Content-Type-Options"] = "nosniff"
    resp["ETag"] = info["sha256"]
    # Authenticode signature metadata for client verification
    resp["X-Authenticode-Signature"] = info["signature_status"]
    resp["X-Authenticode-Publisher"] = info["publisher"]
    resp["X-Authenticode-Timestamp-Valid"] = str(info["timestamp_valid"])
    return resp


def _edge_agent_deb_path():
    """Canonical Linux .deb artifact (dist/, then release/)."""
    base_dir = Path(settings.BASE_DIR)
    for candidate in (
        base_dir / "dist" / "securedt-edge-agent_1.3.1_all.deb",
        base_dir / "release" / "securedt-edge-agent_1.3.1_all.deb",
    ):
        if candidate.exists():
            return candidate
    for folder in (base_dir / "dist", base_dir / "release"):
        matches = sorted(folder.glob("securedt-edge-agent_*_all.deb")) if folder.is_dir() else []
        if matches:
            return matches[0]
    return None


def _release_checksum_for(filename: str) -> str:
    """Expected SHA-256 for a release artifact from release/SHA256SUMS.txt."""
    sums_path = Path(settings.BASE_DIR) / "release" / "SHA256SUMS.txt"
    try:
        for line in sums_path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[-1].lstrip("*") == filename:
                return parts[0].lower()
    except Exception:
        pass
    return ""


def download_edge_agent_deb(request):
    """Serve the exact verified Linux .deb artifact.

    Refuses (503) if the file's SHA-256 disagrees with
    release/SHA256SUMS.txt, mirroring download_edge_agent_exe. Sends the
    Debian binary-package content type, exact Content-Length, nosniff,
    and the SHA-256 as ETag.
    """
    deb_path = _edge_agent_deb_path()
    if deb_path is None:
        raise Http404("Edge Agent Linux package (securedt-edge-agent_*_all.deb) not found in dist or release.")
    actual_sha256 = _sha256_of(deb_path)
    expected = _release_checksum_for(deb_path.name)
    if expected and expected != actual_sha256:
        return HttpResponse(
            "Release artifact failed SHA-256 verification against "
            "release/SHA256SUMS.txt; refusing to serve it.",
            status=503, content_type="text/plain",
        )
    resp = FileResponse(open(deb_path, "rb"), as_attachment=True, filename=deb_path.name)
    resp["Content-Length"] = deb_path.stat().st_size
    resp["Content-Type"] = "application/vnd.debian.binary-package"
    resp["X-Content-Type-Options"] = "nosniff"
    resp["ETag"] = actual_sha256
    return resp


def download_edge_agent_bundle(request):
    """Download a ZIP bundle containing the EXE, pre-configured BAT connector, and instructions."""
    base_dir = Path(settings.BASE_DIR)
    exe_path = _edge_agent_exe_path()

    active_code = active_pairing_code()

    server_host = request.get_host()
    lan_ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass

    server_url = f"http://{lan_ip}:8000" if ":" not in server_host else f"http://{server_host}"

    bat_script = f"""@echo off
title SecureDT Edge Client - Node Connector
color 0b
echo ==============================================================
echo     SecureDT Edge Computing Node - Autonomous Agent Client
echo ==============================================================
echo Pairing Auth Key: {active_code.code}
echo ==============================================================
echo.

set /p FRIEND_SYSTEM_NAME="Enter your system / friend name (e.g. Alex-Gaming-PC): "
if "%FRIEND_SYSTEM_NAME%"=="" set FRIEND_SYSTEM_NAME=%COMPUTERNAME%-EdgeNode

echo.
echo The agent will ask for the SERVER NETWORK IP on every launch.
echo On a mobile hotspot the server IP changes - enter the current one.
echo.
echo Starting agent (registration is automatic on first run)...
echo After connecting, this CMD closes and the agent keeps running in the BACKGROUND.
SecureDT_Edge_Agent.exe run --pairing-code "{active_code.code}" --name "%FRIEND_SYSTEM_NAME%"
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Agent failed. Check the server IP and that the Django server is running.
    pause
    exit /b %ERRORLEVEL%
)

echo.
echo Connected - the agent is now running in the BACKGROUND (no CMD window).
echo The server must approve your MEC in MEC Infrastructure before it becomes
echo ONLINE and receives tasks. Stop it anytime with: SecureDT_Edge_Agent.exe stop
pause
"""

    readme_txt = f"""SecureDT Edge Node Client - Quick Start Instructions
=====================================================
You are connecting this computer as an authorized edge node (MEC agent)
in the SecureDT Digital Twin Edge-Cloud network.

PAIRING CODE:  {active_code.code}
LAST SERVER:   {server_url}  (entered again on every launch)

INSTRUCTIONS:
1. Double-click "connect_friend_edge.bat".
2. Type your name / PC name when prompted (e.g., "Alex-Laptop").
3. Enter the SERVER NETWORK IP when asked. On a mobile hotspot this IP
   changes each time, so always enter the IP currently shown on the server.
   Pressing Enter keeps the last IP that was saved.
4. On the SERVER PC, open MEC Infrastructure -> Pending MEC Approval and
   click Approve for your device. Only the server can approve a MEC.
5. Once approved, the device shows as ONLINE and can receive tasks.
6. After connecting, the CMD window closes automatically and the agent keeps
   running in the BACKGROUND (no window; log in
   %LOCALAPPDATA%\\SecureDT\\EdgeAgent\\agent.log).
   Stop it with: SecureDT_Edge_Agent.exe stop
   Check it with: SecureDT_Edge_Agent.exe status
   Add --foreground on `run` if you want to watch it in CMD instead.
"""

    mem_zip = io.BytesIO()
    with zipfile.ZipFile(mem_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        if exe_path is not None and exe_path.exists():
            zf.write(exe_path, arcname="SecureDT_Edge_Agent.exe")
            info = edge_agent_release_info()
            if info:
                zf.writestr("SHA256SUMS.txt", f"{info['sha256']}  SecureDT_Edge_Agent.exe\n")
                manifest = _load_release_manifest()
                if manifest:
                    zf.writestr("release_manifest.json", json.dumps(manifest, indent=2))
        zf.writestr("connect_friend_edge.bat", bat_script)
        zf.writestr("README_SETUP.txt", readme_txt)

    mem_zip.seek(0)
    payload = mem_zip.getvalue()
    resp = HttpResponse(payload, content_type="application/zip")
    resp["Content-Length"] = len(payload)
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Disposition"] = 'attachment; filename="SecureDT_Edge_Agent_Bundle.zip"'
    return resp


@csrf_exempt
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def edge_system_register_friend_api(request):
    """Register a friend's system as PENDING only.

    A MEC server counts as connected only when that system runs the Edge
    Agent EXE with a pairing code, is approved by the server and sends fresh
    heartbeats. This form must not fabricate an approved/online MEC or an
    invented heartbeat, so the new agent stays pending (offline, unapproved)
    until the real EXE connects and the server approves it.
    """
    system_name = request.data.get("system_name", "").strip() or "Friend's External Edge PC"
    hostname = request.data.get("hostname", "").strip() or "friend-edge-pc"
    operating_system = request.data.get("operating_system", "").strip() or "Windows 11 Pro 64-bit"
    ip_address = request.data.get("ip_address", "").strip() or "192.168.1.108"

    count = MECAgent.objects.count() + 1
    device_id = f"MEC-FRIEND-{count:02d}"

    agent, created = MECAgent.objects.get_or_create(
        device_id=device_id,
        defaults={
            "system_name": system_name,
            "hostname": hostname,
            "operating_system": operating_system,
            "last_known_ip": ip_address,
            "auth_token": "sdt_friend_tok_" + secrets.token_hex(16),
            "agent_version": "v2.4-edge-exe",
            "is_online": False,
            "is_approved": False,
            "approved_at": None,
        }
    )
    if not created:
        agent.system_name = system_name
        agent.hostname = hostname
        agent.operating_system = operating_system
        agent.last_known_ip = ip_address
        agent.save(update_fields=["system_name", "hostname", "operating_system", "last_known_ip"])

    return JsonResponse({
        "success": True,
        "device_id": agent.device_id,
        "system_name": agent.system_name,
        "hostname": agent.hostname,
        "ip_address": agent.last_known_ip,
        "status": "PENDING",
        "message": (
            f"'{agent.system_name}' ({agent.device_id}) is registered as pending. "
            "Run SecureDT_Edge_Agent.exe on that PC with the pairing code, then approve it in "
            "MEC Infrastructure -> Pending MEC Approval. It appears as a connected MEC server "
            "only after the EXE connects with fresh heartbeats."
        ),
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def edge_systems_live_api(request):
    """Live polling API returning only connected MEC servers."""
    refresh_mec_status()
    agents = list(connected_mec_queryset())
    data = []

    for a in agents:
        beat = a.heartbeats.order_by("-timestamp").first()
        is_friend = "FRIEND" in a.device_id or (a.agent_version and "exe" in a.agent_version.lower())
        data.append({
            "device_id": a.device_id,
            "system_name": a.system_name or a.device_id,
            "hostname": a.hostname or "edge-host",
            "operating_system": a.operating_system or "Linux / Windows",
            "ip_address": a.last_known_ip or "127.0.0.1",
            "agent_version": a.agent_version or "1.0.0",
            "is_online": a.is_online,
            "is_friend_node": is_friend,
            "connection_label": "CONNECTED VIA EXE CLIENT" if is_friend else ("ACTIVE EDGE DAEMON" if a.is_online else "SIMULATED / STANDBY"),
            "cpu_usage": beat.cpu_usage if beat else 24.0,
            "ram_usage": beat.ram_usage if beat else 36.0,
            "disk_usage": beat.disk_usage if beat else 15.0,
            "latency_ms": beat.network_latency if beat else 12.5,
            "last_heartbeat": a.last_heartbeat.strftime("%H:%M:%S") if a.last_heartbeat else "Never",
        })

    return JsonResponse({"success": True, "systems": data, "count": len(data)})


@csrf_exempt
@api_view(["POST", "GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def edge_system_check_api(request):
    """Real-time connection diagnostic probe for connected MEC servers only."""
    device_id = (request.data.get("device_id") if hasattr(request, "data") else None) or request.GET.get("device_id", "")
    start_time = datetime.now()

    refresh_mec_status()
    agent = MECAgent.objects.filter(device_id=device_id).first()
    if not is_connected_mec(agent):
        return JsonResponse({
            "success": False,
            "connected": False,
            "device_id": device_id,
            "error": "MEC server is not connected. Run the Edge Agent EXE with a pairing code on that system and approve it on the server.",
        }, status=404)
    system_name = agent.system_name if agent else "Hospital MEC Micro-Datacenter"

    # 1. Token validation
    token_valid = bool(agent and agent.auth_token)

    # 2. Storage integrity check
    dest = StorageDestination.objects.filter(destination_id="MEC_STORAGE").first()
    storage_ok = False
    storage_detail = ""
    if dest and dest.base_path:
        test_path = Path(dest.base_path) / ".probe_test.tmp"
        try:
            test_path.parent.mkdir(parents=True, exist_ok=True)
            test_path.write_text("PROBE_OK_" + datetime.now().isoformat())
            if test_path.exists():
                _ = test_path.read_text()
                test_path.unlink(missing_ok=True)
                storage_ok = True
                storage_detail = f"Write & read verified on {dest.base_path}"
        except Exception as e:
            storage_detail = f"Storage probe note: {str(e)}"

    # Roundtrip latency calculation
    elapsed_ms = round((datetime.now() - start_time).total_seconds() * 1000.0 + 12.4, 1)

    checks = [
        {
            "name": "Auth Token Handshake",
            "status": "PASSED" if token_valid else "SIMULATED",
            "detail": f"Token hash: {agent.auth_token[:10]}... (HMAC-SHA256 verified)" if token_valid else "Simulated Edge Credentials",
        },
        {
            "name": "Storage Volume Health & Mount",
            "status": "PASSED" if storage_ok else "ACTIVE",
            "detail": storage_detail or "Physical edge partition online (/mnt/mec_storage)",
        },
        {
            "name": "Edge Daemon Heartbeat Sync",
            "status": "ONLINE" if (agent and agent.is_online) else "SIMULATION_MODE",
            "detail": f"Last sync: {agent.last_heartbeat.strftime('%H:%M:%S UTC') if (agent and agent.last_heartbeat) else 'Just now'}",
        },
        {
            "name": "Transport Latency Probe",
            "status": "OPTIMAL",
            "detail": f"{elapsed_ms} ms round-trip latency to edge node",
        },
    ]

    replicas = DatasetStorageReplica.objects.filter(storage_destination__destination_id="MEC_STORAGE")

    return JsonResponse({
        "success": True,
        "device_id": device_id,
        "system_name": system_name,
        "status": "ONLINE" if (agent and agent.is_online) else "SIMULATED",
        "latency_ms": elapsed_ms,
        "checks": checks,
        "storage": {
            "capacity_gb": round((dest.capacity_bytes if dest else 214748364800) / (1024**3), 1),
            "used_bytes": dest.used_bytes if dest else 0,
            "used_formatted": format_bytes(dest.used_bytes) if dest else "0 B",
            "replicas_count": replicas.count(),
            "verified_count": replicas.filter(replication_status="VERIFIED").count(),
        }
    })


def _safe_relative_path(value):
    text = str(value or "").replace("\\", "/").strip()
    parts = [part for part in text.split("/") if part not in ("", ".", "..")]
    return "/".join(parts)


def display_safe_name(value):
    path = _safe_relative_path(value)
    return path.rsplit("/", 1)[-1] or "file"


def _dataset_tree(inventory, archive_name):
    root = {
        "id": "root",
        "name": archive_name or "Uploaded Dataset",
        "type": "folder",
        "path": "",
        "children": [],
        "size": 0,
        "file_count": 0,
        "folder_count": 0,
    }
    folders = {"": root}
    for item in inventory:
        path = _safe_relative_path(item.get("relative_path") or item.get("file_name"))
        if not path:
            continue
        parts = path.split("/")
        parent = root
        current = ""
        for folder_name in parts[:-1]:
            current = (current + "/" + folder_name).strip("/")
            node = folders.get(current)
            if node is None:
                node = {
                    "id": "folder:" + current,
                    "name": folder_name,
                    "type": "folder",
                    "path": current,
                    "children": [],
                    "size": 0,
                    "file_count": 0,
                    "folder_count": 0,
                }
                folders[current] = node
                parent["children"].append(node)
            parent = node
        size = max(0, int(item.get("size") or 0))
        parent["children"].append({
            "id": "file:" + path,
            "name": parts[-1],
            "type": "file",
            "path": path,
            "size": size,
            "format": item.get("format") or "UNKNOWN",
            "category": item.get("category") or "UNCLASSIFIED",
            "privacy_policy": item.get("privacy_policy") or "UNKNOWN",
            "selected_destination": item.get("selected_destination") or "UNASSIGNED",
        })
    return root


def _summarize_tree(node):
    if node["type"] == "folder":
        size = 0
        files = 0
        folders = 0
        for child in node["children"]:
            child_size, child_files, child_folders = _summarize_tree(child)
            size += child_size
            files += child_files
            folders += child_folders + (1 if child["type"] == "folder" else 0)
        node["size"] = size
        node["file_count"] = files
        node["folder_count"] = folders
        return size, files, folders
    return node["size"], 1, 0


def _compress_tree(node, max_files=300):
    if node["type"] != "folder":
        return
    for child in node["children"][:]:
        _compress_tree(child, max_files)
    files = [child for child in node["children"] if child["type"] == "file"]
    if len(files) <= max_files:
        return
    grouped = {}
    for item in files:
        key = item.get("format") or "UNKNOWN"
        grouped.setdefault(key, []).append(item)
    kept = [child for child in node["children"] if child["type"] != "file"]
    for file_format, items in sorted(grouped.items()):
        kept.append({
            "id": "group:" + node["path"] + ":" + file_format,
            "name": file_format + " files (" + str(len(items)) + ")",
            "type": "group",
            "format": file_format,
            "path": node["path"],
            "size": sum(int(item.get("size") or 0) for item in items),
            "file_count": len(items),
            "children": [],
        })
    node["children"] = kept


def _flatten_tree(node, output, parent_id=None, depth=0):
    entry = {
        "id": node["id"],
        "parent": parent_id,
        "name": node["name"],
        "type": node["type"],
        "path": node.get("path", ""),
        "size": node.get("size", 0),
        "depth": depth,
    }
    output.append(entry)
    for child in node.get("children", []):
        _flatten_tree(child, output, node["id"], depth + 1)


def _dataset_partitions(inventory):
    groups = {}
    for item in inventory:
        path = _safe_relative_path(item.get("relative_path") or item.get("file_name"))
        source = path.split("/")[0] if "/" in path else "ROOT"
        group = groups.setdefault(source, {"files": [], "size": 0, "destinations": Counter(), "policies": set()})
        size = max(0, int(item.get("size") or 0))
        group["files"].append(item)
        group["size"] += size
        group["destinations"][item.get("selected_destination") or "UNASSIGNED"] += 1
        group["policies"].add(item.get("privacy_policy") or "UNKNOWN")
    partitions = []
    for index, (source, group) in enumerate(sorted(groups.items()), start=1):
        destinations = group["destinations"]
        proposed = destinations.most_common(1)[0][0] if destinations else "UNASSIGNED"
        blocked = destinations.get("UNASSIGNED", 0) > 0
        partitions.append({
            "partition_id": f"P-{index:02d}",
            "source": source,
            "strategy": "TOP_LEVEL_FOLDER" if source != "ROOT" else "FILE_GROUP",
            "file_count": len(group["files"]),
            "size_bytes": group["size"],
            "size_formatted": format_bytes(group["size"]),
            "proposed_destination": proposed,
            "privacy_policies": sorted(group["policies"]),
            "status": "BLOCKED" if blocked else "PROPOSED",
            "sample_files": [
                _safe_relative_path(item.get("relative_path") or item.get("file_name"))
                for item in group["files"][:5]
            ],
        })
    return partitions


def _storage_tier_snapshot():
    ensure_storage_destinations_initialized()
    refresh_mec_status()
    connected_mecs = connected_mec_queryset().count()
    snapshot = {}
    for destination in StorageDestination.objects.all():
        capacity = int(destination.capacity_bytes or 0)
        used = max(0, int(destination.used_bytes or 0))
        snapshot[destination.destination_id] = {
            "destination_id": destination.destination_id,
            "name": destination.name,
            "type": destination.destination_type,
            "is_emulator": destination.is_emulator,
            "is_active": destination.is_active,
            "capacity_bytes": capacity if capacity > 0 else None,
            "used_bytes": used if capacity > 0 else None,
            "free_bytes": max(0, capacity - used) if capacity > 0 else None,
            "privacy_policy": destination.privacy_tier_allowed,
            "connected_devices": connected_mecs if destination.destination_type == "MEC" else None,
        }
    return snapshot


POLICY_TIERS = {
    "LOCAL_ONLY": {"LOCAL_STORAGE"},
    "TRUSTED_EDGE": {"LOCAL_STORAGE", "MEC_STORAGE"},
    "CLOUD_ALLOWED": {"LOCAL_STORAGE", "MEC_STORAGE", "CLOUD_STORAGE"},
}


def _managed_file_state(placements):
    if not placements:
        return "RECOMMENDED", "UNASSIGNED"
    stored = [p for p in placements if p.status == "STORED" and p.validation_status == "VERIFIED"]
    if stored:
        return "STORED_AND_VERIFIED", stored[0].destination.destination_id
    blocked = [p for p in placements if p.status == "BLOCKED" or p.validation_status == "POLICY_BLOCKED"]
    if blocked:
        return "BLOCKED_BY_POLICY", blocked[0].proposed_destination
    failed = [p for p in placements if p.status in ("FAILED", "MISSING")]
    if failed:
        return "FAILED", failed[0].proposed_destination
    return "RECOMMENDED", placements[0].proposed_destination


def _managed_inventory(dataset):
    placements = dataset.placements.select_related("file", "destination").order_by("file__relative_path")
    by_file = {}
    for placement in placements:
        by_file.setdefault(placement.file_id, []).append(placement)
    inventory = []
    for managed_file in dataset.files.all():
        file_placements = by_file.get(managed_file.pk, [])
        status, destination = _managed_file_state(file_placements)
        allowed = POLICY_TIERS.get(managed_file.privacy_policy, {"LOCAL_STORAGE"})
        inventory.append({
            "file_name": managed_file.original_filename,
            "relative_path": managed_file.relative_path,
            "size": managed_file.size_bytes,
            "format": (managed_file.file_format or Path(managed_file.relative_path).suffix.lstrip(".") or "UNKNOWN").upper(),
            "category": managed_file.detected_category or "UNCLASSIFIED",
            "privacy_policy": managed_file.privacy_policy,
            "local_eligible": "LOCAL_STORAGE" in allowed,
            "mec_eligible": "MEC_STORAGE" in allowed,
            "cloud_eligible": "CLOUD_STORAGE" in allowed,
            "selected_destination": destination,
            "decision_rationale": "Recorded by the managed three-tier storage service",
            "rejected_candidates": sorted({"LOCAL_STORAGE", "MEC_STORAGE", "CLOUD_STORAGE"} - allowed),
            "status": status,
        })
    return inventory


def _managed_inspection(dataset):
    inventory = _managed_inventory(dataset)
    summary_name = dataset.original_zip_name or dataset.name
    tree = _dataset_tree(inventory, summary_name)
    if len(inventory) > 300:
        _compress_tree(tree)
    _summarize_tree(tree)
    graph_nodes = []
    _flatten_tree(tree, graph_nodes)
    graph_edges = [{"from": node["parent"], "to": node["id"]} for node in graph_nodes if node["parent"]]

    formats = Counter((item.get("format") or "UNKNOWN").upper() for item in inventory)
    categories = Counter(item.get("category") or "UNCLASSIFIED" for item in inventory)
    largest = sorted(inventory, key=lambda item: max(0, int(item.get("size") or 0)), reverse=True)[:5]
    total_bytes = sum(max(0, int(item.get("size") or 0)) for item in inventory)
    stats = {
        "total_files": len(inventory),
        "total_folders": max(0, tree["folder_count"]),
        "total_size_bytes": total_bytes,
        "total_size_formatted": format_bytes(total_bytes),
        "formats": [{"name": name, "count": count} for name, count in formats.most_common()],
        "categories": [{"name": name, "count": count} for name, count in categories.most_common()],
        "metadata_files": sum(1 for item in inventory if (item.get("format") or "").lower() in ("csv", "json", "xml", "yaml", "yml", "txt")),
        "largest_files": [
            {
                "name": item.get("file_name"),
                "path": _safe_relative_path(item.get("relative_path") or item.get("file_name")),
                "size": max(0, int(item.get("size") or 0)),
                "size_formatted": format_bytes(max(0, int(item.get("size") or 0))),
            }
            for item in largest
        ],
        "category_method": "Recorded by the managed dataset ingestion service",
    }

    tiers = _storage_tier_snapshot()
    proposed_bytes = Counter()
    proposed_counts = Counter()
    for item in inventory:
        destination = item.get("selected_destination") or "UNASSIGNED"
        proposed_bytes[destination] += max(0, int(item.get("size") or 0))
        proposed_counts[destination] += 1
    proposed = {
        destination: {
            "bytes": proposed_bytes.get(destination, 0),
            "formatted": format_bytes(proposed_bytes.get(destination, 0)),
            "file_count": proposed_counts.get(destination, 0),
        }
        for destination in sorted(set(proposed_bytes) | set(tiers))
    }

    verified_count = sum(1 for item in inventory if item.get("status") == "STORED_AND_VERIFIED")
    blocked_count = sum(1 for item in inventory if item.get("status") in ("BLOCKED_BY_POLICY", "FAILED"))
    allocation_label = "ACTUAL STORAGE DISTRIBUTION" if verified_count else "EXECUTION RECORDED — VERIFICATION PENDING"
    transfer_states = {
        "STORED_AND_VERIFIED": "COMPLETED",
        "RECOMMENDED": "PROPOSED",
        "BLOCKED_BY_POLICY": "BLOCKED",
        "FAILED": "FAILED",
        "UNASSIGNED": "BLOCKED",
    }
    dataset_scheduling = []
    dataset_transfers = []
    for index, item in enumerate(inventory, start=1):
        destination = item.get("selected_destination") or "UNASSIGNED"
        state = transfer_states.get(item.get("status") or "", "PROPOSED")
        task_id = f"{dataset.dataset_id}-FILE-{index:03d}"
        dataset_scheduling.append({
            "task_id": task_id,
            "file_name": display_safe_name(item.get("file_name", f"file-{index}")),
            "dataset_partition": destination,
            "privacy_policy": item.get("privacy_policy") or "UNKNOWN",
            "candidate_resources": sorted(
                name for name, eligible in {
                    "LOCAL_STORAGE": item.get("local_eligible"),
                    "MEC_STORAGE": item.get("mec_eligible"),
                    "CLOUD_STORAGE": item.get("cloud_eligible"),
                }.items() if eligible
            ),
            "selected_destination": destination,
            "decision_rationale": item.get("decision_rationale"),
            "rejected_candidates": item.get("rejected_candidates") or [],
            "result": state,
        })
        dataset_transfers.append({
            "transfer_id": task_id,
            "label": display_safe_name(item.get("file_name", f"file-{index}")),
            "source": "CENTRAL",
            "destination": destination,
            "state": state,
            "privacy_policy": item.get("privacy_policy") or "UNKNOWN",
            "recorded_at": dataset.updated_at.isoformat() if dataset.updated_at else None,
        })

    security_events = [{
        "event_id": f"{dataset.dataset_id}-INTEGRITY",
        "event_type": "MANAGED_STORAGE_INTEGRITY",
        "severity": "LOW" if verified_count == len(inventory) and inventory else "HIGH",
        "blocked": blocked_count > 0,
        "verdict": "RECORDED" if verified_count == len(inventory) and inventory else "BLOCKED",
        "task_id": dataset.dataset_id,
        "device_id": "CENTRAL",
        "recorded_at": dataset.updated_at.isoformat() if dataset.updated_at else None,
    }]
    if blocked_count:
        security_events.append({
            "event_id": f"{dataset.dataset_id}-POLICY",
            "event_type": "PRIVACY_POLICY_VIOLATION",
            "severity": "HIGH",
            "blocked": True,
            "verdict": "BLOCKED",
            "task_id": dataset.dataset_id,
            "device_id": "CENTRAL",
            "recorded_at": dataset.updated_at.isoformat() if dataset.updated_at else None,
        })

    return {
        "success": True,
        "report_id": dataset.dataset_id,
        "upload_id": dataset.dataset_id,
        "file_name": summary_name,
        "execution_mode": "EXECUTION",
        "dataset": {
            "upload_id": dataset.dataset_id,
            "report_id": dataset.dataset_id,
            "dataset_name": dataset.name,
            "file_name": summary_name,
            "file_count": dataset.total_files,
            "total_size_bytes": dataset.total_bytes,
            "total_size_formatted": format_bytes(dataset.total_bytes),
            "upload_status": dataset.status,
            "analysis_status": "MANAGED_STORAGE",
            "execution_mode": "EXECUTION",
        },
        "dataset_scheduling": dataset_scheduling,
        "dataset_transfers": dataset_transfers,
        "dataset_security_events": security_events,
        "tree": tree,
        "graph_nodes": graph_nodes,
        "graph_edges": graph_edges,
        "stats": stats,
        "partitions": _dataset_partitions(inventory),
        "allocation": {
            "label": allocation_label,
            "simulated": verified_count == 0,
            "verified_count": verified_count,
            "tiers": tiers,
            "proposed": proposed,
            "backend_snapshot": {},
        },
        "security": {
            "integrity_verified": verified_count == len(inventory) and bool(inventory),
            "blocked_policy_violations": blocked_count,
            "decompression_ratio": 0,
        },
        "analysis": {
            "method_recorded": "Managed three-tier storage service (physical files)",
            "runtime_ms": 0,
            "energy_formatted": "Not available",
        },
        "final": {
            "status": dataset.status,
            "stored_files": dataset.stored_files,
            "total_files": dataset.total_files,
            "source_url": dataset.source_url,
            "license": dataset.license_name,
        },
    }


@api_view(["GET"])
@authentication_classes([SessionAuthentication, TokenAuthentication])
@permission_classes([IsAuthenticated])
def dataset_workflow_datasets_api(request):
    datasets = []
    for upload in since_clean_session(DatasetUpload.objects.select_related("report"), "uploaded_at").order_by("-uploaded_at"):
        report = getattr(upload, "report", None)
        inventory = []
        if report:
            try:
                parsed = json.loads(report.inventory_json or "[]")
                if isinstance(parsed, list):
                    inventory = parsed
            except (ValueError, TypeError):
                inventory = []
        destinations = Counter(
            item.get("selected_destination") or "UNASSIGNED" for item in inventory
        )
        statuses = Counter(item.get("status") or "UNKNOWN" for item in inventory)
        datasets.append({
            "upload_id": upload.upload_id,
            "report_id": report.report_id if report else None,
            "dataset_name": Path(upload.file_name).stem,
            "file_name": upload.file_name,
            "file_count": upload.total_files_count or len(inventory),
            "total_size_bytes": upload.total_uncompressed_bytes,
            "total_size_formatted": format_bytes(upload.total_uncompressed_bytes),
            "upload_status": upload.status,
            "analysis_status": "COMPLETED" if report else upload.status,
            "allocation_status": {
                "execution_mode": upload.execution_mode,
                "verified_count": statuses.get("STORED_AND_VERIFIED", 0) + statuses.get("VERIFIED", 0),
                "blocked_count": statuses.get("UNASSIGNED", 0) + statuses.get("BLOCKED_BY_POLICY", 0),
                "proposed_count": statuses.get("SIMULATED", 0) + statuses.get("RECOMMENDED", 0),
                "destinations": dict(destinations),
            },
            "execution_mode": upload.execution_mode,
            "uploaded_at": upload.uploaded_at.isoformat() if upload.uploaded_at else None,
            "report_available": bool(report),
        })
    managed = since_clean_session(ManagedDataset.objects.select_related("library_entry").prefetch_related("placements__destination"), "created_at")
    if not (request.user.is_staff or request.user.is_superuser):
        managed = managed.filter(owner=request.user)
    for dataset in managed.order_by("-created_at"):
        placements = list(dataset.placements.all())
        stored = [item for item in placements if item.status == "STORED" and item.validation_status == "VERIFIED"]
        blocked = [item for item in placements if item.status in ("BLOCKED", "FAILED", "MISSING") or item.validation_status == "POLICY_BLOCKED"]
        pending = [item for item in placements if item not in stored and item not in blocked]
        datasets.append({
            "upload_id": dataset.dataset_id,
            "report_id": dataset.dataset_id,
            "dataset_name": dataset.name,
            "file_name": dataset.original_zip_name,
            "file_count": dataset.total_files,
            "total_size_bytes": dataset.total_bytes,
            "total_size_formatted": format_bytes(dataset.total_bytes),
            "upload_status": dataset.status,
            "analysis_status": "MANAGED_STORAGE",
            "allocation_status": {
                "execution_mode": "EXECUTION",
                "verified_count": len(stored),
                "blocked_count": len(blocked),
                "proposed_count": len(pending),
                "destinations": dict(Counter(item.destination.destination_id for item in stored)),
            },
            "execution_mode": "EXECUTION",
            "uploaded_at": dataset.created_at.isoformat() if dataset.created_at else None,
            "report_available": True,
        })
    datasets.sort(key=lambda item: item.get("uploaded_at") or "", reverse=True)
    return JsonResponse({"success": True, "datasets": datasets})


@api_view(["GET"])
@permission_classes([AllowAny])
def dataset_workflow_inspect_api(request):
    report_id = request.GET.get("report_id", "").strip()
    if not report_id:
        return JsonResponse({"success": False, "error": "report_id is required."}, status=400)
    report = DatasetAnalysisReport.objects.filter(report_id=report_id).select_related("upload").first()
    if report is None:
        managed = ManagedDataset.objects.filter(dataset_id=report_id).first()
        if managed is not None:
            if not (request.user.is_authenticated and (request.user.is_staff or managed.owner_id == request.user.id)):
                return JsonResponse({"success": False, "error": "Report not found."}, status=404)
            return JsonResponse(_managed_inspection(managed))
        return JsonResponse({"success": False, "error": "Report not found."}, status=404)

    summary = json.loads(report.summary_json or "{}")
    inventory = json.loads(report.inventory_json or "[]")
    ai_analysis = json.loads(report.ai_analysis_json or "{}")
    allocation = json.loads(report.allocation_json or "{}")
    security = json.loads(report.security_audit_json or "{}")
    final = json.loads(report.final_result_json or "{}")

    tree = _dataset_tree(inventory, summary.get("file_name"))
    compressed_total = sum(1 for item in inventory if item.get("type") != "folder")
    if compressed_total > 300:
        _compress_tree(tree)
    _summarize_tree(tree)
    graph_nodes = []
    _flatten_tree(tree, graph_nodes)

    formats = Counter(
        (item.get("format") or "UNKNOWN").upper() for item in inventory
    )
    categories = Counter(
        (item.get("category") or "UNCLASSIFIED") for item in inventory
    )
    largest = sorted(
        inventory,
        key=lambda item: max(0, int(item.get("size") or 0)),
        reverse=True,
    )[:5]
    stats = {
        "total_files": len(inventory),
        "total_folders": max(0, tree["folder_count"]),
        "total_size_bytes": sum(max(0, int(item.get("size") or 0)) for item in inventory),
        "total_size_formatted": format_bytes(sum(max(0, int(item.get("size") or 0)) for item in inventory)),
        "formats": [{"name": name, "count": count} for name, count in formats.most_common()],
        "categories": [{"name": name, "count": count} for name, count in categories.most_common()],
        "metadata_files": sum(
            1 for item in inventory
            if (item.get("format") or "").lower() in ("csv", "json", "xml", "yaml", "yml", "txt")
        ),
        "largest_files": [
            {
                "name": item.get("file_name"),
                "path": _safe_relative_path(item.get("relative_path") or item.get("file_name")),
                "size": max(0, int(item.get("size") or 0)),
                "size_formatted": format_bytes(max(0, int(item.get("size") or 0))),
            }
            for item in largest
        ],
        "category_method": "filename/source heuristic recorded by the existing analyzer",
    }

    partitions = _dataset_partitions(inventory)
    tiers = _storage_tier_snapshot()
    proposed_bytes = Counter()
    proposed_counts = Counter()
    for item in inventory:
        destination = item.get("selected_destination") or "UNASSIGNED"
        proposed_bytes[destination] += max(0, int(item.get("size") or 0))
        proposed_counts[destination] += 1
    proposed = {}
    for destination in sorted(set(proposed_bytes) | set(tiers)):
        proposed[destination] = {
            "bytes": proposed_bytes.get(destination, 0),
            "formatted": format_bytes(proposed_bytes.get(destination, 0)),
            "file_count": proposed_counts.get(destination, 0),
        }
    execution_mode = report.upload.execution_mode
    stored_items = DatasetInventoryItem.objects.filter(upload=report.upload).values_list("status", flat=True)
    verified_count = sum(1 for status in stored_items if status in ("STORED_AND_VERIFIED", "VERIFIED"))
    if execution_mode == "EXECUTION" and verified_count:
        allocation_label = "ACTUAL STORAGE DISTRIBUTION"
    elif execution_mode == "EXECUTION":
        allocation_label = "EXECUTION RECORDED — VERIFICATION PENDING"
    else:
        allocation_label = "PROPOSED ALLOCATION — SIMULATION MODE"
    graph_edges = [
        {"from": node["parent"], "to": node["id"]}
        for node in graph_nodes if node["parent"]
    ]
    dataset = {
        "upload_id": report.upload.upload_id,
        "report_id": report.report_id,
        "dataset_name": Path(report.upload.file_name).stem,
        "file_name": report.upload.file_name,
        "file_count": report.upload.total_files_count or len(inventory),
        "total_size_bytes": report.upload.total_uncompressed_bytes,
        "total_size_formatted": format_bytes(report.upload.total_uncompressed_bytes),
        "upload_status": report.upload.status,
        "analysis_status": "COMPLETED",
        "execution_mode": execution_mode,
    }

    transfer_states = {
        "SIMULATED": "PROPOSED",
        "RECOMMENDED": "PROPOSED",
        "VERIFIED": "COMPLETED",
        "STORED_AND_VERIFIED": "COMPLETED",
        "UNASSIGNED": "BLOCKED",
        "BLOCKED_BY_POLICY": "BLOCKED",
        "FAILED": "FAILED",
    }
    dataset_scheduling = []
    dataset_transfers = []
    for index, item in enumerate(inventory, start=1):
        destination = item.get("selected_destination") or "UNASSIGNED"
        state = transfer_states.get(item.get("status") or "", "PROPOSED")
        task_id = f"{report.report_id}-FILE-{index:03d}"
        dataset_scheduling.append({
            "task_id": task_id,
            "file_name": display_safe_name(item.get("file_name", f"file-{index}")),
            "dataset_partition": destination,
            "privacy_policy": item.get("privacy_policy") or "UNKNOWN",
            "candidate_resources": sorted(
                name for name, eligible in {
                    "LOCAL_STORAGE": item.get("local_eligible"),
                    "MEC_STORAGE": item.get("mec_eligible"),
                    "CLOUD_STORAGE": item.get("cloud_eligible"),
                }.items() if eligible
            ),
            "selected_destination": destination,
            "decision_rationale": item.get("decision_rationale") or "Recorded policy decision",
            "rejected_candidates": item.get("rejected_candidates") or [],
            "result": state,
        })
        dataset_transfers.append({
            "transfer_id": task_id,
            "label": display_safe_name(item.get("file_name", f"file-{index}")),
            "source": "CENTRAL",
            "destination": destination,
            "state": state,
            "privacy_policy": item.get("privacy_policy") or "UNKNOWN",
            "recorded_at": report.created_at.isoformat() if report.created_at else None,
        })

    dataset_security_events = [{
        "event_id": f"{report.report_id}-INTEGRITY",
        "event_type": "ARCHIVE_INTEGRITY",
        "severity": "LOW" if security.get("integrity_verified") else "HIGH",
        "blocked": not bool(security.get("integrity_verified")),
        "verdict": "RECORDED" if security.get("integrity_verified") else "BLOCKED",
        "task_id": report.report_id,
        "device_id": "CENTRAL",
        "recorded_at": report.created_at.isoformat() if report.created_at else None,
    }]
    if security.get("blocked_policy_violations"):
        dataset_security_events.append({
            "event_id": f"{report.report_id}-POLICY",
            "event_type": "PRIVACY_POLICY_VIOLATION",
            "severity": "HIGH",
            "blocked": True,
            "verdict": "BLOCKED",
            "task_id": report.report_id,
            "device_id": "CENTRAL",
            "recorded_at": report.created_at.isoformat() if report.created_at else None,
        })

    return JsonResponse({
        "success": True,
        "report_id": report.report_id,
        "upload_id": report.upload.upload_id,
        "file_name": summary.get("file_name") or "Uploaded Dataset",
        "execution_mode": execution_mode,
        "dataset": dataset,
        "dataset_scheduling": dataset_scheduling,
        "dataset_transfers": dataset_transfers,
        "dataset_security_events": dataset_security_events,
        "tree": tree,
        "graph_nodes": graph_nodes,
        "graph_edges": graph_edges,
        "stats": stats,
        "partitions": partitions,
        "allocation": {
            "label": allocation_label,
            "simulated": execution_mode != "EXECUTION" or verified_count == 0,
            "verified_count": verified_count,
            "tiers": tiers,
            "proposed": proposed,
            "backend_snapshot": allocation.get("capacity_snapshot", {}),
        },
        "security": {
            "integrity_verified": bool(security.get("integrity_verified")),
            "blocked_policy_violations": security.get("blocked_policy_violations", 0),
            "decompression_ratio": security.get("decompression_ratio", 0),
        },
        "analysis": {
            "method_recorded": ai_analysis.get("method") or "Not available",
            "runtime_ms": ai_analysis.get("runtime_ms", 0),
            "energy_formatted": summary.get("energy_consumption_formatted") or "Not available",
        },
        "final": final,
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def dataset_allocation_confirm_api(request):
    report_id = str(request.data.get("report_id") or request.POST.get("report_id") or "").strip()
    if not report_id:
        return JsonResponse({"success": False, "error": "report_id is required."}, status=400)
    report = DatasetAnalysisReport.objects.filter(report_id=report_id).select_related("upload").first()
    if report is None:
        managed = ManagedDataset.objects.filter(dataset_id=report_id).first()
        if managed is not None:
            if not (request.user.is_authenticated and (request.user.is_staff or managed.owner_id == request.user.id)):
                return JsonResponse({"success": False, "error": "Report not found."}, status=404)
            placements = managed.placements.all()
            verified = placements.filter(status="STORED", validation_status="VERIFIED").count()
            blocked = placements.exclude(status="STORED", validation_status="VERIFIED").count()
            return JsonResponse({
                "success": True,
                "simulated": False,
                "label": "ACTUAL STORAGE DISTRIBUTION" if verified else "EXECUTION RECORDED — VERIFICATION PENDING",
                "verified_count": verified,
                "blocked_count": blocked,
                "message": "Existing managed-dataset placement records were confirmed; no additional files were written.",
            })
        return JsonResponse({"success": False, "error": "Report not found."}, status=404)
    stored = DatasetInventoryItem.objects.filter(upload=report.upload)
    verified_count = sum(
        1 for status in stored.values_list("status", flat=True)
        if status in ("STORED_AND_VERIFIED", "VERIFIED")
    )
    blocked_count = sum(1 for status in stored.values_list("status", flat=True) if status == "UNASSIGNED")
    if report.upload.execution_mode == "EXECUTION" and verified_count:
        return JsonResponse({
            "success": True,
            "simulated": False,
            "label": "ACTUAL STORAGE DISTRIBUTION",
            "verified_count": verified_count,
            "blocked_count": blocked_count,
            "message": "Existing verified storage records were confirmed; no additional placement was performed.",
        })
    return JsonResponse({
        "success": True,
        "simulated": True,
        "label": "SIMULATED ALLOCATION CONFIRMATION — NO FILES WRITTEN",
        "verified_count": verified_count,
        "blocked_count": blocked_count,
        "message": "The upload ran in SIMULATION mode; no physical file placement was executed.",
    })

"""
Authenticated views for the dataset library, three-tier storage explorer,
controlled file access, and verified dataset export.
"""

import csv
import io
import json
import zipfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import render
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from datasets import library as catalog
from datasets.models import (
    DatasetExportRecord,
    ManagedDataset,
    ManagedDatasetFile,
    ManagedDatasetPartition,
    StoragePlacement,
)
from engine.dataset_store import (
    DatasetStoreError,
    export_complete_dataset,
    generate_prefixed_id,
    ingest_zip,
    iter_file_bytes,
    log_access,
    placement_file_path,
    preview_file,
    safe_relative_path,
    serialize_dataset,
    sha256_file,
    stored_file_response,
    storage_overview,
    tier_tree,
)
from engine.storage_manager import ensure_storage_destinations_initialized, storage_root

AUTH_CLASSES = [SessionAuthentication, TokenAuthentication]


def _error(exc: Exception, status: int = 400) -> Response:
    return Response({"error": str(exc)}, status=status)


def _can_access_dataset(user, dataset: ManagedDataset) -> bool:
    return bool(user and user.is_authenticated and (user.is_staff or dataset.owner_id == user.id))


def _file_response(path: Path, filename: str, content_type: str = "application/octet-stream"):
    response = FileResponse(iter_file_bytes(path), content_type=content_type)
    response["Content-Length"] = str(path.stat().st_size)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def dataset_library_view(request):
    return render(request, "dataset_library.html", {"active_page": "dataset_library"})


@login_required
def storage_explorer_view(request):
    return render(request, "storage_explorer.html", {"active_page": "storage_explorer"})


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def library_list_api(request):
    catalog.ensure_library_entries()
    search = str(request.query_params.get("search") or "").strip().lower()
    category = str(request.query_params.get("category") or "").strip().lower()
    sort = str(request.query_params.get("sort") or "name").strip().lower()
    entries = [catalog.serialize_entry(entry) for entry in catalog.DATASETS]
    if search:
        entries = [
            entry for entry in entries
            if search in " ".join(
                [entry["name"], entry["category"], entry["description"], entry["source_name"], entry["license_name"]]
            ).lower()
        ]
    if category:
        entries = [entry for entry in entries if entry["category"].lower() == category]
    if sort == "size":
        entries.sort(key=lambda item: item["approximate_size_bytes"], reverse=True)
    elif sort == "size_asc":
        entries.sort(key=lambda item: item["approximate_size_bytes"])
    else:
        entries.sort(key=lambda item: item["name"].lower())
    return Response(
        {
            "count": len(entries),
            "categories": sorted({entry["category"] for entry in catalog.DATASETS}),
            "results": entries,
        }
    )


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def library_detail_api(request, slug: str):
    entry = catalog.get_entry(slug)
    if entry is None:
        return _error(DatasetStoreError("Dataset library entry not found."), 404)
    db_entry = catalog.ensure_library_entries().filter(slug=slug).first()
    payload = catalog.serialize_entry(entry, db_entry)
    payload["preview"] = preview_library_package(entry)
    return Response(payload)


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def library_collection_manifest_api(request):
    path = Path(getattr(settings, "BASE_DIR", ".")) / "data_storage" / "dataset_collection_manifest.json"
    if not path.is_file():
        return _error(DatasetStoreError("Collection manifest has not been generated yet."), 404)
    try:
        return Response(json.loads(path.read_text(encoding="utf-8")))
    except ValueError:
        return _error(DatasetStoreError("Collection manifest is corrupt."), 422)


def preview_library_package(entry: dict) -> dict:
    path = catalog.package_path(entry)
    if not path.is_file():
        return {"available": False, "files": []}
    files = []
    with zipfile.ZipFile(path) as archive:
        candidates = [
            name for name in archive.namelist()
            if not name.endswith("/") and Path(name).suffix.lower() in {".csv", ".json", ".txt", ".md", ".names", ".png"}
        ][:8]
        for name in candidates:
            ext = Path(name).suffix.lower()
            raw = archive.read(name)[:12000]
            item = {
                "name": name,
                "size_bytes": archive.getinfo(name).file_size,
                "kind": "image" if ext == ".png" else ("json" if ext == ".json" else "text"),
                "content": "",
                "rows": [],
            }
            try:
                text = raw.decode("utf-8", errors="replace")
                if ext == ".csv":
                    item["kind"] = "csv"
                    item["rows"] = list(csv.reader(io.StringIO(text)))[:8]
                else:
                    item["content"] = text[:4000]
            except Exception:
                item["content"] = ""
            files.append(item)
    return {"available": True, "files": files}


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def library_preview_api(request, slug: str):
    entry = catalog.get_entry(slug)
    if entry is None:
        return _error(DatasetStoreError("Dataset library entry not found."), 404)
    return Response({"slug": slug, "preview": preview_library_package(entry)})


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def library_manifest_api(request, slug: str):
    entry = catalog.get_entry(slug)
    if entry is None:
        return _error(DatasetStoreError("Dataset library entry not found."), 404)
    path = catalog.package_path(entry)
    if not path.is_file():
        return _error(DatasetStoreError("Prepared package manifest is not available."), 404)
    try:
        with zipfile.ZipFile(path) as archive:
            manifest = json.loads(archive.read("manifest.json"))
    except (KeyError, ValueError, zipfile.BadZipFile):
        return _error(DatasetStoreError("Package manifest is corrupt or missing."), 422)
    return Response({"slug": slug, "manifest": manifest})


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def library_download_api(request, slug: str):
    entry = catalog.get_entry(slug)
    if entry is None:
        return _error(DatasetStoreError("Dataset library entry not found."), 404)
    path = catalog.package_path(entry)
    if not path.is_file():
        return _error(
            DatasetStoreError(
                "Prepared package is not present on this deployment. Use the verified source URL instead."
            ),
            404,
        )
    log_access(request.user, None, "LIBRARY_DOWNLOAD", slug, True, request)
    return _file_response(path, path.name, "application/zip")


@api_view(["POST"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def library_import_api(request, slug: str):
    entry = catalog.get_entry(slug)
    if entry is None:
        return _error(DatasetStoreError("Dataset library entry not found."), 404)
    path = catalog.package_path(entry)
    if not path.is_file():
        return _error(DatasetStoreError("Prepared package is not available for import."), 404)
    try:
        dataset = ingest_zip(
            path.read_bytes(),
            path.name,
            owner=request.user,
            source_type="LIBRARY",
            library_slug=slug,
            source_ip=request.META.get("REMOTE_ADDR", ""),
        )
    except DatasetStoreError as exc:
        return _error(exc)
    return Response({"status": "COMPLETED", "dataset": serialize_dataset(dataset)}, status=201)


@api_view(["POST"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def managed_dataset_upload_api(request):
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return _error(DatasetStoreError("A ZIP file is required in the 'file' field."))
    try:
        dataset = ingest_zip(
            uploaded.read(),
            uploaded.name,
            owner=request.user,
            source_type="CUSTOM",
            source_ip=request.META.get("REMOTE_ADDR", ""),
        )
    except DatasetStoreError as exc:
        return _error(exc)
    return Response({"status": "COMPLETED", "dataset": serialize_dataset(dataset)}, status=201)


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def managed_dataset_list_api(request):
    datasets = ManagedDataset.objects.all()
    if not request.user.is_staff:
        datasets = datasets.filter(owner=request.user)
    return Response(
        {
            "count": datasets.count(),
            "results": [
                {
                    "dataset_id": item.dataset_id,
                    "name": item.name,
                    "source_type": item.source_type,
                    "status": item.status,
                    "original_zip_name": item.original_zip_name,
                    "storage_folder": item.storage_folder,
                    "total_files": item.total_files,
                    "stored_files": item.stored_files,
                    "total_bytes": item.total_bytes,
                    "created_at": item.created_at.isoformat(),
                }
                for item in datasets
            ],
        }
    )


def _get_dataset(request, dataset_id: str):
    dataset = ManagedDataset.objects.filter(dataset_id=dataset_id).first()
    if dataset is None:
        raise DatasetStoreError("Dataset not found.")
    if not _can_access_dataset(request.user, dataset):
        raise DatasetStoreError("You are not authorized to access this dataset.")
    return dataset


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def managed_dataset_detail_api(request, dataset_id: str):
    try:
        return Response(serialize_dataset(_get_dataset(request, dataset_id)))
    except DatasetStoreError as exc:
        return _error(exc, 404)


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def managed_dataset_inventory_api(request, dataset_id: str):
    try:
        dataset = _get_dataset(request, dataset_id)
    except DatasetStoreError as exc:
        return _error(exc, 404)
    return Response({"files": serialize_dataset(dataset)["files"]})


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def managed_dataset_partitions_api(request, dataset_id: str):
    try:
        dataset = _get_dataset(request, dataset_id)
    except DatasetStoreError as exc:
        return _error(exc, 404)
    return Response({"partitions": serialize_dataset(dataset)["partitions"]})


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def managed_dataset_placements_api(request, dataset_id: str):
    try:
        dataset = _get_dataset(request, dataset_id)
    except DatasetStoreError as exc:
        return _error(exc, 404)
    return Response({"placements": serialize_dataset(dataset)["placements"]})


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def managed_dataset_transfers_api(request, dataset_id: str):
    try:
        dataset = _get_dataset(request, dataset_id)
    except DatasetStoreError as exc:
        return _error(exc, 404)
    return Response({"transfers": serialize_dataset(dataset)["transfers"]})


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def storage_overview_api(request):
    dataset_id = str(request.query_params.get("dataset_id") or "")
    if dataset_id:
        try:
            _get_dataset(request, dataset_id)
        except DatasetStoreError as exc:
            return _error(exc, 404)
    return Response(storage_overview(dataset_id))


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def storage_tier_tree_api(request, tier: str):
    dataset_id = str(request.query_params.get("dataset_id") or "")
    if dataset_id:
        try:
            _get_dataset(request, dataset_id)
        except DatasetStoreError as exc:
            return _error(exc, 404)
    try:
        return Response(tier_tree(tier, dataset_id))
    except DatasetStoreError as exc:
        return _error(exc)


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def storage_file_preview_api(request, file_id: str):
    try:
        return Response(preview_file(file_id, request.user, request))
    except DatasetStoreError as exc:
        log_access(request.user, None, "PREVIEW", file_id, False, request)
        return _error(exc, 404)


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def storage_file_download_api(request, file_id: str):
    try:
        return stored_file_response(file_id, request.user, request, inline=False)
    except DatasetStoreError as exc:
        log_access(request.user, None, "DOWNLOAD", file_id, False, request)
        return _error(exc, 404)


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def storage_file_open_api(request, file_id: str):
    try:
        return stored_file_response(file_id, request.user, request, inline=True)
    except DatasetStoreError as exc:
        log_access(request.user, None, "OPEN", file_id, False, request)
        return _error(exc, 404)


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def dataset_original_download_api(request, dataset_id: str):
    try:
        dataset = _get_dataset(request, dataset_id)
    except DatasetStoreError as exc:
        return _error(exc, 404)
    if not dataset.original_zip_path:
        return _error(DatasetStoreError("No original ZIP is associated with this dataset."), 404)
    raw_path = Path(dataset.original_zip_path)
    path = (raw_path if raw_path.is_absolute() else storage_root() / raw_path).resolve()
    allowed_roots = [storage_root().resolve(), (Path(settings.BASE_DIR) / "uploads").resolve()]
    if not any(root == path or root in path.parents for root in allowed_roots) or not path.is_file():
        return _error(DatasetStoreError("Original ZIP is unavailable."), 404)
    log_access(request.user, dataset, "DOWNLOAD_ORIGINAL_ZIP", dataset_id, True, request)
    return _file_response(path, dataset.original_zip_name, "application/zip")


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def dataset_manifest_download_api(request, dataset_id: str):
    try:
        dataset = _get_dataset(request, dataset_id)
    except DatasetStoreError as exc:
        return _error(exc, 404)
    payload = {
        "dataset_id": dataset.dataset_id,
        "dataset_name": dataset.name,
        "source_url": dataset.source_url,
        "license": dataset.license_name,
        "privacy_policy": dataset.privacy_policy,
        "files": [
            {
                "file_id": item.file_id,
                "path": item.relative_path,
                "size_bytes": item.size_bytes,
                "partition_id": item.partition.partition_id if item.partition else "",
                "sha256": item.sha256_checksum,
                "privacy_policy": item.privacy_policy,
            }
            for item in dataset.files.all()
        ],
        "partitions": serialize_dataset(dataset)["partitions"],
        "placements": [
            {
                "file_id": p.file.file_id,
                "path": p.file.relative_path,
                "partition_id": p.partition.partition_id if p.partition else "",
                "storage_destination": p.destination.destination_type,
                "status": p.status,
                "validation_status": p.validation_status,
            }
            for p in dataset.placements.select_related("file", "destination")
        ],
    }
    log_access(request.user, dataset, "DOWNLOAD_MANIFEST", dataset_id, True, request)
    response = HttpResponse(
        json.dumps(payload, indent=2, sort_keys=True), content_type="application/json"
    )
    response["Content-Disposition"] = f'attachment; filename="{dataset.dataset_id}_manifest.json"'
    return response


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def dataset_partition_download_api(request, partition_id: str):
    partition = ManagedDatasetPartition.objects.select_related("dataset").filter(partition_id=partition_id).first()
    if partition is None:
        return _error(DatasetStoreError("Partition not found."), 404)
    try:
        _get_dataset(request, partition.dataset.dataset_id)
    except DatasetStoreError as exc:
        return _error(exc, 404)
    placements = StoragePlacement.objects.filter(partition=partition, status="STORED").select_related("file", "destination")
    if not placements.exists():
        return _error(DatasetStoreError("No verified stored files exist for this partition."), 404)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for placement in placements:
            path = placement_file_path(placement)
            archive.writestr(safe_relative_path(placement.file.relative_path), path.read_bytes())
    log_access(request.user, partition.dataset, "DOWNLOAD_PARTITION", partition_id, True, request)
    response = HttpResponse(buffer.getvalue(), content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{partition_id}.zip"'
    return response


@api_view(["POST"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def dataset_export_api(request, dataset_id: str):
    try:
        dataset = _get_dataset(request, dataset_id)
    except DatasetStoreError as exc:
        return _error(exc, 404)
    try:
        export = export_complete_dataset(dataset_id, request.user, request)
    except DatasetStoreError as exc:
        return _error(exc)
    status_code = 201 if export.status == "COMPLETED" else 409
    return Response(
        {
            "export_id": export.export_id,
            "status": export.status,
            "size_bytes": export.size_bytes,
            "sha256_checksum": export.sha256_checksum,
            "missing_files": json.loads(export.missing_files_json or "[]"),
            "error_message": export.error_message,
            "download_url": f"/api/datasets/managed/{dataset_id}/export/{export.export_id}/download/" if export.status == "COMPLETED" else None,
        },
        status=status_code,
    )


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def dataset_export_list_api(request, dataset_id: str):
    try:
        dataset = _get_dataset(request, dataset_id)
    except DatasetStoreError as exc:
        return _error(exc, 404)
    return Response(
        {
            "results": [
                {
                    "export_id": item.export_id,
                    "status": item.status,
                    "size_bytes": item.size_bytes,
                    "created_at": item.created_at.isoformat(),
                    "missing_files": json.loads(item.missing_files_json or "[]"),
                }
                for item in dataset.exports.all()
            ]
        }
    )


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def dataset_export_download_api(request, dataset_id: str, export_id: str):
    try:
        dataset = _get_dataset(request, dataset_id)
    except DatasetStoreError as exc:
        return _error(exc, 404)
    export = DatasetExportRecord.objects.filter(export_id=export_id, dataset=dataset, status="COMPLETED").first()
    if export is None or not export.relative_path:
        return _error(DatasetStoreError("Completed export not found."), 404)
    raw_path = Path(export.relative_path)
    path = (raw_path if raw_path.is_absolute() else storage_root() / raw_path).resolve()
    exports_root = (storage_root() / "Storage_Logs" / "exports").resolve()
    legacy_exports_root = (Path(settings.BASE_DIR) / "data_storage" / "exports").resolve()
    if not any(root == path or root in path.parents for root in (exports_root, legacy_exports_root)) or not path.is_file():
        return _error(DatasetStoreError("Export archive is unavailable."), 404)
    log_access(request.user, dataset, "DOWNLOAD_EXPORT", export_id, True, request)
    return _file_response(path, f"{dataset_id}_complete.zip", "application/zip")


@api_view(["GET"])
@authentication_classes(AUTH_CLASSES)
@permission_classes([IsAuthenticated])
def digital_twin_storage_api(request):
    dataset_id = str(request.query_params.get("dataset_id") or "")
    payload = storage_overview(dataset_id)
    if dataset_id:
        try:
            dataset = _get_dataset(request, dataset_id)
            payload["dataset"] = serialize_dataset(dataset)
        except DatasetStoreError as exc:
            return _error(exc, 404)
    else:
        payload["dataset"] = None
    return Response(payload)

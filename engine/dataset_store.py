"""
Managed dataset storage service.

This service performs real, verified placement of uploaded ZIP contents into
the three configured storage roots defined by engine.storage_manager. It does
not change a database field without moving the corresponding bytes, and it
never exposes absolute filesystem paths through its API payloads.
"""

import csv
import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import time
import uuid
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
from django.db import transaction
from django.utils import timezone as dj_timezone

from datasets.models import (
    DatasetAccessLog,
    DatasetExportRecord,
    DatasetLibraryEntry,
    DatasetStorageReplica,
    FileTransferRecord,
    ManagedDataset,
    ManagedDatasetFile,
    ManagedDatasetPartition,
    SecurityAuditEvent,
    StorageDestination,
    StoragePlacement,
    UploadSession)
from engine.dataset_analysis_service import classify_workload_file
from engine.storage_manager import (
    append_storage_log,
    ensure_storage_destinations_initialized,
    storage_root,
    write_storage_inventory,
)

MAX_ARCHIVE_BYTES = 120 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 250 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 100 * 1024 * 1024
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_COMPRESSION_RATIO = 300
MAX_FILE_COUNT = 2000
BLOCKED_EXTENSIONS = {".exe", ".bat", ".cmd", ".sh", ".vbs", ".ps1", ".msi", ".dll", ".so", ".bin"}
MANIFEST_SCHEMA = "securedt.dataset.v1"

TIER_ALIASES = {
    "LOCAL": "LOCAL_STORAGE",
    "LOCAL_STORAGE": "LOCAL_STORAGE",
    "MEC": "MEC_STORAGE",
    "MEC_STORAGE": "MEC_STORAGE",
    "EDGE": "MEC_STORAGE",
    "CLOUD": "CLOUD_STORAGE",
    "CLOUD_STORAGE": "CLOUD_STORAGE",
}
POLICY_RANK = {"LOCAL_ONLY": 0, "TRUSTED_EDGE": 1, "CLOUD_ALLOWED": 2}
TIER_RANK = {"LOCAL_STORAGE": 0, "MEC_STORAGE": 1, "CLOUD_STORAGE": 2}
METADATA_NAMES = {"manifest.json", "dataset_manifest.json", "readme.md", "readme.txt", "inventory.csv", "file_inventory.csv"}
PREVIEW_TEXT_EXTENSIONS = {".csv", ".txt", ".log", ".json", ".md", ".data", ".names"}


class DatasetStoreError(ValueError):
    """Raised when an archive, manifest, placement, or export fails validation."""


def project_root() -> Path:
    return Path(getattr(settings, "BASE_DIR", "."))


def upload_root() -> Path:
    """Source/archive location for original ZIPs (inside the storage root)."""
    return storage_root() / "Local_Storage"


def staging_root() -> Path:
    return storage_root() / "Storage_Logs" / "staging"


def export_root() -> Path:
    return storage_root() / "Storage_Logs" / "exports"


def ensure_service_directories():
    for path in (upload_root(), staging_root(), export_root()):
        path.mkdir(parents=True, exist_ok=True)


def timestamped_folder_name(created_at: datetime, dataset_id: str) -> str:
    """Return ``YYYY-MM-DD_HH-MM-SS_DATASET-ID`` for a dataset storage folder."""
    stamp = created_at.strftime("%Y-%m-%d_%H-%M-%S")
    return f"{stamp}_{dataset_id}"


def partition_folder_name(dataset_id: str, partition_id: str) -> str:
    label = str(partition_id or "PART-GENERAL")
    prefix = f"{dataset_id}-"
    if label.startswith(prefix):
        label = label[len(prefix):]
    return safe_relative_path(label).replace("/", "-") or "PART-GENERAL"


def mec_device_folder() -> str:
    """Choose the MEC device folder. Live agents win over the labelled emulator."""
    try:
        from mec_manager.services import connected_mec_queryset

        agent = connected_mec_queryset().first()
        if agent and agent.device_id:
            return safe_relative_path(agent.device_id).replace("/", "-")
    except Exception:
        pass
    return "MEC-EMULATOR"


def tier_dataset_directory(tier: str, dataset_folder: str, mec_device: str = "") -> Path:
    """Return the root directory of one dataset inside a storage tier."""
    from engine.storage_manager import get_destination_absolute_path

    base = get_destination_absolute_path(tier)
    if tier == "MEC_STORAGE":
        return base / (mec_device or mec_device_folder()) / dataset_folder
    return base / dataset_folder


def tier_placement_key(
    tier: str,
    dataset_folder: str,
    partition_folder: str,
    relative_path: str,
    mec_device: str = "",
) -> str:
    """Return the storage-root-relative key used for a real file placement."""
    relative_path = safe_relative_path(relative_path)
    if tier == "LOCAL_STORAGE":
        return f"{dataset_folder}/extracted/{partition_folder}/{relative_path}"
    device = (mec_device or mec_device_folder()) if tier == "MEC_STORAGE" else ""
    prefix = f"{device}/{dataset_folder}" if device else dataset_folder
    return f"{prefix}/partitions/{partition_folder}/{relative_path}"


def generate_prefixed_id(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"{prefix}-{stamp}-{uuid.uuid4().hex[:6].upper()}"


def safe_relative_path(raw_name: str) -> str:
    """Normalize an archive entry name and reject traversal or device paths."""
    value = str(raw_name or "").strip().replace("\\", "/")
    if not value or "\x00" in value or value.startswith("/") or ":" in value:
        raise DatasetStoreError(f"Unsafe archive path rejected: {raw_name!r}")
    cleaned_parts = []
    for part in PurePosixPath(value).parts:
        if part in (".", ""):
            continue
        if part == "..":
            raise DatasetStoreError(f"Path traversal rejected in archive entry: {raw_name!r}")
        part_clean = re.sub(r"[^A-Za-z0-9._\- ]", "_", part).strip(" .")
        if not part_clean:
            raise DatasetStoreError(f"Empty path segment in archive entry: {raw_name!r}")
        cleaned_parts.append(part_clean)
    if not cleaned_parts:
        raise DatasetStoreError(f"Unsafe archive path rejected: {raw_name!r}")
    return "/".join(cleaned_parts)


def is_symlink(info: zipfile.ZipInfo) -> bool:
    return bool(info.external_attr and (info.external_attr >> 16) & 0o120000 == 0o120000)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_tier(value: str) -> Optional[str]:
    return TIER_ALIASES.get(str(value or "").strip().upper())


def normalize_policy(value: str) -> str:
    policy = str(value or "").strip().upper()
    return policy if policy in POLICY_RANK else "CLOUD_ALLOWED"


def policy_allows(policy: str, tier: str) -> bool:
    return TIER_RANK.get(tier, 99) <= POLICY_RANK.get(normalize_policy(policy), 2)


def audit_event(event_type: str, description: str, details: Dict[str, Any], severity: str = "HIGH", blocked: bool = True):
    SecurityAuditEvent.objects.create(
        event_id=generate_prefixed_id("AUD"),
        event_type=event_type,
        severity=severity,
        description=description[:2000],
        details_json=json.dumps(details, sort_keys=True)[:4000],
        blocked=blocked,
        source_ip=str(details.get("source_ip") or ""),
        task_id=str(details.get("dataset_id") or ""),
    )


def log_access(user, dataset, action: str, detail: str = "", success: bool = True, request=None):
    ip = ""
    if request is not None:
        ip = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")
    DatasetAccessLog.objects.create(
        user=user if user is not None and getattr(user, "is_authenticated", False) else None,
        dataset=dataset,
        action=action,
        detail=detail[:1000],
        ip_address=ip[:50],
        success=success,
    )


def validate_archive(data: bytes, source_ip: str = "") -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    if not data:
        raise DatasetStoreError("Uploaded archive is empty.")
    if len(data) > MAX_ARCHIVE_BYTES:
        raise DatasetStoreError(f"Archive exceeds the {MAX_ARCHIVE_BYTES // (1024 * 1024)} MB upload limit.")
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise DatasetStoreError("Uploaded file is not a valid ZIP archive.")

    entries = []
    total_uncompressed = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        corruption = archive.testzip()
        if corruption:
            raise DatasetStoreError(f"Corrupt ZIP entry detected: {corruption}")
        for info in archive.infolist():
            rel = safe_relative_path(info.filename)
            if is_symlink(info):
                raise DatasetStoreError(f"Symbolic links are not permitted in dataset archives: {rel}")
            ext = Path(rel).suffix.lower()
            if ext in BLOCKED_EXTENSIONS:
                raise DatasetStoreError(f"Disallowed executable file type blocked: {rel}")
            if info.file_size > MAX_SINGLE_FILE_BYTES:
                raise DatasetStoreError(f"Single file exceeds the {MAX_SINGLE_FILE_BYTES // (1024 * 1024)} MB limit: {rel}")
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise DatasetStoreError("Archive expansion exceeds the decompression limit.")
            if info.compress_size > 0 and info.file_size / max(info.compress_size, 1) > MAX_COMPRESSION_RATIO:
                raise DatasetStoreError(f"Suspicious compression ratio blocked: {rel}")
            if rel.startswith("__MACOSX/") or Path(rel).name.startswith("."):
                continue
            entries.append(
                {
                    "source_name": info.filename,
                    "relative_path": rel,
                    "size_bytes": int(info.file_size),
                    "extension": ext,
                }
            )
    if not entries:
        raise DatasetStoreError("Archive does not contain any safe data files.")
    if len(entries) > MAX_FILE_COUNT:
        raise DatasetStoreError(f"Archive contains more than the {MAX_FILE_COUNT} file limit.")

    manifest = parse_manifest(data, [entry["relative_path"] for entry in entries])
    return entries, manifest


def parse_manifest(data: bytes, available_paths: List[str]) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "schema": MANIFEST_SCHEMA,
        "dataset_name": "",
        "description": "",
        "source_url": "",
        "license": "",
        "privacy_policy": "CLOUD_ALLOWED",
        "partitions": [],
        "files": {},
        "present": False,
    }
    available = set(available_paths)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        manifest_name = next(
            (name for name in ("manifest.json", "dataset_manifest.json") if name in archive.namelist()),
            None,
        )
        if not manifest_name:
            return result
        raw = archive.read(manifest_name)
        if len(raw) > MAX_MANIFEST_BYTES:
            raise DatasetStoreError("Manifest file exceeds the allowed size.")
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DatasetStoreError(f"Invalid JSON in manifest: {exc}") from exc
        if not isinstance(parsed, dict):
            raise DatasetStoreError("Manifest must be a JSON object.")
        version = str(parsed.get("schema", parsed.get("manifest_version", MANIFEST_SCHEMA)))
        if version != MANIFEST_SCHEMA:
            raise DatasetStoreError(f"Unsupported manifest schema: {version}")
        files = parsed.get("files")
        if not isinstance(files, list) or not files:
            raise DatasetStoreError("Manifest must contain a non-empty 'files' list.")
        for item in files:
            if not isinstance(item, dict):
                raise DatasetStoreError("Each manifest file entry must be an object.")
            rel = safe_relative_path(item.get("path") or item.get("relative_path") or "")
            if rel not in available:
                raise DatasetStoreError(f"Manifest references a file absent from the archive: {rel}")
            tier = normalize_tier(item.get("storage_destination") or item.get("destination") or "AUTO") or "AUTO"
            policy = normalize_policy(item.get("privacy_policy") or parsed.get("privacy_policy") or "CLOUD_ALLOWED")
            result["files"][rel] = {
                "path": rel,
                "file_id": str(item.get("file_id") or ""),
                "partition_id": str(item.get("partition_id") or ""),
                "storage_destination": tier,
                "privacy_policy": policy,
                "size_bytes": int(item.get("size_bytes") or 0),
                "sha256": str(item.get("sha256") or ""),
                "category": str(item.get("category") or ""),
            }
        partitions = parsed.get("partitions") or []
        if not isinstance(partitions, list):
            raise DatasetStoreError("Manifest partitions must be a list.")
        for partition in partitions:
            if not isinstance(partition, dict):
                raise DatasetStoreError("Each partition entry must be an object.")
            partition_id = safe_relative_path(str(partition.get("partition_id") or "")).replace("/", "-")
            result["partitions"].append(
                {
                    "partition_id": partition_id,
                    "name": str(partition.get("name") or partition_id),
                    "suggested_destination": normalize_tier(partition.get("suggested_destination")) or "AUTO",
                    "privacy_policy": normalize_policy(partition.get("privacy_policy") or parsed.get("privacy_policy")),
                }
            )
        result.update(
            {
                "present": True,
                "dataset_name": str(parsed.get("dataset_name") or ""),
                "description": str(parsed.get("description") or parsed.get("dataset_description") or ""),
                "source_url": str(parsed.get("source_url") or ""),
                "license": str(parsed.get("license") or parsed.get("license_terms") or ""),
                "privacy_policy": normalize_policy(parsed.get("privacy_policy") or "CLOUD_ALLOWED"),
            }
        )
    return result


def classify_file(relative_path: str) -> Dict[str, Any]:
    classification = classify_workload_file(relative_path) or {}
    return {
        "tier": classification.get("tier", "CLOUD_STORAGE"),
        "policy": classification.get("policy", "CLOUD_ALLOWED"),
        "category": classification.get("category", "General Dataset File"),
    }


def make_placement_id(dataset_id: str, relative_path: str, tier: str) -> str:
    digest = hashlib.sha256(f"{dataset_id}:{relative_path}:{tier}".encode()).hexdigest()[:12].upper()
    return f"PLCMT-{digest}"


def iter_file_bytes(path: Path):
    with open(path, "rb") as handle:
        yield from handle


def folder_tier_hint(relative_path: str) -> Optional[str]:
    first = relative_path.split("/", 1)[0].lower()
    mapping = {
        "local": "LOCAL_STORAGE",
        "local_partition": "LOCAL_STORAGE",
        "mec": "MEC_STORAGE",
        "mec_partition": "MEC_STORAGE",
        "edge": "MEC_STORAGE",
        "cloud": "CLOUD_STORAGE",
        "cloud_partition": "CLOUD_STORAGE",
    }
    return mapping.get(first)


def recalculate_destination_usage(destination: StorageDestination) -> int:
    total = 0
    root = Path(destination.base_path)
    if root.is_dir():
        for entry in root.rglob("*"):
            if entry.is_file():
                try:
                    total += entry.stat().st_size
                except OSError:
                    continue
    if destination.used_bytes != total:
        # Save only on change, with retry if SQLite is momentarily locked
        # by a concurrent writer (server/agent/script).
        from django.db import OperationalError, connections

        delay = 0.5
        for attempt in range(1, 11):
            try:
                destination.used_bytes = total
                destination.save(update_fields=["used_bytes"])
                break
            except OperationalError as exc:
                if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                    raise
                connections.close_all()
                if attempt >= 10:
                    raise
                time.sleep(delay)
                delay = min(delay * 1.5, 5.0)
    return total


def extract_to_staging(data: bytes, entries: List[Dict[str, Any]], dataset_id: str) -> Path:
    staging = staging_root() / dataset_id
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in entries:
            target = staging / entry["relative_path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            digest = hashlib.sha256()
            with archive.open(entry["source_name"]) as source, open(target, "wb") as output:
                for chunk in iter(lambda: source.read(65536), b""):
                    written += len(chunk)
                    if written > MAX_SINGLE_FILE_BYTES:
                        raise DatasetStoreError(f"Extracted file exceeds the size limit: {entry['relative_path']}")
                    digest.update(chunk)
                    output.write(chunk)
            entry["actual_size"] = written
            entry["sha256"] = digest.hexdigest()
    return staging


def determine_partition_id(relative_path: str, manifest_file: Dict[str, Any], manifest: Dict[str, Any], dataset_id: str) -> str:
    def namespaced(value: str) -> str:
        return f"{dataset_id}-{safe_relative_path(value).replace('/', '-')}"

    declared = manifest_file.get("partition_id") or ""
    if declared:
        return namespaced(declared)
    first = relative_path.split("/", 1)[0]
    if first.lower() in {"local_partition", "mec_partition", "cloud_partition", "local", "mec", "cloud"}:
        return namespaced(f"PART-{first.upper().replace('_', '-')}")
    for partition in manifest["partitions"]:
        if partition["suggested_destination"] in {"LOCAL_STORAGE", "MEC_STORAGE", "CLOUD_STORAGE"}:
            return namespaced(partition["partition_id"])
    return f"{dataset_id}-PART-GENERAL"


def choose_tier(manifest_file: Dict[str, Any], partition, relative_path: str, classification: Dict[str, Any]) -> Tuple[str, bool]:
    policy = manifest_file.get("privacy_policy") or (partition.privacy_policy if partition else classification["policy"])
    declared = manifest_file.get("storage_destination") or (partition.suggested_destination if partition else "AUTO")
    if declared in TIER_RANK:
        if policy_allows(policy, declared):
            return declared, True
        return declared, False
    hint = folder_tier_hint(relative_path) or classification["tier"]
    if policy_allows(policy, hint):
        return hint, True
    allowed = [tier for tier in TIER_RANK if policy_allows(policy, tier)]
    return (allowed[-1] if allowed else "LOCAL_STORAGE"), hint != (allowed[-1] if allowed else "LOCAL_STORAGE")


def write_physical_placement(staging_file: Path, destination: StorageDestination, relative_key: str) -> Tuple[Path, str, int]:
    safe_key = safe_relative_path(relative_key)
    base = Path(destination.base_path).resolve()
    target = (base / safe_key).resolve()
    if base != target and base not in target.parents:
        raise DatasetStoreError("Resolved placement path escapes the configured storage root.")
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp_transfer")
    written = 0
    digest = hashlib.sha256()
    with open(staging_file, "rb") as source, open(temp, "wb") as output:
        for chunk in iter(lambda: source.read(65536), b""):
            written += len(chunk)
            digest.update(chunk)
            output.write(chunk)
    actual_digest = sha256_file(temp)
    if actual_digest != digest.hexdigest():
        temp.unlink(missing_ok=True)
        raise DatasetStoreError("Checksum mismatch while writing staged file.")
    temp.replace(target)
    return target, actual_digest, written


def _write_json_file(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True, default=str)
    temp.replace(path)


def _tier_backend_label(tier: str) -> Tuple[str, bool]:
    if tier == "LOCAL_STORAGE":
        return "LOCAL_FILESYSTEM", False
    if tier == "MEC_STORAGE":
        return "MEC_EMULATOR_LOCAL_FILESYSTEM", True
    return "LOCAL_CLOUD_EMULATOR", True


def preserve_original_zip(tier_directory: Path, archive_bytes: bytes, original_name: str) -> Path:
    """Copy the original uploaded ZIP into a tier dataset folder without altering it."""
    tier_directory.mkdir(parents=True, exist_ok=True)
    target = tier_directory / "original_dataset.zip"
    expected = sha256_bytes(archive_bytes)
    if target.exists():
        if sha256_file(target) == expected:
            return target
        raise DatasetStoreError(f"Refusing to overwrite an existing dataset archive: {target.name}")
    with open(target, "wb") as handle:
        handle.write(archive_bytes)
    if sha256_file(target) != expected:
        target.unlink(missing_ok=True)
        raise DatasetStoreError("Checksum mismatch while preserving the original dataset archive.")
    return target


def write_tier_manifest(
    dataset: ManagedDataset,
    tier: str,
    dataset_folder: str,
    mec_device: str,
) -> Optional[Path]:
    """Write the real-file manifest for one tier and verify each stored byte."""
    from engine.storage_manager import get_destination_absolute_path

    placements = list(
        dataset.placements.filter(destination__destination_type=tier.split("_")[0], status="STORED")
        .select_related("file", "partition", "destination")
    )
    if tier != "LOCAL_STORAGE" and not placements:
        return None

    tier_directory = tier_dataset_directory(tier, dataset_folder, mec_device)
    tier_directory.mkdir(parents=True, exist_ok=True)
    base = Path(get_destination_absolute_path(tier)).resolve()
    backend, is_emulator = _tier_backend_label(tier)

    files_payload = []
    total_bytes = 0
    for placement in placements:
        absolute = (base / safe_relative_path(placement.actual_path or placement.relative_key)).resolve()
        if base not in absolute.parents and absolute != base:
            continue
        try:
            relative_to_dataset = absolute.relative_to(tier_directory.resolve())
        except ValueError:
            relative_to_dataset = Path(absolute.name)
        exists = absolute.is_file()
        actual_size = absolute.stat().st_size if exists else 0
        checksum = sha256_file(absolute) if exists else ""
        verified = exists and checksum == (placement.sha256_checksum or "")
        if exists:
            total_bytes += actual_size
        files_payload.append(
            {
                "file_id": placement.file.file_id,
                "partition_id": placement.partition.partition_id if placement.partition else "",
                "original_relative_path": placement.file.relative_path,
                "stored_relative_path": str(relative_to_dataset).replace("\\", "/"),
                "absolute_path": str(absolute),
                "size_bytes": actual_size,
                "expected_size_bytes": placement.file.size_bytes,
                "sha256": checksum,
                "expected_sha256": placement.sha256_checksum,
                "storage_status": placement.status,
                "verification_status": "VERIFIED" if verified else "FAILED",
                "verified": verified,
            }
        )

    zip_copy = tier_directory / "original_dataset.zip"
    manifest = {
        "schema": "securedt.storage.manifest.v1",
        "dataset_id": dataset.dataset_id,
        "dataset_name": dataset.name,
        "source_type": dataset.source_type,
        "storage_tier": tier,
        "storage_backend": backend,
        "is_emulator": is_emulator,
        "emulator_label": "MEC EMULATOR - LOCAL FILESYSTEM" if tier == "MEC_STORAGE" else (
            "LOCAL CLOUD EMULATOR - NOT A REAL CLOUD PROVIDER" if tier == "CLOUD_STORAGE" else ""
        ),
        "mec_device_id": mec_device if tier == "MEC_STORAGE" else "",
        "storage_folder": dataset_folder,
        "storage_root": str(storage_root()),
        "created_at": dataset.created_at.isoformat() if dataset.created_at else "",
        "timezone": str(dj_timezone.get_current_timezone()),
        "generated_at": dj_timezone.localtime().isoformat(),
        "original_zip": {
            "original_name": dataset.original_zip_name,
            "stored_file": "original_dataset.zip" if zip_copy.is_file() else "",
            "sha256": dataset.original_zip_sha256,
            "size_bytes": zip_copy.stat().st_size if zip_copy.is_file() else 0,
        },
        "partitions": [
            {
                "partition_id": partition.partition_id,
                "name": partition.name,
                "suggested_destination": partition.suggested_destination,
                "privacy_policy": partition.privacy_policy,
                "file_count": partition.file_count,
                "total_bytes": partition.total_bytes,
            }
            for partition in dataset.partitions.all()
        ],
        "files": files_payload,
        "totals": {
            "file_count": len(files_payload),
            "stored_bytes": total_bytes,
            "verified_files": sum(1 for item in files_payload if item["verified"]),
        },
    }
    manifest_path = tier_directory / "manifest.json"
    _write_json_file(manifest_path, manifest)
    append_storage_log(
        "TIER_MANIFEST_WRITTEN",
        {
            "dataset_id": dataset.dataset_id,
            "tier": tier,
            "folder": dataset_folder,
            "manifest": str(manifest_path),
            "files": len(files_payload),
        },
    )
    return manifest_path


def write_tier_artifacts(
    dataset: ManagedDataset,
    archive_bytes: bytes,
    dataset_folder: str,
    mec_device: str,
) -> List[str]:
    """Preserve the original ZIP and write a manifest in every used tier."""
    written = []
    for tier in ("LOCAL_STORAGE", "MEC_STORAGE", "CLOUD_STORAGE"):
        placements_exist = dataset.placements.filter(
            destination__destination_type=tier.split("_")[0], status="STORED"
        ).exists()
        if tier != "LOCAL_STORAGE" and not placements_exist:
            continue
        tier_directory = tier_dataset_directory(tier, dataset_folder, mec_device)
        preserve_original_zip(tier_directory, archive_bytes, dataset.original_zip_name)
        manifest_path = write_tier_manifest(dataset, tier, dataset_folder, mec_device)
        if manifest_path:
            written.append(str(manifest_path))
    return written


@transaction.atomic
def ingest_zip(
    archive_bytes: bytes,
    original_name: str,
    owner=None,
    source_type: str = "CUSTOM",
    library_slug: str = "",
    source_ip: str = "",
) -> ManagedDataset:
    """Validate, extract, allocate, and physically store a dataset ZIP."""
    ensure_service_directories()
    destinations = ensure_storage_destinations_initialized()
    dataset_id = generate_prefixed_id("DATASET")
    safe_name = safe_relative_path(original_name).split("/")[-1]

    try:
        entries, manifest = validate_archive(archive_bytes, source_ip)
    except DatasetStoreError as exc:
        audit_event(
            "MANAGED_ZIP_VALIDATION_ERROR",
            str(exc),
            {"dataset_id": dataset_id, "file_name": safe_name, "source_ip": source_ip},
        )
        raise

    archive_digest = sha256_bytes(archive_bytes)
    now = dj_timezone.localtime()
    dataset_folder = timestamped_folder_name(now, dataset_id)
    mec_device = mec_device_folder()
    local_directory = tier_dataset_directory("LOCAL_STORAGE", dataset_folder, mec_device)
    local_directory.mkdir(parents=True, exist_ok=False)
    zip_target = preserve_original_zip(local_directory, archive_bytes, safe_name)

    staging = extract_to_staging(archive_bytes, entries, dataset_id)

    library_entry = None
    if library_slug:
        library_entry = DatasetLibraryEntry.objects.filter(slug=library_slug).first()

    dataset = ManagedDataset.objects.create(
        dataset_id=dataset_id,
        name=manifest["dataset_name"] or Path(safe_name).stem,
        source_type=source_type,
        library_entry=library_entry,
        owner=owner,
        original_zip_name=safe_name,
        original_zip_path=str(zip_target),
        original_zip_sha256=archive_digest,
        storage_folder=dataset_folder,
        storage_root_path=str(storage_root()),
        mec_device_id=mec_device,
        manifest_json=json.dumps(manifest, sort_keys=True),
        source_url=manifest["source_url"] or (library_entry.source_url if library_entry else ""),
        license_name=manifest["license"] or (library_entry.license_name if library_entry else ""),
        privacy_policy=manifest["privacy_policy"],
        total_files=len(entries),
        total_bytes=sum(entry["actual_size"] for entry in entries),
        status="PROCESSING",
        created_at=now,
    )

    try:
        UploadSession.objects.create(
            session_id=f"SES-{dataset_id}",
            dataset_name=dataset.name,
            original_zip_name=dataset.original_zip_name,
            execution_mode="EXECUTION",
            status="PROCESSING",
            current_stage="Stored",
            managed_dataset=dataset,
            created_by=owner,
        )
    except Exception:
        pass

    partition_lookup: Dict[str, Any] = {}
    raw_partitions = manifest["partitions"] or [
        {
            "partition_id": "PART-LOCAL",
            "name": "Local partition",
            "suggested_destination": "LOCAL_STORAGE",
            "privacy_policy": manifest["privacy_policy"],
        },
        {
            "partition_id": "PART-MEC",
            "name": "MEC partition",
            "suggested_destination": "MEC_STORAGE",
            "privacy_policy": manifest["privacy_policy"],
        },
        {
            "partition_id": "PART-CLOUD",
            "name": "Cloud partition",
            "suggested_destination": "CLOUD_STORAGE",
            "privacy_policy": manifest["privacy_policy"],
        },
    ]
    for raw in raw_partitions:
        internal_partition_id = f"{dataset_id}-{safe_relative_path(raw['partition_id']).replace('/', '-')}"
        partition, _ = ManagedDatasetPartition.objects.get_or_create(
            partition_id=internal_partition_id,
            defaults={
                "dataset": dataset,
                "name": raw["name"],
                "suggested_destination": raw["suggested_destination"],
                "privacy_policy": raw["privacy_policy"],
                "allocation_config_json": json.dumps(raw, sort_keys=True),
            },
        )
        partition_lookup[partition.partition_id] = partition

    stored_count = 0
    for entry in entries:
        rel = entry["relative_path"]
        manifest_file = manifest["files"].get(rel, {})
        classification = classify_file(rel)
        partition_id = determine_partition_id(rel, manifest_file, manifest, dataset_id)
        partition = partition_lookup.get(partition_id)
        if partition is None:
            partition = ManagedDatasetPartition.objects.create(
                partition_id=partition_id,
                dataset=dataset,
                name=partition_id,
                suggested_destination="AUTO",
                privacy_policy=manifest_file.get("privacy_policy", classification["policy"]),
            )
            partition_lookup[partition_id] = partition
        policy = manifest_file.get("privacy_policy") or partition.privacy_policy or classification["policy"]
        declared_tier, policy_ok = choose_tier(manifest_file, partition, rel, classification)
        partition_folder = partition_folder_name(dataset_id, partition.partition_id)
        generated_file_id = "FILE-" + hashlib.sha256(f"{dataset_id}:{rel}".encode()).hexdigest()[:12].upper()
        declared_file_id = str(manifest_file.get("file_id") or "")
        file_id = declared_file_id if declared_file_id.startswith(f"FILE-{dataset_id}-") else generated_file_id
        is_metadata = Path(rel).name.lower() in METADATA_NAMES or rel.startswith("metadata/")
        managed_file = ManagedDatasetFile.objects.create(
            file_id=file_id,
            dataset=dataset,
            partition=partition,
            relative_path=rel,
            original_filename=Path(rel).name,
            file_format=entry["extension"].lstrip(".").upper() or "BIN",
            detected_category=manifest_file.get("category") or classification["category"],
            size_bytes=entry["actual_size"],
            sha256_checksum=entry["sha256"],
            privacy_policy=policy,
            is_metadata=is_metadata,
        )
        partition.file_count += 1
        partition.total_bytes += entry["actual_size"]
        partition.save(update_fields=["file_count", "total_bytes"])

        final_tier = declared_tier if policy_ok else (normalize_tier("LOCAL") if not policy_allows(policy, declared_tier) else declared_tier)
        if not policy_ok:
            allowed = [tier for tier in TIER_RANK if policy_allows(policy, tier)]
            final_tier = allowed[-1] if allowed else "LOCAL_STORAGE"
            audit_event(
                "PLACEMENT_POLICY_BLOCKED",
                f"Proposed tier {declared_tier} blocked for privacy policy {policy}; using {final_tier}.",
                {
                    "dataset_id": dataset_id,
                    "file_id": file_id,
                    "proposed_destination": declared_tier,
                    "selected_destination": final_tier,
                    "privacy_policy": policy,
                    "source_ip": source_ip,
                },
                severity="CRITICAL",
            )
            StoragePlacement.objects.update_or_create(
                placement_id=make_placement_id(dataset_id, rel, declared_tier),
                dataset=dataset,
                file=managed_file,
                destination=destinations[declared_tier],
                defaults={
                    "partition": partition,
                    "proposed_destination": declared_tier,
                    "relative_key": tier_placement_key(
                        declared_tier, dataset_folder, partition_folder, rel, mec_device
                    ),
                    "status": "BLOCKED",
                    "validation_status": "POLICY_BLOCKED",
                    "validation_detail": f"Privacy policy {policy} forbids {declared_tier}.",
                },
            )

        destination = destinations[final_tier]
        available = destination.capacity_bytes - destination.used_bytes
        relative_key = tier_placement_key(final_tier, dataset_folder, partition_folder, rel, mec_device)
        placement, _ = StoragePlacement.objects.update_or_create(
            placement_id=make_placement_id(dataset_id, rel, final_tier),
            dataset=dataset,
            file=managed_file,
            destination=destination,
            defaults={
                "partition": partition,
                "proposed_destination": declared_tier,
                "relative_key": relative_key,
                "actual_size_bytes": entry["actual_size"],
                "sha256_checksum": entry["sha256"],
                "status": "FAILED",
                "validation_status": "PENDING",
                "validation_detail": "",
            },
        )
        transfer = FileTransferRecord.objects.create(
            transfer_id=generate_prefixed_id("XFER"),
            dataset=dataset,
            placement=placement,
            file=managed_file,
            source_tier="UPLOAD_STAGING",
            destination_tier=final_tier,
            bytes_transferred=0,
            status="IN_PROGRESS",
            detail=f"Physical placement of {rel}",
        )
        if entry["actual_size"] > available:
            placement.validation_status = "CAPACITY_EXCEEDED"
            placement.validation_detail = f"Available capacity {available} bytes is less than file size {entry['actual_size']} bytes."
            placement.save(update_fields=["validation_status", "validation_detail", "updated_at"])
            transfer.status = "FAILED"
            transfer.detail = placement.validation_detail
            transfer.completed_at = dj_timezone.now()
            transfer.save(update_fields=["status", "detail", "completed_at"])
            continue

        try:
            actual_path, actual_digest, written = write_physical_placement(staging / rel, destination, relative_key)
        except Exception as exc:
            placement.validation_status = "WRITE_ERROR"
            placement.validation_detail = str(exc)[:1000]
            placement.save(update_fields=["validation_status", "validation_detail", "updated_at"])
            transfer.status = "FAILED"
            transfer.detail = placement.validation_detail
            transfer.completed_at = dj_timezone.now()
            transfer.save(update_fields=["status", "detail", "completed_at"])
            continue

        checksum_ok = actual_digest == entry["sha256"]
        replica, _ = DatasetStorageReplica.objects.update_or_create(
            replica_id=f"REP-{placement.placement_id}",
            defaults={
                "dataset_id": dataset_id,
                "storage_destination": destination,
                "relative_key": relative_key,
                "absolute_path": str(actual_path),
                "file_size_bytes": written,
                "sha256_checksum": actual_digest,
                "replication_status": "VERIFIED" if checksum_ok else "FAILED",
                "last_error": "" if checksum_ok else "Post-write checksum mismatch",
                "is_available": checksum_ok,
                "last_verified_at": dj_timezone.now(),
            },
        )
        placement.replica = replica
        placement.actual_path = relative_key
        placement.actual_size_bytes = written
        placement.sha256_checksum = actual_digest
        placement.status = "STORED" if checksum_ok else "FAILED"
        placement.validation_status = "VERIFIED" if checksum_ok else "CHECKSUM_MISMATCH"
        placement.validation_detail = "SHA-256 verified after physical write." if checksum_ok else "Stored bytes differ from extracted checksum."
        placement.placed_at = dj_timezone.now()
        placement.save()
        transfer.bytes_transferred = written
        transfer.status = "COMPLETED" if checksum_ok else "FAILED"
        transfer.detail = placement.validation_detail
        transfer.completed_at = dj_timezone.now()
        transfer.save(update_fields=["bytes_transferred", "status", "detail", "completed_at"])
        if checksum_ok:
            stored_count += 1

    for destination in destinations.values():
        recalculate_destination_usage(destination)

    dataset.stored_files = stored_count
    dataset.status = "AVAILABLE" if stored_count == dataset.total_files else ("PARTIAL" if stored_count else "FAILED")
    try:
        UploadSession.objects.filter(managed_dataset=dataset).update(
            status="COMPLETED" if dataset.status == "AVAILABLE" else ("PARTIAL" if dataset.status == "PARTIAL" else "FAILED"),
            current_stage="Completed",
            completed_at=dj_timezone.now(),
        )
    except Exception:
        pass
    dataset.save(update_fields=["stored_files", "status"])

    try:
        manifests = write_tier_artifacts(dataset, archive_bytes, dataset_folder, mec_device)
    except Exception as exc:  # noqa: BLE001
        manifests = []
        audit_event(
            "TIER_ARTIFACT_WRITE_ERROR",
            f"Original ZIP/manifest preservation failed: {exc}",
            {"dataset_id": dataset_id, "storage_folder": dataset_folder, "source_ip": source_ip},
            severity="HIGH",
        )
    write_storage_inventory()
    append_storage_log(
        "DATASET_INGESTED",
        {
            "dataset_id": dataset_id,
            "dataset_folder": dataset_folder,
            "storage_root": str(storage_root()),
            "destination_tiers": sorted({p.destination.destination_type for p in dataset.placements.filter(status="STORED")}),
            "stored_files": stored_count,
            "total_files": dataset.total_files,
            "total_bytes": dataset.total_bytes,
            "original_zip_path": str(zip_target),
            "manifests": manifests,
        },
    )
    shutil.rmtree(staging, ignore_errors=True)
    return dataset


def placement_file_path(placement: StoragePlacement) -> Path:
    root = Path(placement.destination.base_path).resolve()
    candidate = (root / safe_relative_path(placement.actual_path or placement.relative_key)).resolve()
    if root not in candidate.parents:
        raise DatasetStoreError("Resolved placement path escapes the configured storage root.")
    if not candidate.is_file():
        raise DatasetStoreError("Stored file is missing from the configured storage tier.")
    return candidate


def tier_status(dataset_id: str = "") -> List[Dict[str, Any]]:
    destinations = ensure_storage_destinations_initialized()
    from mec_manager.services import connected_mec_queryset

    import platform
    import socket

    online_agents = connected_mec_queryset()
    tiers = []
    for destination in destinations.values():
        used = recalculate_destination_usage(destination)
        placements = StoragePlacement.objects.filter(destination=destination, status="STORED").select_related("dataset")
        files = [p for p in placements if p.actual_path and placement_exists(p)]
        if dataset_id:
            placements = placements.filter(dataset__dataset_id=dataset_id)
            files = [p for p in files if p.dataset.dataset_id == dataset_id]
        if destination.destination_type == "LOCAL":
            connection = "ONLINE"
            device_id = f"LOCAL-{socket.gethostname()[:24].upper()}"
            live = True
            emulator = False
            note = "Local filesystem on this SecureDT host."
        elif destination.destination_type == "MEC":
            agent = online_agents.first()
            connection = "CONNECTED" if agent else "OFFLINE / NO LIVE AGENT"
            device_id = agent.device_id if agent else "MEC-EMULATOR"
            live = bool(agent)
            emulator = not bool(agent)
            note = (
                "Live MEC agent inventory." if agent else
                "MEC EMULATOR - LOCAL FILESYSTEM. No approved online MEC agent; files are stored under the labelled emulator root."
            )
        else:
            connection = "EMULATOR ONLINE" if Path(destination.base_path).is_dir() else "STORAGE ERROR"
            device_id = "CLOUD-EMU-001"
            live = Path(destination.base_path).is_dir()
            emulator = True
            note = "LOCAL CLOUD EMULATOR - not a real cloud provider."
        capacity = int(destination.capacity_bytes or 0)
        tiers.append(
            {
                "tier": destination.destination_type,
                "destination_id": destination.destination_id,
                "name": destination.name,
                "device_id": device_id,
                "connection": connection,
                "is_live": live,
                "is_emulator": emulator or bool(destination.is_emulator),
                "note": note,
                "capacity_bytes": capacity,
                "used_bytes": used,
                "available_bytes": max(capacity - used, 0),
                "utilization": round((used / capacity) * 100, 2) if capacity else 0,
                "dataset_count": len({p.dataset.dataset_id for p in placements}),
                "file_count": len(files),
                "inventory_status": "VERIFIED" if not files or all(p.validation_status == "VERIFIED" for p in files) else "STALE INVENTORY",
                "platform": platform.system(),
            }
        )
    return tiers


def placement_exists(placement: StoragePlacement) -> bool:
    try:
        placement_file_path(placement)
        return True
    except DatasetStoreError:
        return False


def tier_tree(tier: str, dataset_id: str = "") -> Dict[str, Any]:
    destinations = ensure_storage_destinations_initialized()
    destination = next((d for d in destinations.values() if d.destination_type == tier.upper()), None)
    if destination is None:
        raise DatasetStoreError(f"Unknown storage tier: {tier}")
    root = Path(destination.base_path)
    placements = StoragePlacement.objects.filter(destination=destination, status="STORED").select_related(
        "file", "partition", "dataset"
    )
    target_folder = ""
    if dataset_id:
        placements = placements.filter(dataset__dataset_id=dataset_id)
        target_folder = (
            ManagedDataset.objects.filter(dataset_id=dataset_id).values_list("storage_folder", flat=True).first() or ""
        )
    placement_map = {p.actual_path: p for p in placements}
    folder_map = {
        record["storage_folder"]: record["dataset_id"]
        for record in ManagedDataset.objects.exclude(storage_folder="").values("storage_folder", "dataset_id")
    }

    tree: Dict[str, Any] = {}
    flat: List[Dict[str, Any]] = []
    if root.is_dir():
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.name.startswith(".") or path.suffix == ".tmp_transfer":
                continue
            relative = str(path.relative_to(Path(destination.base_path))).replace("\\", "/")
            if target_folder and target_folder not in relative.split("/"):
                continue
            parts = relative.split("/")
            node = tree
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            placement = placement_map.get(relative)
            matched_dataset_id = next((folder_map[part] for part in parts if part in folder_map), "")
            item = {
                "name": path.name,
                "relative_key": relative,
                "size_bytes": path.stat().st_size,
                "file_id": placement.file.file_id if placement else "",
                "dataset_id": placement.dataset.dataset_id if placement else matched_dataset_id,
                "partition_id": placement.partition.partition_id if placement and placement.partition else "",
                "privacy_policy": placement.file.privacy_policy if placement else "UNKNOWN",
                "validation_status": placement.validation_status if placement else "UNREGISTERED",
                "placed_at": placement.placed_at.isoformat() if placement and placement.placed_at else "",
                "is_registered": bool(placement),
                "is_artifact": path.name in {"manifest.json", "original_dataset.zip"},
                "preview_url": f"/api/storage/files/{placement.file.file_id}/preview/" if placement else "",
                "download_url": f"/api/storage/files/{placement.file.file_id}/download/" if placement else "",
            }
            node[path.name] = item
            flat.append(item)
    tiers = {item["tier"]: item for item in tier_status(dataset_id)}
    status = tiers.get(tier.upper(), {})
    return {
        "tier": tier.upper(),
        "destination_id": destination.destination_id,
        "connection": status.get("connection", "UNKNOWN"),
        "is_live": status.get("is_live", False),
        "is_emulator": status.get("is_emulator", bool(destination.is_emulator)),
        "note": status.get("note", ""),
        "inventory_status": status.get("inventory_status", "UNKNOWN"),
        "tree": tree,
        "files": flat,
    }


def serialize_dataset(dataset: ManagedDataset) -> Dict[str, Any]:
    tiers = {item["tier"]: item for item in tier_status(dataset.dataset_id)}
    return {
        "dataset_id": dataset.dataset_id,
        "name": dataset.name,
        "source_type": dataset.source_type,
        "source_url": dataset.source_url,
        "license_name": dataset.license_name,
        "original_zip_name": dataset.original_zip_name,
        "original_zip_sha256": dataset.original_zip_sha256,
        "storage_folder": dataset.storage_folder,
        "mec_device_id": dataset.mec_device_id,
        "timezone": str(dj_timezone.get_current_timezone()),
        "status": dataset.status,
        "privacy_policy": dataset.privacy_policy,
        "total_files": dataset.total_files,
        "stored_files": dataset.stored_files,
        "total_bytes": dataset.total_bytes,
        "created_at": dataset.created_at.isoformat(),
        "description": (json.loads(dataset.manifest_json or "{}").get("description") or ""),
        "partitions": [
            {
                "partition_id": p.partition_id,
                "name": p.name,
                "suggested_destination": p.suggested_destination,
                "privacy_policy": p.privacy_policy,
                "file_count": p.file_count,
                "total_bytes": p.total_bytes,
            }
            for p in dataset.partitions.all()
        ],
        "files": [
            {
                "file_id": f.file_id,
                "relative_path": f.relative_path,
                "file_format": f.file_format,
                "size_bytes": f.size_bytes,
                "sha256_checksum": f.sha256_checksum,
                "privacy_policy": f.privacy_policy,
                "partition_id": f.partition.partition_id if f.partition else "",
                "validation_status": f.validation_status,
                "is_metadata": f.is_metadata,
            }
            for f in dataset.files.all()
        ],
        "placements": [
            {
                "placement_id": p.placement_id,
                "file_id": p.file.file_id,
                "relative_path": p.file.relative_path,
                "partition_id": p.partition.partition_id if p.partition else "",
                "destination": p.destination.destination_type,
                "destination_id": p.destination.destination_id,
                "proposed_destination": p.proposed_destination,
                "status": p.status,
                "validation_status": p.validation_status,
                "validation_detail": p.validation_detail,
                "actual_size_bytes": p.actual_size_bytes,
                "placed_at": p.placed_at.isoformat() if p.placed_at else "",
            }
            for p in dataset.placements.select_related("file", "partition", "destination")
        ],
        "transfers": [
            {
                "transfer_id": t.transfer_id,
                "source_tier": t.source_tier,
                "destination_tier": t.destination_tier,
                "bytes_transferred": t.bytes_transferred,
                "status": t.status,
                "started_at": t.started_at.isoformat(),
                "completed_at": t.completed_at.isoformat() if t.completed_at else "",
            }
            for t in dataset.transfers.all()
        ],
        "tasks": [
            {
                "task_id": t.task_id,
                "name": t.name,
                "status": t.status,
                "assigned_tier": t.assigned_tier,
                "privacy_policy": t.privacy_policy,
            }
            for t in dataset.tasks.all()
        ],
        "exports": [
            {
                "export_id": e.export_id,
                "status": e.status,
                "size_bytes": e.size_bytes,
                "created_at": e.created_at.isoformat(),
            }
            for e in dataset.exports.all()
        ],
        "tier_summary": tiers,
    }


def safe_preview(path: Path, extension: str) -> Dict[str, Any]:
    ext = extension.lower()
    result = {"kind": "binary", "content": "", "truncated": False, "rows": []}
    try:
        if ext in {".csv", ".txt", ".log", ".md", ".data", ".names"}:
            raw = path.read_bytes()[:20000]
            result["truncated"] = path.stat().st_size > len(raw)
            text = raw.decode("utf-8", errors="replace")
            if ext == ".csv":
                reader = list(csv.reader(io.StringIO(text)))
                result["kind"] = "csv"
                result["rows"] = reader[:50]
                result["content"] = text[:5000]
            else:
                result["kind"] = "text"
                result["content"] = text
        elif ext == ".json":
            raw = path.read_bytes()[:50000]
            result["truncated"] = path.stat().st_size > len(raw)
            result["kind"] = "json"
            result["content"] = json.dumps(json.loads(raw.decode("utf-8", errors="replace")), indent=2, ensure_ascii=False)[:20000]
        elif ext in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}:
            result["kind"] = "image"
        elif ext == ".pdf":
            result["kind"] = "pdf"
        else:
            result["kind"] = "binary"
    except Exception as exc:
        result["kind"] = "binary"
        result["content"] = f"Preview unavailable: {exc}"
    return result


def preview_file(file_id: str, user=None, request=None) -> Dict[str, Any]:
    managed_file = ManagedDatasetFile.objects.select_related("dataset", "partition").filter(file_id=file_id).first()
    if managed_file is None:
        raise DatasetStoreError("File identifier not found.")
    placement = (
        StoragePlacement.objects.filter(file=managed_file, status="STORED")
        .select_related("destination")
        .first()
    )
    if placement is None:
        raise DatasetStoreError("No successfully stored placement exists for this file.")
    try:
        path = placement_file_path(placement)
    except DatasetStoreError as exc:
        log_access(user, managed_file.dataset, "PREVIEW", file_id, False, request)
        raise
    ext = Path(managed_file.relative_path).suffix.lower()
    preview = safe_preview(path, ext)
    mimetype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    payload = {
        "file_id": managed_file.file_id,
        "filename": managed_file.original_filename,
        "file_type": managed_file.file_format,
        "mime_type": mimetype,
        "size_bytes": managed_file.size_bytes,
        "actual_size_bytes": path.stat().st_size,
        "dataset_id": managed_file.dataset.dataset_id,
        "dataset_name": managed_file.dataset.name,
        "partition_id": managed_file.partition.partition_id if managed_file.partition else "",
        "storage_tier": placement.destination.destination_type,
        "storage_resource": placement.destination.destination_id,
        "is_emulator": bool(placement.destination.is_emulator) or placement.destination.destination_type == "CLOUD",
        "placed_at": placement.placed_at.isoformat() if placement.placed_at else "",
        "validation_status": placement.validation_status,
        "sha256_checksum": placement.sha256_checksum or managed_file.sha256_checksum,
        "privacy_policy": managed_file.privacy_policy,
        "preview": preview,
        "download_url": f"/api/storage/files/{file_id}/download/",
        "open_url": f"/api/storage/files/{file_id}/open/",
    }
    log_access(user, managed_file.dataset, "PREVIEW", file_id, True, request)
    return payload


def stored_file_response(file_id: str, user=None, request=None, inline: bool = False):
    managed_file = ManagedDatasetFile.objects.filter(file_id=file_id).first()
    if managed_file is None:
        raise DatasetStoreError("File identifier not found.")
    placement = StoragePlacement.objects.filter(file=managed_file, status="STORED").select_related("destination").first()
    if placement is None:
        raise DatasetStoreError("No successfully stored placement exists for this file.")
    try:
        path = placement_file_path(placement)
    except DatasetStoreError as exc:
        log_access(user, managed_file.dataset, "DOWNLOAD" if not inline else "OPEN", file_id, False, request)
        raise
    from django.http import FileResponse

    mimetype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    response = FileResponse(
        iter_file_bytes(path),
        content_type=mimetype,
        as_attachment=not inline,
        filename=managed_file.original_filename,
    )
    response["Content-Length"] = str(path.stat().st_size)
    if inline:
        response["Content-Disposition"] = f'inline; filename="{managed_file.original_filename}"'
    else:
        response["Content-Disposition"] = f'attachment; filename="{managed_file.original_filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    log_access(user, managed_file.dataset, "OPEN" if inline else "DOWNLOAD", file_id, True, request)
    return response


def export_complete_dataset(dataset_id: str, user=None, request=None) -> DatasetExportRecord:
    dataset = ManagedDataset.objects.filter(dataset_id=dataset_id).first()
    if dataset is None:
        raise DatasetStoreError("Dataset not found.")
    export = DatasetExportRecord.objects.create(
        export_id=generate_prefixed_id("EXPORT"),
        dataset=dataset,
        requested_by=user if user is not None and getattr(user, "is_authenticated", False) else None,
        status="PENDING",
    )
    files = list(dataset.files.all())
    missing = []
    seen_paths = set()
    for managed_file in files:
        if managed_file.relative_path in seen_paths:
            missing.append(f"Duplicate logical path: {managed_file.relative_path}")
            continue
        seen_paths.add(managed_file.relative_path)
        placement = (
            StoragePlacement.objects.filter(file=managed_file, status="STORED")
            .select_related("destination")
            .first()
        )
        if placement is None:
            missing.append(f"No stored placement: {managed_file.relative_path}")
            continue
        try:
            path = placement_file_path(placement)
        except DatasetStoreError:
            missing.append(f"Missing physical file: {managed_file.relative_path}")
            continue
        if placement.sha256_checksum and sha256_file(path) != placement.sha256_checksum:
            missing.append(f"Checksum mismatch: {managed_file.relative_path}")

    if missing:
        export.status = "FAILED"
        export.missing_files_json = json.dumps(missing[:200])
        export.error_message = "Complete export refused: one or more required files are missing or unverified."
        export.completed_at = dj_timezone.now()
        export.save(update_fields=["status", "missing_files_json", "error_message", "completed_at"])
        log_access(user, dataset, "EXPORT", export.export_id, False, request)
        return export

    ensure_service_directories()
    target = export_root() / f"{dataset_id}_{export.export_id}.zip"
    digest = hashlib.sha256()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for managed_file in files:
            placement = StoragePlacement.objects.filter(file=managed_file, status="STORED").select_related("destination").first()
            path = placement_file_path(placement)
            with open(path, "rb") as source:
                data = source.read()
            digest.update(data)
            archive.writestr(safe_relative_path(managed_file.relative_path), data)
        manifest_payload = serialize_dataset(dataset)
        archive.writestr(
            "secureDT_export_manifest.json",
            json.dumps(
                {
                    "export_id": export.export_id,
                    "dataset_id": dataset_id,
                    "source_type": dataset.source_type,
                    "license": dataset.license_name,
                    "source_url": dataset.source_url,
                    "file_count": len(files),
                    "placements": manifest_payload["placements"],
                },
                indent=2,
                sort_keys=True,
            ),
        )
    export.status = "COMPLETED"
    export.relative_path = str(target)
    export.size_bytes = target.stat().st_size
    export.sha256_checksum = digest.hexdigest()
    export.completed_at = dj_timezone.now()
    export.save(update_fields=["status", "relative_path", "size_bytes", "sha256_checksum", "completed_at"])
    log_access(user, dataset, "EXPORT", export.export_id, True, request)
    return export


def storage_overview(dataset_id: str = "") -> Dict[str, Any]:
    tiers = tier_status(dataset_id)
    return {
        "dataset_id": dataset_id,
        "tiers": tiers,
        "legend": {
            "LOCAL": "Local filesystem on this SecureDT host.",
            "MEC": "Live MEC agent when approved and online; otherwise a labeled MEC emulator root.",
            "CLOUD": "Local cloud emulator, not a real cloud provider.",
        },
    }

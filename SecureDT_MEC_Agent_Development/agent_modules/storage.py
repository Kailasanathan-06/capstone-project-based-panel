"""MEC storage-root monitoring and local task inventory.

Files received for tasks live under the configured storage root:
    <storage_root>/<task_id>/...          input (downloaded or shared), output
    <storage_root>/<task_id>/task.json    task record as received
    <storage_root>/<task_id>/result.json  execution result as reported
    <storage_root>/index.json             local inventory of the above
Nothing is marked stored before the bytes are actually written and, when a
checksum is expected, verified.
"""

import json
import shutil
from datetime import datetime
from pathlib import Path

try:
    import psutil

    PSUTIL_AVAILABLE = True
except ImportError:  # pragma: no cover
    psutil = None
    PSUTIL_AVAILABLE = False


def disk_usage_for(path: Path) -> dict:
    """Real disk usage for the volume holding ``path`` (graceful unknowns)."""
    target = Path(path)
    probe = target if target.exists() else target.parent
    info = {"disk_usage_pct": 0.0, "available_storage_gb": 0.0, "total_storage_gb": 0.0}
    try:
        if PSUTIL_AVAILABLE:
            disk = psutil.disk_usage(str(probe))
        else:
            usage = shutil.disk_usage(str(probe))
            disk = type("D", (), {"free": usage.free, "total": usage.total, "used": usage.used})()
        info["disk_usage_pct"] = round(disk.used / disk.total * 100, 2) if disk.total else 0.0
        info["available_storage_gb"] = round(disk.free / (1024 ** 3), 2)
        info["total_storage_gb"] = round(disk.total / (1024 ** 3), 2)
    except Exception:
        pass
    return info


def has_capacity(storage_root: Path, needed_bytes: int = 0) -> bool:
    try:
        free = shutil.disk_usage(str(storage_root if storage_root.exists() else storage_root.parent)).free
    except Exception:
        return False
    return free > max(0, int(needed_bytes or 0))


def safe_task_id(task_id) -> str:
    text = "".join(c if c.isalnum() or c in ("-", "_") else "-" for c in str(task_id or "unknown"))
    return text.strip("-") or "unknown"


def task_dir(storage_root: Path, task_id) -> Path:
    folder = Path(storage_root) / safe_task_id(task_id)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def session_dir(storage_root: Path, device_id, task_id) -> Path:
    """Timestamped per-device session folder for one dataset/task session.

    Layout: <storage_root>/<device_id>/<YYYY-MM-DD_HH-MM-SS>_<task_id>/
    """
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    device = safe_task_id(device_id or "unregistered-device")
    folder = Path(storage_root) / device / f"{stamp}_{safe_task_id(task_id)}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _load_index(storage_root: Path):
    try:
        data = json.loads((Path(storage_root) / "index.json").read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def record_stored_task(storage_root: Path, task, result, folder: Path, logger) -> str:
    """Persist task.json/result.json and update the local inventory index."""
    task_id = (result or {}).get("task_id") or (task or {}).get("task_id") or "unknown"
    try:
        (folder / "task.json").write_text(json.dumps(task or {}, indent=2, default=str), encoding="utf-8")
        (folder / "result.json").write_text(json.dumps(result or {}, indent=2, default=str), encoding="utf-8")
        files = [
            {"name": child.name, "size_bytes": child.stat().st_size}
            for child in sorted(folder.iterdir()) if child.is_file()
        ]
        stored_at = datetime.now().isoformat(timespec="seconds")
        (folder / "manifest.json").write_text(json.dumps({
            "task_id": str(task_id),
            "task": task or {},
            "files": [
                {"name": f["name"], "relative_path": f["name"], "size_bytes": f["size_bytes"]}
                for f in files
                if f["name"] not in ("task.json", "result.json", "manifest.json", "transfer_report.json")
            ],
            "stored_at": stored_at,
        }, indent=2, default=str), encoding="utf-8")
        (folder / "transfer_report.json").write_text(json.dumps({
            "task_id": str(task_id),
            "status": (result or {}).get("status", "UNKNOWN"),
            "result": result or {},
            "input_checksum": (result or {}).get("input_checksum", ""),
            "output_checksum": (result or {}).get("output_checksum", ""),
            "folder": str(folder),
            "stored_at": stored_at,
        }, indent=2, default=str), encoding="utf-8")
        files = [
            {"name": child.name, "size_bytes": child.stat().st_size}
            for child in sorted(folder.iterdir()) if child.is_file()
        ]
        index = [e for e in _load_index(storage_root) if e.get("task_id") != str(task_id)]
        index.append({
            "task_id": str(task_id),
            "status": (result or {}).get("status", "UNKNOWN"),
            "stored_at": datetime.now().isoformat(timespec="seconds"),
            "folder": str(folder),
            "files": files,
        })
        Path(storage_root).mkdir(parents=True, exist_ok=True)
        (Path(storage_root) / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
        logger.info("Stored task %s locally in %s", task_id, folder)
        return str(folder)
    except Exception as exc:  # storage failures never break execution reporting
        logger.warning("Local task storage failed: %s", exc)
        return str(folder)


def list_stored_data(storage_root: Path):
    """Scan the local storage root (actual files on disk, not just the index).

    Finds every folder containing task.json (legacy flat layout and the
    per-device timestamped session layout are both supported).
    """
    entries = []
    root = Path(storage_root)
    if not root.exists():
        return entries
    index = {str(e.get("task_id")): e for e in _load_index(root)}
    for task_file in sorted(root.rglob("task.json")):
        folder = task_file.parent
        files = [
            {"name": child.name, "size_bytes": child.stat().st_size}
            for child in sorted(folder.iterdir()) if child.is_file()
        ]
        # index keys are task ids; session folders embed the id after "_"
        matched = index.get(folder.name)
        if matched is None:
            for tid, entry in index.items():
                if folder.name.endswith("_" + tid):
                    matched = entry
                    break
        entry = dict(matched or {})
        entry.setdefault("task_id", folder.name.rsplit("_", 1)[-1] if "_" in folder.name else folder.name)
        entry["folder"] = str(folder)
        entry["files"] = files
        entries.append(entry)
    return entries

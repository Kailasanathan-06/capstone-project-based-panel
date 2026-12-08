#!/usr/bin/env python3
"""Build the reproducible source-distribution ZIP for the Edge Agent.

Usage (system Python is enough, stdlib only):
    python tools\\make_distribution_zip.py [--output PATH]

Includes Python source, requirements, batch scripts, docs and this tool.
Excludes: venv/, logs, data contents, .env, credentials/config.json,
__pycache__, *.pyc, pid/shutdown files. A SHA256SUMS.txt manifest of every
included file is generated and placed inside the ZIP; the ZIP's own SHA-256
is printed (and written next to it as <zip>.sha256). Entries are sorted and
timestamped at the ZIP epoch so re-runs over unchanged sources are identical.
"""

import argparse
import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXED_DATE = (1980, 1, 1, 0, 0, 0)
EXCLUDED_DIRS = {"venv", "buildvenv", "build", "__pycache__", ".git"}
EXCLUDED_NAMES = {".env", "config.json", "agent.pid", "shutdown.request", "parent-env.json"}


def collect_files():
    files = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        if rel.parts[0] in ("logs", "data") and rel.name != ".gitkeep":
            continue
        if path.name in EXCLUDED_NAMES or path.suffix in (".pyc", ".zip", ".spec") or path.name == "SHA256SUMS.txt":
            continue
        files.append(path)
    return files


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Build reproducible SecureDT Edge Agent source ZIP")
    parser.add_argument("--output", default=None, help="output ZIP path (default: ../SecureDT_Edge_Agent_source.zip)")
    args = parser.parse_args()

    out = Path(args.output) if args.output else ROOT.parent / "SecureDT_Edge_Agent_source.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    files = collect_files()
    if not files:
        raise SystemExit("No files to package - run from the SecureDT_Edge_Agent folder.")

    manifest_lines = [f"{sha256_of(p)}  {p.relative_to(ROOT).as_posix()}" for p in files]
    manifest = "\n".join(manifest_lines) + "\n"

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in files:
            arcname = f"SecureDT_Edge_Agent/{path.relative_to(ROOT).as_posix()}"
            info = zipfile.ZipInfo(arcname, date_time=FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())
        info = zipfile.ZipInfo("SecureDT_Edge_Agent/SHA256SUMS.txt", date_time=FIXED_DATE)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        zf.writestr(info, manifest.encode("utf-8"))

    digest = sha256_of(out)
    (out.with_suffix(out.suffix + ".sha256")).write_text(f"{digest}  {out.name}\n", encoding="utf-8")
    (ROOT / "SHA256SUMS.txt").write_text(manifest, encoding="utf-8")
    print(f"Wrote {out} ({len(files)} files + SHA256SUMS.txt)")
    print(f"ZIP SHA-256: {digest}")
    print("Verify after extracting with:  certutil -hashfile SecureDT_Edge_Agent_source.zip SHA256")


if __name__ == "__main__":
    main()

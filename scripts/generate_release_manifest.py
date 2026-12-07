#!/usr/bin/env python3
"""Generate release/release_manifest.json for the SecureDT Edge Agent EXE.

Verifies what it can actually check and records the rest honestly:
- SHA-256, file size, PE validity (MZ + PE signature)  -> computed here
- Version / publisher display name                     -> mec_agent.version
- Dependency versions                                  -> importlib.metadata
- Authenticode status/signer                           -> PowerShell
  Get-AuthenticodeSignature on Windows ("unknown" elsewhere; never guessed)
- Defender scan                                        -> NOT run here; the
  field records that explicitly. Run scripts/verify_windows_release.ps1.

Also refreshes dist/SecureDT_Edge_Agent.exe.sha256 and
docs/RELEASE_CHECKSUMS.txt so download verification never uses stale hashes.

Usage:  python scripts/generate_release_manifest.py [--exe dist/SecureDT_Edge_Agent.exe]
"""
import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mec_agent.version import COMPANY_NAME, DESCRIPTION, PRODUCT_NAME, VERSION  # noqa: E402


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def pe_valid(path: Path) -> bool:
    with open(path, "rb") as f:
        head = f.read(64)
        if len(head) < 64 or head[:2] != b"MZ":
            return False
        pe_offset = int.from_bytes(head[60:64], "little")
        f.seek(pe_offset)
        return f.read(4) == b"PE\x00\x00"


def authenticode_status(path: Path) -> dict:
    """Ask Windows itself; return unknown rather than guessing off-Windows."""
    if sys.platform != "win32":
        return {"status": "unknown", "signer": None, "issuer": None,
                "certificate_not_after": None, "timestamp_present": None,
                "source": "not_checked_non_windows"}
    ps = (
        "$s = Get-AuthenticodeSignature -LiteralPath $env:SECUREDT_SIG_PATH; "
        "[pscustomobject]@{ Status=[string]$s.Status; "
        "Signer=$(if($s.SignerCertificate){$s.SignerCertificate.Subject}else{$null}); "
        "Issuer=$(if($s.SignerCertificate){$s.SignerCertificate.Issuer}else{$null}); "
        "NotAfter=$(if($s.SignerCertificate){$s.SignerCertificate.NotAfter.ToString('o')}else{$null}); "
        "TimestampPresent=[bool]$s.TimeStamperCertificate } | ConvertTo-Json -Compress"
    )
    try:
        import os
        env = {**os.environ, "SECUREDT_SIG_PATH": str(path)}
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=120, check=False, env=env,
        )
        data = json.loads(out.stdout.strip().splitlines()[-1])
        return {"status": data.get("Status") or "unknown",
                "signer": data.get("Signer"), "issuer": data.get("Issuer"),
                "certificate_not_after": data.get("NotAfter"),
                "timestamp_present": data.get("TimestampPresent"),
                "source": "Get-AuthenticodeSignature"}
    except Exception as exc:
        return {"status": "unknown", "signer": None, "issuer": None,
                "certificate_not_after": None, "timestamp_present": None,
                "source": f"authenticode_query_failed: {exc}"}


def dep_version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--exe", default=str(ROOT / "dist" / "SecureDT_Edge_Agent.exe"))
    args = ap.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        print(f"ERROR: executable not found: {exe}", file=sys.stderr)
        return 1

    sig = authenticode_status(exe)
    signed_valid = sig["status"] == "Valid"
    digest = sha256_of(exe)
    manifest = {
        "application": PRODUCT_NAME,
        "filename": exe.name,
        "version": VERSION,
        "description": DESCRIPTION,
        "publisher_display_name": COMPANY_NAME,
        "publisher_identity": sig["signer"] if signed_valid else (
            "none - unsigned build; 'SecureDT Project' appears only in the "
            "version resource and is NOT a verified Authenticode publisher"),
        "signature_status": "Valid (Authenticode)" if signed_valid else f"UNSIGNED ({sig['status']})",
        "release_classification": (
            "verified signed production release" if signed_valid
            else "unsigned development build - SmartScreen and Smart App Control may block execution"),
        "authenticode": sig,
        "sha256": digest,
        "file_size_bytes": exe.stat().st_size,
        "build_date": datetime.fromtimestamp(
            exe.stat().st_mtime, tz=timezone.utc).isoformat(),
        "manifest_generated_at": datetime.now(timezone.utc).isoformat(),
        "pe_valid": pe_valid(exe),
        "build_environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "pyinstaller": dep_version("pyinstaller"),
        },
        "dependency_versions": {
            name: dep_version(name)
            for name in ("psutil", "requests", "Pillow", "numpy", "pyinstaller",
                         "urllib3", "certifi")
        },
        "defender_scan": "not_run_by_generator - run scripts/verify_windows_release.ps1 and record the result",
        "smart_app_control": "not_guaranteed_by_signature_or_scan; requires trusted-CA signature + Microsoft reputation",
        "source_paths": ["dist/SecureDT_Edge_Agent.exe", "release/SecureDT_Edge_Agent.exe"],
    }

    release_dir = ROOT / "release"
    release_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = release_dir / "release_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    (exe.parent / f"{exe.name}.sha256").write_text(digest + "\n", encoding="ascii")

    checksums_path = ROOT / "docs" / "RELEASE_CHECKSUMS.txt"
    checksums_path.write_text(
        f"SecureDT Edge Agent v{VERSION} - release checksums "
        f"(generated {datetime.now(timezone.utc).date().isoformat()})\n"
        f"Classification: {manifest['release_classification']}\n"
        f"Authenticode: {manifest['signature_status']}\n\n"
        f"{digest.upper()}  {exe.name} ({exe.stat().st_size} bytes)\n\n"
        "Full verification details: release/release_manifest.json\n"
        "Verify a download with:  certutil -hashfile SecureDT_Edge_Agent.exe SHA256\n"
        "                    or:   Get-FileHash .\\SecureDT_Edge_Agent.exe -Algorithm SHA256\n",
        encoding="utf-8",
    )
    print(f"Wrote {manifest_path}")
    print(f"SHA256  {digest}")
    print(f"Status  {manifest['signature_status']} | PE valid: {manifest['pe_valid']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


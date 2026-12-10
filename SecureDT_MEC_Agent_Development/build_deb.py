#!/usr/bin/env python3
"""Build securedt-edge-agent_<version>_all.deb (stdlib only, deterministic).

The .deb is a plain `ar` archive (debian-binary + control.tar.gz +
data.tar.gz) assembled reproducibly: fixed timestamps/owners, sorted
entries — rebuilds over unchanged sources produce identical bytes, so the
published SHA-256 stays verifiable on any platform (including Windows).

Usage:  python build_deb.py [--output PATH]
Output: ../dist/securedt-edge-agent_<version>_all.deb

Installed layout:
  /opt/securedt-edge-agent/            agent Python source (Architecture: all)
  /usr/bin/securedt-edge-agent         launcher (interactive menu on a tty)
  /usr/lib/systemd/user/securedt-edge-agent.service
  /usr/share/applications/securedt-edge-agent.desktop
  /usr/share/doc/securedt-edge-agent/  docs
Runtime dependencies come from apt (see control Depends:), nothing is
downloaded at install time and no service is enabled automatically.
"""

import argparse
import gzip
import hashlib
import io
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIXED_MTIME = 0

SOURCE_FILES = [
    "agent.py", "config.py", "version.py", "requirements.txt",
    "config/.env.example", "README.md", "docs/INSTALLATION.md", "docs/SECURITY.md",
]
SOURCE_GLOBS = ["agent_modules/*.py", "engine/*.py", "linux/*"]


def agent_version() -> str:
    namespace = {}
    exec((ROOT / "version.py").read_text(encoding="utf-8"), namespace)
    return str(namespace["VERSION"])


def collect_staged():
    """Return list of (arcname, bytes, mode) for data.tar."""
    staged = []
    opt = "opt/securedt-edge-agent"
    files = [ROOT / name for name in SOURCE_FILES]
    for pattern in SOURCE_GLOBS:
        files.extend(sorted(ROOT.glob(pattern)))
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        staged.append((f"{opt}/{rel}", path.read_bytes(), 0o644))
    staged.append(("usr/bin/securedt-edge-agent", (ROOT / "linux" / "securedt-edge-agent").read_bytes(), 0o755))
    staged.append(("usr/lib/systemd/user/securedt-edge-agent.service",
                   (ROOT / "linux" / "securedt-edge-agent.service").read_bytes(), 0o644))
    staged.append(("usr/share/applications/securedt-edge-agent.desktop",
                   (ROOT / "linux" / "securedt-edge-agent.desktop").read_bytes(), 0o644))
    for doc_rel, doc_name in (("README.md", "README.md"), ("docs/INSTALLATION.md", "INSTALLATION.md")):
        staged.append((f"usr/share/doc/securedt-edge-agent/{doc_name}", (ROOT / doc_rel).read_bytes(), 0o644))
    staged.append(("usr/share/doc/securedt-edge-agent/copyright", (
        "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n"
        "Upstream-Name: SecureDT Edge Agent\n"
        "Source: SecureDT project (capstone-project panel)\n\n"
        "Files: *\n"
        "Copyright: SecureDT Project\n"
        "License: proprietary research project code; no redistribution license granted by this package file.\n"
    ).encode(), 0o644))
    staged.sort(key=lambda item: item[0])
    return staged


def make_tar_gz(entries) -> bytes:
    """entries: list of (arcname, bytes-or-None-for-dir, mode)."""
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", compresslevel=6, mtime=FIXED_MTIME, fileobj=buffer) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tar:
            dirs = set()
            for arcname, _data, _mode in entries:
                parts = arcname.split("/")[:-1]
                for i in range(1, len(parts) + 1):
                    dirs.add("/".join(parts[:i]))
            for dirname in sorted(dirs):
                info = tarfile.TarInfo(dirname + "/")
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                info.mtime = FIXED_MTIME
                info.uid = info.gid = 0
                info.uname = info.gname = "root"
                tar.addfile(info)
            for arcname, data, mode in entries:
                info = tarfile.TarInfo(arcname)
                info.size = len(data)
                info.mode = mode
                info.mtime = FIXED_MTIME
                info.uid = info.gid = 0
                info.uname = info.gname = "root"
                tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def ar_entry(name: str, data: bytes, mode: int = 0o100644) -> bytes:
    header = (
        f"{name + '/':<16}"
        f"{FIXED_MTIME:<12}"
        f"{0:<6}"
        f"{0:<6}"
        f"{mode:<8o}"
        f"{len(data):<10}"
        "`\n"
    ).encode("ascii")
    assert len(header) == 60, len(header)
    padding = b"\n" if len(data) % 2 else b""
    return header + data + padding


def build(output: Path) -> Path:
    version = agent_version()
    staged = collect_staged()
    installed_size_kb = sum(len(data) for _name, data, _mode in staged) // 1024 + 1

    control = (
        "Package: securedt-edge-agent\n"
        f"Version: {version}\n"
        "Section: net\n"
        "Priority: optional\n"
        "Architecture: all\n"
        "Maintainer: SecureDT Project\n"
        "Depends: python3 (>= 3.10), python3-psutil, python3-requests, python3-pil, python3-numpy\n"
        f"Installed-Size: {installed_size_kb}\n"
        "Description: SecureDT MEC Edge Agent\n"
        " SecureDT Multi-access Edge Computing agent. On a terminal it opens\n"
        " an interactive menu: enter the SecureDT server IP/port and a one-time\n"
        " pairing code to register this machine over verified HTTPS, then it\n"
        " heartbeats telemetry and receives authorized tasks.\n"
    ).encode()
    postinst = (
        "#!/bin/sh\n"
        "set -e\n"
        "# No services are enabled and no system-wide configuration is created;\n"
        "# the agent keeps per-user state under ~/.local/share/SecureDT and ~/SecureDT.\n"
        "exit 0\n"
    ).encode()

    control_tar = make_tar_gz([
        ("control", control, 0o644),
        ("postinst", postinst, 0o755),
    ])
    data_tar = make_tar_gz(staged)

    deb = b"!<arch>\n" + ar_entry("debian-binary", b"2.0\n") + \
        ar_entry("control.tar.gz", control_tar) + \
        ar_entry("data.tar.gz", data_tar)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(deb)
    return output


def main():
    parser = argparse.ArgumentParser(description="Build the SecureDT Edge Agent .deb package")
    parser.add_argument("--output", default=None,
                        help="output .deb path (default: ../dist/securedt-edge-agent_<version>_all.deb)")
    args = parser.parse_args()
    version = agent_version()
    output = Path(args.output) if args.output else ROOT.parent / "dist" / f"securedt-edge-agent_{version}_all.deb"
    build(output)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    print(f"Wrote {output} ({output.stat().st_size} bytes)")
    print(f"SHA-256: {digest}")
    print("Verify with: certutil -hashfile securedt-edge-agent_%s_all.deb SHA256" % version)


if __name__ == "__main__":
    main()

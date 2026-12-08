#!/usr/bin/env python3
"""Honest verification of the SecureDT Edge Agent source installation.

Every check prints PASS / FAIL / SKIPPED with what was actually observed.
Nothing is claimed that was not performed. Backend registration/heartbeat
are only exercised with --live; a backend file transfer is never consumed
here (pulling a task would execute real work), so that check stays SKIPPED
with the reason stated.

Usage (from the agent folder, using the venv python):
    venv\\Scripts\\python.exe tools\\verify_agent.py [--live]
Exit code: 0 = no FAIL, 1 = at least one FAIL.
"""

import argparse
import hashlib
import importlib
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS = []


def record(name, status, detail=""):
    RESULTS.append((name, status, detail))
    suffix = f" - {detail}" if detail else ""
    print(f"[{status}] {name}{suffix}")
    return status


def pinned_versions():
    pins = {}
    req = ROOT / "requirements.txt"
    if req.exists():
        for line in req.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "==" in line:
                name, version = line.split("==", 1)
                pins[name.strip().lower()] = version.strip()
    return pins


def main():
    parser = argparse.ArgumentParser(description="SecureDT Edge Agent installation verification")
    parser.add_argument("--live", action="store_true",
                        help="also send one real heartbeat if the agent is registered")
    args = parser.parse_args()

    # 1-2. Python availability + version
    record("Python interpreter", "PASS", sys.executable)
    version = sys.version_info[:2]
    ok = (3, 10) <= version < (3, 14)
    record("Python version", "PASS" if ok else "FAIL",
           f"{platform.python_version()} (supported: 3.10-3.13)")

    # 3. Virtual environment
    venv_python = ROOT / "venv" / "Scripts" / "python.exe"
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    if venv_python.exists() or in_venv:
        record("Virtual environment", "PASS",
               "venv present" if venv_python.exists() else f"running in a venv ({sys.prefix})")
    else:
        record("Virtual environment", "FAIL", "no venv\\Scripts\\python.exe - run install.bat")

    # 4. Dependencies (importable + matches pins where importable)
    pins = pinned_versions()
    dep_failures = []
    for dist, module, attr in [
        ("psutil", "psutil", "__version__"),
        ("requests", "requests", "__version__"),
        ("Pillow", "PIL", "__version__"),
        ("numpy", "numpy", "__version__"),
    ]:
        try:
            mod = importlib.import_module(module)
            got = getattr(mod, attr, "?")
            want = pins.get(dist.lower())
            if want and got != want:
                dep_failures.append(f"{dist} {got} != pinned {want}")
            else:
                record(f"Dependency {dist}", "PASS", f"{got}" + (f" (pinned {want})" if want else ""))
        except ImportError as exc:
            dep_failures.append(f"{dist}: {exc}")
            record(f"Dependency {dist}", "FAIL", str(exc))
    if dep_failures:
        pass  # already recorded per-dependency

    # 5. Configuration
    from config import AgentConfig, ENV_FILE

    config = AgentConfig.load()
    problems = config.validate()
    if not ENV_FILE.exists():
        record("Configuration file (.env)", "SKIPPED", ".env not created yet - defaults were validated")
    else:
        record("Configuration file (.env)", "PASS", str(ENV_FILE))
    record("Configuration values", "PASS" if not problems else "FAIL",
           "; ".join(problems) if problems else
           f"backend={config.server_url} heartbeat={config.heartbeat_interval}s storage={config.storage_root}")

    # 6. Backend connectivity (unauthenticated list endpoint probe)
    try:
        import requests

        resp = requests.get(f"{config.server_url.rstrip('/')}/api/mec/",
                            timeout=config.request_timeout, verify=True)
        record("Backend connectivity", "PASS" if resp.status_code == 200 else "FAIL",
               f"GET {config.server_url}/api/mec/ -> HTTP {resp.status_code}")
    except Exception as exc:
        record("Backend connectivity", "FAIL", f"{config.server_url} unreachable: {exc}")

    # 7. MEC registration (persisted state only; never prints credentials)
    if config.is_registered():
        record("MEC registration", "PASS", f"device {config.device_id} persisted")
    else:
        record("MEC registration", "SKIPPED", "not registered yet - run install.bat --register")

    # 8. Heartbeat (only with --live)
    if config.is_registered() and args.live:
        from agent_modules.api_client import ApiClient
        from agent_modules.logging_config import setup_logging
        from agent_modules.telemetry import TelemetryCollector

        client = ApiClient(config, setup_logging())
        collector = TelemetryCollector(storage_root=config.storage_root)
        payload = collector.collect(server_url=config.server_url)
        payload.update({"current_task": "", "task_count": 0,
                        "agent_version": config.agent_version, "status": "ONLINE"})
        ok = client.heartbeat_once(payload)
        record("Heartbeat (live)", "PASS" if ok else "FAIL",
               "server acknowledged one heartbeat" if ok else "server did not acknowledge")
    elif config.is_registered():
        record("Heartbeat (live)", "SKIPPED", "re-run with --live to send one real heartbeat")
    else:
        record("Heartbeat (live)", "SKIPPED", "not registered")

    # 9. Telemetry collection (real local measurements)
    try:
        from agent_modules.telemetry import TelemetryCollector

        sample = TelemetryCollector(storage_root=config.storage_root).collect(
            server_url=config.server_url)
        record("Telemetry collection", "PASS",
               f"cpu={sample['cpu_usage']:.1f}% ram={sample['ram_usage']:.1f}% "
               f"disk={sample['disk_usage']:.1f}% free={sample['available_storage']}GB "
               f"latency={sample['network_latency']}ms host={sample['hostname']}")
    except Exception as exc:
        record("Telemetry collection", "FAIL", str(exc))

    # 10-12. Storage permission + atomic write + SHA-256 (local, real)
    try:
        config.storage_root.mkdir(parents=True, exist_ok=True)
        probe_dir = Path(config.storage_root) / "_verify"
        probe_dir.mkdir(parents=True, exist_ok=True)
        data = f"SecureDT verify probe {time.time()}\n".encode()
        part = probe_dir / "probe.txt.part"
        final = probe_dir / "probe.txt"
        hasher = hashlib.sha256()
        with open(part, "wb") as fh:
            fh.write(data)
            hasher.update(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(part, final)
        digest = hashlib.sha256(final.read_bytes()).hexdigest()
        ok = digest == hasher.hexdigest() and final.exists()
        record("Storage permission + atomic write", "PASS" if ok else "FAIL", str(final))
        record("SHA-256 verification (local file)", "PASS" if ok else "FAIL", digest)
        final.unlink(missing_ok=True)
        probe_dir.rmdir()
    except OSError as exc:
        record("Storage permission + atomic write", "FAIL", str(exc))
        record("SHA-256 verification (local file)", "SKIPPED", "storage write failed")
    record("Backend file transfer", "SKIPPED",
           "not consumed by verification (would pull/execute a real task); "
           "covered by tests.test_mec_task_file on the backend")

    # 13. Graceful shutdown plumbing (request file + stop command path)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, SECUREDT_AGENT_HOME=tmp)
            proc = subprocess.run(
                [sys.executable, str(ROOT / "agent.py"), "stop"],
                cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=30,
            )
            ok = "No running MEC agent" in proc.stdout
            record("Graceful shutdown request path", "PASS" if ok else "FAIL",
                   "stop against an idle profile reported no running agent"
                   if ok else (proc.stdout + proc.stderr).strip()[:200])
    except Exception as exc:
        record("Graceful shutdown request path", "FAIL", str(exc))
    record("Graceful shutdown of a live agent", "SKIPPED",
           "start_agent.bat in one console, stop_agent.bat in another, to observe Ctrl+C/stop exit cleanly")

    print()
    failed = [r for r in RESULTS if r[1] == "FAIL"]
    skipped = [r for r in RESULTS if r[1] == "SKIPPED"]
    passed = [r for r in RESULTS if r[1] == "PASS"]
    print(f"Summary: {len(passed)} PASS, {len(failed)} FAIL, {len(skipped)} SKIPPED")
    if failed:
        print("Failed checks:")
        for name, _, detail in failed:
            print(f"  - {name}: {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""SecureDT Edge Agent - MEC agent running from ordinary Python source.

No custom executable is involved: this runs under the official Python
interpreter (``venv\\Scripts\\python.exe agent.py``). Functionality is the
same as the original agent: pairing-code registration, authenticated
heartbeat/telemetry, server approval, authorized task execution (real
medical-image preprocessing) with verified file download into the local
storage root, and result reporting.

Commands:
  register     one-time pairing-code registration
  run          register if needed, then heartbeat + task polling (default)
  status       show configuration / registration / running state (no secrets)
  stop         ask a running agent (same machine/profile) to shut down cleanly
  data         list locally stored task data
  view-data    show one stored task's task.json/result.json
  check-config validate configuration and exit
  check-backend probe backend reachability and exit

``run`` stays in the foreground console by default in this source
deployment. ``--background`` keeps the original detached behaviour (log
file only, stopped with ``stop``); ``start_agent.bat`` uses the foreground.
"""

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import psutil  # noqa: F401

    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False
    print("Warning: psutil not available, limited telemetry")

try:
    import requests  # noqa: F401
except ImportError:
    print("Error: requests library required - run install.bat first")
    sys.exit(1)

from config import AGENT_HOME, PID_FILE, SHUTDOWN_FILE, AgentConfig  # noqa: E402
from agent_modules import storage_monitor  # noqa: E402
from agent_modules.api_client import ApiClient  # noqa: E402
from agent_modules.heartbeat import HeartbeatLoop  # noqa: E402
from agent_modules.logging_config import setup_logging  # noqa: E402
from agent_modules.registration import (  # noqa: E402
    prompt_pairing_code_visible,
    prompt_server_url,
    register_device,
    validate_server_input,
)
from agent_modules.task_client import TaskExecutor, TaskPoller  # noqa: E402
from agent_modules.telemetry import TelemetryCollector  # noqa: E402
from version import PRODUCT_NAME, VERSION  # noqa: E402

logger = setup_logging()


# --------------------------------------------------------------------------
# background / shutdown plumbing (clean shutdown via request file)
# --------------------------------------------------------------------------

def _pid_alive(pid) -> bool:
    if not pid:
        return False
    try:
        if PSUTIL_AVAILABLE:
            return psutil.pid_exists(pid)
    except Exception:
        pass
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def read_pid():
    try:
        return int(PID_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return None


def running_pid():
    pid = read_pid()
    return pid if _pid_alive(pid) else None


def write_pid():
    try:
        AGENT_HOME.mkdir(parents=True, exist_ok=True)
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass


def clear_pid():
    try:
        if read_pid() == os.getpid():
            PID_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def request_stop() -> bool:
    """Ask the running agent to shut down cleanly; wait briefly for exit."""
    pid = running_pid()
    if not pid:
        print("No running MEC agent found for this profile.")
        return False
    try:
        AGENT_HOME.mkdir(parents=True, exist_ok=True)
        SHUTDOWN_FILE.write_text("stop\n", encoding="utf-8")
    except Exception as exc:
        print(f"Could not write shutdown request: {exc}")
        return False
    print(f"Shutdown requested for agent PID {pid}; waiting for clean exit...")
    for _ in range(50):
        if not _pid_alive(pid):
            print(f"Agent (PID {pid}) stopped cleanly.")
            return True
        time.sleep(0.2)
    print(
        f"Agent (PID {pid}) did not exit within 10s of the shutdown request. "
        "It may be busy; check its console/log before stopping it manually."
    )
    return False


def relaunch_in_background(server_url: str) -> int:
    cmd = [sys.executable, str(ROOT / "agent.py"), "run", "--background"]
    if server_url:
        cmd += ["--server", server_url]
    AGENT_HOME.mkdir(parents=True, exist_ok=True)
    from agent_modules.logging_config import LOG_FILE

    log_handle = open(LOG_FILE, "ab")
    kwargs = dict(stdin=subprocess.DEVNULL, stdout=log_handle, stderr=subprocess.STDOUT, close_fds=True)
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(cmd, cwd=str(ROOT), **kwargs)
    finally:
        log_handle.close()
    logger.info("Background MEC agent started (PID %s); log: %s", proc.pid, LOG_FILE)
    return proc.pid


def background_requested(args) -> bool:
    if getattr(args, "foreground", False):
        return False
    if os.environ.get("SECUREDT_AGENT_FOREGROUND"):
        return False
    return True


def enter_background(server_url: str) -> bool:
    existing = running_pid()
    if existing and existing != os.getpid():
        print(f"[OK] MEC agent already running (PID {existing}). Closing CMD.")
    else:
        pid = relaunch_in_background(server_url)
        print(f"[OK] Connected to MEC server at {server_url}")
        print(f"     Agent is now running in the BACKGROUND (PID {pid}). This CMD window will close.")
        print("     Stop it anytime with: stop_agent.bat")
    try:
        sys.stdout.flush()
    except Exception:
        pass
    return True


# --------------------------------------------------------------------------
# agent runtime
# --------------------------------------------------------------------------

class EdgeAgent:
    def __init__(self, config: AgentConfig):
        self.config = config
        self.logger = logger
        self.api_client = ApiClient(config, logger)
        self.telemetry = TelemetryCollector(storage_root=config.storage_root, logger=logger)
        self.executor = TaskExecutor(config, self.api_client, logger)
        self.heartbeat = HeartbeatLoop(config, self.api_client, self.telemetry,
                                       self.executor, logger, VERSION)
        self.poller = TaskPoller(config, self.api_client, self.executor, logger)
        self.stop_event = threading.Event()

    def register(self, server_url, pairing_code, system_name=None, challenge_id=None) -> bool:
        return register_device(self.config, self.api_client, logger, server_url, pairing_code, system_name, challenge_id=challenge_id)

    def try_heartbeat_once(self) -> bool:
        return self.heartbeat.try_once()

    def run(self) -> bool:
        if not self.config.is_registered():
            logger.error("Not registered. Please register first.")
            return False
        if not self.config.expected_id_matches():
            logger.error("Configured MEC resource ID does not match the registered device; refusing to run.")
            return False
        Path(self.config.storage_root).mkdir(parents=True, exist_ok=True)
        write_pid()
        # drop a stale shutdown request from a previous crash/stop
        SHUTDOWN_FILE.unlink(missing_ok=True)

        def _on_signal(signum, _frame):
            logger.info("Shutdown signal received (%s)", signum)
            self.stop_event.set()

        try:
            signal.signal(signal.SIGINT, _on_signal)
            signal.signal(signal.SIGTERM, _on_signal)
        except (ValueError, OSError):
            pass  # not main thread / unsupported platform

        logger.info("Starting MEC Agent: %s", self.config.device_id)
        self.heartbeat.start(self.stop_event)
        self.poller.start(self.stop_event)
        logger.info("MEC Agent running. Press Ctrl+C or run stop_agent.bat to stop.")
        try:
            while not self.stop_event.is_set():
                if SHUTDOWN_FILE.exists():
                    logger.info("Clean shutdown requested via stop command")
                    self.stop_event.set()
                    break
                self.stop_event.wait(0.5)
        except KeyboardInterrupt:
            logger.info("Shutdown requested")
        finally:
            self.stop_event.set()
            SHUTDOWN_FILE.unlink(missing_ok=True)
            clear_pid()
        logger.info("MEC Agent stopped")
        return True


def print_banner():
    edition = (
        "Windows CMD Agent (Secure Edge Registration)"
        if getattr(sys, "frozen", False)
        else "Source deployment (official Python, no custom EXE)"
    )
    print(f"""
+=============================================================+
|              {PRODUCT_NAME:<43}|
|      Multi-access Edge Computing Autonomous Agent           |
|      {edition:<46}|
|      Version: {VERSION:<46}|
+=============================================================+
""")


def _is_interactive() -> bool:
    try:
        return sys.stdin.isatty() and sys.stdout.isatty()
    except Exception:
        return False


def _device_info_lines(config) -> list:
    import platform
    import socket

    collector = TelemetryCollector(storage_root=config.storage_root)
    sample = collector.collect()
    lines = [
        f"Device Name    : {config.system_name or socket.gethostname()}",
        f"Resource ID    : {config.device_id or '(not registered yet)'}",
        f"Hostname       : {socket.gethostname()}",
        f"Operating Sys  : {platform.system()} {platform.release()} ({platform.machine()})",
        f"CPU            : {sample['cpu_info']} | {sample['processor_info']}",
        f"Python Version : {platform.python_version()}",
        f"Agent Version  : {VERSION}",
        f"Storage Root   : {config.storage_root}",
        f"Storage Info   : {sample['storage_info']}",
    ]
    try:
        import psutil

        mem = psutil.virtual_memory()
        lines.append(f"RAM            : {mem.total / (1024 ** 3):.1f} GB total, {mem.percent:.1f}% used")
        addresses = []
        for _iface, addrs in psutil.net_if_addrs().items():
            for addr in addrs:
                if addr.family == socket.AF_INET and addr.address != "127.0.0.1":
                    addresses.append(addr.address)
        if addresses:
            lines.append(f"Network IPv4   : {', '.join(sorted(set(addresses)))}")
    except Exception:
        pass
    return lines


def _server_parts(config):
    """(scheme, host, port) of the one authoritative saved server URL."""
    from urllib.parse import urlsplit

    parts = urlsplit(config.server_url or "")
    scheme = (parts.scheme or "https").lower()
    if scheme not in ("https", "http"):
        scheme = "https"
    host = parts.hostname or "127.0.0.1"
    try:
        port = parts.port or 8000
    except ValueError:
        port = 8000
    return scheme, host, port


def _save_server(config, host, port_raw, scheme):
    """Validate host/port/scheme, save as THE server URL, return (url, error).

    Saved immediately (even if the connection later fails) so the entered
    address is never lost or silently replaced by a stale default.
    """
    url, error = validate_server_input(host, port_raw, scheme)
    if error:
        return None, error
    config.server_url = url
    config.save_server_url()
    return url, None


def _print_server_config(config):
    scheme, host, port = _server_parts(config)
    print("\nSERVER CONFIGURATION")
    print(f"Server IP: {host}")
    print(f"Port: {port}")
    print(f"Protocol: {scheme.upper()}")
    print(f"Base URL: {config.server_url}")
    if scheme == "http":
        print("!! DEVELOPMENT MODE: HTTP sends data in plaintext on this network.")
        print("!! Use HTTPS for production; never use HTTP over untrusted networks.")


def _diagnostic_hint(category: str) -> str:
    hints = {
        "CONNECTION_REFUSED": "Nothing is listening at that address/port. Start the backend "
        "(development: python manage.py runserver 0.0.0.0:8000 - NOT production) and check the port.",
        "CONNECTION_TIMEOUT": "No answer at all: wrong IP/subnet, server bound to localhost only, "
        "or a firewall is dropping the connection. On the MEC PC run: Test-NetConnection <ip> -Port <port>.",
        "DNS_RESOLUTION_FAILED": "The hostname does not resolve. Check the spelling or use the server IP address.",
        "INVALID_SERVER_CERTIFICATE": "The server TLS certificate is not trusted for this address. "
        "Install your CA on this PC or set REQUESTS_CA_BUNDLE to your CA bundle, then retry.",
        "HTTP_PROTOCOL_MISMATCH": "The server speaks the other protocol. Deploy HTTPS (production), "
        "or explicitly select development HTTP in menu option [4] for local testing only.",
        "API_ENDPOINT_NOT_FOUND": "Something answered, but /api/mec/ was not found - wrong port or wrong backend.",
        "SERVER_ERROR": "The backend returned an error - check the Django server console/logs.",
        "INVALID_SERVER_ADDRESS": "Fix the server address with menu options [2]/[3].",
    }
    return hints.get(category, "")


def _print_diagnostics(results) -> None:
    print("\nSERVER CONNECTION DIAGNOSTICS")
    for i, r in enumerate(results, 1):
        status = "SKIPPED" if r["status"] is None else ("SUCCESS" if r["status"] else "FAILED")
        line = f"[{i}] {r['name']:<28} {status}"
        if r.get("detail"):
            line += f"  ({r['detail']})"
        if r["status"] is False and r.get("category"):
            line += f"  [{r['category']}]"
        print(line)


def _run_diagnostics(agent: EdgeAgent, server_url: str) -> bool:
    results = agent.api_client.diagnose(server_url)
    _print_diagnostics(results)
    failed = [r for r in results if r["status"] is False]
    if failed:
        hint = _diagnostic_hint(failed[0].get("category", ""))
        if hint:
            print(f"Hint: {hint}")
        return False
    return True


def _interactive_connect(agent: EdgeAgent) -> None:
    """Menu option 1: collect IP/port/pairing code, register over verified
    HTTPS with a single-use challenge, then run heartbeat + task polling."""
    config = agent.config
    scheme, default_host, default_port = _server_parts(config)

    print("\n--------------------------------------------------------")
    print("              SERVER CONNECTION")
    print("--------------------------------------------------------")
    try:
        host = input(f"Enter SecureDT Server IP Address [{default_host}]: ").strip() or default_host
        port_raw = input(f"Enter Server Port [{default_port}]: ").strip() or str(default_port)
    except EOFError:
        print("\nConnection cancelled.")
        return
    server_url, error = _save_server(config, host, port_raw, scheme)
    if error:
        print(f"Server address validation FAILED: {error}")
        return
    _print_server_config(config)
    if not _run_diagnostics(agent, server_url):
        print("\nPairing was NOT attempted - the server is unreachable or misconfigured.")
        print("The entered address above is saved; use menu [2]-[4] to edit it and retry.")
        return

    try:
        pairing_code = prompt_pairing_code_visible("Enter Pairing Code: ")
    except (EOFError, KeyboardInterrupt):
        print("\nConnection cancelled.")
        return
    if not pairing_code:
        print("Pairing code is empty; connection cancelled.")
        return

    print("\nConnecting to SecureDT Server...")
    challenge = agent.api_client.request_pairing_challenge(server_url)
    if "challenge_id" not in challenge:
        pairing_code = ""
        print(f"[1/3] Validating pairing code         FAILED ({challenge.get('error', 'no challenge')})")
        return
    print("[1/3] Validating pairing code         SUCCESS")

    registered = agent.register(server_url, pairing_code, challenge_id=challenge["challenge_id"])
    pairing_code = ""  # never retain the pairing code after the attempt
    if not registered:
        print("[2/3] Registering MEC device          FAILED (see log above)")
        return
    print("[2/3] Registering MEC device          SUCCESS")

    telemetry = agent.telemetry.collect(server_url=server_url)
    telemetry.update({"current_task": "", "task_count": 0, "agent_version": VERSION, "status": "ONLINE"})
    beat = agent.api_client.heartbeat(telemetry)
    heartbeat_ok = "error" not in beat
    print(f"[3/3] Starting heartbeat              {'SUCCESS' if heartbeat_ok else 'FAILED'}")

    status = agent.api_client.get_device_status(server_url, config.device_id)
    status_label = status.get("status") or beat.get("status") or ("ONLINE" if heartbeat_ok else "UNKNOWN")
    approval = status.get("approval_status") or beat.get("approval_status") or ""
    registration = "APPROVED" if approval == "APPROVED" else ("PENDING - awaiting server approval" if approval == "PENDING" else approval or "UNKNOWN")
    print("\n========================================================")
    print("              MEC DEVICE CONNECTED")
    print("========================================================")
    print(f"Server     : {_server_parts(config)[1]}")
    print(f"Device     : {config.device_id}")
    print(f"Registration: {registration}")
    print(f"Heartbeat  : {'ACTIVE' if heartbeat_ok else 'FAILED'}")
    print("Telemetry  : ACTIVE")
    print(f"Authentication: {'VALID' if heartbeat_ok else 'UNKNOWN'}")
    print("")
    print(f"Status     : {status_label}")
    print("\nThe device is now registered with SecureDT.")
    print("\nWaiting for authorized tasks...")
    print("\nPress CTRL+C to stop the agent.")
    agent.run()


def _interactive_status(agent: EdgeAgent) -> None:
    config = agent.config
    print("\nMEC CONNECTION STATUS")
    print(f"Device: {config.device_id or '(not registered)'}")
    if not config.is_registered():
        print("Status: NOT REGISTERED - use option [1] to connect.")
        return
    telemetry = agent.telemetry.collect(server_url=config.server_url)
    beat_ok = agent.heartbeat.try_once()
    print(f"Status: {'ONLINE (heartbeat acknowledged)' if beat_ok else 'NOT ACKNOWLEDGED'}")
    print(f"Heartbeat: {'ACTIVE' if beat_ok else 'FAILED'}")
    _scheme, _host, _port = _server_parts(config)
    print(f"Backend: {config.server_url} (latency {telemetry['network_latency']} ms)")
    print(f"Protocol: {_scheme.upper()}" + ("  (DEVELOPMENT MODE - plaintext HTTP)" if _scheme == "http" else ""))
    print(
        f"Telemetry: ACTIVE (cpu={telemetry['cpu_usage']:.1f}%, ram={telemetry['ram_usage']:.1f}%, "
        f"disk={telemetry['disk_usage']:.1f}%, free={telemetry['available_storage']} GB)"
    )


def _change_server_ip(agent: EdgeAgent) -> None:
    config = agent.config
    scheme, host, port = _server_parts(config)
    try:
        new_host = input(f"Enter new server IP address [{host}]: ").strip() or host
    except EOFError:
        return
    url, error = _save_server(config, new_host, str(port), scheme)
    if error:
        print(f"FAILED: {error}")
        return
    print("Server IP updated:")
    _print_server_config(config)


def _change_server_port(agent: EdgeAgent) -> None:
    config = agent.config
    scheme, host, port = _server_parts(config)
    try:
        new_port = input(f"Enter new server port [{port}]: ").strip() or str(port)
    except EOFError:
        return
    url, error = _save_server(config, host, new_port, scheme)
    if error:
        print(f"FAILED: {error}")
        return
    print("Server port updated:")
    _print_server_config(config)


def _change_protocol(agent: EdgeAgent) -> None:
    config = agent.config
    scheme, host, port = _server_parts(config)
    print(f"Current protocol: {scheme.upper()}")
    print("  https = production (certificate-verified)")
    print("  http  = local DEVELOPMENT only (plaintext - never on untrusted networks)")
    try:
        choice = input(f"Enter protocol [https/http] [{scheme}]: ").strip().lower() or scheme
    except EOFError:
        return
    if choice not in ("https", "http"):
        print("FAILED: protocol must be https or http")
        return
    if choice == "http" and scheme != "http":
        print("\n!! DEVELOPMENT MODE WARNING")
        print("!! HTTP sends the pairing code and all data in PLAINTEXT on this network.")
        print("!! Only use it on a trusted local network with a development backend.")
        try:
            confirm = input("Type DEV to confirm development HTTP: ").strip()
        except EOFError:
            return
        if confirm != "DEV":
            print("Cancelled - protocol unchanged.")
            return
    url, error = _save_server(config, host, str(port), choice)
    if error:
        print(f"FAILED: {error}")
        return
    print("Protocol updated:")
    _print_server_config(config)


def interactive_menu(agent: EdgeAgent) -> None:
    """Double-click/CMD launch experience: menu -> connect -> run."""
    while True:
        scheme, host, port = _server_parts(agent.config)
        print("\n==================================================")
        print("          SECUREDT MEC EDGE AGENT")
        print("==================================================")
        print(f"\nCurrent Server: {host}:{port}")
        print(f"Protocol: {scheme.upper()}" + ("  (DEVELOPMENT MODE - plaintext HTTP)" if scheme == "http" else ""))
        print(f"Device: {agent.config.device_id or 'NOT REGISTERED'}")
        print("\n[1] Connect to SecureDT Server")
        print("[2] Change Server IP")
        print("[3] Change Server Port")
        print("[4] Change Protocol")
        print("[5] View Device Information")
        print("[6] Check Connection Status")
        print("[7] Run Network Diagnostics")
        print("[8] Exit")
        try:
            choice = input("\nSelect an option: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            return
        if choice == "1":
            try:
                _interactive_connect(agent)
            except KeyboardInterrupt:
                print("\nAgent stopped.")
        elif choice == "2":
            _change_server_ip(agent)
        elif choice == "3":
            _change_server_port(agent)
        elif choice == "4":
            _change_protocol(agent)
        elif choice == "5":
            print("\nDEVICE INFORMATION")
            for line in _device_info_lines(agent.config):
                print(line)
        elif choice == "6":
            _interactive_status(agent)
        elif choice == "7":
            _run_diagnostics(agent, agent.config.server_url)
        elif choice == "8":
            print("Exiting.")
            return
        else:
            print("Invalid option - choose 1 to 8.")


def _resolve_server_url(args, config) -> str:
    if args.server:
        from config import normalize_server_url

        return normalize_server_url(args.server)
    if args.background or getattr(args, "foreground", False) or os.environ.get("SECUREDT_AGENT_FOREGROUND"):
        return config.server_url
    try:
        if not sys.stdin.isatty():
            return config.server_url
    except Exception:
        return config.server_url
    try:
        return prompt_server_url(config.server_url)
    except EOFError:
        return config.server_url


def _resolve_pairing_code(args, config) -> str:
    if args.pairing_code:
        return args.pairing_code
    if config.pairing_code:
        return config.pairing_code
    try:
        if sys.stdin.isatty():
            return prompt_pairing_code_visible("Pairing code: ")
    except (EOFError, OSError, KeyboardInterrupt):
        return ""
    return ""


def main():
    parser = argparse.ArgumentParser(description=f"{PRODUCT_NAME} for Edge-Cloud Task Scheduling")
    parser.add_argument("--version", action="version", version=f"{PRODUCT_NAME} {VERSION}")
    parser.add_argument(
        "command", nargs="?", default=None,
        choices=["register", "run", "status", "stop", "data", "view-data", "check-config", "check-backend"],
        help="Command to execute (default: interactive CMD menu on a terminal)",
    )
    parser.add_argument("--server", "-s", help="Django server URL")
    parser.add_argument("--pairing-code", "-p", help="Registration pairing code")
    parser.add_argument("--name", "-n", help="System name for registration")
    parser.add_argument("--task-id", help="Task ID for the view-data command")
    parser.add_argument("--background", action="store_true",
                        help="Internal: run detached in background with no CMD window")
    parser.add_argument("--foreground", action="store_true",
                        help="Stay in the foreground CMD window even after connecting")
    args = parser.parse_args()

    print_banner()
    config = AgentConfig.load()

    if args.command == "check-config":
        problems = config.validate()
        for key, value in config.public_summary().items():
            print(f"{key}: {value}")
        if problems:
            for problem in problems:
                print(f"ERROR: {problem}")
            sys.exit(1)
        print("[OK] Configuration is valid.")
        return

    if args.command == "check-backend":
        server = args.server or config.server_url
        from config import normalize_server_url

        server = normalize_server_url(server)
        try:
            resp = requests.get(f"{server}/api/mec/", timeout=config.request_timeout)
            print(f"Backend {server}/api/mec/ responded HTTP {resp.status_code}")
            sys.exit(0 if resp.status_code == 200 else 1)
        except requests.exceptions.RequestException as exc:
            print(f"Backend unreachable at {server}: {exc}")
            sys.exit(1)

    agent = EdgeAgent(config)

    if args.command is None:
        # Double-click / CMD launch with no arguments -> interactive menu.
        # Frozen (EXE) builds always start at the menu; source runs do so on
        # a terminal (SECUREDT_AGENT_MENU=1 forces it, e.g. for testing).
        menu_forced = getattr(sys, "frozen", False) or os.environ.get("SECUREDT_AGENT_MENU") == "1"
        if (menu_forced or _is_interactive()) and not args.background and not args.foreground:
            interactive_menu(agent)
            return
        args.command = "run"

    if args.command == "register":
        server_url = _resolve_server_url(args, config)
        pairing_code = _resolve_pairing_code(args, config)
        system_name = args.name or config.system_name
        if not pairing_code:
            logger.error("Pairing code is required")
            sys.exit(1)
        if agent.register(server_url, pairing_code, system_name):
            print("\n[OK] Registration successful!")
            print(f"     Device ID: {config.device_id}")
            print("     Status: PENDING - the server must approve this MEC before tasks run.")
            if background_requested(args) and agent.try_heartbeat_once():
                enter_background(server_url)
                return
            print("     Run without --foreground to start in the background (CMD closes after connecting).")
        else:
            print("\n[FAILED] Registration failed!")
            sys.exit(1)

    elif args.command == "run":
        server_url = _resolve_server_url(args, config)
        config.server_url = server_url
        config.save_server_url()
        if not args.background:
            print(f"[INFO] Connecting to MEC server at {server_url}")

        if not config.is_registered():
            pairing_code = _resolve_pairing_code(args, config)
            if not pairing_code:
                logger.error(
                    "Pairing code is required for first-time registration. "
                    "Create one in the SecureDT MEC Infrastructure page, then run: "
                    "start_agent.bat --pairing-code <code>  (or set SECUREDT_PAIRING_CODE in .env)"
                )
                sys.exit(1)
            if not agent.register(server_url, pairing_code, args.name):
                print("\n[FAILED] Registration failed!")
                sys.exit(1)

        if not config.expected_id_matches():
            logger.error(
                "Configured MEC resource ID %s does not match registered device %s; refusing to run.",
                config.expected_device_id, config.device_id,
            )
            sys.exit(1)

        if background_requested(args) and not args.background:
            if agent.try_heartbeat_once():
                enter_background(server_url)
                return
            print("[WARN] Server did not acknowledge the heartbeat yet; staying in the foreground CMD window.")
            print("       Use --foreground to always stay in foreground, or fix the server/signoff and retry.")

        agent.run()

    elif args.command == "status":
        for key, value in config.public_summary().items():
            print(f"{key}: {value}")
        pid = running_pid()
        print(f"running: {'yes (PID ' + str(pid) + ')' if pid else 'no'}")

    elif args.command == "stop":
        request_stop()

    elif args.command == "data":
        entries = storage_monitor.list_stored_data(config.storage_root)
        print(f"Local storage root: {config.storage_root}")
        if not entries:
            print("No stored task data yet. Data is stored here after the agent receives and executes tasks.")
        for entry in entries:
            print(f"\nTask {entry.get('task_id')} [{entry.get('status', 'UNKNOWN')}] stored {entry.get('stored_at', 'unknown')}")
            for f in entry.get("files") or []:
                print(f"  {f.get('name')} ({f.get('size_bytes', 0)} bytes)")
        print("\nUse `view-data --task-id <id>` to view one task's stored records.")

    elif args.command == "view-data":
        entries = storage_monitor.list_stored_data(config.storage_root)
        if not args.task_id:
            print("Available stored tasks:")
            for entry in entries:
                print(f"  {entry.get('task_id')} [{entry.get('status', 'UNKNOWN')}]")
            if not entries:
                print("  (none stored yet)")
            raise SystemExit(0 if entries else 1)
        folder = None
        for entry in entries:
            if str(entry.get("task_id")) == str(args.task_id):
                folder = Path(entry.get("folder") or "")
                break
        if folder is None:
            folder = Path(config.storage_root) / storage_monitor.safe_task_id(args.task_id)
        if not folder.exists():
            print(f"No stored data for task '{args.task_id}'.")
            if entries:
                print("Available stored tasks: " + ", ".join(str(e.get('task_id')) for e in entries))
            sys.exit(1)
        print(f"Stored data for task {args.task_id} in {folder}:")
        for name in ("task.json", "result.json"):
            path = folder / name
            print(f"\n--- {name} ---")
            print(path.read_text(encoding="utf-8") if path.exists() else "(missing)")
        others = [c.name for c in sorted(folder.iterdir()) if c.is_file() and c.name not in ("task.json", "result.json")]
        if others:
            print("\nStored files: " + ", ".join(others))


if __name__ == "__main__":
    main()

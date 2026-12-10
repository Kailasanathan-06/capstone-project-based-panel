"""SecureDT MEC Edge Agent - interactive CMD client.

Flow
  1. Server connection (IP / port / HTTPS or explicit HTTP)
  2. Five checks: address, connectivity, backend health, MEC API, pairing session
  3. Visible one-time pairing-code entry (never stored or logged)
  4. Registration block: assigned MEC device ID, registration + approval status
  5. Verified heartbeat / telemetry / dataset task processing

Every value shown comes from this host or the server; nothing is hard-coded or
invented. TLS certificates are always verified (agent_modules/security.py).
"""

import argparse
import logging
import os
import platform
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from config import CONFIG_FILE, AgentConfig
from version import PRODUCT_NAME, VERSION
from agent_modules import network_monitor, storage
from agent_modules.api_client import ApiClient
from agent_modules.connection import (
    TOTAL_STEPS,
    interface_summary,
    local_ipv4_networks,
    run_connection_checks,
)
from agent_modules.heartbeat import HeartbeatLoop
from agent_modules.logging_config import setup_logging
from agent_modules.pairing import MAX_ATTEMPTS, normalize_code, prompt_visible
from agent_modules.registration import register_device, validate_server_input
from agent_modules.task_client import TaskExecutor, TaskPoller
from agent_modules.telemetry import TelemetryCollector

RULE = "=" * 64
THIN = "-" * 64
OK = "[ OK ]"
FAIL = "[FAIL]"
SKIP = "[SKIP]"


def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")


def _server_parts(server_url):
    parts = urlsplit(server_url or "")
    scheme = (parts.scheme or "").lower()
    host = parts.hostname or ""
    try:
        port = parts.port
        if port is None:
            port = 443 if scheme == "https" else 80
    except ValueError:
        port = None
    return scheme, host, port


def _is_loopback(host):
    return (host or "").lower() in ("127.0.0.1", "localhost", "::1", "0.0.0.0")


class AgentApp:
    def __init__(self, config: AgentConfig, logger):
        self.config = config
        self.logger = logger
        self.api_client = ApiClient(config, logger)
        self.telemetry = TelemetryCollector(storage_root=config.storage_root, logger=logger)
        self.executor = TaskExecutor(config, self.api_client, logger)
        self.heartbeat = HeartbeatLoop(
            config, self.api_client, self.telemetry, self.executor, logger, config.agent_version
        )
        self.poller = TaskPoller(config, self.api_client, self.executor, logger)
        self.status = "NOT_CONFIGURED"
        self.approval = ""
        self.last_heartbeat = None

    # -- presentation -----------------------------------------------------
    def header(self):
        print(RULE)
        print(f"  {PRODUCT_NAME}")
        print("  Medical Image Processing Node")
        print(f"  Version {VERSION:<24} Powered by SecureDT")
        print(RULE)

    def server_panel(self):
        scheme, host, port = _server_parts(self.config.server_url)
        if not host or (self.status == "NOT_CONFIGURED"):
            ip_display, port_display, proto_display = "(not configured)", "-", "-"
            status_display = "Not configured"
        else:
            ip_display = host
            port_display = str(port) if port else "-"
            proto_display = "HTTPS" if scheme == "https" else "HTTP"
            if self.status == "CONNECTED":
                status_display = "Connected (heartbeat verified)"
            elif self.status == "AWAITING_APPROVAL":
                status_display = "Registered - awaiting server approval"
            else:
                status_display = "Not connected"
        print("SERVER CONNECTION")
        print(THIN)
        print(f"  IP Address : {ip_display}")
        print(f"  Port       : {port_display}")
        print(f"  Protocol   : {proto_display}")
        print(f"  Status     : {status_display}")
        if host and host not in ("(not configured)",) and not _is_loopback(host):
            if not self._host_on_local_subnet(host):
                print("  [!] Server is not on a local subnet - network changed, or a VPN")
                print("      (e.g. the vgate0 tunnel) may be routing this traffic.")
        print(THIN)
        print()

    @staticmethod
    def _host_on_local_subnet(host):
        import ipaddress

        try:
            target = ipaddress.ip_address(host)
        except ValueError:
            return True  # hostname: resolution is checked during Connect
        return any(target in net for _name, _ip, _mask, net in local_ipv4_networks())

    def menu(self):
        print("[1] Connect to Server")
        print("[2] Change Server Address")
        print("[3] Network Diagnostics")
        print("[4] Device Information")
        print("[5] Exit")
        print()

    # -- helpers ----------------------------------------------------------
    def tail(self):
        input("\nPress Enter to return to the menu... ")

    def _server_is_unset(self):
        _, host, _ = _server_parts(self.config.server_url)
        return (not host) or (_is_loopback(host) and not self.config.is_registered())

    def _heartbeat_payload(self):
        data = self.telemetry.collect(server_url=self.config.server_url)
        current = self.executor.current_task
        data["current_task"] = current.get("task_id", "") if current else ""
        data["task_count"] = 1 if current else 0
        data["agent_version"] = self.config.agent_version
        data["status"] = "ONLINE"
        return data

    def _verify_and_show(self):
        """Send one real heartbeat and print the registration block."""
        result = self.api_client.heartbeat(self._heartbeat_payload())
        if "error" in result:
            self.status = "NOT_CONNECTED"
            print(f"\n  {FAIL} Device verification failed: {result['error']}")
            return False
        self.last_heartbeat = datetime.now()
        approved = bool(result.get("approved"))
        self.approval = result.get("approval_status", "PENDING")
        self.status = "CONNECTED" if approved else "AWAITING_APPROVAL"
        self.registration_block(approved=approved, verified=True)
        return True

    def registration_block(self, approved=None, verified=True):
        if approved is None:
            approved = self.approval == "APPROVED"
        print()
        print("REGISTRATION")
        print(THIN)
        print(f"  Device ID            : {self.config.device_id or '-'}")
        print(f"  Registration Status  : {'REGISTERED' if self.config.is_registered() else 'NOT REGISTERED'}")
        print(f"  Approval Status      : {'APPROVED' if approved else 'PENDING APPROVAL'}")
        print(f"  Auth Token           : {'VERIFIED' if verified else 'NOT VERIFIED'}")
        print(f"  Server               : {self.config.server_url}")
        if self.last_heartbeat:
            print(f"  Last Heartbeat       : {self.last_heartbeat.strftime('%Y-%m-%d %H:%M:%S')} (acknowledged)")
        print(THIN)
        if not approved:
            print("  [!] Awaiting approval in the SecureDT MEC Infrastructure panel.")
        print()

    # -- option 1: connect -------------------------------------------------
    def _run_checks(self):
        def progress(result):
            if result["skipped"]:
                label = SKIP
            elif result["ok"] and result["warn"]:
                label = "[WARN]"
            elif result["ok"]:
                label = OK
            else:
                label = FAIL
            name = result["name"]
            dots = "." * max(3, 48 - len(name))
            print(f"  [{result['step']}/{TOTAL_STEPS}] {name} {dots} {label}")
            for line in str(result.get("detail") or "").splitlines():
                if line.strip():
                    print(f"         {line}")
        return run_connection_checks(self.api_client, self.config.server_url, progress=progress)

    def _connection_failed_menu(self, report):
        scheme, host, port = _server_parts(self.config.server_url)
        target = f"{host}:{port}" if host and port else (self.config.server_url or "(not set)")
        category = report.error_category or "CONNECTION_FAILED"
        print()
        print("CONNECTION FAILED")
        print(THIN)
        print(f"  Server: {target}")
        print(f"  Error : {category}")
        failing = report.failing_step
        if failing and failing.get("detail"):
            print(f"  Detail: {failing['detail'].splitlines()[-1]}")
        print(THIN)
        print("  Check:")
        print("  1. Is Django running?")
        print("  2. Is the server IP correct?")
        print("  3. Is Django listening on 0.0.0.0?  (python manage.py runserver 0.0.0.0:8000)")
        print("  4. Is port 8000 accessible?  (netstat -ano | findstr :8000)")
        print("  5. Are both computers on the same reachable network? (VPN/split tunnel?)")
        print("  6. Is Windows Firewall allowing the connection? (Private/Public profile)")
        print()
        print("  [1] Retry   [2] Change Server IP   [3] Change Port   [4] Run Diagnostics   [5] Exit")
        try:
            choice = input("  Select: ").strip()
        except (EOFError, KeyboardInterrupt):
            return "exit"
        return {"1": "retry", "2": "server", "3": "server", "4": "diagnostics", "5": "exit"}.get(choice, "retry")

    def connect_flow(self):
        clear_screen()
        self.header()
        print()
        print("CONNECT TO SERVER")
        print(THIN)

        if self._server_is_unset():
            print("  No production server configured yet.")
            if not self.change_server_flow(embedded=True):
                return

        while True:
            scheme, host, port = _server_parts(self.config.server_url)
            device_name = self.config.system_name or socket.gethostname()
            print(f"  Server       : {self.config.server_url}")
            print(f"  Device Name  : {device_name}")
            print(THIN)
            print()

            report = self._run_checks()
            if report.ok:
                break

            action = self._connection_failed_menu(report)
            if action == "exit":
                return
            if action == "diagnostics":
                self.diagnostics_flow()
            elif action == "server":
                if not self.change_server_flow(embedded=True):
                    return
            clear_screen()
            self.header()
            print()
            print("CONNECT TO SERVER")
            print(THIN)

        print()
        already = self.config.is_registered()
        if already and self._verify_and_show():
            self.monitoring_flow()
            return

        if already:
            print("  Existing credentials were rejected by the server. Re-pairing is required.")

        if not self._pairing_flow():
            self.tail()
            return
        self.monitoring_flow()

    def _pairing_flow(self):
        device_name = self.config.system_name or socket.gethostname()
        print(f"  Device Name  : {device_name}")
        print(THIN)
        print("  Enter the one-time pairing code shown on the SecureDT dashboard.")
        print("  The code is valid for a short time and can be used only once.")
        print()
        for attempt in range(1, MAX_ATTEMPTS + 1):
            # The server consumes one challenge per registration attempt (even
            # a rejected one), so fetch a fresh single-use challenge each time.
            challenge = self.api_client.request_pairing_challenge(self.config.server_url)
            if "error" in challenge:
                print(f"  {FAIL} Could not prepare pairing session: {challenge['error']}")
                return False
            code = prompt_visible(attempt)
            if not code:
                print("  No code entered.")
                continue
            ok = register_device(
                self.config, self.api_client, self.logger,
                self.config.server_url, code, device_name,
                challenge_id=challenge.get("challenge_id", ""),
            )
            if ok:
                self._verify_and_show()
                return True
            print(f"  {FAIL} Pairing rejected: check the code, its expiry, and the server dashboard.")
        print(f"\n  {FAIL} Pairing failed after {MAX_ATTEMPTS} attempts.")
        return False

    # -- option 2: change server ------------------------------------------
    def change_server_flow(self, embedded=False):
        if not embedded:
            clear_screen()
            self.header()
            print()
            print("CHANGE SERVER ADDRESS")
            print(THIN)
        scheme, host, port = _server_parts(self.config.server_url)
        default_host = host if host and not _is_loopback(host) else ""
        default_port = str(port) if port else "8000"
        while True:
            try:
                raw_host = input(f"  Server IP or hostname [{default_host or 'required'}]: ").strip() or default_host
                if not raw_host:
                    print("  A server IP or hostname is required.")
                    continue
                raw_port = input(f"  Server port [{default_port}]: ").strip() or default_port
                proto = input("  Protocol - [1] HTTPS (recommended)  [2] HTTP (LAN dev only) [1]: ").strip() or "1"
            except (EOFError, KeyboardInterrupt):
                return False
            scheme = "http" if proto == "2" else "https"
            base_url, error = validate_server_input(raw_host, raw_port, scheme)
            if error:
                print(f"  {FAIL} {error}")
                continue
            if scheme == "http":
                print("  [!] Plaintext HTTP selected - use only on a trusted LAN/development host.")
            self.config.server_url = base_url
            self.config.save_server_url()
            self.status = "NOT_CONNECTED"
            self.approval = ""
            print(f"  {OK} Server saved: {base_url}")
            break
        if embedded:
            print()
            return True
        self.tail()
        return True

    # -- option 3: diagnostics --------------------------------------------
    def diagnostics_flow(self):
        clear_screen()
        self.header()
        print()
        print("NETWORK DIAGNOSTICS")
        print(THIN)
        print(f"  Target: {self.config.server_url}")
        print(THIN)
        print("  Local IPv4 interfaces:")
        for line in interface_summary().split(", "):
            print(f"    {line}")
        print(THIN)
        results = self.api_client.diagnose(self.config.server_url)
        for item in results:
            status = item.get("status")
            mark = OK if status is True else (SKIP if status is None else FAIL)
            print(f"  {item['name']:<26} {mark}")
            if item.get("detail"):
                print(f"       {item['detail']}")
            if item.get("category"):
                print(f"       category: {item['category']}")
        print()
        if all(item.get("status") is True for item in results):
            print("  All checks passed.")
        else:
            print("  Some checks failed - see details above.")
        self.tail()

    # -- option 4: device info --------------------------------------------
    def device_info_flow(self):
        clear_screen()
        self.header()
        print()
        print("DEVICE INFORMATION")
        print(THIN)
        print(f"  Hostname        : {socket.gethostname()}")
        print(f"  Operating System: {platform.system()} {platform.release()} ({platform.version()})")
        print(f"  Architecture    : {platform.machine()}")
        print(f"  Python          : {platform.python_version()}")
        print(f"  Agent Version   : {VERSION}")
        print(f"  Device ID       : {self.config.device_id or '(not registered)'}")
        try:
            import psutil
            print(f"  CPU Cores       : {psutil.cpu_count(logical=False)} physical / {psutil.cpu_count()} logical")
            print(f"  CPU Usage       : {psutil.cpu_percent(interval=0.3):.1f}%")
            mem = psutil.virtual_memory()
            print(f"  RAM             : {mem.used / (1024**3):.1f} GB / {mem.total / (1024**3):.1f} GB ({mem.percent:.1f}%)")
            boot = datetime.fromtimestamp(psutil.boot_time())
            print(f"  System Uptime   : {str(datetime.now() - boot).split('.')[0]}")
        except Exception:
            print("  CPU / RAM       : unavailable (psutil not installed)")
        usage = storage.disk_usage_for(self.config.storage_root)
        print(f"  Storage Root    : {self.config.storage_root}")
        print(f"  Storage Free    : {usage['available_storage_gb']} GB / {usage['total_storage_gb']} GB")
        try:
            _, _, addresses = socket.gethostbyname_ex(socket.gethostname())
            local_ips = ", ".join(sorted(set(addresses))) or "(none)"
        except Exception:
            local_ips = "(unknown)"
        print(f"  Local IP(s)     : {local_ips}")
        scheme, host, port = _server_parts(self.config.server_url)
        if host:
            latency = network_monitor.measure_latency_ms(self.config.server_url)
            reachable = "reachable" if network_monitor.is_reachable(self.config.server_url) else "unreachable"
            print(f"  Server Latency  : {latency if latency is not None else 'n/a'} ms ({reachable})")
        print(THIN)
        self.tail()

    # -- registration monitoring loop -------------------------------------
    def monitoring_flow(self):
        clear_screen()
        self.header()
        print()
        print("CONNECTED - MONITORING")
        print(THIN)
        if self.status == "AWAITING_APPROVAL":
            print("  Device is registered. Heartbeats are being sent.")
            print("  Waiting for server approval before dataset tasks are assigned.")
        else:
            print("  Heartbeat and dataset task polling are running.")
        print("  Press Ctrl+C to stop and return to the main menu.")
        print(THIN)

        stop_event = threading.Event()
        self.heartbeat.start(stop_event)
        self.poller.start(stop_event)
        try:
            while not stop_event.is_set():
                time.sleep(3)
                age = "-"
                if self.heartbeat.last_heartbeat_at:
                    age = f"{int(time.time() - self.heartbeat.last_heartbeat_at)}s ago"
                current = self.executor.current_task
                task_id = current.get("task_id") if current else "-"
                approval = "APPROVED" if self.status == "CONNECTED" else self.approval or "PENDING"
                sys.stdout.write(
                    f"\r  heartbeat: {age:<10} failures: {self.heartbeat.failures:<3} "
                    f"approval: {approval:<8} task: {task_id:<24}"
                )
                sys.stdout.flush()
        except KeyboardInterrupt:
            print("\n\n  Stopping heartbeat and task polling...")
        finally:
            stop_event.set()
            for worker in (self.heartbeat.thread, self.poller.thread):
                if worker and worker.is_alive():
                    worker.join(timeout=5)
        print("  Stopped. Returning to menu.")
        time.sleep(1)

    # -- main interactive loop --------------------------------------------
    def run(self):
        while True:
            clear_screen()
            self.header()
            print()
            self.server_panel()
            self.menu()
            try:
                choice = input("Select option: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nExiting.")
                return 0
            if choice == "1":
                self.connect_flow()
            elif choice == "2":
                self.change_server_flow()
            elif choice == "3":
                self.diagnostics_flow()
            elif choice == "4":
                self.device_info_flow()
            elif choice == "5":
                print("Goodbye.")
                return 0
            else:
                print("  Invalid option. Enter 1-5.")
                time.sleep(1)


# ---------------------------------------------------------------------------
# Headless / scheduled mode (no menu; for service or frozen autostart)
# ---------------------------------------------------------------------------
def run_headless(app: AgentApp, args) -> int:
    if args.server:
        scheme = (args.protocol or "https").lower()
        base_url, error = validate_server_input(args.server, args.port or 8000, scheme)
        if error:
            print(f"{FAIL} {error}")
            return 2
        app.config.server_url = base_url
        app.config.save_server_url()

    if app._server_is_unset():
        _, host, _ = _server_parts(app.config.server_url)
        if not host:
            print(f"{FAIL} No server configured. Use --server <ip> --port <port> --protocol https")
            return 2

    print(f"Server: {app.config.server_url}")
    report = run_connection_checks(app.api_client, app.config.server_url)
    for r in report.results:
        print(f"  [{r['step']}/5] {r['name']}: {'OK' if r['ok'] else 'FAIL'} - {r['detail']}")
    if not report.ok:
        return 2

    pairing_code = args.pairing_code or os.environ.get("SECUREDT_PAIRING_CODE", "")
    if not app.config.is_registered() or pairing_code:
        code = normalize_code(pairing_code)
        if not code:
            print(f"{FAIL} Pairing code required: --pairing-code <code> or SECUREDT_PAIRING_CODE")
            return 2
        if not register_device(
            app.config, app.api_client, app.logger, app.config.server_url, code,
            args.name or app.config.system_name or socket.gethostname(),
            challenge_id=report.challenge.get("challenge_id", ""),
        ):
            return 2

    app._verify_and_show()
    if app.config.is_registered():
        app.monitoring_flow()
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description=f"{PRODUCT_NAME} {VERSION}",
        add_help=True,
    )
    parser.add_argument("--headless", action="store_true", help="run without the interactive menu")
    parser.add_argument("--server", help="server IP or hostname (headless mode)")
    parser.add_argument("--port", help="server port (headless mode)")
    parser.add_argument("--protocol", choices=("https", "http"), help="https (default) or explicit LAN http")
    parser.add_argument("--pairing-code", help="one-time pairing code (headless mode)")
    parser.add_argument("--name", help="device name shown on the dashboard")
    parser.add_argument("--version", action="version", version=f"{PRODUCT_NAME} {VERSION}")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = parse_args(argv)
    interactive = not args.headless and sys.stdin and sys.stdin.isatty()

    config = AgentConfig.load()
    if args.name:
        config.system_name = args.name
    logger = setup_logging(
        device_id=config.device_id,
        console_level=logging.ERROR if interactive else logging.INFO,
    )

    app = AgentApp(config, logger)
    if config.is_registered():
        app.status = "NOT_CONNECTED"

    if interactive:
        return app.run()
    return run_headless(app, args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted.")
        raise SystemExit(130)

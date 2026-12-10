"""Staged connection checks shown to the operator during Connect.

Order (matches the acceptance spec):
  1. Validate server address
  2. Check local network interface / subnet
  3. Test TCP connectivity (bounded retries, short delays)
  4. Check backend health
  5. Verify MEC API
  6. Validate HTTP/HTTPS protocol
  7. Prepare a single-use pairing challenge

Every stage reports a real result from the host/server; nothing is assumed and
success is never printed for a request that did not succeed.
"""

import ipaddress
import socket
import time
from urllib.parse import urlsplit

import requests

from .registration import validate_server_input

STEP_NAMES = (
    "Validating server address",
    "Checking local network interface",
    "Testing TCP connectivity",
    "Checking backend health",
    "Verifying MEC API",
    "Validating protocol",
    "Preparing secure pairing session",
)
TOTAL_STEPS = len(STEP_NAMES)


class ConnectionReport:
    def __init__(self):
        self.results = []
        self.challenge = {}
        self.base_url = ""
        self.host = ""
        self.port = 0
        self.scheme = ""

    @property
    def ok(self):
        return bool(self.results) and all(r["ok"] for r in self.results)

    @property
    def total(self):
        return TOTAL_STEPS

    def add(self, step, ok, detail, skipped=False, warn=False, category=""):
        self.results.append({
            "step": step,
            "name": STEP_NAMES[step - 1],
            "ok": bool(ok),
            "detail": detail,
            "skipped": skipped,
            "warn": bool(warn),
            "category": category,
        })
        return ok

    @property
    def error_category(self):
        for r in self.results:
            if not r["ok"]:
                return r.get("category") or ""
        return ""

    @property
    def failing_step(self):
        for r in self.results:
            if not r["ok"]:
                return r
        return self.results[-1] if self.results else None


# ---------------------------------------------------------------------------
# Local interface helpers (used for the subnet check and diagnostics)
# ---------------------------------------------------------------------------
def local_ipv4_networks():
    """Return [(interface, ip, netmask, network)] for non-loopback IPv4 addrs."""
    networks = []
    try:
        import psutil
    except ImportError:
        return networks
    try:
        for name, addrs in psutil.net_if_addrs().items():
            for addr in addrs:
                if addr.family != socket.AF_INET:
                    continue
                ip = addr.address
                if not ip or ip.startswith("127."):
                    continue
                mask = addr.netmask or "255.255.255.0"
                try:
                    net = ipaddress.ip_network(f"{ip}/{mask}", strict=False)
                except ValueError:
                    continue
                networks.append((name, ip, mask, net))
    except Exception:
        return networks
    return networks


def interface_summary():
    networks = local_ipv4_networks()
    if not networks:
        return "(no non-loopback IPv4 interface detected)"
    return ", ".join(f"{name}: {ip} ({net})" for name, ip, _mask, net in networks)


def _find_subnet(host):
    try:
        target = ipaddress.ip_address(host)
    except ValueError:
        return None
    for name, ip, _mask, net in local_ipv4_networks():
        if target in net:
            return (name, ip, net)
    return None


def _classify_tcp(exc):
    if isinstance(exc, socket.gaierror):
        return "DNS_RESOLUTION_FAILED"
    if isinstance(exc, ConnectionRefusedError):
        return "CONNECTION_REFUSED"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "CONNECTION_TIMEOUT"
    text = str(exc).lower()
    if "timed out" in text:
        return "CONNECTION_TIMEOUT"
    return "CONNECTION_ERROR"


def _classify_ssl(exc):
    msg = str(exc).lower()
    if "certificate verify failed" in msg or "self-signed" in msg or "unable to get local issuer" in msg:
        return "INVALID_SERVER_CERTIFICATE", "TLS certificate verification failed - the server certificate is not trusted"
    if "wrong version" in msg or "unknown protocol" in msg or "packet length too long" in msg or "eof occurred" in msg:
        return "HTTP_PROTOCOL_MISMATCH", "server did not complete a TLS handshake (it is probably plain HTTP)"
    return "INVALID_SERVER_CERTIFICATE", f"TLS handshake failed: {exc}"


def run_connection_checks(api_client, server_url, progress=None) -> ConnectionReport:
    """Run all seven checks with bounded retries; stop early on a hard failure."""
    report = ConnectionReport()

    def emit(step, ok, detail, skipped=False, warn=False, category=""):
        report.add(step, ok, detail, skipped, warn, category)
        if progress:
            progress(report.results[-1])
        return ok

    def skip_rest(from_step, reason):
        for step in range(from_step, TOTAL_STEPS + 1):
            emit(step, False, f"skipped ({reason})", skipped=True)

    parts = urlsplit(server_url or "")
    scheme = (parts.scheme or "https").lower()
    host = parts.hostname or ""
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError:
        port = 0
    report.scheme, report.host, report.port = scheme, host, port

    request_timeout = api_client.config.get("request_timeout", 15)
    connect_timeout = api_client.config.get("connect_timeout", 10)
    max_attempts = max(1, min(3, int(api_client.config.get("tcp_retries", 3))))
    retry_delay = float(api_client.config.get("retry_delay", 1.5))

    # --- 1. address validation -------------------------------------------
    base_url, error = validate_server_input(host, str(port), scheme)
    if error:
        emit(1, False, error, category="INVALID_SERVER_ADDRESS")
        skip_rest(2, "invalid server address")
        return report
    emit(1, True, f"{scheme}://{host}:{port}")
    report.base_url = base_url

    # --- 2. local interface / subnet -------------------------------------
    if host.lower() in ("localhost",):
        emit(2, True, "loopback hostname (local machine only)")
    else:
        try:
            parsed = ipaddress.ip_address(host)
        except ValueError:
            parsed = None
        if parsed is not None and parsed.is_loopback:
            emit(2, True, f"{host} is a loopback address (local machine only)")
        elif parsed is None:
            emit(2, True, f"{host} is a hostname; name resolution is tested in the TCP step")
        else:
            subnet = _find_subnet(host)
            if subnet:
                name, ip, net = subnet
                emit(2, True, f"{host} is on local subnet {net} via {name} (this host {ip})")
            else:
                emit(
                    2, True,
                    f"warning: {host} is not on any local subnet ({interface_summary()}). "
                    "A VPN, different Wi-Fi network, or client isolation may block it.",
                    warn=True,
                )

    # --- 3. TCP connectivity with bounded retries ------------------------
    lines = []
    tcp_ok = False
    category = ""
    for attempt in range(1, max_attempts + 1):
        start = time.perf_counter()
        try:
            with socket.create_connection((host, port), timeout=connect_timeout):
                latency_ms = round((time.perf_counter() - start) * 1000, 1)
            lines.append(f"Attempt {attempt}: SUCCESS ({latency_ms} ms)")
            tcp_ok = True
            break
        except Exception as exc:  # noqa: BLE001 - classified below
            category = _classify_tcp(exc)
            label = {
                "DNS_RESOLUTION_FAILED": f"DNS_RESOLUTION_FAILED ({exc})",
                "CONNECTION_REFUSED": "CONNECTION_REFUSED (nothing listening)",
                "CONNECTION_TIMEOUT": f"TIMEOUT after {connect_timeout:g}s",
            }.get(category, f"ERROR ({exc})")
            lines.append(f"Attempt {attempt}: {label}")
            if attempt < max_attempts:
                time.sleep(retry_delay)
    emit(3, tcp_ok, "\n".join(lines), category=category if not tcp_ok else "")
    if not tcp_ok:
        skip_rest(4, category or "server not reachable")
        return report

    def get(path):
        return api_client.session.get(
            f"{base_url.rstrip('/')}{path}", timeout=request_timeout, allow_redirects=False
        )

    # --- 4. backend health ----------------------------------------------
    redirected_to_https = False
    try:
        resp = get("/api/mec/connected/")
        if resp.status_code == 200:
            emit(4, True, "GET /api/mec/connected/ -> HTTP 200")
        elif resp.status_code in (301, 302, 307, 308):
            location = resp.headers.get("Location", "")
            redirected_to_https = location.startswith("https")
            emit(4, False, f"HTTP {resp.status_code} redirect to {location}", category="HTTP_PROTOCOL_MISMATCH")
            skip_rest(5, "unexpected redirect")
            return report
        else:
            emit(4, False, f"GET /api/mec/connected/ -> HTTP {resp.status_code}", category="SERVER_ERROR")
            skip_rest(5, "backend health failed")
            return report
    except requests.exceptions.SSLError as exc:
        cat, detail = _classify_ssl(exc)
        emit(4, False, detail, category=cat)
        skip_rest(5, "TLS failed")
        return report
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
        emit(4, False, f"no HTTP response: {exc}", category="CONNECTION_TIMEOUT")
        skip_rest(5, "no HTTP response")
        return report
    except requests.exceptions.RequestException as exc:
        emit(4, False, str(exc), category="SERVER_ERROR")
        skip_rest(5, "request failed")
        return report

    # --- 5. MEC API ------------------------------------------------------
    try:
        resp = get("/api/mec/")
        if resp.status_code == 200:
            emit(5, True, "GET /api/mec/ -> HTTP 200")
        elif resp.status_code == 404:
            emit(5, False, "GET /api/mec/ -> HTTP 404 (wrong backend or port?)", category="API_ENDPOINT_NOT_FOUND")
            skip_rest(6, "MEC API not found")
            return report
        else:
            emit(5, False, f"GET /api/mec/ -> HTTP {resp.status_code}", category="SERVER_ERROR")
            skip_rest(6, "MEC API unavailable")
            return report
    except requests.exceptions.SSLError as exc:
        cat, detail = _classify_ssl(exc)
        emit(5, False, detail, category=cat)
        skip_rest(6, "TLS failed")
        return report
    except requests.exceptions.RequestException as exc:
        emit(5, False, str(exc), category="SERVER_ERROR")
        skip_rest(6, "MEC API request failed")
        return report

    # --- 6. protocol validation -----------------------------------------
    if scheme == "https":
        emit(6, True, "HTTPS with verified certificate (TLS validation passed)")
    elif redirected_to_https:
        emit(6, False, "server redirects HTTP to HTTPS; select HTTPS instead", category="HTTP_PROTOCOL_MISMATCH")
        skip_rest(7, "protocol mismatch")
        return report
    else:
        emit(6, True, "HTTP plaintext selected (development / trusted LAN only)", warn=True)

    # --- 7. pairing challenge -------------------------------------------
    challenge = api_client.request_pairing_challenge(base_url)
    if "error" in challenge:
        emit(7, False, challenge["error"], category="PAIRING_SESSION_FAILED")
        return report
    ttl = challenge.get("expires_in_seconds")
    emit(7, True, f"pairing challenge issued{f' (valid {ttl}s)' if ttl else ''}")
    challenge.pop("error", None)
    report.challenge = challenge
    return report

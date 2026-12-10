"""Five-stage connection checks shown to the operator during Connect.

Each stage reports a real result from the host/server; nothing is assumed.
The final stage obtains a single-use pairing challenge that is bound to this
client's source IP and reused for the actual registration call.
"""

import socket
import time
from urllib.parse import urlsplit

import requests

from .registration import validate_server_input

STEP_NAMES = (
    "Validating server address",
    "Testing server connectivity",
    "Checking backend health",
    "Verifying MEC API",
    "Preparing secure pairing session",
)


def _classify_ssl(exc) -> str:
    msg = str(exc).lower()
    if "certificate verify failed" in msg or "self-signed" in msg or "unable to get local issuer" in msg:
        return "TLS certificate verification failed - the server certificate is not trusted"
    if "wrong version" in msg or "unknown protocol" in msg or "packet length too long" in msg or "eof occurred" in msg:
        return "server did not complete a TLS handshake (it is probably plain HTTP)"
    return f"TLS handshake failed: {exc}"


class ConnectionReport:
    def __init__(self):
        self.results = []
        self.challenge = {}
        self.base_url = ""

    @property
    def ok(self):
        return bool(self.results) and all(r["ok"] for r in self.results)

    def add(self, step, ok, detail, skipped=False):
        self.results.append({
            "step": step,
            "name": STEP_NAMES[step - 1],
            "ok": bool(ok),
            "detail": detail,
            "skipped": skipped,
        })
        return ok


def run_connection_checks(api_client, server_url, progress=None) -> ConnectionReport:
    """Run all five checks without retries; stop early on a hard failure."""
    report = ConnectionReport()

    def emit(step, ok, detail, skipped=False):
        report.add(step, ok, detail, skipped)
        if progress:
            progress(report.results[-1])
        return ok

    parts = urlsplit(server_url or "")
    scheme = (parts.scheme or "https").lower()
    host = parts.hostname or ""
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError:
        port = 0
    timeout = api_client.config.get("request_timeout", 15)

    base_url, error = validate_server_input(host, str(port), scheme)
    if error:
        emit(1, False, error)
        for step in range(2, 6):
            emit(step, False, "skipped (invalid server address)", skipped=True)
        return report
    emit(1, True, f"{scheme}://{host}:{port}")
    report.base_url = base_url

    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=5):
            latency_ms = round((time.perf_counter() - start) * 1000, 1)
    except socket.gaierror as exc:
        emit(2, False, f"cannot resolve '{host}': {exc}")
        for step in range(3, 6):
            emit(step, False, "skipped (server not reachable)", skipped=True)
        return report
    except ConnectionRefusedError:
        emit(2, False, f"connection refused by {host}:{port} (nothing listening there)")
        for step in range(3, 6):
            emit(step, False, "skipped (server not reachable)", skipped=True)
        return report
    except (socket.timeout, TimeoutError):
        emit(2, False, f"TCP connect to {host}:{port} timed out after 5s")
        for step in range(3, 6):
            emit(step, False, "skipped (server not reachable)", skipped=True)
        return report
    except OSError as exc:
        emit(2, False, str(exc))
        for step in range(3, 6):
            emit(step, False, "skipped (server not reachable)", skipped=True)
        return report
    emit(2, True, f"TCP connect to {host}:{port} succeeded ({latency_ms} ms)")

    def get(path):
        return api_client.session.get(f"{base_url.rstrip('/')}{path}", timeout=timeout, allow_redirects=False)

    try:
        resp = get("/api/mec/connected/")
        if resp.status_code == 200:
            emit(3, True, "GET /api/mec/connected/ -> HTTP 200")
        elif resp.status_code in (301, 302, 307, 308):
            location = resp.headers.get("Location", "")
            emit(3, False, f"HTTP {resp.status_code} redirect to {location}")
            emit(4, False, "skipped (unexpected redirect)", skipped=True)
            emit(5, False, "skipped (unexpected redirect)", skipped=True)
            return report
        else:
            emit(3, False, f"GET /api/mec/connected/ -> HTTP {resp.status_code}")
            emit(4, False, "skipped (backend health failed)", skipped=True)
            emit(5, False, "skipped (backend health failed)", skipped=True)
            return report
    except requests.exceptions.SSLError as exc:
        detail = _classify_ssl(exc)
        emit(3, False, detail)
        for step in (4, 5):
            emit(step, False, "skipped (TLS failed)", skipped=True)
        return report
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
        emit(3, False, f"no HTTP response: {exc}")
        for step in (4, 5):
            emit(step, False, "skipped (no HTTP response)", skipped=True)
        return report
    except requests.exceptions.RequestException as exc:
        emit(3, False, str(exc))
        for step in (4, 5):
            emit(step, False, "skipped (request failed)", skipped=True)
        return report

    try:
        resp = get("/api/mec/")
        if resp.status_code == 200:
            emit(4, True, "GET /api/mec/ -> HTTP 200")
        elif resp.status_code == 404:
            emit(4, False, "GET /api/mec/ -> HTTP 404 (wrong backend or port?)")
            emit(5, False, "skipped (MEC API not found)", skipped=True)
            return report
        else:
            emit(4, False, f"GET /api/mec/ -> HTTP {resp.status_code}")
            emit(5, False, "skipped (MEC API unavailable)", skipped=True)
            return report
    except requests.exceptions.RequestException as exc:
        emit(4, False, str(exc))
        emit(5, False, "skipped (MEC API request failed)", skipped=True)
        return report

    challenge = api_client.request_pairing_challenge(base_url)
    if "error" in challenge:
        emit(5, False, challenge["error"])
        return report
    ttl = challenge.get("expires_in_seconds")
    emit(5, True, f"pairing challenge issued{f' (valid {ttl}s)' if ttl else ''}")
    challenge.pop("error", None)
    report.challenge = challenge
    return report

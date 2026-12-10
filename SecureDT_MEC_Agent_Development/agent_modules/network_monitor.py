"""Network availability / latency measurement toward the SecureDT backend."""

import socket
import time
from urllib.parse import urlsplit


def server_host_port(server_url: str):
    parts = urlsplit(server_url or "")
    host = parts.hostname or "127.0.0.1"
    try:
        port = parts.port or (443 if parts.scheme == "https" else 8000)
    except ValueError:
        port = 8000
    return host, port


def measure_latency_ms(server_url: str, timeout: float = 3.0):
    """TCP connect time in ms to the backend, or None when unreachable."""
    host, port = server_host_port(server_url)
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return round((time.perf_counter() - start) * 1000.0, 2)
    except OSError:
        return None


def is_reachable(server_url: str, timeout: float = 3.0) -> bool:
    return measure_latency_ms(server_url, timeout=timeout) is not None

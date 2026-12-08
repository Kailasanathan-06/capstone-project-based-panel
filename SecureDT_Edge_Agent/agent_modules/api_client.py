"""Authenticated HTTP client for the SecureDT backend MEC API.

Endpoints (unchanged from the executable agent):
  POST /api/mec/register/                 pairing-code registration
  POST /api/mec/heartbeat/                body credentials (mec_id + auth_token)
  GET  /api/mec/<id>/next-task/           DRF token + X-MEC-ID (approved only)
  GET  /api/mec/<id>/task-file/           DRF token + X-MEC-ID, streams input file
  POST /api/mec/<id>/report-result/       DRF token + X-MEC-ID
TLS verification is always on (agent_modules/security.py).
"""

import hashlib
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional

import requests

from .security import VERIFY_SSL, mec_auth_headers


class ApiClient:
    def __init__(self, config, logger):
        self.config = config
        self.logger = logger
        self.session = requests.Session()
        self.session.verify = VERIFY_SSL

    # -- low level --------------------------------------------------------
    def _request_with_retry(self, method: str, url: str, **kwargs) -> Optional[requests.Response]:
        timeout = kwargs.pop("timeout", self.config.get("request_timeout", 15))
        max_retries = int(self.config.get("max_retries", 5))
        base_delay = float(self.config.get("base_retry_delay", 2))
        max_delay = float(self.config.get("max_retry_delay", 60))
        for attempt in range(max_retries):
            try:
                return self.session.request(method, url, timeout=timeout, **kwargs)
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
                if attempt == max_retries - 1:
                    self.logger.warning("Request to %s failed after %s attempts: %s", url, max_retries, exc)
                    return None
                delay = min(base_delay * (2 ** attempt), max_delay)
                self.logger.warning(
                    "Connection failed (attempt %s/%s), retrying in %.1fs: %s",
                    attempt + 1, max_retries, delay, exc,
                )
                time.sleep(delay)
            except requests.exceptions.RequestException as exc:
                self.logger.error("Request error: %s", exc)
                return None
        return None

    def _url(self, path: str) -> str:
        return f"{self.config.get('server_url').rstrip('/')}{path}"

    # -- server probing ---------------------------------------------------
    def probe_server(self, server_url: str):
        """One verified-TLS GET of /api/mec/. Returns (ok, detail)."""
        try:
            resp = self.session.get(f"{server_url.rstrip('/')}/api/mec/",
                                    timeout=self.config.get("request_timeout", 15))
        except requests.exceptions.SSLError as exc:
            return False, f"TLS certificate verification failed ({exc})"
        except requests.exceptions.ConnectionError as exc:
            return False, f"connection failed ({exc})"
        except requests.exceptions.RequestException as exc:
            return False, f"request failed ({exc})"
        if resp.status_code == 200:
            return True, "HTTP 200"
        return False, f"HTTP {resp.status_code} (not a SecureDT backend?)"

    def request_pairing_challenge(self, server_url: str) -> Dict[str, Any]:
        """Single-use pairing challenge bound to this client's server IP."""
        try:
            resp = self.session.post(f"{server_url.rstrip('/')}/api/mec/pairing-challenge/",
                                     json={}, timeout=self.config.get("request_timeout", 15))
        except requests.exceptions.RequestException as exc:
            return {"error": f"pairing challenge request failed ({exc})"}
        if resp.status_code == 200:
            return resp.json()
        try:
            return {"error": resp.json().get("error", f"HTTP {resp.status_code}")}
        except Exception:
            return {"error": f"pairing challenge failed (HTTP {resp.status_code})"}

    def get_device_status(self, server_url: str, device_id: str) -> Dict[str, Any]:
        try:
            resp = self.session.get(f"{server_url.rstrip('/')}/api/mec/{device_id}/",
                                    timeout=self.config.get("request_timeout", 15))
            if resp.status_code == 200:
                return resp.json()
        except requests.exceptions.RequestException:
            pass
        return {}

    # -- registration -----------------------------------------------------
    def register(self, server_url: str, pairing_code: str, system_name: str = None, agent_version: str = "1.2.0", challenge_id: str = None) -> Dict[str, Any]:
        if challenge_id is None:
            # Backwards-compatible: obtain a challenge when supported; older
            # backends return 404 here and registration proceeds code-only.
            challenge = self.request_pairing_challenge(server_url)
            challenge_id = challenge.get("challenge_id", "")
        data = {
            "pairing_code": pairing_code,
            "challenge_id": challenge_id or "",
            "system_name": system_name or _hostname(),
            "server_url": server_url,
            "agent_version": agent_version,
        }
        response = self._request_with_retry("POST", f"{server_url.rstrip('/')}/api/mec/register/", json=data)
        if response is not None and response.status_code == 201:
            return response.json()
        if response is not None:
            try:
                return {"error": response.json().get("error", "Registration failed")}
            except Exception:
                return {"error": f"Registration failed (HTTP {response.status_code})"}
        return {"error": "Server unreachable"}

    # -- heartbeat --------------------------------------------------------
    def heartbeat(self, telemetry: Dict[str, Any]) -> Dict[str, Any]:
        data = {
            "mec_id": self.config.get("device_id"),
            "auth_token": self.config.get("auth_token"),
            "server_url": self.config.get("server_url"),
            **telemetry,
        }
        response = self._request_with_retry("POST", self._url("/api/mec/heartbeat/"), json=data)
        if response and response.status_code == 200:
            return response.json()
        if response and response.status_code == 401:
            return {"error": "Authentication failed - invalid device or token"}
        return {"error": "Heartbeat failed"}

    def heartbeat_once(self, telemetry: Dict[str, Any]) -> bool:
        """Single heartbeat attempt (no retry loop) used as a connection probe."""
        try:
            data = {
                "mec_id": self.config.get("device_id"),
                "auth_token": self.config.get("auth_token"),
                "server_url": self.config.get("server_url"),
                **telemetry,
            }
            resp = self.session.post(self._url("/api/mec/heartbeat/"), json=data,
                                     timeout=self.config.get("request_timeout", 15))
            return resp.status_code == 200
        except requests.exceptions.RequestException as exc:
            self.logger.warning("Heartbeat probe failed: %s", exc)
            return False

    # -- tasks ------------------------------------------------------------
    def get_next_task(self) -> Optional[Dict[str, Any]]:
        url = self._url(f"/api/mec/{self.config.get('device_id')}/next-task/")
        response = self._request_with_retry("GET", url, headers=mec_auth_headers(self.config))
        if response and response.status_code == 200:
            return response.json().get("task")
        return None

    def report_result(self, task: Dict[str, Any], result: Dict[str, Any]) -> bool:
        url = self._url(f"/api/mec/{self.config.get('device_id')}/report-result/")
        data = {
            "task_id": task.get("task_id"),
            "success": result.get("status") == "COMPLETED",
            "status": result.get("status"),
            "execution_time": result.get("execution_time", 0),
            "cpu_usage": result.get("cpu_usage"),
            "ram_usage": result.get("ram_usage"),
            "network_latency": result.get("network_latency"),
            "estimated_energy": result.get("energy_estimate", 0),
            "result_location": result.get("result_location", ""),
            "output_path": result.get("output_path", ""),
            "output_checksum": result.get("output_checksum", ""),
            "input_checksum": result.get("input_checksum", ""),
            "image_processing_time": result.get("image_processing_time", 0),
            "error_message": result.get("error", ""),
        }
        response = self._request_with_retry(
            "POST", url, json=data, headers=mec_auth_headers(self.config))
        return response is not None and response.status_code == 200

    # -- real task-file transfer ------------------------------------------
    def download_task_file(self, task: Dict[str, Any], dest_dir: Path) -> Path:
        """Download the assigned task's input file atomically and verify SHA-256.

        Writes ``<dest_dir>/<name>.part`` while hashing, verifies against the
        task's expected ``input_checksum`` (or the server's
        ``X-Checksum-Sha256`` header), then ``os.replace``\\ s it into place.
        The file is never executed. Raises ValueError on integrity failure.
        """
        task_id = task.get("task_id")
        url = self._url(f"/api/mec/{self.config.get('device_id')}/task-file/")
        params = {"task_id": task_id}
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        with self.session.get(url, params=params, headers=mec_auth_headers(self.config),
                              timeout=max(self.config.get("request_timeout", 15), 30),
                              stream=True) as resp:
            if resp.status_code != 200:
                raise IOError(f"task-file download failed (HTTP {resp.status_code}) for task {task_id}")
            filename = Path(resp.headers.get("X-File-Name") or Path(task.get("image_path") or "input").name).name
            expected = (task.get("input_checksum") or resp.headers.get("X-Checksum-Sha256") or "").lower()
            existing = dest_dir / filename
            if existing.is_file() and expected:
                # Never overwrite: reuse only an identical verified copy,
                # otherwise pick the next free name in this session folder.
                digest = hashlib.sha256(existing.read_bytes()).hexdigest()
                if digest.lower() == expected:
                    return existing
                stem, suffix = Path(filename).stem, Path(filename).suffix
                counter = 1
                while (dest_dir / f"{stem}.{counter}{suffix}").exists():
                    counter += 1
                filename = f"{stem}.{counter}{suffix}"
            part_path = dest_dir / (filename + ".part")
            final_path = dest_dir / filename
            hasher = hashlib.sha256()
            with open(part_path, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        hasher.update(chunk)
                        fh.write(chunk)
                fh.flush()
                os.fsync(fh.fileno())
            digest = hasher.hexdigest()
            if expected and digest.lower() != expected:
                part_path.unlink(missing_ok=True)
                raise ValueError(
                    f"SHA-256 mismatch for task {task_id}: expected {expected}, got {digest}"
                )
            os.replace(part_path, final_path)
            self.logger.info(
                "Downloaded task file %s for task %s (sha256 verified: %s)",
                filename, task_id, bool(expected),
            )
            return final_path


def _hostname() -> str:
    import socket

    return socket.gethostname()

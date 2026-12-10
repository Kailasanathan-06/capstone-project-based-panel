"""Configuration for the SecureDT MEC Edge Agent (source deployment).

Layering (lowest to highest precedence):
  1. built-in defaults
  2. ``.env`` next to ``agent.py`` (copied from ``.env.example`` at install)
  3. process environment variables (``SECUREDT_*``)
  4. persisted credentials in ``%LOCALAPPDATA%\\SecureDT\\EdgeAgent\\config.json``
     (written once by the pairing-code registration, exactly like the
     original executable agent; it remembers the last server URL so a
     changed LAN/hotspot IP only needs a re-entry at startup)

Credentials are never hard-coded, never taken from ``.env`` templates, and
never printed. TLS verification is always on (see agent_modules/security.py).
"""

import base64
import ctypes
import json
import os
import sys
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"

if sys.platform == "win32":
    APPDATA = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    _DEFAULT_AGENT_HOME = APPDATA / "SecureDT" / "EdgeAgent"
else:  # Linux (.deb) and other Unix: XDG data home
    _XDG_DATA = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    APPDATA = _XDG_DATA
    _DEFAULT_AGENT_HOME = _XDG_DATA / "SecureDT" / "EdgeAgent"
AGENT_HOME = Path(os.environ.get("SECUREDT_AGENT_HOME") or _DEFAULT_AGENT_HOME)
CONFIG_FILE = AGENT_HOME / "config.json"
PID_FILE = AGENT_HOME / "agent.pid"
SHUTDOWN_FILE = AGENT_HOME / "shutdown.request"

DEFAULT_SERVER_URL = "https://127.0.0.1:8000"
PYTHON_MIN = (3, 10)
PYTHON_MAX_EXCL = (3, 14)  # pinned deps verified on 3.13; see INSTALLATION.md

# environment variable -> AgentConfig field
_ENV_MAP = {
    "SECUREDT_BACKEND_URL": "server_url",
    "SECUREDT_SERVER_URL": "server_url",
    "SECUREDT_MEC_ID": "expected_device_id",
    "SECUREDT_DEVICE_ID": "expected_device_id",
    "SECUREDT_AGENT_VERSION": "agent_version",
    "SECUREDT_STORAGE_ROOT": "storage_root",
    "SECUREDT_HEARTBEAT_INTERVAL": "heartbeat_interval",
    "SECUREDT_TIMEOUT_SECONDS": "request_timeout",
    "SECUREDT_CONNECT_TIMEOUT": "connect_timeout",
    "SECUREDT_TCP_RETRIES": "tcp_retries",
    "SECUREDT_SYSTEM_NAME": "system_name",
    "SECUREDT_PAIRING_CODE": "pairing_code",
}


# ---------------------------------------------------------------------------
# Windows DPAPI credential protection at rest.
# Tokens are encrypted with CryptProtectData (bound to this user/machine)
# before being written to config.json, and decrypted on load. Values without
# the "dpapi:" prefix (legacy plaintext configs) are read as-is.
# ---------------------------------------------------------------------------

_DPAPI_PREFIX = "dpapi:"


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi_transform(data: bytes, protect: bool) -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    blob_out = _DataBlob()
    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in), None, None, None, None, 0x01, ctypes.byref(blob_out))
    else:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0x01, ctypes.byref(blob_out))
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def protect_secret(value):
    """Encrypt a token for storage (Windows DPAPI); passthrough off-Windows."""
    if not value or sys.platform != "win32":
        return value
    encrypted = _dpapi_transform(str(value).encode("utf-8"), protect=True)
    return _DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")


def unprotect_secret(value):
    """Decrypt a stored token; legacy plaintext values are returned unchanged."""
    if not value or not str(value).startswith(_DPAPI_PREFIX) or sys.platform != "win32":
        return value
    try:
        raw = base64.b64decode(str(value)[len(_DPAPI_PREFIX):])
        return _dpapi_transform(raw, protect=False).decode("utf-8")
    except Exception:
        return None


def load_dotenv(path: Path = ENV_FILE) -> dict:
    """Minimal .env parser (KEY=VALUE, # comments, optional quotes). Stdlib only."""
    values = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def normalize_server_url(value: str) -> str:
    """Normalize an entered network IP / URL into a full backend base URL."""
    from urllib.parse import urlunsplit

    value = (value or "").strip().rstrip("/")
    if not value:
        return DEFAULT_SERVER_URL
    if "://" not in value:
        value = "http://" + value
    parts = urlsplit(value)
    host = parts.hostname
    if not host:
        raise ValueError("invalid server address")
    try:
        port = parts.port or 8000
    except ValueError:
        port = 8000
    return urlunsplit((parts.scheme or "http", f"{host}:{port}", "", "", ""))


@dataclass
class AgentConfig:
    server_url: str = DEFAULT_SERVER_URL
    device_id: str = None
    auth_token: str = None
    token: str = None
    system_name: str = None
    expected_device_id: str = None
    pairing_code: str = None
    agent_version: str = "1.3.1"
    heartbeat_interval: int = 10
    request_timeout: int = 15
    connect_timeout: int = 10
    tcp_retries: int = 3
    retry_delay: float = 1.5
    storage_root: Path = field(default_factory=lambda: Path.home() / "SecureDT")
    max_retries: int = 5
    base_retry_delay: int = 2
    max_retry_delay: int = 60

    # -- loading ---------------------------------------------------------
    @classmethod
    def load(cls) -> "AgentConfig":
        cfg = cls()
        dotenv = load_dotenv()
        for env_name, field_name in _ENV_MAP.items():
            raw = os.environ.get(env_name) or dotenv.get(env_name)
            if raw:
                setattr(cfg, field_name, raw)
        # persisted credentials / last server (highest precedence, as before)
        persisted = {}
        if CONFIG_FILE.exists():
            try:
                persisted = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            except Exception:
                persisted = {}
        for key in ("server_url", "device_id", "auth_token", "token", "system_name",
                    "heartbeat_interval", "request_timeout"):
            if persisted.get(key) is not None:
                value = persisted[key]
                if key in ("auth_token", "token"):
                    value = unprotect_secret(value)
                setattr(cfg, key, value)
        cfg._coerce()
        return cfg

    def _coerce(self):
        try:
            self.heartbeat_interval = int(self.heartbeat_interval)
        except (TypeError, ValueError):
            self.heartbeat_interval = 10
        try:
            self.request_timeout = int(self.request_timeout)
        except (TypeError, ValueError):
            self.request_timeout = 15
        try:
            self.connect_timeout = int(self.connect_timeout)
        except (TypeError, ValueError):
            self.connect_timeout = 10
        try:
            self.tcp_retries = max(1, min(3, int(self.tcp_retries)))
        except (TypeError, ValueError):
            self.tcp_retries = 3
        try:
            self.retry_delay = float(self.retry_delay)
        except (TypeError, ValueError):
            self.retry_delay = 1.5
        if self.storage_root and not isinstance(self.storage_root, Path):
            self.storage_root = Path(str(self.storage_root)).expanduser()
        if not self.storage_root.is_absolute():
            self.storage_root = (ROOT / self.storage_root).resolve()

    # -- persistence -----------------------------------------------------
    def _write_config(self, data):
        CONFIG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        if sys.platform != "win32":  # tokens are DPAPI-encrypted on Windows;
            try:  # elsewhere rely on owner-only file permissions
                os.chmod(CONFIG_FILE, 0o600)
            except OSError:
                pass

    def save_credentials(self):
        """Persist registration credentials (0600-style user profile dir)."""
        AGENT_HOME.mkdir(parents=True, exist_ok=True)
        data = {
            "server_url": self.server_url,
            "device_id": self.device_id,
            "auth_token": protect_secret(self.auth_token),
            "token": protect_secret(self.token),
            "system_name": self.system_name,
            "heartbeat_interval": self.heartbeat_interval,
            "request_timeout": self.request_timeout,
        }
        self._write_config(data)

    def save_server_url(self):
        if self.device_id:
            self.save_credentials()
        else:
            AGENT_HOME.mkdir(parents=True, exist_ok=True)
            data = {"server_url": self.server_url}
            if CONFIG_FILE.exists():
                try:
                    data.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
                    data["server_url"] = self.server_url
                except Exception:
                    pass
            self._write_config(data)

    # -- helpers ---------------------------------------------------------
    def get(self, key: str, default=None):
        """Dict-style access used by the agent modules (port of the original)."""
        return getattr(self, key, default)

    def set(self, key: str, value):
        setattr(self, key, value)

    def is_registered(self) -> bool:
        return bool(self.device_id and self.auth_token)

    def expected_id_matches(self) -> bool:
        """True when no MEC id is pinned in config, or the pin matches."""
        return not self.expected_device_id or self.expected_device_id == self.device_id

    def validate(self):
        """Return a list of human-readable problems (empty == valid)."""
        problems = []
        if not self.server_url:
            problems.append("Backend URL is empty (set SECUREDT_BACKEND_URL in .env)")
        else:
            parts = urlsplit(self.server_url)
            if parts.scheme not in ("http", "https") or not parts.hostname:
                problems.append(f"Backend URL is invalid: {self.server_url}")
        if not (1 <= int(self.heartbeat_interval) <= 300):
            problems.append("Heartbeat interval must be between 1 and 300 seconds")
        if int(self.request_timeout) < 1:
            problems.append("Connection timeout must be at least 1 second")
        if self.expected_device_id and self.device_id and self.expected_device_id != self.device_id:
            problems.append(
                f"Configured MEC resource ID ({self.expected_device_id}) does not match "
                f"the registered device ({self.device_id}); refusing to run as another device"
            )
        return problems

    def public_summary(self) -> dict:
        """Config summary safe to print (no credentials)."""
        return {
            "server_url": self.server_url,
            "device_id": self.device_id,
            "registered": self.is_registered(),
            "system_name": self.system_name,
            "agent_version": self.agent_version,
            "heartbeat_interval_s": self.heartbeat_interval,
            "request_timeout_s": self.request_timeout,
            "storage_root": str(self.storage_root),
            "config_file": str(CONFIG_FILE),
        }

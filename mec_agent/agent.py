#!/usr/bin/env python3
"""
SecureDT Edge Agent - autonomous MEC/edge agent.

This agent runs on MEC (Multi-access Edge Computing) nodes and:
1. Prompts for the server network IP on every launch (mobile hotspot friendly)
2. Registers with the Django server once using a pairing code
3. Stores configuration securely, including the last used server IP
4. Sends periodic heartbeats with system telemetry
5. Waits for server approval before receiving tasks
6. Receives and executes authorized tasks
7. Returns results through the Django API
8. Handles network changes and reconnection with exponential backoff
9. Stores every received/executed task's data locally (input copy, task and
   result records) under the agent home `data/` folder, browsable with the
   `data` and `view-data` commands
9. Once connected, closes the CMD window and keeps running detached in the
   background (log file only). Stop it with `stop`; use --foreground to stay
   in the CMD window instead.
"""

import argparse
import hashlib
import json
import logging
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlsplit, urlunsplit

try:
    from mec_agent.version import PRODUCT_NAME, VERSION
except Exception:  # pragma: no cover - source/build fallback
    try:
        from version import PRODUCT_NAME, VERSION
    except Exception:
        PRODUCT_NAME = "SecureDT Edge Agent"
        VERSION = "1.0.0"

# Third-party imports
try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False
    print("Warning: psutil not available, limited telemetry")

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False
    print("Error: requests library required")
    sys.exit(1)

def runtime_base_dir() -> Path:
    """Directory containing the executable (frozen) or source project (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def bundled_base_dir() -> Path:
    """Read-only bundled resources (PyInstaller _MEIPASS) or source project."""
    return Path(getattr(sys, "_MEIPASS", runtime_base_dir()))


BASE_DIR = runtime_base_dir()
for candidate in (BASE_DIR, bundled_base_dir()):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

try:
    from engine.image_processor import MedicalImageProcessor
    PROCESSOR_AVAILABLE = True
except Exception:
    PROCESSOR_AVAILABLE = False


# =============================================================================
# Configuration
# =============================================================================

APPDATA = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
CONFIG_DIR = Path(os.environ.get("SECUREDT_AGENT_HOME") or (APPDATA / "SecureDT" / "EdgeAgent"))
CONFIG_FILE = CONFIG_DIR / "config.json"
LOG_FILE = CONFIG_DIR / "agent.log"
PID_FILE = CONFIG_DIR / "agent.pid"
DATA_DIR = CONFIG_DIR / "data"
DATA_INDEX_FILE = DATA_DIR / "index.json"

# Default configuration
DEFAULT_CONFIG = {
    "server_url": "http://127.0.0.1:8000",
    "device_id": None,
    "auth_token": None,
    "token": None,
    "system_name": None,
    "heartbeat_interval": 10,
    "heartbeat_timeout": 30,
    "auto_start": True,
    "max_retries": 10,
    "base_retry_delay": 5,
    "max_retry_delay": 300,
    "verify_ssl": True,
}


def _safe_task_id(task_id) -> str:
    """Filesystem-safe folder name for a task id."""
    text = "".join(c if c.isalnum() or c in ("-", "_") else "-" for c in str(task_id or "unknown"))
    return text.strip("-") or "unknown"


def _load_data_index():
    try:
        data = json.loads(DATA_INDEX_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def store_task_data(task, result):
    """Persist one executed task locally: input copy, task.json, result.json.

    Files are copied actually-read bytes only; nothing is fabricated when an
    input/output path does not exist. Returns the stored folder path or None.
    Storage failures never break task execution.
    """
    try:
        task_id = (result or {}).get("task_id") or (task or {}).get("task_id") or "unknown"
        folder = DATA_DIR / _safe_task_id(task_id)
        folder.mkdir(parents=True, exist_ok=True)
        stored_files = []
        for label, raw_path in (
            ("input", (task or {}).get("image_path")),
            ("output", (result or {}).get("output_path") or (result or {}).get("result_location")),
        ):
            if raw_path and os.path.exists(str(raw_path)) and os.path.isfile(str(raw_path)):
                try:
                    dest_name = f"{label}_{Path(str(raw_path)).name}"
                    shutil.copy2(str(raw_path), folder / dest_name)
                    stored_files.append(dest_name)
                except Exception as exc:
                    logger.warning("Could not store %s file for task %s: %s", label, task_id, exc)
        (folder / "task.json").write_text(json.dumps(task or {}, indent=2, default=str), encoding="utf-8")
        (folder / "result.json").write_text(json.dumps(result or {}, indent=2, default=str), encoding="utf-8")
        for name in ("task.json", "result.json"):
            if name not in stored_files:
                stored_files.append(name)
        index = [e for e in _load_data_index() if e.get("task_id") != str(task_id)]
        index.append({
            "task_id": str(task_id),
            "status": (result or {}).get("status", "UNKNOWN"),
            "stored_at": datetime.now().isoformat(timespec="seconds"),
            "folder": str(folder),
            "files": [
                {"name": name, "size_bytes": (folder / name).stat().st_size if (folder / name).exists() else 0}
                for name in stored_files
            ],
        })
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        DATA_INDEX_FILE.write_text(json.dumps(index, indent=2), encoding="utf-8")
        logger.info("Stored task %s locally in %s", task_id, folder)
        return str(folder)
    except Exception as exc:
        logger.warning("Local task storage failed: %s", exc)
        return None


def list_stored_data():
    """Scan the local data store (actual files on disk, not just the index)."""
    entries = []
    if not DATA_DIR.exists():
        return entries
    index = {str(e.get("task_id")): e for e in _load_data_index()}
    for folder in sorted(DATA_DIR.iterdir()):
        if not folder.is_dir():
            continue
        files = [
            {"name": child.name, "size_bytes": child.stat().st_size}
            for child in sorted(folder.iterdir()) if child.is_file()
        ]
        entry = dict(index.get(folder.name, {}))
        entry.setdefault("task_id", folder.name)
        entry["folder"] = str(folder)
        entry["files"] = files
        entries.append(entry)
    return entries


def normalize_server_url(value: str) -> str:
    """Normalize an entered network IP / URL into a full Django base URL."""
    value = (value or "").strip().rstrip("/")
    if not value:
        return DEFAULT_CONFIG["server_url"]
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


def prompt_server_url(current: str = None) -> str:
    """Ask for the server network IP every launch; keep the last IP on empty input."""
    default = current or DEFAULT_CONFIG["server_url"]
    print("\n" + "=" * 61)
    print(" MEC storage / heartbeat connection uses the SERVER NETWORK IP.")
    print(" Mobile hotspot changes the IP - enter the server's new LAN IP.")
    print(f" Last used server: {default}")
    print("=" * 61)
    raw = input("Server network IP (e.g. 192.168.43.10) or full URL [Enter = keep last]: ").strip()
    if not raw:
        return default
    try:
        return normalize_server_url(raw)
    except ValueError as exc:
        print(f" [WARN] {exc} - keeping {default}")
        return default


# =============================================================================
# Logging Setup
# =============================================================================

def setup_logging():
    """Configure logging for the MEC agent."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(LOG_FILE),
            logging.StreamHandler(sys.stdout)
        ]
    )
    return logging.getLogger("MECAgent")


logger = setup_logging()


# =============================================================================
# Configuration Management
# =============================================================================

class ConfigManager:
    """Manages persistent configuration for the MEC agent."""
    
    def __init__(self, config_path: Path = CONFIG_FILE):
        self.config_path = config_path
        self.config = self._load_config()
    
    def _load_config(self) -> Dict[str, Any]:
        """Load configuration from file."""
        if self.config_path.exists():
            try:
                with open(self.config_path, 'r') as f:
                    config = json.load(f)
                # Merge with defaults
                merged = DEFAULT_CONFIG.copy()
                merged.update(config)
                return merged
            except Exception as e:
                logger.error(f"Failed to load config: {e}")
        return DEFAULT_CONFIG.copy()
    
    def save_config(self):
        """Save configuration to file."""
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            with open(self.config_path, 'w') as f:
                json.dump(self.config, f, indent=2)
            logger.info("Configuration saved")
        except Exception as e:
            logger.error(f"Failed to save config: {e}")
    
    def get(self, key: str, default=None):
        return self.config.get(key, default)
    
    def set(self, key: str, value):
        self.config[key] = value
        self.save_config()
    
    def is_registered(self) -> bool:
        return bool(self.config.get("device_id") and self.config.get("auth_token"))


# =============================================================================
# Background (detached) operation
# =============================================================================
# After the agent connects to the MEC server, the foreground CMD window
# closes and a detached copy keeps running in the background with no window
# (stdout/stderr go to the log file). Use `stop` to end it, `status` to check.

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


def read_background_pid():
    try:
        return int(PID_FILE.read_text().strip())
    except Exception:
        return None


def background_pid_if_running():
    pid = read_background_pid()
    return pid if _pid_alive(pid) else None


def write_background_pid():
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        PID_FILE.write_text(str(os.getpid()))
    except Exception:
        pass


def clear_background_pid():
    try:
        if read_background_pid() == os.getpid():
            PID_FILE.unlink()
    except Exception:
        pass


def stop_background_agent() -> bool:
    pid = background_pid_if_running()
    if not pid:
        print("No background MEC agent is running.")
        return False
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    else:
        os.kill(pid, signal.SIGTERM)
    try:
        if read_background_pid() == pid:
            PID_FILE.unlink()
    except Exception:
        pass
    print(f"Background MEC agent (PID {pid}) stopped.")
    return True


def _clean_child_env() -> Dict[str, str]:
    """Environment for the detached copy.

    A frozen (PyInstaller) parent inherits bootloader variables pointing at
    its own temporary extraction folder; when this foreground process exits,
    the bootloader deletes that folder. If the background copy inherits
    those variables it starts against the deleted folder and its bundled
    imports fail, so strip them (and the folder's PATH entry) here.
    """
    mei = getattr(sys, "_MEIPASS", None)
    env: Dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if upper.startswith(("_MEI", "_PYI", "PYI")) or "MEIPASS" in upper:
            continue
        if upper == "PATH" and mei:
            parts = [p for p in value.split(os.pathsep) if p.strip().lower() != str(mei).lower()]
            value = os.pathsep.join(parts)
        env[key] = value
    return env


def relaunch_in_background(server_url: str) -> int:
    """Spawn a detached, window-less copy of this agent and return its PID."""
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "run", "--background"]
    else:
        cmd = [sys.executable, str(Path(__file__).resolve()), "run", "--background"]
    if server_url:
        cmd += ["--server", server_url]

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if os.environ.get("SECUREDT_AGENT_DEBUG_ENV"):
        try:
            (CONFIG_DIR / "parent-env.json").write_text(
                json.dumps(dict(os.environ), indent=1, sort_keys=True), encoding="utf-8"
            )
        except Exception:
            pass
    log_handle = open(LOG_FILE, "ab")
    kwargs = dict(
        stdin=subprocess.DEVNULL,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        close_fds=True,
        env=_clean_child_env(),
    )
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(cmd, **kwargs)
    finally:
        log_handle.close()
    logger.info(f"Background MEC agent started (PID {proc.pid}); log: {LOG_FILE}")
    return proc.pid


def background_requested(args) -> bool:
    """Foreground is the default only when explicitly requested."""
    if getattr(args, "foreground", False):
        return False
    if os.environ.get("SECUREDT_AGENT_FOREGROUND"):
        return False
    return True


def enter_background(server_url: str) -> bool:
    """Hand over to a detached background agent; the caller then exits so
    the CMD window closes."""
    existing = background_pid_if_running()
    if existing and existing != os.getpid():
        print(f"[OK] MEC agent already running in background (PID {existing}). Closing CMD.")
    else:
        pid = relaunch_in_background(server_url)
        print(f"[OK] Connected to MEC server at {server_url}")
        print(f"     Agent is now running in the BACKGROUND (PID {pid}). This CMD window will close.")
        print(f"     Log file: {LOG_FILE}")
        print("     Stop it anytime with: SecureDT_Edge_Agent.exe stop")
    try:
        sys.stdout.flush()
    except Exception:
        pass
    return True


# =============================================================================
# System Telemetry
# =============================================================================

class TelemetryCollector:
    """Collects system telemetry data."""
    
    @staticmethod
    def get_hostname() -> str:
        return socket.gethostname()
    
    @staticmethod
    def get_os_info() -> str:
        return f"{platform.system()} {platform.release()}"
    
    @staticmethod
    def get_cpu_info() -> str:
        return platform.processor() or "Unknown"
    
    @staticmethod
    def get_storage_info() -> str:
        try:
            disk = psutil.disk_usage('/')
            return f"{disk.free // (1024**3)} GB free"
        except:
            return "Unknown"
    
    @staticmethod
    def get_processor_info() -> str:
        try:
            return f"{psutil.cpu_count(logical=False)} cores, {psutil.cpu_count()} threads"
        except:
            return "Unknown"
    
    def collect(self) -> Dict[str, Any]:
        """Collect all telemetry data."""
        telemetry = {
            "hostname": self.get_hostname(),
            "os_info": self.get_os_info(),
            "cpu_info": self.get_cpu_info(),
            "storage_info": self.get_storage_info(),
            "processor_info": self.get_processor_info(),
            "cpu_usage": 0.0,
            "ram_usage": 0.0,
            "disk_usage": 0.0,
            "network_latency": 0.0,
            "energy_estimate": 0.0,
        }
        
        if PSUTIL_AVAILABLE:
            try:
                telemetry["cpu_usage"] = psutil.cpu_percent(interval=1)
                mem = psutil.virtual_memory()
                telemetry["ram_usage"] = mem.percent
                disk = psutil.disk_usage('/')
                telemetry["disk_usage"] = (disk.used / disk.total) * 100
                
                # Estimate energy based on CPU usage
                # This is a rough estimate - real energy monitoring requires hardware support
                base_power = 50  # Watts base
                cpu_power = (telemetry["cpu_usage"] / 100) * 65  # Max 65W for CPU
                telemetry["energy_estimate"] = (base_power + cpu_power) / 3600  # Wh per second
            except Exception as e:
                logger.warning(f"Telemetry collection error: {e}")
        
        return telemetry


# =============================================================================
# HTTP Client with Retry Logic
# =============================================================================

class APIClient:
    """HTTP client for communicating with Django server."""
    
    def __init__(self, config: ConfigManager):
        self.config = config
        self.session = requests.Session()
        self.session.verify = config.get("verify_ssl", True)
    
    def _get_headers(self, include_mec_auth: bool = False) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        # MEC-authenticated endpoints require the DRF token plus the X-MEC-ID header.
        if include_mec_auth and self.config.get("token") and self.config.get("device_id"):
            headers["Authorization"] = f"Token {self.config.get('token')}"
            headers["X-MEC-ID"] = self.config.get("device_id")
        else:
            # Legacy mode: heartbeats are authorized by the body credentials.
            headers["Authorization"] = f"Bearer {self.config.get('auth_token')}"
        return headers
    
    def _request_with_retry(self, method: str, url: str, **kwargs) -> Optional[requests.Response]:
        """Make HTTP request with exponential backoff retry."""
        max_retries = self.config.get("max_retries", 10)
        base_delay = self.config.get("base_retry_delay", 5)
        max_delay = self.config.get("max_retry_delay", 300)
        
        for attempt in range(max_retries):
            try:
                response = self.session.request(method, url, **kwargs)
                return response
            except requests.exceptions.ConnectionError as e:
                delay = min(base_delay * (2 ** attempt), max_delay)
                logger.warning(f"Connection failed (attempt {attempt+1}/{max_retries}), retrying in {delay}s: {e}")
                time.sleep(delay)
            except requests.exceptions.Timeout:
                delay = min(base_delay * (2 ** attempt), max_delay)
                logger.warning(f"Request timeout (attempt {attempt+1}/{max_retries}), retrying in {delay}s")
                time.sleep(delay)
            except Exception as e:
                logger.error(f"Request error: {e}")
                return None
        
        logger.error(f"Max retries exceeded for {url}")
        return None
    
    def register(self, server_url: str, pairing_code: str, system_name: str = None) -> Dict[str, Any]:
        """Register the MEC agent with the server using a one-time pairing code.

        The server assigns the device ID (MEC-XXX) and returns credentials.
        """
        url = f"{server_url}/api/mec/register/"
        data = {
            "pairing_code": pairing_code,
            "system_name": system_name or socket.gethostname(),
            "server_url": server_url,
            "agent_version": VERSION,
        }

        response = self._request_with_retry("POST", url, json=data, timeout=15)
        if response and response.status_code == 201:
            return response.json()
        elif response:
            try:
                return {"error": response.json().get("error", "Registration failed")}
            except Exception:
                return {"error": f"Registration failed (HTTP {response.status_code})"}
        return {"error": "Server unreachable"}

    def heartbeat(self, telemetry: Dict[str, Any]) -> Dict[str, Any]:
        """Send heartbeat + telemetry to the server."""
        url = f"{self.config.get('server_url')}/api/mec/heartbeat/"
        data = {
            "mec_id": self.config.get("device_id"),
            "auth_token": self.config.get("auth_token"),
            "server_url": self.config.get("server_url"),
            **telemetry,
        }

        response = self._request_with_retry("POST", url, json=data, timeout=15)
        if response and response.status_code == 200:
            return response.json()
        return {"error": "Heartbeat failed"}

    def get_next_task(self) -> Optional[Dict[str, Any]]:
        """Pull the single task currently assigned to this MEC (MEC-authenticated)."""
        url = f"{self.config.get('server_url')}/api/mec/{self.config.get('device_id')}/next-task/"
        headers = self._get_headers(include_mec_auth=True)
        response = self._request_with_retry("GET", url, headers=headers, timeout=15)
        if response and response.status_code == 200:
            return response.json().get("task")
        return None

    def report_result(self, task: Dict[str, Any], result: Dict[str, Any]) -> bool:
        """Report task completion/failure to the server (MEC-authenticated)."""
        url = f"{self.config.get('server_url')}/api/mec/{self.config.get('device_id')}/report-result/"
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
        headers = self._get_headers(include_mec_auth=True)
        response = self._request_with_retry("POST", url, json=data, headers=headers, timeout=15)
        return response is not None and response.status_code == 200


# =============================================================================
# Task Executor
# =============================================================================

class TaskExecutor:
    """Executes tasks received from the server with genuine computation."""
    
    def __init__(self, config: ConfigManager, api_client: APIClient):
        self.config = config
        self.api_client = api_client
        self.current_task = None
        self.task_lock = threading.Lock()
    
    def execute_task(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a task (real medical-image processing or verified CPU computation) and return results."""
        task_id = task.get("task_id")
        logger.info(f"Executing task: {task_id}")
        
        start_mono = time.perf_counter()
        self.current_task = task
        
        try:
            image_path = task.get("image_path")
            operation = task.get("operation") or "normalize_clahe"
            target_res = int(task.get("target_resolution") or 224)

            if PROCESSOR_AVAILABLE and image_path and os.path.exists(image_path):
                # Genuine medical image preprocessing workload
                logger.info(f"Running MedicalImageProcessor for task {task_id}: {operation} on {image_path}")
                processor = MedicalImageProcessor()
                proc_res = processor.process(
                    image_path=image_path,
                    operation=operation,
                    target_resolution=target_res,
                )
                exec_time = proc_res["processing_time_s"]
                cpu_u = psutil.cpu_percent(interval=None) if PSUTIL_AVAILABLE else 25.0
                ram_u = psutil.virtual_memory().percent if PSUTIL_AVAILABLE else 30.0

                result = {
                    "task_id": task_id,
                    "status": "COMPLETED",
                    "execution_time": round(exec_time, 4),
                    "image_processing_time": round(exec_time, 4),
                    "output_path": proc_res["output_path"],
                    "input_checksum": proc_res["input_checksum"],
                    "output_checksum": proc_res["output_checksum"],
                    "result_location": proc_res["output_path"],
                    "cpu_usage": round(cpu_u, 2),
                    "ram_usage": round(ram_u, 2),
                    "energy_estimate": round(exec_time * 0.08, 4),
                }
            else:
                # Real CPU cryptographic/matrix workload (replaces artificial sleep)
                cpu_cycles = float(task.get("cpu_cycles_giga") or 0.5)
                rounds = int(max(10000, min(500000, cpu_cycles * 150000)))
                data_buf = b"SecureDT_Medical_Preprocessing_Benchmark" * 64
                hasher = hashlib.sha256()
                for _ in range(rounds):
                    hasher.update(data_buf)
                digest = hasher.hexdigest()

                exec_time = time.perf_counter() - start_mono
                cpu_u = psutil.cpu_percent(interval=None) if PSUTIL_AVAILABLE else 20.0
                ram_u = psutil.virtual_memory().percent if PSUTIL_AVAILABLE else 25.0

                result = {
                    "task_id": task_id,
                    "status": "COMPLETED",
                    "execution_time": round(exec_time, 4),
                    "result_location": f"results/{task_id}_{digest[:12]}.bin",
                    "cpu_usage": round(cpu_u, 2),
                    "ram_usage": round(ram_u, 2),
                    "energy_estimate": round(exec_time * 0.1, 4),
                }
            
            logger.info(f"Task {task_id} completed in {result['execution_time']:.4f}s")
            store_task_data(task, result)
            return result
            
        except Exception as e:
            logger.error(f"Task {task_id} failed: {e}")
            failure = {
                "task_id": task_id,
                "status": "FAILED",
                "error": str(e),
            }
            store_task_data(task, failure)
            return failure
        finally:
            self.current_task = None


# =============================================================================
# MEC Agent Main Class
# =============================================================================

class MECAgent:
    """Main MEC Agent class."""
    
    def __init__(self):
        self.config = ConfigManager()
        self.api_client = APIClient(self.config)
        self.telemetry = TelemetryCollector()
        self.executor = TaskExecutor(self.config, self.api_client)
        self.running = False
        self.heartbeat_thread = None
        self.task_poll_thread = None
    
    def register(self, server_url: str, pairing_code: str, system_name: str = None) -> bool:
        """Register the MEC agent with the server."""
        logger.info(f"Registering with server: {server_url}")
        
        result = self.api_client.register(server_url, pairing_code, system_name)
        
        if "error" in result:
            logger.error(f"Registration failed: {result['error']}")
            return False
        
        # Save credentials
        self.config.set("server_url", server_url)
        self.config.set("device_id", result.get("device_id"))
        self.config.set("auth_token", result.get("auth_token"))
        self.config.set("token", result.get("token"))
        self.config.set("system_name", system_name or socket.gethostname())
        
        logger.info(f"Registration successful! Device ID: {result.get('device_id')}")
        return True

    def try_heartbeat_once(self) -> bool:
        """Send a single heartbeat (no retry loop). True when the server
        acknowledges it - i.e. this agent is connected."""
        try:
            telemetry = self.telemetry.collect()
            telemetry["current_task"] = ""
            telemetry["task_count"] = 0
            telemetry["agent_version"] = VERSION
            telemetry["status"] = "ONLINE"
            url = f"{self.config.get('server_url')}/api/mec/heartbeat/"
            data = {
                "mec_id": self.config.get("device_id"),
                "auth_token": self.config.get("auth_token"),
                "server_url": self.config.get("server_url"),
                **telemetry,
            }
            resp = self.api_client.session.post(url, json=data, timeout=10)
            if resp.status_code == 200:
                return True
            logger.warning(f"Heartbeat probe not acknowledged (HTTP {resp.status_code})")
        except Exception as exc:
            logger.warning(f"Heartbeat probe failed: {exc}")
        return False

    def start_heartbeat(self):
        """Start the heartbeat loop."""
        def heartbeat_loop():
            interval = self.config.get("heartbeat_interval", 10)
            while self.running:
                try:
                    telemetry = self.telemetry.collect()
                    telemetry["current_task"] = self.executor.current_task.get("task_id", "") if self.executor.current_task else ""
                    telemetry["task_count"] = 1 if self.executor.current_task else 0
                    telemetry["agent_version"] = VERSION
                    telemetry["status"] = "ONLINE"
                    
                    result = self.api_client.heartbeat(telemetry)
                    if "error" in result:
                        logger.warning(f"Heartbeat failed: {result['error']}")
                    else:
                        if result.get("approval_status") == "PENDING":
                            logger.info("Awaiting SERVER APPROVAL - open MEC Infrastructure and approve this device.")
                        else:
                            logger.debug("Heartbeat sent successfully")
                except Exception as e:
                    logger.error(f"Heartbeat error: {e}")
                
                time.sleep(interval)
        
        self.heartbeat_thread = threading.Thread(target=heartbeat_loop, daemon=True)
        self.heartbeat_thread.start()
        logger.info("Heartbeat started")
    
    def start_task_polling(self):
        """Start polling for tasks."""
        def task_poll_loop():
            while self.running:
                try:
                    if not self.executor.current_task:
                        task = self.api_client.get_next_task()
                        if task:
                            result = self.executor.execute_task(task)
                            if result.get("status") == "COMPLETED":
                                self.api_client.report_result(task, result)
                            else:
                                self.api_client.report_result(task, result)
                except Exception as e:
                    logger.error(f"Task polling error: {e}")

                time.sleep(5)  # Poll every 5 seconds

        self.task_poll_thread = threading.Thread(target=task_poll_loop, daemon=True)
        self.task_poll_thread.start()
        logger.info("Task polling started")
    
    def run(self):
        """Main agent loop."""
        if not self.config.is_registered():
            logger.error("Not registered. Please register first.")
            return False
        
        self.running = True
        logger.info(f"Starting MEC Agent: {self.config.get('device_id')}")
        
        self.start_heartbeat()
        self.start_task_polling()
        
        logger.info("MEC Agent running. Press Ctrl+C to stop.")
        
        try:
            while self.running:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Shutdown requested")
            self.stop()
        
        return True
    
    def stop(self):
        """Stop the agent."""
        self.running = False
        logger.info("MEC Agent stopped")


# =============================================================================
# CLI Interface
# =============================================================================

def print_banner():
    print(f"""
+=============================================================+
|              {PRODUCT_NAME:<43}|
|      Multi-access Edge Computing Autonomous Agent           |
|      Version: {VERSION:<46}|
+=============================================================+
""")

def main():
    import argparse
    
    parser = argparse.ArgumentParser(description=f"{PRODUCT_NAME} for Edge-Cloud Task Scheduling")
    parser.add_argument("--version", action="version", version=f"{PRODUCT_NAME} {VERSION}")
    parser.add_argument("command", nargs="?", choices=["register", "run", "status", "stop", "data", "view-data"], default="run",
                        help="Command to execute")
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
    
    agent = MECAgent()
    
    if args.command == "register":
        server_url = normalize_server_url(args.server) if args.server else prompt_server_url(agent.config.get("server_url"))
        pairing_code = args.pairing_code or input("Pairing code: ").strip()
        system_name = args.name or input("System name (optional): ").strip() or None

        if not pairing_code:
            logger.error("Pairing code is required")
            sys.exit(1)

        if agent.register(server_url, pairing_code, system_name):
            print("\n[OK] Registration successful!")
            print(f"     Device ID: {agent.config.get('device_id')}")
            print(f"     Auth Token: {agent.config.get('auth_token')[:16]}...")
            print("     Status: PENDING - the server must approve this MEC before tasks run.")
            if background_requested(args) and agent.try_heartbeat_once():
                enter_background(server_url)
                return
            print("     Run without --foreground to start in the background (CMD closes after connecting).")
        else:
            print("\n[FAILED] Registration failed!")
            sys.exit(1)

    elif args.command == "run":
        if args.background:
            # Detached child: no prompts, no CMD window. Heartbeat/task loops
            # run until `stop` is used or the process is terminated.
            server_url = normalize_server_url(args.server) if args.server else agent.config.get("server_url")
            agent.config.set("server_url", server_url)
            if not agent.config.is_registered():
                logger.error("Background agent is not registered; run in foreground once to register.")
                sys.exit(1)
            write_background_pid()
            try:
                agent.run()
            finally:
                clear_background_pid()
            return

        server_url = normalize_server_url(args.server) if args.server else prompt_server_url(agent.config.get("server_url"))
        agent.config.set("server_url", server_url)
        print(f"[INFO] Connecting to MEC server at {server_url}")

        if not agent.config.is_registered():
            pairing_code = args.pairing_code or input("Pairing code: ").strip()
            if not pairing_code:
                logger.error("Pairing code is required for first-time registration.")
                sys.exit(1)
            if not agent.register(server_url, pairing_code, args.name):
                print("\n[FAILED] Registration failed!")
                sys.exit(1)

        if background_requested(args):
            if agent.try_heartbeat_once():
                enter_background(server_url)
                return
            print("[WARN] Server did not acknowledge the heartbeat yet; staying in the foreground CMD window.")
            print("       Use --foreground to always stay in foreground, or fix the server/signoff and retry.")

        agent.run()

    elif args.command == "status":
        if agent.config.is_registered():
            print(f"Device ID: {agent.config.get('device_id')}")
            print(f"Server URL: {agent.config.get('server_url')}")
            print(f"System Name: {agent.config.get('system_name')}")
            print(f"Registered: Yes")
        else:
            print("Agent not registered")
        pid = background_pid_if_running()
        print(f"Background agent: {'running (PID ' + str(pid) + ')' if pid else 'not running'}")

    elif args.command == "stop":
        stop_background_agent()

    elif args.command == "data":
        entries = list_stored_data()
        print(f"Local data store: {DATA_DIR}")
        if not entries:
            print("No stored task data yet. Data is stored here after the agent receives and executes tasks.")
        for entry in entries:
            print(f"\nTask {entry.get('task_id')} [{entry.get('status', 'UNKNOWN')}] stored {entry.get('stored_at', 'unknown')}")
            for f in entry.get("files") or []:
                print(f"  {f.get('name')} ({f.get('size_bytes', 0)} bytes)")
        print(f"\nUse `view-data --task-id <id>` to view one task's stored records.")

    elif args.command == "view-data":
        entries = list_stored_data()
        if not args.task_id:
            print("Available stored tasks:")
            for entry in entries:
                print(f"  {entry.get('task_id')} [{entry.get('status', 'UNKNOWN')}]")
            if not entries:
                print("  (none stored yet)")
            raise SystemExit(0 if entries else 1)
        folder = DATA_DIR / _safe_task_id(args.task_id)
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
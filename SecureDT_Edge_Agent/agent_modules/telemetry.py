"""Real system telemetry collection (port of the original agent's collector).

Every value is measured on this host with psutil/stdlib. Unavailable
metrics degrade to 0.0/"Unknown" instead of being invented.
"""

import platform
import socket
from pathlib import Path
from typing import Any, Dict

from . import network_monitor, storage_monitor

try:
    import psutil

    PSUTIL_AVAILABLE = True
except ImportError:  # pragma: no cover
    psutil = None
    PSUTIL_AVAILABLE = False


class TelemetryCollector:
    def __init__(self, storage_root: Path = None, logger=None):
        self.storage_root = Path(storage_root) if storage_root else Path.cwd()
        self.logger = logger
        self.connection_failures = 0

    @staticmethod
    def get_hostname() -> str:
        return socket.gethostname()

    @staticmethod
    def get_os_info() -> str:
        return f"{platform.system()} {platform.release()}"

    @staticmethod
    def get_cpu_info() -> str:
        return platform.processor() or "Unknown"

    def get_storage_info(self) -> str:
        info = storage_monitor.disk_usage_for(self.storage_root)
        return f"{int(info['available_storage_gb'])} GB free" if info["total_storage_gb"] else "Unknown"

    @staticmethod
    def get_processor_info() -> str:
        if not PSUTIL_AVAILABLE:
            return "Unknown"
        try:
            return f"{psutil.cpu_count(logical=False)} cores, {psutil.cpu_count()} threads"
        except Exception:
            return "Unknown"

    def collect(self, server_url: str = None) -> Dict[str, Any]:
        telemetry = {
            "hostname": self.get_hostname(),
            "os_info": self.get_os_info(),
            "cpu_info": self.get_cpu_info(),
            "storage_info": self.get_storage_info(),
            "processor_info": self.get_processor_info(),
            "python_version": platform.python_version(),
            "cpu_usage": 0.0,
            "ram_usage": 0.0,
            "disk_usage": 0.0,
            "available_storage": 0.0,
            "network_latency": 0.0,
            "energy_estimate": 0.0,
        }
        if PSUTIL_AVAILABLE:
            try:
                telemetry["cpu_usage"] = psutil.cpu_percent(interval=0.1)
                telemetry["ram_usage"] = psutil.virtual_memory().percent
            except Exception as exc:
                if self.logger:
                    self.logger.warning("Telemetry collection error: %s", exc)
            # Rough estimate only (no hardware power meter): labelled as such
            # by the backend field name `energy_estimate`.
            telemetry["energy_estimate"] = round(
                (50 + (telemetry["cpu_usage"] / 100) * 65) / 3600, 6
            )
        disk = storage_monitor.disk_usage_for(self.storage_root)
        telemetry["disk_usage"] = disk["disk_usage_pct"]
        telemetry["available_storage"] = disk["available_storage_gb"]
        if server_url:
            latency = network_monitor.measure_latency_ms(server_url)
            if latency is None:
                self.connection_failures += 1
                telemetry["network_latency"] = 0.0
            else:
                telemetry["network_latency"] = latency
            telemetry["connection_failures"] = self.connection_failures
        return telemetry

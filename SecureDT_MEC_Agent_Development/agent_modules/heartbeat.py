"""Periodic heartbeat + telemetry submission loop."""

import threading
import time


class HeartbeatLoop:
    def __init__(self, config, api_client, telemetry_collector, executor, logger, agent_version):
        self.config = config
        self.api_client = api_client
        self.telemetry = telemetry_collector
        self.executor = executor
        self.logger = logger
        self.agent_version = agent_version
        self.thread = None
        self.last_heartbeat_at = None
        self.failures = 0

    def _payload(self):
        data = self.telemetry.collect(server_url=self.config.get("server_url"))
        current = self.executor.current_task if self.executor else None
        data["current_task"] = current.get("task_id", "") if current else ""
        data["task_count"] = 1 if current else 0
        data["agent_version"] = self.agent_version
        data["status"] = "ONLINE"
        return data

    def try_once(self) -> bool:
        """Send a single heartbeat; True when the server acknowledges it."""
        ok = self.api_client.heartbeat_once(self._payload())
        if ok:
            self.last_heartbeat_at = time.time()
        return ok

    def _loop(self, stop_event: threading.Event):
        interval = max(1, int(self.config.get("heartbeat_interval", 10)))
        while not stop_event.is_set():
            try:
                result = self.api_client.heartbeat(self._payload())
                if "error" in result:
                    self.failures += 1
                    self.logger.warning("Heartbeat failed: %s", result["error"])
                else:
                    self.last_heartbeat_at = time.time()
                    if result.get("approval_status") == "PENDING":
                        self.logger.info(
                            "Awaiting SERVER APPROVAL - open MEC Infrastructure and approve this device."
                        )
            except Exception as exc:  # keep the loop alive through transient errors
                self.failures += 1
                self.logger.error("Heartbeat error: %s", exc)
            stop_event.wait(interval)

    def start(self, stop_event: threading.Event):
        self.thread = threading.Thread(target=self._loop, args=(stop_event,), daemon=True, name="heartbeat")
        self.thread.start()
        self.logger.info("Heartbeat started (interval %ss)", self.config.get("heartbeat_interval", 10))
        return self.thread

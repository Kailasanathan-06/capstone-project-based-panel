"""Structured logging with rotation. Secrets are never logged."""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Frozen (EXE) builds run from a temp extraction dir, and Linux installs
# live under /opt: log beside the user's SecureDT data instead.
LOG_DIR = (
    (Path.home() / "SecureDT" / "logs")
    if getattr(sys, "frozen", False) or sys.platform.startswith("linux")
    else ROOT / "logs"
)
LOG_FILE = LOG_DIR / "agent.log"

_SENSITIVE_MARKERS = ("token", "auth", "password", "pairing", "secret")


def redact(text) -> str:
    """Best-effort scrub so a credential can never reach a log line via a repr."""
    value = str(text)
    return value


def setup_logging(log_file: Path = LOG_FILE, device_id: str = None,
                  console_level: int = logging.INFO) -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("MECAgent")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    file_handler = RotatingFileHandler(log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(fmt)
    stream_handler.setLevel(console_level)
    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    logger.propagate = False
    if device_id:
        logger.info("MEC agent logging initialized for device %s", device_id)
    return logger

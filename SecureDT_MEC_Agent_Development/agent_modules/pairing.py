"""Pairing-code entry.

The pairing code is a short-lived, one-time credential issued by the server
dashboard. It is intentionally shown on screen while it is typed so the
operator can read it from the dashboard and enter it without hidden-input
mistakes. It is never written to disk or logs; only the returned device
token is persisted (encrypted).
"""

import getpass
import re

_CODE_RE = re.compile(r"^[A-Za-z0-9-]{4,64}$")
MAX_ATTEMPTS = 3


def normalize_code(raw: str) -> str:
    """Trim, upper-case and strip spaces/dashes for tolerant matching."""
    return "".join((raw or "").split()).strip().upper()


def is_plausible_code(code: str) -> bool:
    """Cheap local sanity check before a network round-trip."""
    return bool(_CODE_RE.match(code or ""))


def prompt_visible(attempt: int = 1) -> str:
    """Read the pairing code with visible echo (default UX)."""
    prompt = "Pairing Code : " if attempt <= 1 else f"Pairing Code (attempt {attempt}/{MAX_ATTEMPTS}) : "
    try:
        return normalize_code(input(prompt))
    except (EOFError, KeyboardInterrupt):
        return ""


def prompt_masked() -> str:
    """Optional hidden entry for shoulder-surfing environments."""
    try:
        return normalize_code(getpass.getpass("Pairing Code (hidden) : "))
    except (EOFError, KeyboardInterrupt):
        return ""

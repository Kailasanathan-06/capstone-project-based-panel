"""One-time MEC registration with a server pairing code (port of original).

The server assigns the device ID (MEC-XXX) and returns credentials; they are
persisted in the user-profile config file. Credentials are never printed.
"""

import ipaddress
import re
import socket
import sys

from config import normalize_server_url

_HOSTNAME_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")


def validate_server_input(host: str, port_raw, scheme: str = "https") -> tuple:
    """Validate a user-entered server host + port; return (base_url, error).

    Accepts IPv4/IPv6 addresses and DNS hostnames with an explicit TCP
    port. URL schemes, credentials, paths and other arbitrary URL parts are
    rejected. ``scheme`` is the explicitly configured protocol: ``https``
    (production, certificate-verified) or ``http`` (explicit local
    development mode only — see the interactive menu's protocol option).
    """
    scheme = (scheme or "https").strip().lower()
    if scheme not in ("https", "http"):
        return None, "Protocol must be https (production) or http (explicit development mode)"
    host = (host or "").strip()
    if not host:
        return None, "Server IP address / hostname is empty"
    if any(sep in host for sep in ("://", "/", "\\", "@", "?", "#", " ", "\t")):
        return None, "Enter only the server IP address or hostname (no scheme, path or credentials)"
    try:
        port = int(str(port_raw).strip())
    except (TypeError, ValueError):
        return None, "Server port must be a number"
    if not (1 <= port <= 65535):
        return None, "Server port must be between 1 and 65535"
    try:
        ip = ipaddress.ip_address(host)
        host_part = f"[{host}]" if ip.version == 6 else host
        return f"{scheme}://{host_part}:{port}", None
    except ValueError:
        pass
    if len(host) > 253 or not _HOSTNAME_RE.match(host):
        return None, "Server hostname is not valid"
    return f"{scheme}://{host}:{port}", None


def prompt_pairing_code_masked(prompt: str = "Enter Pairing Code: ") -> str:
    """Read a pairing code without echoing it (asterisk mask on a tty)."""
    if sys.platform == "win32" and sys.stdin.isatty():
        import msvcrt

        sys.stdout.write(prompt)
        sys.stdout.flush()
        chars = []
        while True:
            ch = msvcrt.getwch()
            if ch in ("\r", "\n"):
                break
            if ch == "\x03":  # Ctrl+C
                raise KeyboardInterrupt
            if ch in ("\b", "\x7f"):
                if chars:
                    chars.pop()
                    sys.stdout.write("\b \b")
                    sys.stdout.flush()
                continue
            if ch.isprintable():
                chars.append(ch)
                sys.stdout.write("*")
                sys.stdout.flush()
        sys.stdout.write("\n")
        sys.stdout.flush()
        return "".join(chars).strip()
    if sys.stdin.isatty():
        import getpass

        return getpass.getpass(prompt).strip()
    return input(prompt).strip()


def prompt_pairing_code_visible(prompt: str = "Enter Pairing Code: ") -> str:
    """Read a pairing code with the typed characters visible (default).

    On a real terminal the user is first offered a show/hide choice;
    answering "n" falls back to masked asterisk input. The code is only
    returned to the caller — never printed by this function, logged, or
    included in any message here.
    """
    if sys.stdin.isatty():
        try:
            choice = input("Show pairing code while typing? [Y/n]: ").strip().lower()
        except EOFError:
            raise
        if choice == "n":
            return prompt_pairing_code_masked(prompt)
    return input(prompt).strip()


def prompt_server_url(current: str = None) -> str:
    """Ask for the server network IP; keep the last IP on empty input."""
    default = current or "https://127.0.0.1:8000"
    print("\n" + "=" * 61)
    print(" MEC storage / heartbeat connection uses the SERVER NETWORK IP.")
    print(" Mobile hotspot changes the IP - enter the server's new LAN IP.")
    print(f" Last used server: {default}")
    print("=" * 61)
    try:
        raw = input("Server network IP (e.g. 192.168.43.10) or full URL [Enter = keep last]: ").strip()
    except EOFError:
        return default
    if not raw:
        return default
    try:
        return normalize_server_url(raw)
    except ValueError as exc:
        print(f" [WARN] {exc} - keeping {default}")
        return default


def register_device(config, api_client, logger, server_url: str, pairing_code: str, system_name: str = None, challenge_id: str = None) -> bool:
    logger.info("Registering with server: %s", server_url)
    result = api_client.register(server_url, pairing_code, system_name, agent_version=config.agent_version, challenge_id=challenge_id)
    if "error" in result:
        logger.error("Registration failed: %s", result["error"])
        return False
    config.server_url = server_url
    config.device_id = result.get("device_id")
    config.auth_token = result.get("auth_token")
    config.token = result.get("token")
    config.system_name = system_name or socket.gethostname()
    config.save_credentials()
    logger.info("Registration successful! Device ID: %s", result.get("device_id"))
    return True

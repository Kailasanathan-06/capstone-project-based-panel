"""One-time MEC registration with a server-issued pairing code.

The server assigns the device ID (MEC-XXX) and returns the device auth token
plus a DRF token; they are persisted DPAPI-encrypted on Windows in the
per-user config file. Credentials are never printed or logged.
"""

import ipaddress
import re
import socket

_HOMNAME_RE = re.compile(
    r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)


def validate_server_input(host: str, port_raw, scheme: str = "https") -> tuple:
    """Validate a user-entered host + port; return ``(base_url, error)``.

    Accepts IPv4/IPv6 addresses and DNS hostnames with an explicit TCP port.
    URL schemes, credentials, paths and other arbitrary URL parts are
    rejected. ``scheme`` is the explicitly configured protocol: ``https``
    (production, certificate-verified) or ``http`` (explicit local development
    mode only).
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
    if len(host) > 253 or not _HOMNAME_RE.match(host):
        return None, "Server hostname is not valid"
    return f"{scheme}://{host}:{port}", None


def register_device(config, api_client, logger, server_url: str, pairing_code: str,
                    system_name: str = None, challenge_id: str = None) -> bool:
    """Register using a one-time pairing code; persist credentials on success."""
    logger.info("Registering with server: %s", server_url)
    result = api_client.register(
        server_url,
        pairing_code,
        system_name,
        agent_version=config.agent_version,
        challenge_id=challenge_id,
    )
    if "error" in result:
        logger.error("Registration failed: %s", result["error"])
        return False
    config.server_url = server_url
    config.device_id = result.get("device_id")
    config.auth_token = result.get("auth_token")
    config.token = result.get("token")
    config.system_name = system_name or socket.gethostname()
    config.save_credentials()
    logger.info("Registration successful: device %s", result.get("device_id"))
    return True

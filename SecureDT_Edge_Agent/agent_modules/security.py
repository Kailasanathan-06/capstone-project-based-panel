"""Security helpers: authenticated headers and strict TLS verification.

TLS verification is always enabled. A custom CA bundle can be supplied the
standard way (``REQUESTS_CA_BUNDLE`` / ``SSL_CERT_FILE`` environment
variables, honoured by ``requests``/``certifi``); verification is never
turned off by this agent.
"""

# Always verify certificates. Deliberately no opt-out flag exists here.
VERIFY_SSL = True


def mec_auth_headers(config) -> dict:
    """Headers for MEC-authenticated endpoints (DRF token + X-MEC-ID).

    Requires the device to be approved server-side. Note that for the
    heartbeat endpoint the legacy body credentials (mec_id + auth_token)
    are used instead, exactly as the original agent did.
    """
    headers = {"Content-Type": "application/json"}
    if config.get("token") and config.get("device_id"):
        headers["Authorization"] = f"Token {config.get('token')}"
        headers["X-MEC-ID"] = config.get("device_id")
    return headers


def validate_task_assignment(task, config, logger) -> bool:
    """Defense in depth: only execute tasks assigned to this device."""
    assigned = task.get("assigned_mec")
    if assigned and config.get("device_id") and assigned != config.get("device_id"):
        logger.error(
            "Security rejection: task %s is assigned to %s, not this device (%s); refusing to execute",
            task.get("task_id"), assigned, config.get("device_id"),
        )
        return False
    return True


def validate_privacy_policy(task, logger) -> bool:
    """LOCAL_ONLY tasks must never be processed/downloaded by the MEC tier.

    Mirrors the backend storage policy (LOCAL_ONLY -> LOCAL_STORAGE only;
    TRUSTED_EDGE / CLOUD_ALLOWED -> MEC tier eligible).
    """
    policy = (task.get("privacy_policy") or "TRUSTED_EDGE").upper()
    if policy == "LOCAL_ONLY":
        logger.error(
            "Security-policy rejection: task %s is LOCAL_ONLY and must not run on a MEC device",
            task.get("task_id"),
        )
        return False
    return True

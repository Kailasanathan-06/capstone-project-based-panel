# Backend API used by the agent

Base path: `/api/mec/`

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| POST | `pairing-challenge/` | none (IP-bound, rate-limited) | Issue single-use challenge |
| POST | `register/` | pairing code + challenge | Create device; returns device_id, auth_token, DRF token |
| POST | `heartbeat/` | mec_id + auth_token | Online signal + telemetry; returns approval status |
| GET | `connected/` | none | Backend health / connected device summary |
| GET | `` | none | MEC API availability |
| GET | `<id>/next-task/` | DRF token + `X-MEC-ID` | Next assigned task (approved only) |
| GET | `<id>/task-file/` | DRF token + `X-MEC-ID` | Download task input (streamed, checksum header) |
| POST | `<id>/report-result/` | DRF token + `X-MEC-ID` | Report task result |
| GET | `<id>/` | session/DRF | Device detail |
| POST | `pairing-codes/` | session | Create pairing code (dashboard) |
| POST | `<id>/approve/` \| `<id>/reject/` | session | Approve / withdraw approval |
| POST | `<id>/revoke/` \| `<id>/unrevoke/` | session | Revoke / restore a device |

## Registration sequence

1. `POST pairing-challenge/` → `{challenge_id, expires_in_seconds}`.
   The challenge is bound to the caller's source IP and is single-use.
2. `POST register/` with `pairing_code`, `challenge_id`, `system_name`,
   `server_url`, `agent_version`.
   - `201` → `{device_id, auth_token, token, approval_status, ...}`
   - `400` → `{error}` (invalid/expired/used code, or bad challenge)
   - `429` → too many failed attempts from this IP
3. The agent persists `device_id`, `auth_token`, `token`, `server_url`.
4. The device starts `PENDING`; it must be approved before tasks are assigned.

## Heartbeat response

```json
{
  "device_id": "MEC-1A2",
  "status": "ONLINE",
  "approval_status": "APPROVED",
  "approved": true,
  "last_seen": "...",
  "next_action": "acknowledged"
}
```

A `401` response means the device ID/token pair is invalid and re-pairing is
required. The agent never treats a failed heartbeat as success.

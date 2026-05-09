# NUI password & session — operator guide

> Covers: setting the login password on a fresh deploy, rotating it later,
> tuning session/refresh TTLs, and forcing every existing operator to re-login.
> Wired up by INT-016 (silent refresh) + INT-016A (env-overridable TTLs).

## TL;DR

| Goal | Command |
|---|---|
| Set password on a fresh deploy | `echo -n 'pass' > secrets/nautilus_ui_password.secret && chmod 600 secrets/nautilus_ui_password.secret` |
| Rotate password (interactive) | `scripts/rotate_nui_password.sh` |
| Rotate password (one-shot) | `scripts/rotate_nui_password.sh 'new-pass'` |
| Generate a strong random password | `scripts/rotate_nui_password.sh --random` |
| Make sessions last 30 minutes instead of 15 | set `NAUTILUS_UI_ACCESS_TTL_S=1800` in `.env` and restart manager |
| Make refresh cookie last 7 days instead of 30 | set `NAUTILUS_UI_REFRESH_TTL_S=604800` in `.env` and restart manager |
| Force every existing user to re-login NOW | rotate `secrets/nautilus_ui_secret.secret` (the JWT signing key) and restart manager |

---

## 1. Where the password lives

The password is a **Docker secret**, not an env var or a file in the source tree.

- File on the host: `secrets/nautilus_ui_password.secret`
- Mode required: `600` (read-only owner; the container reads it as the manager UID)
- Mounted into the container at: `/run/secrets/nautilus_ui_password`
- Read by the manager via env var `NAUTILUS_UI_PASSWORD_FILE` (set in `docker-compose.yml`)

Resolution order in [`auth.py`](../nui/manager/auth.py):

```
NAUTILUS_UI_PASSWORD_FILE  (Docker secret path)   — preferred
   ↓ fallback
NAUTILUS_UI_PASSWORD       (literal env var)      — dev only; visible in `ps`
   ↓ fallback
[disabled — every login attempt 401]
```

## 2. Fresh deploy — set the password

```bash
# strong, ~24-char password
PASS=$(head -c 32 /dev/urandom | base64 | tr -d '/+= \n' | cut -c1-24)
echo "Save this password somewhere safe: $PASS"
echo -n "$PASS" > secrets/nautilus_ui_password.secret
chmod 600 secrets/nautilus_ui_password.secret
docker compose up -d manager
```

Verify:

```bash
curl -sS -X POST http://localhost:8096/api/v1/token/login \
  -H 'Content-Type: application/json' \
  -d "$(printf '{"password":"%s"}' "$PASS")"
# expect: {"access_token":"…","refresh_token":"…"}
```

If you forget to chmod 600, the manager logs a warning at startup and the
container's healthcheck still passes — but anyone with shell access on the
host can read the file. **Always `chmod 600`.**

## 3. Rotate the password later

The convenience script handles writing, restarting, and verifying:

```bash
# Interactive (recommended on shared workstations — no shell history)
scripts/rotate_nui_password.sh

# One-shot (avoid in shared shells; ends up in your bash history)
scripts/rotate_nui_password.sh 'new-pass'

# Generate + use a strong random password (printed once, never logged)
scripts/rotate_nui_password.sh --random
```

The script:

1. Writes the new value to `secrets/nautilus_ui_password.secret` (mode 600).
2. `docker compose restart manager` so the new value is loaded at startup.
3. Probes `POST /api/v1/token/login` to confirm the new password works.
4. Returns non-zero if the probe fails so CI can fail loud.

**What it does NOT do:**

- It does NOT invalidate existing sessions — anyone holding a valid access OR
  refresh token can keep using the system until the token's TTL elapses. To
  force-evict every existing user immediately, see §5.
- It does NOT distribute the password to other operators. That's an
  out-of-band task (1Password, Bitwarden, etc.).

## 4. Tune session and refresh TTLs

`.env`:

```bash
# Default 900 (15 min). Range [60, 86400] — bounded so a typo can't produce
# a 1-second session that requires re-login on every click.
NAUTILUS_UI_ACCESS_TTL_S=900

# Default 2592000 (30 days). Range [3600, 31536000] — bounded so an "8" typo
# (8 seconds) doesn't force operators back to login every minute.
NAUTILUS_UI_REFRESH_TTL_S=2592000
```

Apply:

```bash
docker compose up -d manager   # picks up new env on next start
```

How they interact (post INT-016):

- The browser holds three cookies after login:
  - `nautilus_session` (HttpOnly) — TTL = `NAUTILUS_UI_ACCESS_TTL_S`
  - `nautilus_csrf` (JS-readable) — TTL = `NAUTILUS_UI_ACCESS_TTL_S`
  - `nautilus_refresh` (HttpOnly, path=`/api/v1/token`) — TTL = `NAUTILUS_UI_REFRESH_TTL_S`
- Every page load + every API call within the access TTL: cookies sent → request authorised.
- After the access TTL elapses: the next API call returns 401 → SPA silently calls `POST /api/v1/token/refresh` (sending the refresh cookie automatically) → manager mints a new access token + re-issues `nautilus_session` and `nautilus_csrf` → SPA replays the original request.
- After the refresh TTL elapses: refresh returns 401 → SPA shows the relogin overlay.

**Pick a profile that matches your threat model:**

| Profile | Access TTL | Refresh TTL | When |
|---|---|---|---|
| Long-living personal workstation | 1800 (30 min) | 7776000 (90 d) | Single operator, locked screen |
| Shared workstation / office | 900 (15 min) | 86400 (1 d) | Multiple operators sharing keyboard |
| Hands-off monitoring | 7200 (2 h) | 31536000 (365 d) | Dashboard left open on a TV |
| High-security | 600 (10 min) | 28800 (8 h) | Audited environment, force re-login per shift |

Default (15 min / 30 d) is a reasonable middle ground for a home/team trading box.

## 5. Force-evict every existing operator (rotate JWT signing key)

If you suspect a token leaked or you want to invalidate all sessions:

```bash
# Generate a fresh signing key
NEW_SECRET="$(head -c 32 /dev/urandom | base64)"
echo -n "$NEW_SECRET" > secrets/nautilus_ui_secret.secret
chmod 600 secrets/nautilus_ui_secret.secret
docker compose restart manager
```

The new key won't validate any tokens issued under the old key, so every
existing access AND refresh cookie immediately fails as 401. Operators must
log in fresh.

Both `nautilus_ui_password.secret` AND `nautilus_ui_secret.secret` should be
rotated together if a credential is suspected leaked.

## 6. Login rate limit

`auth.py` enforces 5 failed logins per IP per 5 minutes (`HTTP 429`).
Counter is in-process — restart the manager to clear it. The
`scripts/rotate_nui_password.sh` script restarts the manager as part of its
flow, so it incidentally clears the counter too.

## 7. SSE / EventSource auth nuance

Browsers can't send a Bearer header on `EventSource` connections. NUI's SSE
endpoint accepts the `nautilus_session` cookie instead. Implication: if you
rotate the JWT signing key (§5), all open SSE connections also drop and
reconnect with the new cookie after the SPA re-logs in.

## 8. Health/observability

- `GET /api/v1/admin/session` (auth-gated) returns the *current* operator's
  session metadata: user, role, login time, last activity, configured access
  TTL. The Settings page surfaces these values so you can sanity-check what
  the manager actually loaded.
- `GET /api/v1/admin/health.subsystems` does NOT expose auth state.
- `docker logs nt-v3-manager 2>&1 | grep -E '\[SEC\]|\[auth\]'` shows login
  successes, failed attempts, rate-limit triggers, and out-of-range TTL
  warnings.

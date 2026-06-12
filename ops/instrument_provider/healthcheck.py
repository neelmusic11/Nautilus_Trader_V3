"""RC-001 — instrument-provider sidecar healthcheck probe.

Replaces the previous Docker healthcheck, which shelled out to ``curl``
(absent from the ``python:3.12-slim`` image → ``curl: not found`` →
container permanently *unhealthy* even while ``/health`` returned 200),
and the stale Dockerfile ``HEALTHCHECK`` that probed plaintext ``http://``
against a server that now mandates mTLS (§9.6.2 — no plaintext path
admissible).

This probe speaks the same transport as ``client.py``: an mTLS ``GET``
to ``/health`` presenting the *dedicated healthcheck* client cert (H3 —
separate identity from the strategy-fleet client cert) and verifying the
server against the pinned CA bundle. It uses ``requests`` (already pinned
in the image), so no OS package is added to the hardened, read-only
sidecar.

Exit status is the Docker health signal: ``0`` healthy, ``1`` unhealthy.
Any 2xx from ``/health`` is healthy — the endpoint returns 200 in both
``"ok"`` and ``"starting"`` cache states. This is **liveness, not
readiness** (matching the old ``curl --fail`` semantics): a sidecar whose
refresh thread has wedged still answers 200 here while ``/instruments``
503s. That parity is intentional for RC-001; readiness-gating (fail when
both caches are cold past a grace window) is a deferred follow-up, not
this change.

The default URL uses the service name ``instrument-provider`` (a cert SAN
+ the cert CN), NOT ``localhost`` — production server certs deliberately
drop the loopback SAN (init-sidecar-certs.sh, H2 2026-05-31 audit), so an
mTLS probe to ``localhost`` would fail hostname verification. The
container resolves its own service name on the docker network.

Configuration (env, with production defaults matching the compose mounts):
  * ``SIDECAR_HEALTHCHECK_URL``  — default ``https://instrument-provider:8765/health``
  * ``SIDECAR_HEALTHCHECK_CERT`` — default ``/secrets/sidecar/sidecar_healthcheck.crt``
  * ``SIDECAR_HEALTHCHECK_KEY``  — default ``/secrets/sidecar/sidecar_healthcheck.key``
  * ``SIDECAR_SSL_CA_CERTS``     — default ``/secrets/sidecar/sidecar_ca.crt``
    (same var the server uses for its pinned CA)
  * ``SIDECAR_HEALTHCHECK_TIMEOUT_S`` — default ``3``

For local/unit use the URL may be ``http://...``; plaintext is allowed
ONLY when the URL is not https. An ``https://`` URL without all three of
cert/key/CA is a hard failure (never ``verify=False`` — that would accept
any CA-signed cert and defeat the pin; mirrors client.py's H1 guard).
"""

from __future__ import annotations

import os
import sys

import requests


def _env(name: str, default: str) -> str:
    # Unset → default. Explicitly set (even to empty) → honour it, so an
    # operator who blanks a cert path trips the fail-closed guard rather
    # than silently getting the default back.
    val = os.environ.get(name)
    return default if val is None else val.strip()


def probe() -> tuple[bool, str]:
    """Run one healthcheck. Returns ``(ok, detail)``; never raises."""
    url = _env("SIDECAR_HEALTHCHECK_URL", "https://instrument-provider:8765/health")
    cert_file = _env("SIDECAR_HEALTHCHECK_CERT", "/secrets/sidecar/sidecar_healthcheck.crt")
    key_file = _env("SIDECAR_HEALTHCHECK_KEY", "/secrets/sidecar/sidecar_healthcheck.key")
    ca_file = _env("SIDECAR_SSL_CA_CERTS", "/secrets/sidecar/sidecar_ca.crt")
    try:
        timeout = float(_env("SIDECAR_HEALTHCHECK_TIMEOUT_S", "3"))
    except ValueError:
        timeout = 3.0

    kwargs: dict = {"timeout": timeout}
    if url.startswith("https://"):
        # mTLS required. Refuse to proceed without the full cert/key/CA
        # triple — falling back to verify=False would accept any CA-signed
        # server cert (MITM). Fail loud instead (client.py H1 precedent).
        if not (cert_file and key_file and ca_file):
            return False, (
                "https healthcheck URL but SIDECAR_HEALTHCHECK_CERT / "
                "SIDECAR_HEALTHCHECK_KEY / SIDECAR_SSL_CA_CERTS not all set"
            )
        kwargs["cert"] = (cert_file, key_file)
        kwargs["verify"] = ca_file

    try:
        resp = requests.get(url, **kwargs)
    except Exception as exc:  # connection refused, TLS handshake, timeout
        return False, f"request to {url} failed: {exc!r}"

    if not (200 <= resp.status_code < 300):
        return False, f"{url} returned HTTP {resp.status_code}"
    return True, f"{url} HTTP {resp.status_code}"


def main() -> int:
    ok, detail = probe()
    if ok:
        return 0
    # Surface the reason to the Docker health log (operator-readable).
    print(f"instrument-provider healthcheck FAILED: {detail}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

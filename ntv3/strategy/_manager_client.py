"""Shared manager HTTP client for the ntv3 mutating lifecycle verbs (BP-002).

The read-only BP-001 verbs (`list`/`status`/`logs`) read local overlay files +
`docker inspect` and never touch the manager. The mutating verbs
(`restart`/`pause`/`resume`/`force-exit`) are the CLI's first HTTP integration:
each is a thin wrapper around an EXISTING manager REST endpoint that funnels
into the Phase 15 canonical command ingress (`enqueue_command`). This module
owns the single HTTP path so auth, CSRF, URL resolution, and the
error→operator-message mapping stay consistent across the four verbs.

No new dependency: this uses the stdlib `urllib`, matching the project's
stdlib-only posture (the manager's own JWT is stdlib-hmac).

Connection model (PF8.1 static/non-live boundary)
=================================================
- Manager URL: explicit `--manager-url`, then a verified signed install
  manifest at `$NTV4_SIGNED_INSTALL_CONFIG`, then the explicit legacy
  `$NTV3_MANAGER_URL` override. There is no implicit localhost fallback.
- Auth: a manager-issued JWT access token via `--token`, else env `NTV3_TOKEN`.
  Sent as `Authorization: Bearer <token>`.
- CSRF: the manager's `require_csrf_token` is a STATELESS double-submit check —
  it only asserts the `nautilus_csrf` cookie equals the `X-CSRF-Token` header
  (no server-side store, no Bearer exemption). A non-browser client satisfies
  it by sending one self-generated nonce as BOTH the cookie and the header.
  This is correct, not a bypass: double-submit CSRF defends against a browser
  silently attaching its cookie on a cross-site request; a CLI that sets every
  header itself is not the threat the check is built for.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Optional, Tuple, Union
from urllib.parse import urlsplit

from nui.sdk.supervisor_onboarding_contract import resolve_signed_manager_url

DEFAULT_MANAGER_URL = None
_CSRF_COOKIE = "nautilus_csrf"
_CSRF_HEADER = "X-CSRF-Token"
DEFAULT_TIMEOUT_S = 30


class ManagerClientError(Exception):
    """Transport-level failure (unreachable / timeout / malformed URL).

    Carries an operator-facing message and the exit code the caller should
    return (2 = system error). Distinct from an HTTP error response, which is
    returned as a CallResult so the caller can show the endpoint's own detail.
    """

    def __init__(self, message: str, exit_code: int = 2) -> None:
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code


@dataclass
class CallResult:
    """Outcome of a manager call. `ok` is True for 2xx; otherwise `error` holds
    an operator-facing message and `exit_code` the code the verb should return."""

    ok: bool
    status: int
    data: Union[dict, list, str, None]
    error: str = ""
    exit_code: int = 0


def add_connection_args(parser: argparse.ArgumentParser) -> None:
    """Add `--manager-url` / `--token` to a mutating verb's subparser."""
    parser.add_argument(
        "--manager-url",
        default=None,
        help=(
            "Explicit manager base URL override. Otherwise use a verified "
            "$NTV4_SIGNED_INSTALL_CONFIG, then $NTV3_MANAGER_URL; there is "
            "no implicit default."
        ),
    )
    parser.add_argument(
        "--token",
        default=None,
        help="Manager JWT access token (default: $NTV3_TOKEN).",
    )


def _normalize_manager_url(value: str, *, source: str) -> str:
    url = value.strip()
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ManagerClientError(f"Invalid manager URL from {source}.")
    return url.rstrip("/")


def resolve_manager_url(arg: Optional[str]) -> str:
    """Resolve a manager URL without a hard-coded or implicit target.

    An explicit CLI URL is an operator-supplied override. The normal implicit
    source is a signed install manifest whose signature was verified by the
    installer. The legacy environment variable remains an explicit development
    override for existing offline CLI tests and local authoring.
    """

    if arg and arg.strip():
        return _normalize_manager_url(arg, source="--manager-url")

    install_config_path = os.environ.get("NTV4_SIGNED_INSTALL_CONFIG", "").strip()
    if install_config_path:
        try:
            with open(install_config_path, encoding="utf-8") as handle:  # noqa: PTH123
                install_config = json.load(handle)
            return resolve_signed_manager_url(install_config)
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
            if isinstance(exc, ManagerClientError):
                raise
            raise ManagerClientError(
                "The signed install config could not provide a verified manager URL."
            ) from exc

    env_url = os.environ.get("NTV3_MANAGER_URL", "").strip()
    if env_url:
        return _normalize_manager_url(env_url, source="$NTV3_MANAGER_URL")

    raise ManagerClientError(
        "No manager URL: provide --manager-url, a verified signed install config "
        "via $NTV4_SIGNED_INSTALL_CONFIG, or an explicit $NTV3_MANAGER_URL."
    )


def resolve_token(arg: Optional[str]) -> Optional[str]:
    """`--token` > $NTV3_TOKEN. None when unset (caller renders a clear error)."""
    tok = arg if arg is not None else os.environ.get("NTV3_TOKEN")
    tok = (tok or "").strip()
    return tok or None


# Single network seam — tests monkeypatch THIS, never the whole client, so the
# verb logic (URL build, auth, CSRF, error mapping) is exercised for real.
def _transport(req: urllib.request.Request, timeout: int) -> Tuple[int, bytes]:
    """Execute the request; return (status, body-bytes). Raises urllib errors."""
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (operator-supplied URL)
        return resp.status, resp.read()


def _parse_body(raw: bytes) -> Union[dict, list, str, None]:
    text = (raw or b"").decode("utf-8", "replace").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _detail(data: Union[dict, list, str, None], fallback: str) -> str:
    """Pull FastAPI's `{"detail": ...}` (or a plain string body) for the operator."""
    if isinstance(data, dict):
        det = data.get("detail")
        if isinstance(det, str) and det.strip():
            return det.strip()
        if det is not None:
            return json.dumps(det)
    if isinstance(data, str) and data.strip():
        return data.strip()
    return fallback


def post(
    path: str,
    body: Optional[dict],
    *,
    manager_url: str,
    token: str,
    timeout: int = DEFAULT_TIMEOUT_S,
) -> CallResult:
    """POST JSON to `manager_url + path` with Bearer auth + CSRF double-submit.

    Returns a CallResult. Transport failures (unreachable/timeout) raise
    ManagerClientError; HTTP error STATUSES (4xx/5xx) come back as a non-ok
    CallResult so the caller can surface the endpoint's own `detail`.
    """
    url = f"{manager_url}{path}"
    payload = json.dumps(body or {}).encode("utf-8")
    nonce = secrets.token_hex(16)
    req = urllib.request.Request(url, data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {token}")
    # Double-submit CSRF: same nonce in the cookie and the header.
    req.add_header(_CSRF_HEADER, nonce)
    req.add_header("Cookie", f"{_CSRF_COOKIE}={nonce}")

    try:
        status, raw = _transport(req, timeout)
    except urllib.error.HTTPError as e:
        data = _parse_body(e.read())
        code = int(e.code)
        # 401/403 (auth/CSRF), 404 (no such target), 409/422 (rejected by
        # endpoint guard) are operator-actionable → exit 1. 5xx is a manager
        # fault → exit 2.
        exit_code = 1 if 400 <= code < 500 else 2
        if code in (401, 403):
            msg = (
                f"The manager rejected the request as unauthorized (HTTP {code}: "
                f"{_detail(data, 'auth failed')}). Check $NTV3_TOKEN / --token is a "
                f"current manager access token."
            )
        else:
            msg = f"The manager rejected the request (HTTP {code}): {_detail(data, 'no detail')}."
        return CallResult(ok=False, status=code, data=data, error=msg, exit_code=exit_code)
    except urllib.error.URLError as e:
        # A connect/send timeout is wrapped by urllib in URLError (only a read
        # timeout surfaces as a bare TimeoutError below) — word it as a timeout,
        # not "down", so the operator's remediation is right (audit F8).
        if isinstance(e.reason, (TimeoutError, socket.timeout)):
            raise ManagerClientError(
                f"The manager at {manager_url} did not respond in time."
            ) from e
        raise ManagerClientError(
            f"Could not reach the manager at {manager_url} ({e.reason}). "
            f"Is it running, and is $NTV3_MANAGER_URL / --manager-url correct?"
        ) from e
    except TimeoutError as e:
        raise ManagerClientError(
            f"The manager at {manager_url} did not respond within {timeout}s."
        ) from e
    except (OSError, ValueError) as e:
        raise ManagerClientError(
            f"Could not reach the manager at {manager_url} ({type(e).__name__}: {e})."
        ) from e

    data = _parse_body(raw)
    if 200 <= status < 300:
        return CallResult(ok=True, status=status, data=data, exit_code=0)
    exit_code = 1 if 400 <= status < 500 else 2
    return CallResult(
        ok=False,
        status=status,
        data=data,
        error=f"The manager returned HTTP {status}: {_detail(data, 'no detail')}.",
        exit_code=exit_code,
    )

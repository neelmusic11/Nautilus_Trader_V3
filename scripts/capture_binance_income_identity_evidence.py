#!/usr/bin/env python3
"""Acquire one tightly bounded Binance Demo income-identity fixture.

The command is a no-call dry-run unless ``--execute-signed-read`` is supplied.
It records a conservative call reservation before transport so a crash cannot
silently exceed the two-call operator authorization.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import stat
import sys
from contextlib import contextmanager
from decimal import InvalidOperation
from pathlib import Path
from typing import Any, Sequence

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from nui.sdk.venue_binance import (  # noqa: E402
    _make_signer,
    _parse_futures_income_event,
    _source_signed_get,
    load_credentials,
)


BASE_URL = "https://demo-fapi.binance.com"
ACCOUNT_NAMESPACE = "ntv3-demo-primary"
ENDPOINT = "/fapi/v1/income"
START_TIME_MS = 1_793_242_328_248
END_TIME_MS = 1_793_242_638_863
LIMIT = 1000
MAX_SIGNED_CALLS = 2
TIMEOUT_SECONDS = 10.0

DEFAULT_STATE_DIR = Path(
    "/home/neelesh/.local/state/nt-v3-forensics/2026-11-08-binance-income-identity"
)
DEFAULT_LOCK_DIR = Path("/home/neelesh/.local/state")
LOCK_FILE_NAME = ".nt-v3-binance-income-identity-2026-11-08.lock"
DEFAULT_EVIDENCE_DIR = REPOSITORY_ROOT / (
    "docs/sys_docs/_forensics/accounting/nui-pnl-misattribution/"
    "2026-11-08-binance-income-identity"
)
DEFAULT_AUTHORIZATION_RECORD = DEFAULT_EVIDENCE_DIR / "ACQUISITION_RECORD.md"
APPROVED_API_KEY_PATH = Path(
    "/home/neelesh/.config/superpowers/worktrees/NT-V3/"
    "universal-reconciliation-identity-repair-integration/"
    "secrets/binance_demo_api_key.secret"
)
APPROVED_API_SECRET_PATH = Path(
    "/home/neelesh/.config/superpowers/worktrees/NT-V3/"
    "universal-reconciliation-identity-repair-integration/"
    "secrets/binance_demo_api_secret.secret"
)
STATE_DIRECTORY_MODE = 0o700
EVIDENCE_DIRECTORY_MODE = 0o775
AUTHORIZATION_RECORD_MODE = 0o664
PRIVATE_FILE_MODE = 0o600

# The capture is file-credential-only. These deliberately unusual names are
# passed to the existing loader solely to disable fallback to ordinary runtime
# credential environment variables.
DISABLED_API_KEY_ENV = "__NUI_TASK8_FILE_ONLY_API_KEY_DISABLED__"
DISABLED_API_SECRET_ENV = "__NUI_TASK8_FILE_ONLY_API_SECRET_DISABLED__"

REQUIRED_ROW_FIELDS = frozenset(
    {
        "symbol",
        "incomeType",
        "income",
        "asset",
        "info",
        "time",
        "tranId",
        "tradeId",
    }
)
FORBIDDEN_METADATA_KEYS = frozenset(
    {
        "apikey",
        "apisecret",
        "headers",
        "query",
        "querystring",
        "requestheaders",
        "requestquery",
        "requesturl",
        "secret",
        "signature",
        "signedquerystring",
        "url",
        "xmbxapikey",
    }
)


def _scope() -> dict[str, Any]:
    return {
        "account_namespace": ACCOUNT_NAMESPACE,
        "base_url": BASE_URL,
        "end_time_ms": END_TIME_MS,
        "endpoint": ENDPOINT,
        "limit": LIMIT,
        "start_time_ms": START_TIME_MS,
    }


def _validate_fixed_scope() -> None:
    if _scope() != {
        "account_namespace": "ntv3-demo-primary",
        "base_url": "https://demo-fapi.binance.com",
        "end_time_ms": 1_793_242_638_863,
        "endpoint": "/fapi/v1/income",
        "limit": 1000,
        "start_time_ms": 1_793_242_328_248,
    }:
        raise RuntimeError("capture differs from the fixed Binance Demo scope")


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_raw_hash(row: dict[str, Any]) -> str:
    encoded = _canonical_json(row).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _normalized_key(value: Any) -> str:
    return "".join(character for character in str(value).lower() if character.isalnum())


def _reject_forbidden_metadata(value: Any) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if _normalized_key(key) in FORBIDDEN_METADATA_KEYS:
                raise ValueError("income response contained forbidden metadata")
            _reject_forbidden_metadata(child)
    elif isinstance(value, list):
        for child in value:
            _reject_forbidden_metadata(child)


def _validate_rows(
    rows: Any, *, enforce_response_limit: bool = True
) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        raise ValueError("income response was not a list")
    if enforce_response_limit and len(rows) > LIMIT:
        raise ValueError("income response exceeded the fixed requested limit")
    validated: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("income response row was not an object")
        _reject_forbidden_metadata(row)
        missing = REQUIRED_ROW_FIELDS - row.keys()
        if missing:
            raise ValueError(f"income row missing required fields: {sorted(missing)}")
        try:
            event = _parse_futures_income_event(
                row,
                fetched_at_ms=0,
                account_namespace=ACCOUNT_NAMESPACE,
            )
        except (InvalidOperation, KeyError, RuntimeError, TypeError, ValueError) as exc:
            raise ValueError(
                f"income row failed production parser: {type(exc).__name__}"
            ) from None
        if not START_TIME_MS <= event.event_time_ms <= END_TIME_MS:
            raise ValueError("income row fell outside the fixed acquisition window")
        if event.raw_payload_hash != canonical_raw_hash(row):
            raise ValueError(
                "income row canonical hash differed from production parser"
            )
        validated.append(row)
    return validated


def sanitized_conflicting_pair(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    validated = _validate_rows(rows, enforce_response_limit=False)
    by_identity: dict[tuple[str, str], tuple[dict[str, Any], str]] = {}
    for row in validated:
        income_type = row["incomeType"]
        transaction_id = str(row["tranId"])
        identity = (income_type, transaction_id)
        row_hash = canonical_raw_hash(row)
        previous = by_identity.get(identity)
        if previous is None:
            by_identity[identity] = (row, row_hash)
            continue
        previous_row, previous_hash = previous
        if previous_hash == row_hash:
            continue
        differing_fields = sorted(
            key
            for key in previous_row.keys() | row.keys()
            if key not in previous_row
            or key not in row
            or _canonical_json(previous_row[key]) != _canonical_json(row[key])
        )
        return {
            "identity": {
                "account_namespace": ACCOUNT_NAMESPACE,
                "incomeType": income_type,
                "tranId": transaction_id,
            },
            "differing_fields": differing_fields,
            "rows": [
                {"payload": previous_row, "raw_payload_hash": previous_hash},
                {"payload": row, "raw_payload_hash": row_hash},
            ],
        }
    return None


def _directory_flags() -> int:
    flags = os.O_RDONLY
    if hasattr(os, "O_DIRECTORY"):
        flags |= os.O_DIRECTORY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    return flags


def _open_secure_directory(
    path: Path,
    *,
    label: str,
    leaf_mode: int | None,
    create: bool,
    allow_missing: bool = False,
) -> int | None:
    path = path.absolute()
    if not path.is_absolute():
        raise RuntimeError(f"{label} must be absolute")
    descriptor = os.open(path.anchor, _directory_flags())
    try:
        parts = path.parts[1:]
        for index, part in enumerate(parts):
            is_leaf = index == len(parts) - 1
            try:
                child = os.open(part, _directory_flags(), dir_fd=descriptor)
            except FileNotFoundError:
                if allow_missing and not create:
                    os.close(descriptor)
                    return None
                if not create:
                    raise RuntimeError(f"{label} is unavailable") from None
                created = False
                try:
                    os.mkdir(part, STATE_DIRECTORY_MODE, dir_fd=descriptor)
                except FileExistsError:
                    pass
                else:
                    created = True
                if created:
                    os.fsync(descriptor)
                try:
                    child = os.open(part, _directory_flags(), dir_fd=descriptor)
                except OSError as exc:
                    raise RuntimeError(
                        f"{label} failed secure creation: {type(exc).__name__}"
                    ) from None
            except OSError as exc:
                raise RuntimeError(
                    f"{label} failed secure traversal: {type(exc).__name__}"
                ) from None
            metadata = os.fstat(child)
            mode = stat.S_IMODE(metadata.st_mode)
            if not stat.S_ISDIR(metadata.st_mode):
                os.close(child)
                raise RuntimeError(f"{label} contains a non-directory component")
            if is_leaf and leaf_mode is not None:
                if metadata.st_uid != os.getuid() or mode != leaf_mode:
                    os.close(child)
                    raise RuntimeError(
                        f"{label} must be current-user owned mode {leaf_mode:04o}"
                    )
            elif metadata.st_uid not in {0, os.getuid()} or mode & 0o002:
                os.close(child)
                raise RuntimeError(f"{label} contains an unsafe directory component")
            os.close(descriptor)
            descriptor = child
        return descriptor
    except Exception:
        os.close(descriptor)
        raise


def _write_json_at(
    directory_descriptor: int,
    name: str,
    payload: Any,
    *,
    exclusive: bool,
) -> None:
    flags = os.O_WRONLY | os.O_CREAT
    flags |= os.O_EXCL if exclusive else os.O_TRUNC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(name, flags, PRIVATE_FILE_MODE, dir_fd=directory_descriptor)
    try:
        os.fchmod(descriptor, PRIVATE_FILE_MODE)
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) != PRIVATE_FILE_MODE
        ):
            raise RuntimeError("secure JSON target is not a private regular file")
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            descriptor = -1
            json.dump(payload, handle, sort_keys=True, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _write_json_secure(
    path: Path,
    payload: Any,
    *,
    exclusive: bool,
    parent_mode: int = STATE_DIRECTORY_MODE,
) -> None:
    directory_descriptor = _open_secure_directory(
        path.parent,
        label="approved JSON parent directory",
        leaf_mode=parent_mode,
        create=False,
    )
    assert directory_descriptor is not None
    try:
        _write_json_at(
            directory_descriptor,
            path.name,
            payload,
            exclusive=exclusive,
        )
        os.fsync(directory_descriptor)
    finally:
        os.close(directory_descriptor)


def _write_state(path: Path, state: dict[str, Any]) -> None:
    directory_descriptor = _open_secure_directory(
        path.parent,
        label="approved state directory",
        leaf_mode=STATE_DIRECTORY_MODE,
        create=False,
    )
    assert directory_descriptor is not None
    temporary_name = f".{path.name}.tmp-{os.getpid()}"
    try:
        _write_json_at(
            directory_descriptor,
            temporary_name,
            state,
            exclusive=True,
        )
        os.replace(
            temporary_name,
            path.name,
            src_dir_fd=directory_descriptor,
            dst_dir_fd=directory_descriptor,
        )
        os.fsync(directory_descriptor)
    finally:
        try:
            os.unlink(temporary_name, dir_fd=directory_descriptor)
        except FileNotFoundError:
            pass
        os.close(directory_descriptor)


@contextmanager
def _acquisition_lock(lock_dir: Path):
    directory_descriptor = _open_secure_directory(
        lock_dir,
        label="approved stable lock directory",
        leaf_mode=None,
        create=False,
    )
    assert directory_descriptor is not None
    directory_metadata = os.fstat(directory_descriptor)
    if (
        directory_metadata.st_uid != os.getuid()
        or stat.S_IMODE(directory_metadata.st_mode) & 0o002
    ):
        os.close(directory_descriptor)
        raise RuntimeError(
            "approved stable lock directory must be current-user owned and "
            "non-world-writable"
        )
    flags = os.O_RDWR
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = -1
    locked = False
    try:
        try:
            descriptor = os.open(
                LOCK_FILE_NAME,
                flags | os.O_CREAT | os.O_EXCL,
                PRIVATE_FILE_MODE,
                dir_fd=directory_descriptor,
            )
            os.fchmod(descriptor, PRIVATE_FILE_MODE)
            os.fsync(directory_descriptor)
        except FileExistsError:
            descriptor = os.open(
                LOCK_FILE_NAME,
                flags,
                dir_fd=directory_descriptor,
            )
        except OSError as exc:
            raise RuntimeError(
                f"acquisition lock failed secure open: {type(exc).__name__}"
            ) from None
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) != PRIVATE_FILE_MODE
        ):
            raise RuntimeError("acquisition lock is not a private regular file")
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("acquisition is already running") from None
        locked = True
        yield
    finally:
        if locked:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        if descriptor >= 0:
            os.close(descriptor)
        os.close(directory_descriptor)


def _initial_state() -> dict[str, Any]:
    return {
        "calls_made": 0,
        "calls_reserved": 0,
        "call_2_eligible": False,
        "scope": _scope(),
        "status": "authorized",
        "stop_reason": None,
    }


def _secure_read_json(path: Path, *, label: str, parent_mode: int | None = None) -> Any:
    directory_descriptor = _open_secure_directory(
        path.parent,
        label=f"{label} parent directory",
        leaf_mode=parent_mode,
        create=False,
    )
    assert directory_descriptor is not None
    descriptor = -1
    try:
        metadata = os.stat(
            path.name,
            dir_fd=directory_descriptor,
            follow_symlinks=False,
        )
        if (
            not stat.S_ISREG(metadata.st_mode)
            or stat.S_IMODE(metadata.st_mode) != PRIVATE_FILE_MODE
            or metadata.st_uid != os.getuid()
        ):
            raise RuntimeError(f"{label} is not a private current-user regular file")
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        descriptor = os.open(path.name, flags, dir_fd=directory_descriptor)
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISREG(opened.st_mode)
            or stat.S_IMODE(opened.st_mode) != 0o600
            or opened.st_uid != os.getuid()
            or (opened.st_dev, opened.st_ino) != (metadata.st_dev, metadata.st_ino)
        ):
            raise RuntimeError(f"{label} changed during secure open")
        with os.fdopen(descriptor, encoding="utf-8") as handle:
            descriptor = -1
            return json.load(handle)
    except RuntimeError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"{label} failed secure validation: {type(exc).__name__}"
        ) from None
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        os.close(directory_descriptor)


def _load_state(path: Path) -> dict[str, Any]:
    if not os.path.lexists(path):
        return _initial_state()
    state = _secure_read_json(
        path,
        label="persisted capture state",
        parent_mode=STATE_DIRECTORY_MODE,
    )
    if not isinstance(state, dict) or state.get("scope") != _scope():
        raise RuntimeError("persisted capture state does not match fixed scope")
    expected_fields = {
        "calls_made",
        "calls_reserved",
        "call_2_eligible",
        "scope",
        "status",
        "stop_reason",
    }
    if set(state) != expected_fields:
        raise RuntimeError("persisted capture state fields are invalid")
    for field in ("calls_made", "calls_reserved"):
        value = state.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise RuntimeError("persisted capture state is invalid")
    calls_made = state["calls_made"]
    calls_reserved = state["calls_reserved"]
    if not calls_made <= calls_reserved <= MAX_SIGNED_CALLS:
        raise RuntimeError("persisted capture state call counts are invalid")
    eligible = state["call_2_eligible"]
    if not isinstance(eligible, bool):
        raise RuntimeError("persisted capture state eligibility is invalid")
    status = state["status"]
    reason = state["stop_reason"]
    if status == "authorized":
        if (calls_made, calls_reserved, eligible, reason) != (0, 0, False, None):
            raise RuntimeError("persisted capture state authorized invariant failed")
    elif status == "awaiting_optional_second_call":
        if (calls_made, calls_reserved, eligible, reason) != (1, 1, True, None):
            raise RuntimeError("persisted capture state call-2 invariant failed")
    elif status == "call_reserved":
        raise RuntimeError("a prior signed-call reservation is unresolved")
    elif status == "stopped":
        if (
            eligible
            or calls_reserved not in {1, 2}
            or calls_reserved - calls_made not in {0, 1}
            or not isinstance(reason, str)
            or not reason.strip()
        ):
            raise RuntimeError("persisted capture state stopped invariant failed")
    else:
        raise RuntimeError("persisted capture state status is invalid")
    return state


def _load_prior_raw_capture(path: Path) -> list[dict[str, Any]]:
    try:
        payload = _secure_read_json(
            path,
            label="prior raw capture",
            parent_mode=STATE_DIRECTORY_MODE,
        )
        rows = _validate_rows(payload)
        if len(rows) == LIMIT or sanitized_conflicting_pair(rows) is not None:
            raise RuntimeError("prior raw capture contradicts call-2 eligibility")
        return rows
    except RuntimeError:
        raise
    except (TypeError, ValueError) as exc:
        raise RuntimeError(
            f"prior raw capture failed secure validation: {type(exc).__name__}"
        ) from None


def _require_exact_directory(
    supplied: Path,
    approved: Path,
    *,
    label: str,
    mode: int,
    allow_missing: bool,
) -> None:
    if not supplied.is_absolute() or not approved.is_absolute():
        raise RuntimeError(f"exact approved {label} directory must be absolute")
    if supplied.absolute() != approved.absolute():
        raise RuntimeError(f"exact approved {label} directory is required")
    descriptor = _open_secure_directory(
        supplied,
        label=f"approved {label} directory",
        leaf_mode=mode,
        create=False,
        allow_missing=allow_missing,
    )
    if descriptor is not None:
        os.close(descriptor)


def _secure_file_metadata(metadata: os.stat_result) -> tuple[int, ...]:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_uid,
        stat.S_IMODE(metadata.st_mode),
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_ctime_ns,
    )


def _secure_directory_identity(metadata: os.stat_result) -> tuple[int, ...]:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_uid,
        stat.S_IMODE(metadata.st_mode),
    )


def _verify_pinned_state_directory(
    path: Path,
    descriptor: int,
    original: os.stat_result,
) -> None:
    current_descriptor = _open_secure_directory(
        path,
        label="approved state directory",
        leaf_mode=STATE_DIRECTORY_MODE,
        create=False,
    )
    assert current_descriptor is not None
    try:
        expected = _secure_directory_identity(original)
        if (
            _secure_directory_identity(os.fstat(descriptor)) != expected
            or _secure_directory_identity(os.fstat(current_descriptor)) != expected
        ):
            raise RuntimeError("approved state directory changed during acquisition")
    finally:
        os.close(current_descriptor)


def _open_exact_secure_leaf(
    supplied: Path,
    approved: Path,
    *,
    label: str,
    mode: int,
) -> tuple[int, os.stat_result]:
    if (
        not supplied.is_absolute()
        or not approved.is_absolute()
        or supplied.absolute() != approved.absolute()
    ):
        raise RuntimeError(f"{label} path is required")
    parent_descriptor = _open_secure_directory(
        supplied.parent,
        label=f"{label} parent directory",
        leaf_mode=None,
        create=False,
    )
    assert parent_descriptor is not None
    descriptor = -1
    try:
        before = os.stat(
            supplied.name,
            dir_fd=parent_descriptor,
            follow_symlinks=False,
        )
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_uid != os.getuid()
            or stat.S_IMODE(before.st_mode) != mode
        ):
            raise RuntimeError(
                f"{label} must be a current-user regular file mode {mode:04o}"
            )
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        descriptor = os.open(supplied.name, flags, dir_fd=parent_descriptor)
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISREG(opened.st_mode)
            or opened.st_uid != os.getuid()
            or stat.S_IMODE(opened.st_mode) != mode
            or _secure_file_metadata(opened) != _secure_file_metadata(before)
        ):
            raise RuntimeError(f"{label} changed during secure open")
        return descriptor, opened
    except RuntimeError:
        if descriptor >= 0:
            os.close(descriptor)
        raise
    except OSError as exc:
        if descriptor >= 0:
            os.close(descriptor)
        raise RuntimeError(
            f"{label} failed secure validation: {type(exc).__name__}"
        ) from None
    finally:
        os.close(parent_descriptor)


def _verify_pinned_secure_leaf(
    path: Path,
    descriptor: int,
    original: os.stat_result,
    *,
    label: str,
) -> None:
    parent_descriptor = _open_secure_directory(
        path.parent,
        label=f"{label} parent directory",
        leaf_mode=None,
        create=False,
    )
    assert parent_descriptor is not None
    try:
        current = os.stat(
            path.name,
            dir_fd=parent_descriptor,
            follow_symlinks=False,
        )
        opened = os.fstat(descriptor)
        expected = _secure_file_metadata(original)
        if (
            _secure_file_metadata(current) != expected
            or _secure_file_metadata(opened) != expected
        ):
            raise RuntimeError(f"{label} changed while credentials were loaded")
    except OSError as exc:
        raise RuntimeError(
            f"{label} failed post-load validation: {type(exc).__name__}"
        ) from None
    finally:
        os.close(parent_descriptor)


def _validate_artifacts_for_state(
    *,
    state: dict[str, Any],
    state_existed: bool,
    state_dir: Path,
    evidence_dir: Path,
) -> list[dict[str, Any]]:
    raw1 = state_dir / "raw-response-call-01.json"
    raw2 = state_dir / "raw-response-call-02.json"
    pair = evidence_dir / "sanitized-conflicting-pair.json"
    artifacts = (raw1, raw2, pair)
    status = state["status"]
    if status == "authorized":
        if any(os.path.lexists(path) for path in artifacts):
            if not state_existed:
                raise RuntimeError(
                    "orphan acquisition evidence exists without capture state"
                )
            raise RuntimeError("acquisition artifacts contradict authorized state")
        return []
    if status == "awaiting_optional_second_call":
        if os.path.lexists(raw2) or os.path.lexists(pair):
            raise RuntimeError("acquisition artifacts contradict call-2 state")
        return _load_prior_raw_capture(raw1)
    raise RuntimeError(f"acquisition state {status} permits no signed call")


def _outside_repository(path: Path) -> bool:
    resolved = path.resolve()
    try:
        resolved.relative_to(REPOSITORY_ROOT)
    except ValueError:
        return True
    return False


def _metadata(state: dict[str, Any], *, mode: str) -> dict[str, Any]:
    return {
        "call_2_eligible": bool(state.get("call_2_eligible", False)),
        "mode": mode,
        "scope": _scope(),
        "signed_calls_made": int(state.get("calls_made", 0)),
        "status": state.get("status", "dry-run"),
        "stop_reason": state.get("stop_reason"),
    }


def _run_capture_under_lock(
    *,
    state_dir: Path,
    evidence_dir: Path,
    api_key_path: Path,
    api_secret_path: Path,
    state_directory_pin: tuple[int, os.stat_result],
) -> dict[str, Any]:
    state_path = state_dir / "capture-state.json"
    state_existed = os.path.lexists(state_path)
    state = _load_state(state_path)
    if state.get("status") == "stopped":
        raise RuntimeError("acquisition is stopped")
    prior_rows = _validate_artifacts_for_state(
        state=state,
        state_existed=state_existed,
        state_dir=state_dir,
        evidence_dir=evidence_dir,
    )
    if state["calls_reserved"] >= MAX_SIGNED_CALLS:
        raise RuntimeError("signed-call authorization is exhausted")
    if state["calls_reserved"] == 1 and not state.get("call_2_eligible"):
        raise RuntimeError("second signed call is not eligible")
    state_directory_descriptor, state_directory_metadata = state_directory_pin
    _verify_pinned_state_directory(
        state_dir,
        state_directory_descriptor,
        state_directory_metadata,
    )

    approved_paths = (
        (api_key_path, APPROVED_API_KEY_PATH, "approved credential source (API key)"),
        (
            api_secret_path,
            APPROVED_API_SECRET_PATH,
            "approved credential source (API secret)",
        ),
    )
    pins: list[tuple[Path, int, os.stat_result, str]] = []
    try:
        for supplied, approved, label in approved_paths:
            descriptor, leaf_metadata = _open_exact_secure_leaf(
                supplied,
                approved,
                label=label,
                mode=PRIVATE_FILE_MODE,
            )
            pins.append((supplied, descriptor, leaf_metadata, label))
        credentials = load_credentials(
            api_key_path=str(api_key_path),
            api_secret_path=str(api_secret_path),
            api_key_env=DISABLED_API_KEY_ENV,
            api_secret_env=DISABLED_API_SECRET_ENV,
        )
        if credentials is None:
            raise RuntimeError("file credentials are unavailable")
        for path, descriptor, original, label in pins:
            _verify_pinned_secure_leaf(
                path,
                descriptor,
                original,
                label=label,
            )
    finally:
        for _path, descriptor, _leaf_metadata, _label in pins:
            os.close(descriptor)
    api_key, api_secret = credentials
    try:
        _, sign = _make_signer(api_secret)
    except Exception as exc:
        raise RuntimeError(
            f"existing signer rejected credential type: {type(exc).__name__}"
        ) from None

    call_number = state["calls_reserved"] + 1
    state["calls_reserved"] = call_number
    state["call_2_eligible"] = False
    state["status"] = "call_reserved"
    _write_state(state_path, state)

    _verify_pinned_state_directory(
        state_dir,
        state_directory_descriptor,
        state_directory_metadata,
    )
    try:
        response = _source_signed_get(
            BASE_URL,
            api_key,
            sign,
            ENDPOINT,
            {
                "startTime": START_TIME_MS,
                "endTime": END_TIME_MS,
                "limit": LIMIT,
            },
            TIMEOUT_SECONDS,
        )
    except Exception as exc:
        state["status"] = "stopped"
        state["stop_reason"] = f"signed_call_failed:{type(exc).__name__}"
        _write_state(state_path, state)
        raise RuntimeError("bounded signed read failed; acquisition stopped") from None

    try:
        rows = _validate_rows(response)
    except (TypeError, ValueError) as exc:
        state["calls_made"] = call_number
        state["status"] = "stopped"
        state["stop_reason"] = f"response_validation_failed:{type(exc).__name__}"
        _write_state(state_path, state)
        raise RuntimeError("signed response failed safe validation") from None

    raw_path = state_dir / f"raw-response-call-{call_number:02d}.json"
    _write_json_secure(
        raw_path,
        rows,
        exclusive=True,
        parent_mode=STATE_DIRECTORY_MODE,
    )
    state["calls_made"] = call_number

    pair = sanitized_conflicting_pair([*prior_rows, *rows])
    differing_fields: list[str] = []
    pair_path: Path | None = None
    if pair is not None:
        pair_path = evidence_dir / "sanitized-conflicting-pair.json"
        _write_json_secure(
            pair_path,
            pair,
            exclusive=True,
            parent_mode=EVIDENCE_DIRECTORY_MODE,
        )
        differing_fields = list(pair["differing_fields"])
        state["status"] = "stopped"
        state["stop_reason"] = (
            "conflicting_pair_reproduced_response_at_limit"
            if len(rows) == LIMIT
            else "conflicting_pair_reproduced"
        )
    elif len(rows) == LIMIT:
        state["status"] = "stopped"
        state["stop_reason"] = "response_at_limit_completeness_unproven"
    elif call_number == 1:
        state["call_2_eligible"] = True
        state["status"] = "awaiting_optional_second_call"
        state["stop_reason"] = None
    else:
        state["status"] = "stopped"
        state["stop_reason"] = "conflict_not_reproduced_in_two_calls"
    _write_state(state_path, state)

    metadata = _metadata(state, mode="execute-signed-read")
    metadata["differing_fields"] = differing_fields
    metadata["raw_capture_path"] = str(raw_path)
    metadata["sanitized_pair_path"] = str(pair_path) if pair_path else None
    return metadata


def run_capture(
    *,
    execute_signed_read: bool = False,
    state_dir: Path = DEFAULT_STATE_DIR,
    evidence_dir: Path = DEFAULT_EVIDENCE_DIR,
    authorization_record: Path = DEFAULT_AUTHORIZATION_RECORD,
    api_key_path: Path | None = None,
    api_secret_path: Path | None = None,
) -> dict[str, Any]:
    _validate_fixed_scope()
    if not execute_signed_read:
        return _metadata(_initial_state(), mode="dry-run")

    state_dir = Path(state_dir)
    evidence_dir = Path(evidence_dir)
    authorization_record = Path(authorization_record)
    _require_exact_directory(
        state_dir,
        DEFAULT_STATE_DIR,
        label="state",
        mode=STATE_DIRECTORY_MODE,
        allow_missing=True,
    )
    _require_exact_directory(
        evidence_dir,
        DEFAULT_EVIDENCE_DIR,
        label="evidence",
        mode=EVIDENCE_DIRECTORY_MODE,
        allow_missing=False,
    )
    if not _outside_repository(state_dir):
        raise RuntimeError("raw capture and call state must remain outside Git")
    authorization_descriptor, authorization_metadata = _open_exact_secure_leaf(
        authorization_record,
        DEFAULT_AUTHORIZATION_RECORD,
        label="exact acquisition authorization record",
        mode=AUTHORIZATION_RECORD_MODE,
    )
    os.close(authorization_descriptor)
    if authorization_metadata.st_size == 0:
        raise RuntimeError("nonempty acquisition authorization record is required")
    if api_key_path is None or api_secret_path is None:
        raise RuntimeError("file credential paths are required")
    api_key_path = Path(api_key_path)
    api_secret_path = Path(api_secret_path)
    approved_paths = (
        (api_key_path, APPROVED_API_KEY_PATH, "approved credential source (API key)"),
        (
            api_secret_path,
            APPROVED_API_SECRET_PATH,
            "approved credential source (API secret)",
        ),
    )
    if DISABLED_API_KEY_ENV in os.environ or DISABLED_API_SECRET_ENV in os.environ:
        raise RuntimeError("file-only credential fallback guard is not clean")
    for supplied, approved, label in approved_paths:
        if (
            not supplied.is_absolute()
            or not approved.is_absolute()
            or supplied.absolute() != approved.absolute()
        ):
            raise RuntimeError(f"{label} path is required")

    with _acquisition_lock(DEFAULT_LOCK_DIR):
        state_directory_descriptor = _open_secure_directory(
            state_dir,
            label="approved state directory",
            leaf_mode=STATE_DIRECTORY_MODE,
            create=True,
        )
        assert state_directory_descriptor is not None
        state_directory_metadata = os.fstat(state_directory_descriptor)
        try:
            return _run_capture_under_lock(
                state_dir=state_dir,
                evidence_dir=evidence_dir,
                api_key_path=api_key_path,
                api_secret_path=api_secret_path,
                state_directory_pin=(
                    state_directory_descriptor,
                    state_directory_metadata,
                ),
            )
        finally:
            os.close(state_directory_descriptor)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Capture the fixed Task 8 Binance Demo income window",
    )
    parser.add_argument("--execute-signed-read", action="store_true")
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR)
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE_DIR)
    parser.add_argument(
        "--authorization-record", type=Path, default=DEFAULT_AUTHORIZATION_RECORD
    )
    parser.add_argument("--api-key-file", type=Path)
    parser.add_argument("--api-secret-file", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    metadata = run_capture(
        execute_signed_read=args.execute_signed_read,
        state_dir=args.state_dir,
        evidence_dir=args.evidence_dir,
        authorization_record=args.authorization_record,
        api_key_path=args.api_key_file,
        api_secret_path=args.api_secret_file,
    )
    print(json.dumps(metadata, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

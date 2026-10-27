"""Tests for nui/sdk/dsn.py — canonical PG DSN resolver (AUD-025).

Coverage targets per A2.T2 Round 2 Lens 6 §A test-coverage spec:
  - Per-kind, per-tier resolution (4 kinds × 3 tiers)
  - Tier precedence (Tier 1 wins when all three set)
  - Cross-kind fallback (POSTGRES_DSN Tier-3 universal)
  - FileNotFoundError silent fallthrough
  - Empty / whitespace-only file → treated as miss
  - PermissionError → warning logged + continues
  - `tried` list isolation (empty env vars + nonexistent secrets NOT in tried)
  - Contract: existing shared kinds retain their single-DB fallback topology
  - resolve_dsn raises DSNUnresolvedError (subclass of RuntimeError)
  - resolve_dsn_or_none returns None on miss / DSN string on hit
  - Error message contains 'Tried (in order):' + each attempted path
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator

import pytest

from nui.sdk.dsn import (
    DSNUnresolvedError,
    Kind,
    resolve_dsn,
    resolve_dsn_or_none,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

_ALL_DSN_ENVS = [
    "TRADING_OPS_DSN_FILE", "POSTGRES_DSN_FILE", "PG_MARKETDATA_DSN_FILE",
    "ACCOUNTING_DSN_FILE", "TRADING_OPS_DSN", "POSTGRES_DSN", "PG_MARKETDATA_DSN",
    "ACCOUNTING_DSN",
]


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch) -> Iterator[None]:
    """Strip any leaking DSN env vars from the host so test cases start clean."""
    for var in _ALL_DSN_ENVS:
        monkeypatch.delenv(var, raising=False)
    yield


@pytest.fixture
def patch_secret_paths(monkeypatch, tmp_path):
    """Helper: redirect /run/secrets/* paths in _KIND_SECRETS to tmp paths.

    Returns a dict mapping logical secret name → tmp path that tests can write to.
    """
    from nui.sdk import dsn as dsn_mod

    secret_files = {
        "pg_dsn":              tmp_path / "pg_dsn",
        "trading_ops_dsn":     tmp_path / "trading_ops_dsn",
        "pg_strategy_dsn":     tmp_path / "pg_strategy_dsn",
        "pg_marketdata_dsn":   tmp_path / "pg_marketdata_dsn",
        "accounting_dsn":      tmp_path / "accounting_dsn",
    }

    patched_secrets: dict[str, list[str]] = {
        "trading_ops":  [str(secret_files["pg_dsn"]), str(secret_files["trading_ops_dsn"])],
        "strategy":     [str(secret_files["pg_strategy_dsn"]), str(secret_files["pg_dsn"])],
        "marketdata":   [str(secret_files["pg_marketdata_dsn"])],
        "accounting":   [str(secret_files["accounting_dsn"])],
    }
    monkeypatch.setattr(dsn_mod, "_KIND_SECRETS", patched_secrets)
    return secret_files


# ── Tier-1: fixed secret paths ──────────────────────────────────────────────

@pytest.mark.parametrize("kind,secret_key,dsn", [
    ("trading_ops", "pg_dsn",            "postgres://ops/nt_trading"),
    ("strategy",    "pg_strategy_dsn",   "postgres://strat/nt_trading"),
    ("marketdata",  "pg_marketdata_dsn", "postgres://md/nt_trading"),
    ("accounting",  "accounting_dsn",     "postgres://acct/nt_trading"),
])
def test_tier1_secret_path_per_kind(patch_secret_paths, kind, secret_key, dsn):
    patch_secret_paths[secret_key].write_text(dsn)
    assert resolve_dsn(kind) == dsn


def test_tier1_falls_through_to_secondary_secret(patch_secret_paths):
    """trading_ops first secret (pg_dsn) absent → falls through to trading_ops_dsn."""
    # pg_dsn not written → file does not exist
    patch_secret_paths["trading_ops_dsn"].write_text("postgres://ops/from_secondary")
    assert resolve_dsn("trading_ops") == "postgres://ops/from_secondary"


# ── Tier-2: *_FILE env pointers ─────────────────────────────────────────────

@pytest.mark.parametrize("kind,env_var", [
    ("trading_ops", "TRADING_OPS_DSN_FILE"),
    ("trading_ops", "POSTGRES_DSN_FILE"),
    ("strategy",    "POSTGRES_DSN_FILE"),
    ("marketdata",  "PG_MARKETDATA_DSN_FILE"),
    ("accounting",  "ACCOUNTING_DSN_FILE"),
])
def test_tier2_env_file_per_kind(patch_secret_paths, monkeypatch, tmp_path, kind, env_var):
    dsn_file = tmp_path / f"{env_var}.txt"
    dsn_file.write_text(f"postgres://via_{env_var}")
    monkeypatch.setenv(env_var, str(dsn_file))
    assert resolve_dsn(kind) == f"postgres://via_{env_var}"


# ── Tier-3: direct env values ───────────────────────────────────────────────

@pytest.mark.parametrize("kind,env_var", [
    ("trading_ops", "TRADING_OPS_DSN"),
    ("trading_ops", "POSTGRES_DSN"),
    ("strategy",    "POSTGRES_DSN"),
    ("marketdata",  "PG_MARKETDATA_DSN"),
    ("marketdata",  "POSTGRES_DSN"),
    ("accounting",  "ACCOUNTING_DSN"),
])
def test_tier3_direct_env_per_kind(patch_secret_paths, monkeypatch, kind, env_var):
    monkeypatch.setenv(env_var, f"postgres://direct_{env_var}")
    assert resolve_dsn(kind) == f"postgres://direct_{env_var}"


# ── Tier precedence ─────────────────────────────────────────────────────────

def test_tier1_wins_over_tier2_and_tier3(patch_secret_paths, monkeypatch, tmp_path):
    patch_secret_paths["pg_dsn"].write_text("postgres://tier1_secret")
    env_file = tmp_path / "env_file"
    env_file.write_text("postgres://tier2_env_file")
    monkeypatch.setenv("TRADING_OPS_DSN_FILE", str(env_file))
    monkeypatch.setenv("TRADING_OPS_DSN", "postgres://tier3_direct")
    assert resolve_dsn("trading_ops") == "postgres://tier1_secret"


def test_tier2_wins_over_tier3(patch_secret_paths, monkeypatch, tmp_path):
    env_file = tmp_path / "env_file"
    env_file.write_text("postgres://tier2_env_file")
    monkeypatch.setenv("TRADING_OPS_DSN_FILE", str(env_file))
    monkeypatch.setenv("TRADING_OPS_DSN", "postgres://tier3_direct")
    assert resolve_dsn("trading_ops") == "postgres://tier2_env_file"


# ── Edge cases: file states ─────────────────────────────────────────────────

def test_env_file_not_exists_falls_through(patch_secret_paths, monkeypatch):
    """env *_FILE points to nonexistent path → silent fallthrough to next tier."""
    monkeypatch.setenv("TRADING_OPS_DSN_FILE", "/nonexistent/abs/path.txt")
    monkeypatch.setenv("TRADING_OPS_DSN", "postgres://fallback")
    assert resolve_dsn("trading_ops") == "postgres://fallback"


def test_env_file_empty_treated_as_miss(patch_secret_paths, monkeypatch, tmp_path):
    """File exists but empty/whitespace → next tier attempted."""
    empty_file = tmp_path / "empty.txt"
    empty_file.write_text("  \n  ")
    monkeypatch.setenv("TRADING_OPS_DSN_FILE", str(empty_file))
    monkeypatch.setenv("TRADING_OPS_DSN", "postgres://fallback")
    assert resolve_dsn("trading_ops") == "postgres://fallback"


def test_secret_file_empty_treated_as_miss(patch_secret_paths, monkeypatch):
    """Secret file exists but empty → next tier attempted."""
    patch_secret_paths["pg_dsn"].write_text("")  # empty
    monkeypatch.setenv("TRADING_OPS_DSN", "postgres://fallback")
    assert resolve_dsn("trading_ops") == "postgres://fallback"


def test_permission_error_warns_and_continues(patch_secret_paths, monkeypatch, tmp_path, caplog):
    """Unreadable secret file → warning logged + falls through."""
    import logging
    unreadable = tmp_path / "unreadable"
    unreadable.write_text("postgres://secret")
    unreadable.chmod(0o000)  # no perms
    try:
        monkeypatch.setenv("TRADING_OPS_DSN_FILE", str(unreadable))
        monkeypatch.setenv("TRADING_OPS_DSN", "postgres://fallback")
        with caplog.at_level(logging.WARNING):
            result = resolve_dsn("trading_ops")
        assert result == "postgres://fallback"
        assert any("Cannot read DSN file" in rec.message for rec in caplog.records)
    finally:
        unreadable.chmod(0o644)  # restore so tmp_path can be cleaned up


# ── tried list isolation ────────────────────────────────────────────────────

def test_tried_list_excludes_empty_env_vars(patch_secret_paths, monkeypatch):
    """If env var is empty string, NOT added to tried list (and not attempted)."""
    monkeypatch.setenv("TRADING_OPS_DSN_FILE", "")
    monkeypatch.setenv("POSTGRES_DSN_FILE", "")
    monkeypatch.setenv("TRADING_OPS_DSN", "")
    monkeypatch.setenv("POSTGRES_DSN", "")
    with pytest.raises(DSNUnresolvedError) as exc:
        resolve_dsn("trading_ops")
    assert "(no env vars or secrets set)" in str(exc.value)


def test_tried_list_excludes_nonexistent_secrets(patch_secret_paths, monkeypatch):
    """Secret files that don't exist on disk are NOT in the tried list."""
    monkeypatch.setenv("TRADING_OPS_DSN", "postgres://fallback")
    # No secret files written; no env *_FILE set
    # resolve_dsn should succeed via Tier-3 with tried=['TRADING_OPS_DSN']
    # We can't introspect 'tried' externally — but we can confirm via raise path:
    monkeypatch.delenv("TRADING_OPS_DSN")
    with pytest.raises(DSNUnresolvedError) as exc:
        resolve_dsn("trading_ops")
    # No secrets exist and no envs set → tried list empty → marker string
    assert "(no env vars or secrets set)" in str(exc.value)


def test_tried_list_includes_attempted_paths_in_order(patch_secret_paths, monkeypatch, tmp_path):
    """When multiple things are tried but all empty, error lists each in order."""
    patch_secret_paths["pg_dsn"].write_text("")  # tier 1: exists but empty
    env_file = tmp_path / "env_file"
    env_file.write_text("")  # tier 2: exists but empty
    monkeypatch.setenv("TRADING_OPS_DSN_FILE", str(env_file))
    with pytest.raises(DSNUnresolvedError) as exc:
        resolve_dsn("trading_ops")
    msg = str(exc.value)
    assert str(patch_secret_paths["pg_dsn"]) in msg
    assert f"TRADING_OPS_DSN_FILE={env_file}" in msg


# ── Cross-kind & contract tests ─────────────────────────────────────────────

def test_all_three_kinds_resolve_to_same_dsn_when_universal_secret_present(patch_secret_paths):
    """Single-DB V3 topology: all 3 kinds → same DSN via /run/secrets/pg_dsn."""
    patch_secret_paths["pg_dsn"].write_text("postgres://nt_trading_shared")
    # marketdata does NOT fall back to /run/secrets/pg_dsn per v2 design, so this
    # contract holds only for trading_ops + strategy (which both include pg_dsn).
    # marketdata needs its own /run/secrets/pg_marketdata_dsn set.
    patch_secret_paths["pg_marketdata_dsn"].write_text("postgres://nt_trading_shared")
    assert resolve_dsn("trading_ops") == "postgres://nt_trading_shared"
    assert resolve_dsn("strategy") == "postgres://nt_trading_shared"
    assert resolve_dsn("marketdata") == "postgres://nt_trading_shared"


def test_marketdata_does_not_fall_back_to_trading_ops_secrets(patch_secret_paths, monkeypatch):
    """marketdata kind must NOT silently resolve to /run/secrets/pg_dsn (topology safety)."""
    patch_secret_paths["pg_dsn"].write_text("postgres://trading_ops_only")
    # No marketdata secret, no marketdata env var → must raise
    with pytest.raises(DSNUnresolvedError):
        resolve_dsn("marketdata")


def test_marketdata_tier3_universal_fallback_via_postgres_dsn(patch_secret_paths, monkeypatch):
    """marketdata may fall back to POSTGRES_DSN at Tier-3 only (back-compat)."""
    monkeypatch.setenv("POSTGRES_DSN", "postgres://universal_fallback")
    assert resolve_dsn("marketdata") == "postgres://universal_fallback"


# ── Miss behavior + or_none ─────────────────────────────────────────────────

def test_resolve_dsn_raises_on_total_miss(patch_secret_paths):
    """No secrets, no env vars → DSNUnresolvedError."""
    with pytest.raises(DSNUnresolvedError) as exc:
        resolve_dsn("strategy")
    assert "PostgreSQL DSN not configured for kind='strategy'" in str(exc.value)


def test_error_message_includes_hostname_for_container_attribution():
    """Operator must be able to attribute a DSN error to a specific container."""
    import socket
    with pytest.raises(DSNUnresolvedError) as exc:
        resolve_dsn("trading_ops")
    # Hostname is the container name in Docker; here it'll be the test host's
    # hostname. Just verify the bracketed prefix structure is present.
    assert f"[{socket.gethostname()}]" in str(exc.value)


def test_dsn_unresolved_error_is_runtime_error_subclass():
    """Existing `except RuntimeError` handlers must catch DSNUnresolvedError."""
    assert issubclass(DSNUnresolvedError, RuntimeError)


def test_resolve_dsn_or_none_returns_none_on_miss(patch_secret_paths):
    assert resolve_dsn_or_none("trading_ops") is None


def test_resolve_dsn_or_none_returns_string_on_hit(patch_secret_paths):
    patch_secret_paths["pg_dsn"].write_text("postgres://ok")
    assert resolve_dsn_or_none("trading_ops") == "postgres://ok"


# ── Error message content ───────────────────────────────────────────────────

def test_error_message_lists_setup_hints(patch_secret_paths):
    """Error message must point operators at the right env var names."""
    with pytest.raises(DSNUnresolvedError) as exc:
        resolve_dsn("marketdata")
    msg = str(exc.value)
    assert "PG_MARKETDATA_DSN_FILE" in msg
    assert "PG_MARKETDATA_DSN" in msg


def test_error_message_uses_canonical_marker_when_nothing_tried(patch_secret_paths):
    with pytest.raises(DSNUnresolvedError) as exc:
        resolve_dsn("strategy")
    assert "(no env vars or secrets set)" in str(exc.value)

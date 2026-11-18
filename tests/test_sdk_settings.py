"""B.1.T1 — Settings singleton tests.

Behavioural per `feedback_test_gates_must_be_behavioral.md`: tests
construct Settings + observe runtime behaviour (frozen-ness, env-var
resolution, mode validation, cache semantics). No substring-grep
gates; the contract is the runtime behaviour of the module.
"""
from __future__ import annotations

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pydantic import ValidationError

from nui.sdk.settings import (
    Settings,
    get_settings,
    reset_settings_cache_for_tests,
)


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """Ensure each test starts with a fresh cache so env stubs take effect."""
    reset_settings_cache_for_tests()
    yield
    reset_settings_cache_for_tests()


# ─────────────────────────────────────────────────────────────────────────────
# Frozen / extra-forbid invariants
# ─────────────────────────────────────────────────────────────────────────────

def test_settings_is_frozen_post_construction() -> None:
    """LD-24: load-once + immutable. Mutating a field must raise."""
    s = Settings()  # all defaults
    with pytest.raises(ValidationError):
        s.binance_mode = "live"  # type: ignore[misc]


def test_settings_rejects_unknown_field() -> None:
    """LD-9: extra='forbid'. An unknown field must error at construction."""
    with pytest.raises(ValidationError):
        Settings(unknown_field="oops")  # type: ignore[call-arg]


def test_settings_rejects_invalid_mode_literal() -> None:
    """The mode fields use Literal[...] — typo'd values must loud-fail."""
    with pytest.raises(ValidationError):
        Settings(binance_mode="demp")  # type: ignore[arg-type]


# ─────────────────────────────────────────────────────────────────────────────
# Env-var resolution via from_env()
# ─────────────────────────────────────────────────────────────────────────────

def test_from_env_defaults_when_unset(monkeypatch) -> None:
    """No env vars set → all fields use the declared defaults."""
    for key in (
        "BINANCE_MODE", "STRATEGY_MODE", "ACCOUNTING_MODE",
        "ACCOUNTING_LEDGER_MODE", "STRATEGY_ACCOUNTING_MODE",
        "STRATEGY_ACCOUNTING_DISPLAY_MAX_AGE_SECONDS",
        "CAPITAL_RESERVATION_MODE",
        "ACCOUNTING_POOL_KIND",
        "ACCOUNTING_SPOT_MARKETS", "INSTRUMENT_PROVIDER_URL",
        "INSTRUMENT_PROVIDER_CA_PATH", "INSTRUMENT_PROVIDER_CLIENT_CERT_PATH",
        "INSTRUMENT_PROVIDER_CLIENT_KEY_PATH",
        "REDIS_MEM_WARN_BYTES", "REDIS_MEM_CRIT_BYTES",
        "REDIS_MEM_COOLDOWN_SECS", "NTV3_NT_CORE_BUILD_MODE", "LOG_LEVEL",
    ):
        monkeypatch.delenv(key, raising=False)
    s = Settings.from_env()
    assert s.binance_mode == "demo"
    assert s.strategy_mode == "demo"
    assert s.accounting_mode == "off"
    assert s.accounting_ledger_mode == "shadow"
    assert s.strategy_accounting_mode == "off"
    assert s.strategy_accounting_display_max_age_seconds == 30
    assert s.capital_reservation_mode == "off"
    assert s.accounting_pool_kind == "futures"
    assert s.instrument_provider_url == ""
    assert s.redis_mem_warn_bytes == 1536 * 1024 * 1024
    assert s.redis_mem_crit_bytes == 1843 * 1024 * 1024
    assert s.redis_mem_cooldown_secs == 1800
    assert s.nt_core_build_mode == "local"
    assert s.log_level == "INFO"


def test_from_env_overrides_from_environment(monkeypatch) -> None:
    """Env-var override is the primary contract — every field reads
    from environment when present."""
    monkeypatch.setenv("BINANCE_MODE", "live")
    monkeypatch.setenv("STRATEGY_MODE", "testnet")
    monkeypatch.setenv("ACCOUNTING_MODE", "observe")
    monkeypatch.setenv("INSTRUMENT_PROVIDER_URL", "https://sidecar.local:8443")
    monkeypatch.setenv("INSTRUMENT_PROVIDER_CA_PATH", "/etc/ssl/ca.pem")
    monkeypatch.setenv("REDIS_MEM_WARN_BYTES", str(2 * 1024**3))
    monkeypatch.setenv("REDIS_MEM_CRIT_BYTES", str(3 * 1024**3))
    monkeypatch.setenv("REDIS_MEM_COOLDOWN_SECS", "600")
    monkeypatch.setenv("NTV3_NT_CORE_BUILD_MODE", "release")
    monkeypatch.setenv("LOG_LEVEL", "debug")  # case-insensitive

    s = Settings.from_env()
    assert s.binance_mode == "live"
    assert s.strategy_mode == "testnet"
    assert s.accounting_mode == "observe"
    assert s.instrument_provider_url == "https://sidecar.local:8443"
    assert s.instrument_provider_ca_path == "/etc/ssl/ca.pem"
    assert s.redis_mem_warn_bytes == 2 * 1024**3
    assert s.redis_mem_crit_bytes == 3 * 1024**3
    assert s.redis_mem_cooldown_secs == 600
    assert s.nt_core_build_mode == "release"
    assert s.log_level == "DEBUG"  # normalized to uppercase


def test_strategy_mode_falls_back_to_binance_mode(monkeypatch) -> None:
    """Legacy compose pattern: ${BINANCE_MODE:-demo} is the strategy
    mode default. STRATEGY_MODE unset → use BINANCE_MODE."""
    monkeypatch.setenv("BINANCE_MODE", "live")
    monkeypatch.delenv("STRATEGY_MODE", raising=False)
    s = Settings.from_env()
    assert s.binance_mode == "live"
    assert s.strategy_mode == "live"


def test_unknown_mode_string_coerces_to_demo_with_warning(monkeypatch, caplog) -> None:
    """Typo'd BINANCE_MODE in env → coerce to 'demo' + WARN log.

    Loud-fail at the Literal validator would crash all strategy
    containers if an operator set BINANCE_MODE=demmo across the fleet;
    coercing to safe default + warning is the safer ops choice.
    """
    monkeypatch.setenv("BINANCE_MODE", "demmo")  # typo
    with caplog.at_level("WARNING", logger="nui.sdk.settings"):
        s = Settings.from_env()
    assert s.binance_mode == "demo"
    assert any("BINANCE_MODE" in r.getMessage() and "demmo" in r.getMessage()
               for r in caplog.records)


def test_invalid_accounting_mode_fails_closed(monkeypatch) -> None:
    monkeypatch.setenv("ACCOUNTING_MODE", "enabled")
    with pytest.raises(ValidationError):
        Settings.from_env()


def test_phase2_accounting_settings_are_immutable_and_fail_closed(monkeypatch) -> None:
    monkeypatch.setenv("ACCOUNTING_LEDGER_MODE", "active")
    monkeypatch.setenv("ACCOUNTING_POOL_KIND", "spot")
    monkeypatch.setenv("ACCOUNTING_SPOT_MARKETS", "BTCUSDT:BTC:USDT")
    settings = Settings.from_env()
    assert settings.accounting_ledger_mode == "active"
    assert settings.accounting_pool_kind == "spot"
    assert settings.accounting_spot_markets == "BTCUSDT:BTC:USDT"
    with pytest.raises(ValidationError):
        Settings(accounting_ledger_mode="write")


@pytest.mark.parametrize("mode", ["off", "shadow", "display"])
def test_phase3_strategy_accounting_mode_accepts_only_supported_values(
    monkeypatch,
    mode: str,
) -> None:
    monkeypatch.setenv("STRATEGY_ACCOUNTING_MODE", mode)
    assert Settings.from_env().strategy_accounting_mode == mode


def test_phase3_strategy_accounting_mode_defaults_off_and_is_immutable(
    monkeypatch,
) -> None:
    monkeypatch.delenv("STRATEGY_ACCOUNTING_MODE", raising=False)
    settings = Settings.from_env()
    assert settings.strategy_accounting_mode == "off"
    with pytest.raises(ValidationError):
        settings.strategy_accounting_mode = "shadow"  # type: ignore[misc]


@pytest.mark.parametrize("mode", ["observe", "active", "enabled", ""])
def test_phase3_strategy_accounting_mode_rejects_unsupported_values(
    monkeypatch,
    mode: str,
) -> None:
    monkeypatch.setenv("STRATEGY_ACCOUNTING_MODE", mode)
    with pytest.raises(ValidationError):
        Settings.from_env()


@pytest.mark.parametrize("value", ["1", "15", "30"])
def test_task45_display_max_age_accepts_only_bounded_integer_seconds(
    monkeypatch, value: str,
) -> None:
    monkeypatch.setenv("STRATEGY_ACCOUNTING_DISPLAY_MAX_AGE_SECONDS", value)
    assert Settings.from_env().strategy_accounting_display_max_age_seconds == int(value)


@pytest.mark.parametrize("value", ["", "0", "31", "1.5", "seconds", " 3 "])
def test_task45_display_max_age_rejects_empty_out_of_range_or_noncanonical(
    monkeypatch, value: str,
) -> None:
    monkeypatch.setenv("STRATEGY_ACCOUNTING_DISPLAY_MAX_AGE_SECONDS", value)
    with pytest.raises((ValidationError, ValueError)):
        Settings.from_env()


@pytest.mark.parametrize("mode", ["off", "observe", "enforce"])
def test_phase4_capital_reservation_mode_accepts_only_supported_values(
    monkeypatch,
    mode: str,
) -> None:
    monkeypatch.setenv("CAPITAL_RESERVATION_MODE", mode)
    assert Settings.from_env().capital_reservation_mode == mode


def test_phase4_capital_reservation_mode_defaults_off_and_is_immutable(
    monkeypatch,
) -> None:
    monkeypatch.delenv("CAPITAL_RESERVATION_MODE", raising=False)
    settings = Settings.from_env()
    assert settings.capital_reservation_mode == "off"
    with pytest.raises(ValidationError):
        settings.capital_reservation_mode = "observe"  # type: ignore[misc]


@pytest.mark.parametrize("mode", ["", "shadow", "display", "active", "enabled"])
def test_phase4_capital_reservation_mode_rejects_empty_and_unsupported_values(
    monkeypatch,
    mode: str,
) -> None:
    monkeypatch.setenv("CAPITAL_RESERVATION_MODE", mode)
    with pytest.raises(ValidationError):
        Settings.from_env()


def test_phase4_capital_reservation_mode_is_read_once_by_cached_settings(
    monkeypatch,
) -> None:
    monkeypatch.setenv("CAPITAL_RESERVATION_MODE", "observe")
    first = get_settings()
    monkeypatch.setenv("CAPITAL_RESERVATION_MODE", "enforce")
    second = get_settings()
    assert first is second
    assert second.capital_reservation_mode == "observe"


def test_malformed_int_env_falls_back_with_warning(monkeypatch, caplog) -> None:
    """REDIS_MEM_WARN_BYTES=not_a_number must NOT crash boot. Fall back
    to default + warn so the operator sees the bad config."""
    monkeypatch.setenv("REDIS_MEM_WARN_BYTES", "lots_of_memory")
    with caplog.at_level("WARNING", logger="nui.sdk.settings"):
        s = Settings.from_env()
    assert s.redis_mem_warn_bytes == 1536 * 1024 * 1024
    assert any("REDIS_MEM_WARN_BYTES" in r.getMessage() for r in caplog.records)


def test_negative_int_value_rejected_at_validation() -> None:
    """The byte-count fields are `ge=0` so negative ints loud-fail at
    Settings(...) construction (NOT silently coerce)."""
    with pytest.raises(ValidationError):
        Settings(redis_mem_warn_bytes=-1)


# ─────────────────────────────────────────────────────────────────────────────
# get_settings() singleton + cache reset for tests
# ─────────────────────────────────────────────────────────────────────────────

def test_get_settings_returns_same_instance() -> None:
    """Singleton invariant: every caller sees the same object."""
    a = get_settings()
    b = get_settings()
    assert a is b


def test_get_settings_cache_persists_across_env_changes(monkeypatch) -> None:
    """LD-24: load-once + immutable. Changing env after first
    `get_settings()` must NOT change the cached singleton — this is
    the whole point of the singleton (FM-02 prevention)."""
    monkeypatch.setenv("BINANCE_MODE", "demo")
    s1 = get_settings()
    assert s1.binance_mode == "demo"

    monkeypatch.setenv("BINANCE_MODE", "live")  # post-boot change
    s2 = get_settings()
    assert s2 is s1  # SAME instance, env change ignored
    assert s2.binance_mode == "demo"  # unchanged


def test_reset_settings_cache_for_tests_rebuilds_from_env(monkeypatch) -> None:
    """The test-only reset is the ONLY way to pick up env changes
    mid-process. Required for test isolation."""
    monkeypatch.setenv("BINANCE_MODE", "demo")
    s1 = get_settings()
    assert s1.binance_mode == "demo"

    monkeypatch.setenv("BINANCE_MODE", "live")
    reset_settings_cache_for_tests()  # explicit drop
    s2 = get_settings()
    assert s2 is not s1
    assert s2.binance_mode == "live"


# ─────────────────────────────────────────────────────────────────────────────
# Module surface — exported API
# ─────────────────────────────────────────────────────────────────────────────

def test_module_exports_canonical_api() -> None:
    """__all__ must declare exactly the production API surface.
    The reset helper IS exported (tests use it) but is documented
    test-only inside the module."""
    mod = importlib.import_module("nui.sdk.settings")
    assert set(mod.__all__) == {
        "Settings",
        "get_settings",
        "reset_settings_cache_for_tests",
    }


def test_settings_imports_from_runner_sdk_bind_mount_topology(tmp_path: Path) -> None:
    """Runner containers mount ``nui/sdk`` as the top-level ``sdk`` package."""
    env = os.environ.copy()
    env.pop("STRATEGY_ACCOUNTING_MODE", None)
    env["PYTHONPATH"] = str(REPO_ROOT / "nui")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from sdk.settings import get_settings; "
                "assert get_settings().strategy_accounting_mode == 'off'"
            ),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_settings_uses_unambiguous_package_relative_risk_calendar_import() -> None:
    source = (REPO_ROOT / "nui/sdk/settings.py").read_text()

    assert "from .risk_calendar import validate_iana_timezone" in source
    assert "except ImportError" not in source


def test_settings_holds_no_dsn_field() -> None:
    """Per the module's design boundary, DSN fields stay in
    `nui/sdk/dsn.py` (fresh-read for secret rotation). Settings must
    NOT introduce DSN fields without revisiting the boundary doc.
    """
    field_names = set(Settings.model_fields.keys())
    forbidden = {
        "trading_ops_dsn", "strategy_dsn", "marketdata_dsn",
        "pg_dsn", "postgres_dsn", "database_dsn",
    }
    overlap = field_names & forbidden
    assert not overlap, (
        f"Settings must not hold DSN fields ({overlap}). DSNs live in "
        f"nui/sdk/dsn.py for secret-rotation support — see settings.py "
        f"module docstring 'Design boundary' section."
    )


def test_settings_holds_no_api_key_field() -> None:
    """Same boundary applies to API keys/secrets."""
    field_names = set(Settings.model_fields.keys())
    forbidden_prefixes = ("api_key", "api_secret", "binance_api", "secret_")
    matched = [
        f for f in field_names
        if any(f.startswith(p) for p in forbidden_prefixes)
    ]
    assert not matched, (
        f"Settings must not hold API keys/secrets ({matched}). "
        f"Secrets are read directly from /run/secrets/* at the call "
        f"site so rotation works without container restart."
    )

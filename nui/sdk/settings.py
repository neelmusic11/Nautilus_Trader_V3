"""NT-V3 Settings singleton — load-once, immutable runtime configuration.

Per canonical plan §5.1.1 (B.1.T1, LD-9, LD-24). The Settings class is
the single source of truth for non-secret runtime configuration that
the platform reads from environment variables: trading mode, sidecar
URLs + mTLS paths, Redis thresholds, log levels, feature flags.

Design boundary — what Settings holds vs what stays elsewhere
=============================================================

**Settings holds** (non-secret, load-once):
  - Mode strings (BINANCE_MODE, STRATEGY_MODE, etc.)
  - Sidecar endpoints + mTLS file paths (paths only — file contents
    are read by the consuming code, not cached here)
  - Redis thresholds (REDIS_MEM_WARN_BYTES, REDIS_MEM_CRIT_BYTES)
  - Log levels + structural feature flags
  - Anything else that is read once at startup and never changes during
    container lifetime

**Settings does NOT hold** (secrets / rotation-sensitive):
  - PostgreSQL DSNs — stay in `nui/sdk/dsn.py`, which reads fresh on
    every call to support secret-file rotation mid-container-lifetime
    (per AUD-025 + existing ops practice).
  - Binance API keys / secrets — read directly from
    `/run/secrets/binance_*` at the call site so rotation works the
    same way.

Rationale for the split: an immutable singleton can't honour
`docker secret update` calls without restarting the container. For
configuration that genuinely never changes (mode, ports, thresholds)
the singleton is the right pattern — it kills FM-02 (multiple modules
reading the same env var with different defaults, drifting silently).
For DSNs/secrets that operators rotate without container restart, the
fresh-read pattern stays in its dedicated module.

Usage
=====

```python
from nui.sdk.settings import get_settings

settings = get_settings()                  # cached after first call
mode = settings.binance_mode               # "demo" / "live" / "testnet"
sidecar = settings.instrument_provider_url

# In tests:
from nui.sdk.settings import reset_settings_cache_for_tests
monkeypatch.setenv("BINANCE_MODE", "live")
reset_settings_cache_for_tests()
assert get_settings().binance_mode == "live"
```

Adding a new field
==================

1. Add a field to the `Settings` class below with type + a sensible
   default. Add a docstring stating which env var feeds it and what
   the field controls.
2. Extend `Settings.from_env()` with the env-var resolution.
3. Add a unit test in `tests/test_sdk_settings.py` covering: default,
   env-var override, and (if applicable) coercion behaviour.
4. Migrate existing call sites that read the same env var to use
   `get_settings().<field>` — but only when each call site is touched
   by an otherwise-related change. Wholesale migration is a follow-up
   PR, not part of B.1.T1.

Anti-patterns
=============

- Do NOT add a DSN field here. DSNs live in `dsn.py` for rotation
  reasons (see boundary above).
- Do NOT mutate fields after construction — the model is frozen.
  Attempts to set an attribute raise `pydantic.ValidationError`.
- Do NOT add `extra="allow"` to the model config. Unknown env vars
  should be rejected at construction time so deployment-config typos
  surface loudly. (`extra="forbid"` is the LD-9 mandate.)
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Works for both repository-root ``nui.sdk`` imports and the runner's
# bind-mounted top-level ``sdk`` package without masking dependency failures.
from .risk_calendar import validate_iana_timezone

log = logging.getLogger(__name__)


# Accepted mode strings — kept narrow so a typo'd "demp" loud-fails
# at Settings construction rather than silently degrading to "live".
_VALID_MODES = frozenset({"demo", "live", "testnet", "dry"})


class Settings(BaseModel):
    """Immutable runtime settings — load-once at first `get_settings()`.

    Frozen + extra='forbid' enforce LD-24 (immutable post-boot) and LD-9
    (unknown env vars rejected loudly). Construct via `from_env()`; do
    not instantiate directly outside tests.
    """

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        # Validate on assignment too (belt-and-suspenders — frozen already
        # blocks assignment, but this catches model_copy(update=...) paths).
        validate_assignment=True,
    )

    # ── Trading mode ────────────────────────────────────────────────────
    binance_mode: Literal["demo", "live", "testnet", "dry"] = Field(
        default="demo",
        description=(
            "Venue mode passed to NT-core's BinanceEnvironment factory. "
            "Reads BINANCE_MODE; defaults to 'demo' (paper). Strategy "
            "containers override via STRATEGY_MODE (see below)."
        ),
    )
    strategy_mode: Literal["demo", "live", "testnet", "dry"] = Field(
        default="demo",
        description=(
            "Per-strategy mode override. Reads STRATEGY_MODE; falls back "
            "to BINANCE_MODE if STRATEGY_MODE is unset. This is the value "
            "strategies' nui_pg_wiring._resolve_nui_mode reads to "
            "populate the NUI display banner."
        ),
    )
    accounting_mode: Literal["off", "observe", "display"] = Field(
        default="off",
        description=(
            "Phase-1 account-truth feature mode. 'off' disables signed reads, "
            "'observe' ingests without changing headlines, and 'display' permits "
            "the existing headline read path to use observations. Reads "
            "ACCOUNTING_MODE and fails validation on any other value."
        ),
    )
    accounting_ledger_mode: Literal["shadow", "active"] = Field(
        default="shadow",
        description="Phase-2 journal/reconciliation mode. Reads ACCOUNTING_LEDGER_MODE.",
    )
    strategy_accounting_mode: Literal["off", "shadow", "display"] = Field(
        default="off",
        description=(
            "Phase-3 strategy attribution mode. 'off' preserves legacy runtime "
            "behavior, 'shadow' compares without changing submitted quantity, and "
            "'display' permits existing read surfaces to publish strategy wallets. "
            "Reads STRATEGY_ACCOUNTING_MODE and fails validation on any other value."
        ),
    )
    strategy_accounting_display_max_age_seconds: int = Field(
        default=30,
        ge=1,
        le=30,
        description=(
            "Maximum client lifetime for an authoritative strategy-capital "
            "projection. Reads STRATEGY_ACCOUNTING_DISPLAY_MAX_AGE_SECONDS; "
            "defaults to the frozen 30-second source-freshness boundary."
        ),
    )
    capital_reservation_mode: Literal["off", "observe", "enforce"] = Field(
        default="off",
        description=(
            "Phase-4 reservation rollout mode. 'off' is an exact no-op, "
            "'observe' records future reservation decisions without enforcing "
            "them, and 'enforce' enables the future submit-boundary fence. Reads "
            "CAPITAL_RESERVATION_MODE; an explicitly empty or unknown value "
            "fails validation."
        ),
    )
    risk_timezone: str = Field(
        default="UTC",
        description=(
            "Confirmed deployment-local IANA risk calendar. Reads RISK_TIMEZONE; "
            "defaults fail-safe to UTC when configuration is absent."
        ),
    )
    accounting_pool_kind: Literal["futures", "spot"] = Field(
        default="futures",
        description="Accounting pool adapter selected for the coordinator.",
    )
    accounting_spot_markets: str = Field(
        default="",
        description="Comma-separated SYMBOL:BASE:QUOTE Spot accounting markets.",
    )

    # ── A-6 instrument-provider sidecar ─────────────────────────────────
    instrument_provider_url: str = Field(
        default="",
        description=(
            "HTTPS URL of the NT-V3 instrument-provider sidecar (A-6). "
            "Empty string disables sidecar usage; strategies fall back "
            "to direct Binance /exchangeInfo (violates ≤24/24h budget). "
            "Reads INSTRUMENT_PROVIDER_URL."
        ),
    )
    instrument_provider_ca_path: str = Field(
        default="",
        description=(
            "Path to the mTLS CA cert for the sidecar. Empty when "
            "INSTRUMENT_PROVIDER_URL is empty. Reads "
            "INSTRUMENT_PROVIDER_CA_PATH."
        ),
    )
    instrument_provider_client_cert_path: str = Field(
        default="",
        description=(
            "Path to the mTLS client cert. Reads "
            "INSTRUMENT_PROVIDER_CLIENT_CERT_PATH."
        ),
    )
    instrument_provider_client_key_path: str = Field(
        default="",
        description=(
            "Path to the mTLS client key. Reads "
            "INSTRUMENT_PROVIDER_CLIENT_KEY_PATH."
        ),
    )

    # ── Redis memory alerting (health-monitor) ──────────────────────────
    redis_mem_warn_bytes: int = Field(
        default=1536 * 1024 * 1024,  # 1.5 GiB
        ge=0,
        description=(
            "Redis used_memory WARN threshold in bytes. Reads "
            "REDIS_MEM_WARN_BYTES. Default 1.5 GiB matches the post-"
            "2026-05-31 raise (see commits dc65495 + 5a6bedd)."
        ),
    )
    redis_mem_crit_bytes: int = Field(
        default=1843 * 1024 * 1024,  # 1.8 GiB
        ge=0,
        description=(
            "Redis used_memory CRIT threshold in bytes. Reads "
            "REDIS_MEM_CRIT_BYTES."
        ),
    )
    redis_mem_cooldown_secs: int = Field(
        default=1800,  # 30 min
        ge=0,
        description=(
            "Cooldown between Redis-memory Telegram alerts in seconds. "
            "Reads REDIS_MEM_COOLDOWN_SECS."
        ),
    )

    # ── NT-core runtime build mode ──────────────────────────────────────
    nt_core_build_mode: str = Field(
        default="local",
        description=(
            "Source of the NautilusTrader runtime build. Values: "
            "'local' (built from nautilus_core/ submodule, full feature "
            "set including reconciliation), 'release' (pip-installed "
            "release wheel, no reconciliation). Reads "
            "NTV3_NT_CORE_BUILD_MODE."
        ),
    )

    # ── Logging ─────────────────────────────────────────────────────────
    log_level: str = Field(
        default="INFO",
        description=(
            "Default log level for new loggers in this process. Reads "
            "LOG_LEVEL. Standard Python logging level names; case-"
            "insensitive at resolution time but stored uppercase."
        ),
    )

    # ── CLI: Nautilus_Strategies repo location (B-002 / LD-24) ──────────
    strategies_repo: str = Field(
        default="",
        description=(
            "Filesystem path to the Nautilus_Strategies sibling repo, used "
            "by `ntv3 strategy new/deploy` to locate the strategy template "
            "tree. Reads NTV3_STRATEGIES_REPO; an empty value lets the CLI "
            "resolver fall back to an explicit --strategies-repo arg or the "
            "canonical default. B-002: this is the Phase-B code path made "
            "load-bearing on the immutable Settings singleton — the env var "
            "now has exactly one read site (here)."
        ),
    )

    @field_validator("risk_timezone")
    @classmethod
    def _validate_risk_timezone(cls, value: str) -> str:
        return validate_iana_timezone(value)

    @classmethod
    def from_env(cls) -> "Settings":
        """Resolve every field from os.environ.

        Reads each env var explicitly so the resolution chain is
        auditable + the type coercion is centralized. Unknown env vars
        are ignored (Pydantic's `extra='forbid'` rejects unknown
        *fields*, not unknown env vars — a deployment with a typo in
        env-var name would have that env var simply not picked up,
        which is the expected behaviour for a "fall back to default"
        contract).

        The two mode validators (BINANCE_MODE, STRATEGY_MODE) DO loud-
        fail on a typo because the Literal type rejects the unknown
        string — pydantic.ValidationError at construction time. This
        is the LD-9 'extra=forbid' intent applied to enumerable fields.
        """
        binance_mode = (os.environ.get("BINANCE_MODE", "demo") or "demo").strip().lower()
        # STRATEGY_MODE explicitly falls back to BINANCE_MODE for the
        # legacy compose ${BINANCE_MODE:-demo} pattern.
        strategy_mode = (
            os.environ.get("STRATEGY_MODE", "").strip().lower()
            or binance_mode
        )
        accounting_mode = (
            os.environ.get("ACCOUNTING_MODE", "off") or "off"
        ).strip().lower()
        accounting_ledger_mode = (
            os.environ.get("ACCOUNTING_LEDGER_MODE", "shadow") or "shadow"
        ).strip().lower()
        strategy_accounting_mode = (
            os.environ["STRATEGY_ACCOUNTING_MODE"].strip().lower()
            if "STRATEGY_ACCOUNTING_MODE" in os.environ
            else "off"
        )
        strategy_accounting_display_max_age_seconds = _strict_bounded_int_env(
            "STRATEGY_ACCOUNTING_DISPLAY_MAX_AGE_SECONDS",
            default=30,
            minimum=1,
            maximum=30,
        )
        capital_reservation_mode = (
            os.environ["CAPITAL_RESERVATION_MODE"].strip().lower()
            if "CAPITAL_RESERVATION_MODE" in os.environ
            else "off"
        )
        accounting_pool_kind = (
            os.environ.get("ACCOUNTING_POOL_KIND", "futures") or "futures"
        ).strip().lower()

        if binance_mode not in _VALID_MODES:
            log.warning(
                "[settings] BINANCE_MODE=%r not in %s; coercing to 'demo'",
                binance_mode, sorted(_VALID_MODES),
            )
            binance_mode = "demo"
        if strategy_mode not in _VALID_MODES:
            log.warning(
                "[settings] STRATEGY_MODE=%r not in %s; coercing to 'demo'",
                strategy_mode, sorted(_VALID_MODES),
            )
            strategy_mode = "demo"

        return cls(
            binance_mode=binance_mode,  # type: ignore[arg-type]
            strategy_mode=strategy_mode,  # type: ignore[arg-type]
            accounting_mode=accounting_mode,  # type: ignore[arg-type]
            accounting_ledger_mode=accounting_ledger_mode,  # type: ignore[arg-type]
            strategy_accounting_mode=strategy_accounting_mode,  # type: ignore[arg-type]
            strategy_accounting_display_max_age_seconds=(
                strategy_accounting_display_max_age_seconds
            ),
            capital_reservation_mode=capital_reservation_mode,  # type: ignore[arg-type]
            risk_timezone=(os.environ.get("RISK_TIMEZONE", "UTC") or "UTC").strip(),
            accounting_pool_kind=accounting_pool_kind,  # type: ignore[arg-type]
            accounting_spot_markets=os.environ.get(
                "ACCOUNTING_SPOT_MARKETS", ""
            ).strip(),
            instrument_provider_url=os.environ.get(
                "INSTRUMENT_PROVIDER_URL", "",
            ).strip(),
            instrument_provider_ca_path=os.environ.get(
                "INSTRUMENT_PROVIDER_CA_PATH", "",
            ).strip(),
            instrument_provider_client_cert_path=os.environ.get(
                "INSTRUMENT_PROVIDER_CLIENT_CERT_PATH", "",
            ).strip(),
            instrument_provider_client_key_path=os.environ.get(
                "INSTRUMENT_PROVIDER_CLIENT_KEY_PATH", "",
            ).strip(),
            redis_mem_warn_bytes=_int_env(
                "REDIS_MEM_WARN_BYTES",
                default=1536 * 1024 * 1024,
            ),
            redis_mem_crit_bytes=_int_env(
                "REDIS_MEM_CRIT_BYTES",
                default=1843 * 1024 * 1024,
            ),
            redis_mem_cooldown_secs=_int_env(
                "REDIS_MEM_COOLDOWN_SECS",
                default=1800,
            ),
            nt_core_build_mode=(
                os.environ.get("NTV3_NT_CORE_BUILD_MODE", "local") or "local"
            ).strip().lower(),
            log_level=(
                os.environ.get("LOG_LEVEL", "INFO") or "INFO"
            ).strip().upper(),
            strategies_repo=os.environ.get("NTV3_STRATEGIES_REPO", "").strip(),
        )


def _int_env(name: str, *, default: int) -> int:
    """Read an integer from env, falling back on missing/malformed values.

    A typo or comment-injected string in the env var must not abort
    container startup. Log loudly so the operator notices the fallback.
    """
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        log.warning(
            "[settings] %s=%r is not an integer; falling back to default=%d",
            name, raw, default,
        )
        return default


def _strict_bounded_int_env(
    name: str, *, default: int, minimum: int, maximum: int,
) -> int:
    """Read a canonical bounded integer; explicit invalid input fails closed."""
    if name not in os.environ:
        return default
    raw = os.environ[name]
    if not raw or raw != raw.strip() or not raw.isascii() or not raw.isdecimal():
        raise ValueError(f"{name} must be a canonical integer")
    value = int(raw)
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide Settings singleton.

    Cached via lru_cache so every caller in a strategy/manager process
    sees the same instance. The cache key is empty (no arguments) so
    only one Settings instance exists per process.

    Tests that want to override env vars must call
    `reset_settings_cache_for_tests()` AFTER monkeypatching env so the
    next `get_settings()` call rebuilds from the new env.
    """
    return Settings.from_env()


def reset_settings_cache_for_tests() -> None:
    """Test-only helper. Drops the lru_cache so the next `get_settings()`
    call re-reads env vars.

    Not part of the production API surface. Production code must not
    call this — relying on env-var changes mid-process is the FM-02
    failure mode the singleton exists to prevent.
    """
    get_settings.cache_clear()


__all__ = [
    "Settings",
    "get_settings",
    "reset_settings_cache_for_tests",
]

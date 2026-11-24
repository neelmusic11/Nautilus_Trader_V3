"""
NautilusUIClient — integrate any Nautilus Trader strategy with the dashboard.

AL-P2-CTRL-001: Full PostgreSQL cutover — all NUI DB operations use psycopg2.
No SQLite dependency remains. Configure via POSTGRES_DSN or POSTGRES_DSN_FILE
(Docker secret), or pass a postgresql:// DSN as the db_path argument.

System-level command handling: register() auto-starts a 5s background poller
that picks up commands from the NUI DB (written by telegram-relay / web manager),
executes standard commands (pause/resume/stop), and delegates strategy-specific
commands (force_exit, reload_config) to registered callbacks.

All commands + actions are logged to the nui_audit_log table for full traceability.

Minimal usage:
    client = NautilusUIClient("v11", "V11 RegimeGuard")
    client.register()                  # auto-starts command poller
    client.heartbeat()                 # call periodically from strategy

    # Optional: register strategy-specific command handlers
    client.set_command_callback("force_exit", my_force_exit_handler)
"""
# A3.T3: import-tolerance-allowlist:multi-topology-sdk — `.dsn`/`.order_sizing`/`.liveness` three-form fallbacks (13+ sites) per feedback_sdk_relative_import_topology.md

import os
import math
import time
import json
import logging
import re
import threading
import uuid
from datetime import datetime, timezone, timedelta  # T-P2-05: timedelta for lease_expires_ts
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional, Any, Callable

import psycopg2
import psycopg2.extras

# Step-aware quantizer — see nui/sdk/order_sizing.py header for context.
# Multiple import paths needed because the SDK ships into both the
# manager container (`nui.sdk.*`) and the strategy container
# (`sdk.*` — bind-mounted at /app/sdk). Try every form.
try:
    from .order_sizing import quantize_qty_to_step  # relative; works in both contexts
except ImportError:
    try:
        from nui.sdk.order_sizing import quantize_qty_to_step
    except ImportError:
        from sdk.order_sizing import quantize_qty_to_step

try:
    from .structured_logging import log_event
except ImportError:
    try:
        from nui.sdk.structured_logging import log_event
    except ImportError:
        from structured_logging import log_event

_log = logging.getLogger("nautilus_ui.sdk")


class CapitalReservationDenied(RuntimeError):
    """Raised when an enforce-mode reservation is not exact and durable."""


@dataclass(frozen=True)
class CapitalReservationPreparation:
    """Mode-aware result consumed by the strategy entry seam.

    Observe diagnostics are intentionally separate from enforce authorization.
    Only a successful enforce result carries durable lifecycle identity.
    """

    mode: str
    submitted_quantity: Decimal
    observation: Optional[dict[str, Any]] = None
    authorization: Optional[dict[str, Any]] = None
    approved_reservation_requirement: Optional[Decimal] = None
    reservation_id: Optional[str] = None
    claim_id: Optional[str] = None
    native_side: Optional[str] = None


_RESERVATION_JSONB_FUNCTION_ARITIES = {
    "evaluate_strategy_capital_reservation": 7,
    "reserve_strategy_capital": 8,
    "activate_strategy_instrument_claim": 2,
    "mark_strategy_reservation_submitting": 2,
    "mark_strategy_reservation_submitted": 3,
    "consume_strategy_reservation": 5,
    "amend_strategy_reservation": 4,
    "begin_strategy_instrument_claim_release": 1,
    "release_proven_unsubmitted_strategy_reservation": 1,
    "authorize_symbol_risk_configuration": 6,
    "validate_symbol_risk_configuration_mutation": 7,
    "complete_symbol_risk_configuration": 8,
}

_RESERVATION_DECIMAL_RESULT_FIELDS = frozenset(
    {
        "allocation_pct",
        "approved_order_quantity",
        "approved_reservation_requirement",
        "approved_capital_transfers",
        "committed_quantity",
        "frozen_allocated_budget",
        "authority_frozen_allocated_budget",
        "held_committed",
        "held_quantity",
        "max_deployable",
        "opening_allocation",
        "physical_headroom",
        "realized_wallet",
        "released_commitment",
        "risk_valuation_usdt",
        "safety_buffer_amount",
        "safety_buffer_pct",
    }
)

# Phase I (I-1, LD-I-4): cross-process safety-order tag. The STRING VALUE MUST
# equal NS strategies/shared/hard_floor_stop.SAFETY_ORDER_TAG (and the future
# NT-core risk/engine.pyx safety-lane check, I-1b). Pinned by
# tests/test_phase_i_safety_tag_contract.py so a rename in one repo can't
# silently disable the never-drop lane.
SAFETY_ORDER_TAG = "safety"


@dataclass
class NautilusUIClient:
    strategy_id:     str
    display_name:    str
    version:         str  = "unknown"
    mode:            str  = "dry"               # dry | live
    venue:           str  = ""                  # exchange: BINANCE | BYBIT | OKX | …
    # db_path accepts a postgresql:// DSN for backward compat.
    # If empty or not a DSN, DSN is read from POSTGRES_DSN / POSTGRES_DSN_FILE env.
    db_path:         str  = ""
    # trades_db_path: V2 compat field — ignored in V3 (PG is authoritative for all trade writes).
    trades_db_path:  str  = ""
    log_buffer_size: int  = 1000
    poll_interval_s: int  = 1800               # expected heartbeat interval (staleness detection)
    data_interval_s: Optional[int] = None      # expected market-data cadence in seconds
    cmd_poll_interval_s: int = 5               # command poll interval (seconds)
    account_type:    str  = ""                 # spot | futures (for live account-state telemetry)
    account_summary_interval_s: int = 60       # Binance account-summary refresh cadence
    # Config-declared starting capital — the truth source for the drawdown baseline.
    initial_equity:  Optional[float] = None
    # Exact core/runner-owned identity context for generic operator retry.
    # If any field is absent, the default retry path refuses the entry before
    # journaling or submission; it never infers account/mode/NT StrategyId.
    runtime_account_id: str = ""
    runtime_declared_position_mode: str = ""
    runtime_position_mode_source: str = ""
    runtime_nt_strategy_id: str = ""

    _lock:            threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _paused:          bool           = field(default=False,                  init=False, repr=False)
    _log_write_count: int            = field(default=0,                      init=False, repr=False)
    _pre_exit_hook:   "Any"          = field(default=None,                   init=False, repr=False)
    _cmd_thread:      "Any"          = field(default=None,                   init=False, repr=False)
    _cmd_stop:        "Any"          = field(default=None,                   init=False, repr=False)
    _cmd_callbacks:   dict           = field(default_factory=dict,           init=False, repr=False)
    # A3.T5-γ: LISTEN-driven wake-up so push delivery <100ms typical.
    _cmd_wakeup:      "Any"          = field(default=None,                   init=False, repr=False)
    _listen_thread:   "Any"          = field(default=None,                   init=False, repr=False)
    _listen_conn:     "Any"          = field(default=None,                   init=False, repr=False)
    _shutdown_requested: threading.Event = field(default_factory=threading.Event, init=False, repr=False)
    _thread_local:    threading.local = field(default_factory=threading.local, init=False, repr=False)
    _last_account_summary_ts: float = field(default=0.0, init=False, repr=False)
    # W2-004: Internal PgTradeWriter for trade writes (initialized in register())
    _pg_writer:       "Any"          = field(default=None,                   init=False, repr=False)
    # Item 45: realized PnL booked BEFORE this strategy session started
    # (queried from PG live_trades on register). Added to every reported
    # equity so compounding survives strategy restarts — NT cache evicts
    # closed positions across restarts so cache.realized_pnl alone misses
    # them. Intra-session closes still flow through cache, so no double-
    # count: this snapshot is taken once at register() and never updated.
    _pre_session_realized_pnl: float = field(default=0.0,                   init=False, repr=False)
    # Optional NT Strategy actor ref — set via set_actor_ref(self) from
    # the strategy's on_start. Default V3 command handlers (force_exit,
    # reduce_position, resubmit_order) close over this ref to call NT
    # primitives (cache, order_factory, submit_order, close_position).
    # None means defaults are not auto-wired and the strategy must
    # register its own handlers via set_command_callback().
    _actor:           "Any"          = field(default=None,                  init=False, repr=False)

    # ── Internal DB helpers ──────────────────────────────────────────────────

    @staticmethod
    def _nt_core_build_mode() -> str:
        raw = str(os.environ.get("NTV3_NT_CORE_BUILD_MODE", "vendor") or "vendor").strip().lower()
        return raw or "vendor"

    @classmethod
    def _supports_managed_reduce_and_reconciliation(cls) -> bool:
        return cls._nt_core_build_mode() in {"local", "release-wheel"}

    def _get_dsn(self) -> str:
        """Resolve PostgreSQL DSN: db_path field → canonical resolver."""
        if self.db_path and (
            self.db_path.startswith("postgresql://") or self.db_path.startswith("postgres://")
        ):
            return self.db_path
        # AUD-025 canonical resolver. Three-form fallback mirrors the
        # order_sizing import at top of file: relative works when client.py
        # is loaded as `sdk.client` (manager: `nui.sdk.client`); the
        # top-level form `from dsn import resolve_dsn` works when a strategy
        # does `sys.path.insert(0, "/app/sdk"); from client import ...`
        # which makes `__package__=''` and breaks the relative import.
        # Regression introduced 2026-05-25 by A2.T2 commit 64566e3 silently
        # disabled ns4dca-ctl's NUI logging and PG trade writes.
        try:
            from .dsn import resolve_dsn
        except ImportError:
            try:
                from nui.sdk.dsn import resolve_dsn
            except ImportError:
                from dsn import resolve_dsn
        return resolve_dsn("trading_ops")

    @staticmethod
    def _strategy_accounting_mode() -> str:
        """Return the immutable Phase-3 mode from the canonical Settings."""
        try:
            from .settings import get_settings
        except ImportError:
            try:
                from nui.sdk.settings import get_settings
            except ImportError:
                from settings import get_settings
        return get_settings().strategy_accounting_mode

    @staticmethod
    def _capital_reservation_mode() -> str:
        """Return the immutable Phase-4 mode from the canonical Settings."""
        try:
            from .settings import get_settings
        except ImportError:
            try:
                from nui.sdk.settings import get_settings
            except ImportError:
                from settings import get_settings
        return get_settings().capital_reservation_mode

    def _conn(self):
        """Return a thread-local PGConnection, opening one on first call per thread.

        Validates the cached connection on every call (zero-I/O — just inspects
        psycopg2's `closed` flag and `status` field). If the cached handle is
        closed or in error state, it's dropped and a fresh one is opened. This
        is the robust permanent fix for the long-running command-poll loop:
        idle timeouts on the PG server, network blips, or a PG container
        recreate would otherwise leave every strategy stuck on a dead handle
        emitting "connection already closed" warnings every poll interval.
        """
        pg_conn = getattr(self._thread_local, "nui_conn", None)
        if pg_conn is not None and not self._conn_alive(pg_conn):
            self._close_thread_connections()
            pg_conn = None
        if pg_conn is None:
            raw = psycopg2.connect(self._get_dsn(), connect_timeout=10)
            # Use DictCursor as default so row['key'] access works
            raw.cursor_factory = psycopg2.extras.DictCursor
            # Import PGConnection from db module
            try:
                from .db import PGConnection  # type: ignore
            except ImportError:
                from db import PGConnection  # type: ignore
            pg_conn = PGConnection(raw)
            self._thread_local.nui_conn = pg_conn
            _log.info("[SDK] Opened PG connection (thread=%s)", threading.current_thread().name)
        return pg_conn

    @staticmethod
    def _conn_alive(pg_conn) -> bool:
        """True iff the wrapped psycopg2 connection is still usable.

        Inspects `closed` (non-zero == permanently closed) and `status`
        (STATUS_BAD == 3, meaning the connection is broken / in an
        unrecoverable error state). Both checks are zero-I/O — no SELECT-1
        round-trip on every call. The actual query in the caller will
        surface any breakage that slipped past these checks, which the
        poll loop catches and forces a reconnect.
        """
        raw = getattr(pg_conn, "_conn", None)
        if raw is None:
            return False
        try:
            if raw.closed != 0:
                return False
            # psycopg2.extensions.STATUS_BAD == 3 — broken connection
            if getattr(raw, "status", 0) == 3:
                return False
        except Exception:
            return False
        return True

    def _close_thread_connections(self) -> None:
        conn = getattr(self._thread_local, "nui_conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
            try:
                delattr(self._thread_local, "nui_conn")
            except AttributeError:
                pass

    @staticmethod
    def _normalize_decimal(name: str, value: Decimal) -> Decimal:
        """Exactly normalize signed NUMERIC(38,18) evidence without floats."""
        if not isinstance(value, Decimal):
            raise TypeError(f"{name} must be Decimal, got {type(value).__name__}")
        if not value.is_finite():
            raise ValueError(f"{name} must be finite")
        if value == 0:
            return Decimal(0)
        sign, digits, exponent = value.as_tuple()
        digits = list(digits)
        while exponent < 0 and digits and digits[-1] == 0:
            digits.pop()
            exponent += 1
        normalized = Decimal((sign, tuple(digits) or (0,), exponent))
        if exponent < -18 or (normalized != 0 and normalized.adjusted() >= 20):
            raise ValueError(f"{name} must be exactly representable as NUMERIC(38,18)")
        return normalized

    @classmethod
    def _require_decimal(cls, name: str, value: Decimal, *, positive: bool = False) -> Decimal:
        """Validate an exact non-negative/positive NUMERIC(38,18) input."""
        normalized = cls._normalize_decimal(name, value)
        if (positive and normalized <= 0) or (not positive and normalized < 0):
            comparator = "positive" if positive else "non-negative"
            raise ValueError(f"{name} must be {comparator}")
        return normalized

    @staticmethod
    def _require_aware_datetime(name: str, value: datetime) -> datetime:
        if not isinstance(value, datetime):
            raise TypeError(f"{name} must be datetime, got {type(value).__name__}")
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{name} must be timezone-aware")
        return value

    @staticmethod
    def _normalize_identity(name: str, value: str) -> str:
        if not isinstance(value, str):
            raise TypeError(f"{name} must be str, got {type(value).__name__}")
        normalized = value.strip()
        if not normalized:
            raise ValueError(f"{name} must be non-empty")
        return normalized

    @staticmethod
    def _require_response_identity(
        result: dict[str, Any],
        key: str,
        *,
        expected: Optional[str] = None,
        allow_uuid: bool = False,
    ) -> Any:
        value = result.get(key)
        if allow_uuid and isinstance(value, uuid.UUID):
            return value
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise RuntimeError(f"response omitted exact {key} identity")
        if expected is not None and value != expected:
            raise RuntimeError(f"response returned cross-identity {key}")
        return value

    @staticmethod
    def _require_replayed(result: dict[str, Any], *, optional: bool = False) -> None:
        if optional and "replayed" not in result:
            return
        if not isinstance(result.get("replayed"), bool):
            raise RuntimeError("response omitted strict replay evidence")

    @classmethod
    def _normalize_reservation_result(cls, payload: dict[str, Any]) -> dict[str, Any]:
        result = dict(payload)
        for key in _RESERVATION_DECIMAL_RESULT_FIELDS.intersection(result):
            value = result[key]
            if value is None:
                continue
            if isinstance(value, bool) or isinstance(value, float):
                raise TypeError(f"{key} must be exact PostgreSQL NUMERIC evidence")
            if isinstance(value, int):
                value = Decimal(value)
            result[key] = cls._normalize_decimal(key, value)
        return result

    @staticmethod
    def _serialize_symbol_mutation_plan(
        mutation_plan: dict[str, Any],
        step_index: int,
    ) -> tuple[str, str]:
        if (
            type(mutation_plan) is not dict
            or len(mutation_plan) != 1
            or "steps" not in mutation_plan
        ):
            raise TypeError("mutation_plan must contain only a steps list")
        steps = mutation_plan["steps"]
        if type(steps) is not list or len(steps) not in {1, 2}:
            raise ValueError("mutation_plan must contain one or two exact steps")
        if step_index < 1 or step_index > len(steps):
            raise ValueError("step_index must identify a mutation_plan step")
        seen_kinds: set[str] = set()
        for step in steps:
            if (
                type(step) is not dict
                or len(step) != 2
                or "kind" not in step
                or "value" not in step
            ):
                raise TypeError("each mutation step must contain only kind and value")
            kind = step["kind"]
            value = step["value"]
            if not isinstance(kind, str) or kind not in {"MARGIN_TYPE", "LEVERAGE"}:
                raise ValueError("mutation step kind is not canonical")
            if kind in seen_kinds:
                raise ValueError("mutation_plan contains a duplicate step kind")
            seen_kinds.add(kind)
            if isinstance(value, float):
                raise TypeError("mutation step value must not be a float")
            if not isinstance(value, str) or value != value.strip():
                raise TypeError("mutation step value must be an exact string")
            if kind == "MARGIN_TYPE":
                if value not in {"ISOLATED", "CROSS", "CROSSED"}:
                    raise ValueError("margin mutation target is not canonical")
            elif (
                len(value) > 39
                or re.fullmatch(r"(?:0|[1-9][0-9]{0,19})\.[0-9]{18}", value) is None
                or Decimal(value) <= 0
            ):
                raise ValueError("leverage mutation target is not canonical NUMERIC(38,18)")
        serialized = json.dumps(
            mutation_plan,
            sort_keys=True,
            separators=(",", ":"),
        )
        if len(serialized.encode("utf-8")) > 256:
            raise ValueError("mutation_plan exceeds the bounded canonical encoding")
        return serialized, steps[step_index - 1]["kind"]

    def _call_reservation_jsonb_function(
        self,
        function_name: str,
        params: tuple[Any, ...],
        *,
        commit: bool,
        validate: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> dict[str, Any]:
        """Call one allowlisted revision-016 JSONB capability transactionally."""
        arity = _RESERVATION_JSONB_FUNCTION_ARITIES.get(function_name)
        if arity is None or len(params) != arity:
            raise ValueError("reservation function name or arity is not allowlisted")
        placeholders = ",".join("?" for _ in range(arity))
        sql = f"SELECT public.{function_name}({placeholders})::text"
        connection = None
        try:
            with self._lock:
                connection = self._conn()
                row = connection.execute(sql, params).fetchone()
                if row is None:
                    raise RuntimeError(f"{function_name} returned no JSONB result")
                try:
                    payload = row[0]
                except (KeyError, IndexError, TypeError):
                    if not hasattr(row, "values") or len(row) != 1:
                        raise RuntimeError(
                            f"{function_name} returned an invalid JSONB row"
                        ) from None
                    payload = next(iter(row.values()))
                if isinstance(payload, str):
                    payload = json.loads(payload, parse_float=Decimal)
                if not isinstance(payload, dict):
                    raise RuntimeError(f"{function_name} must return one JSON object")
                result = self._normalize_reservation_result(payload)
                if validate is not None:
                    validate(result)
                if commit:
                    connection.commit()
                else:
                    connection.rollback()
                return result
        except Exception:
            if connection is not None:
                try:
                    connection.rollback()
                except Exception:
                    pass
            raise

    def record_strategy_entry_intent(
        self,
        *,
        request_id: str,
        pool: str,
        client_order_id: str,
        instrument_id: str,
        side: str,
        position_side: str,
        desired_capital: Decimal,
        desired_quantity: Decimal,
        desired_notional: Decimal,
        leverage: Optional[Decimal],
        margin_mode: Optional[str],
        intent_config_hash: str,
        price_evidence: Optional[Decimal] = None,
        price_evidence_source: Optional[str] = None,
        price_evidence_at: Optional[datetime] = None,
        trader_id: Optional[str] = None,
        order_type: Optional[str] = None,
        authority_epoch_id: Optional[str] = None,
        authority_allocation_version: Optional[int] = None,
        authority_allocation_config_hash: Optional[str] = None,
        authority_capital_adjustment_version: Optional[int] = None,
        authority_capital_adjustment_hash: Optional[str] = None,
        authority_frozen_allocated_budget: Optional[Decimal] = None,
    ) -> bool:
        """Append immutable entry evidence without authorizing or resizing an order.

        Off mode is an exact no-op. In Phase-3 shadow (and the separately
        gated display mode), an unavailable/invalid accounting write is
        diagnostic only: it is logged and False is returned so existing
        readiness, sizing and submission behavior remains unchanged. A paired
        unknown leverage/margin value is durable shadow evidence; it is never
        guessed and remains ineligible for later authoritative display.
        """
        strategy_mode = self._strategy_accounting_mode()
        reservation_mode = (
            self._capital_reservation_mode() if strategy_mode == "off" else "off"
        )
        if strategy_mode == "off" and reservation_mode == "off":
            return False
        mode = strategy_mode if strategy_mode != "off" else reservation_mode

        connection = None
        try:
            desired_capital = self._require_decimal("desired_capital", desired_capital)
            desired_quantity = self._require_decimal(
                "desired_quantity", desired_quantity, positive=True
            )
            desired_notional = self._require_decimal("desired_notional", desired_notional)
            if (leverage is None) != (margin_mode is None):
                raise ValueError(
                    "leverage and margin_mode must both be known or both be unknown"
                )
            if leverage is not None:
                leverage = self._require_decimal("leverage", leverage, positive=True)
            if price_evidence is not None:
                price_evidence = self._require_decimal("price_evidence", price_evidence)
            if price_evidence_at is not None and (
                price_evidence_at.tzinfo is None
                or price_evidence_at.utcoffset() is None
            ):
                raise ValueError("price_evidence_at must be timezone-aware")
            authority = self._sizing_authority_identity(
                epoch_id=authority_epoch_id,
                allocation_version=authority_allocation_version,
                allocation_config_hash=authority_allocation_config_hash,
                capital_adjustment_version=authority_capital_adjustment_version,
                capital_adjustment_hash=authority_capital_adjustment_hash,
                frozen_allocated_budget=authority_frozen_allocated_budget,
                required=False,
            )

            params = (
                str(pool).strip(),
                self.strategy_id,
                str(request_id).strip(),
                str(client_order_id).strip(),
                str(instrument_id).strip(),
                str(side).strip().upper(),
                str(position_side).strip().upper(),
                None if trader_id is None else str(trader_id).strip(),
                desired_capital,
                desired_quantity,
                desired_notional,
                leverage,
                None if margin_mode is None else str(margin_mode).strip().upper(),
                price_evidence,
                None if price_evidence_source is None else str(price_evidence_source).strip(),
                price_evidence_at,
                str(intent_config_hash).strip(),
                None if order_type is None else str(order_type).strip().upper(),
                *authority,
            )
            with self._lock:
                connection = self._conn()
                row = connection.execute(
                    "SELECT public.record_strategy_entry_intent("
                    "?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    params,
                ).fetchone()
                if row is None:
                    raise RuntimeError("entry intent function returned no identity")
                connection.commit()
            return True
        except Exception as exc:  # noqa: BLE001 - Phase-3 shadow is diagnostic only
            if connection is not None:
                try:
                    connection.rollback()
                except Exception:
                    pass
            _log.warning(
                "[ACCOUNTING] %s entry intent was not recorded for %s/%s: %s; "
                "the caller must preserve the active accounting-mode gate",
                mode,
                self.strategy_id,
                client_order_id,
                exc,
            )
            return False

    def read_strategy_capital_snapshot(self, *, pool: str) -> Optional[dict[str, Any]]:
        """Read the allocation basis through its named database capability.

        Decimal values are returned unchanged. The Phase-3 caller may compare
        this snapshot with its legacy sizing result, but this method never
        reserves capital, acquires a claim, or changes submitted quantity.
        """
        strategy_mode = self._strategy_accounting_mode()
        reservation_mode = (
            self._capital_reservation_mode() if strategy_mode == "off" else "off"
        )
        if strategy_mode == "off" and reservation_mode == "off":
            return None
        mode = strategy_mode if strategy_mode != "off" else reservation_mode
        try:
            with self._lock:
                connection = self._conn()
                try:
                    row = connection.execute(
                        "SELECT * FROM public.read_strategy_capital_snapshot(?,?)",
                        (str(pool).strip(), self.strategy_id),
                    ).fetchone()
                except Exception:
                    try:
                        connection.rollback()
                    except Exception:
                        pass
                    raise
                connection.rollback()
            if row is None:
                return None
            if hasattr(row, "keys"):
                return self._normalize_reservation_result(
                    {key: row[key] for key in row.keys()}
                )
            keys = (
                "pool_key",
                "epoch_id",
                "epoch_state",
                "pool_eligibility",
                "allocation_version",
                "allocation_config_hash",
                "activation_state",
                "allocation_pct",
                "opening_allocation",
                "approved_capital_transfers",
                "frozen_allocated_budget",
                "allocation_basis",
                "capital_adjustment_version",
                "capital_adjustment_hash",
                "realized_wallet",
                "held_quantity",
                "committed_quantity",
                "physical_headroom",
                "max_deployable",
                "source_fresh_at",
                "block_reason",
            )
            return self._normalize_reservation_result(dict(zip(keys, row)))
        except Exception as exc:  # noqa: BLE001 - Phase-3 shadow is diagnostic only
            _log.warning(
                "[ACCOUNTING] %s capital snapshot unavailable for %s/%s: %s",
                mode,
                self.strategy_id,
                pool,
                exc,
            )
            return None

    @staticmethod
    def _normalize_native_side(side: str) -> str:
        if not isinstance(side, str):
            raise TypeError("native side must be a string")
        normalized = side.strip().upper()
        if normalized not in {"BUY", "SELL"}:
            raise ValueError("native side must normalize to BUY or SELL")
        return normalized

    @classmethod
    def _sizing_authority_identity(
        cls,
        *,
        epoch_id: Optional[str],
        allocation_version: Optional[int],
        allocation_config_hash: Optional[str],
        capital_adjustment_version: Optional[int],
        capital_adjustment_hash: Optional[str],
        frozen_allocated_budget: Optional[Decimal],
        required: bool,
    ) -> tuple[
        Optional[str], Optional[int], Optional[str], Optional[int], Optional[str],
        Optional[Decimal],
    ]:
        values = (
            epoch_id,
            allocation_version,
            allocation_config_hash,
            capital_adjustment_version,
            capital_adjustment_hash,
            frozen_allocated_budget,
        )
        if all(value is None for value in values):
            if required:
                raise ValueError("exact sizing authority evidence is required")
            return values
        required_values = (
            epoch_id,
            allocation_version,
            allocation_config_hash,
            capital_adjustment_version,
            frozen_allocated_budget,
        )
        if any(value is None for value in required_values):
            raise ValueError("sizing authority evidence must be complete")
        if not isinstance(epoch_id, str) or epoch_id != epoch_id.strip():
            raise ValueError("authority epoch id must be a canonical UUID")
        try:
            if str(uuid.UUID(epoch_id)) != epoch_id:
                raise ValueError
        except (ValueError, AttributeError, TypeError):
            raise ValueError("authority epoch id must be a canonical UUID") from None
        if (
            isinstance(allocation_version, bool)
            or not isinstance(allocation_version, int)
            or allocation_version <= 0
        ):
            raise ValueError("authority allocation version must be a positive integer")
        if (
            isinstance(capital_adjustment_version, bool)
            or not isinstance(capital_adjustment_version, int)
            or capital_adjustment_version < 0
        ):
            raise ValueError(
                "authority capital adjustment version must be a nonnegative integer"
            )
        for name, value in (("allocation config hash", allocation_config_hash),):
            if (
                not isinstance(value, str)
                or not value
                or value != value.strip()
                or len(value.encode("utf-8")) > 128
            ):
                raise ValueError(f"authority {name} must be canonical text")
        if capital_adjustment_version == 0:
            if capital_adjustment_hash is not None:
                raise ValueError(
                    "authority capital adjustment hash must be absent at version zero"
                )
        elif (
            not isinstance(capital_adjustment_hash, str)
            or not capital_adjustment_hash
            or capital_adjustment_hash != capital_adjustment_hash.strip()
            or len(capital_adjustment_hash.encode("utf-8")) > 128
        ):
            raise ValueError(
                "authority capital adjustment hash must be canonical text"
            )
        budget = cls._require_decimal(
            "authority_frozen_allocated_budget",
            frozen_allocated_budget,
        )
        if budget < 0:
            raise ValueError("authority frozen allocated budget must be nonnegative")
        return (
            epoch_id,
            allocation_version,
            allocation_config_hash,
            capital_adjustment_version,
            capital_adjustment_hash,
            budget,
        )

    @classmethod
    def _validate_sizing_authority_response(
        cls,
        decision: dict[str, Any],
        authority: tuple[str, int, str, int, Optional[str], Decimal],
    ) -> None:
        fields = (
            "authority_epoch_id",
            "authority_allocation_version",
            "authority_allocation_config_hash",
            "authority_capital_adjustment_version",
            "authority_capital_adjustment_hash",
            "authority_frozen_allocated_budget",
        )
        missing = [field_name for field_name in fields if field_name not in decision]
        if missing:
            raise RuntimeError(
                "reservation decision omitted sizing authority fields: "
                + ", ".join(missing)
            )
        if decision.get("epoch_id") != authority[0]:
            raise RuntimeError("reservation decision returned cross-authority epoch")
        response = cls._sizing_authority_identity(
            epoch_id=decision[fields[0]],
            allocation_version=decision[fields[1]],
            allocation_config_hash=decision[fields[2]],
            capital_adjustment_version=decision[fields[3]],
            capital_adjustment_hash=decision[fields[4]],
            frozen_allocated_budget=decision[fields[5]],
            required=True,
        )
        if response != authority:
            raise RuntimeError("reservation decision returned cross-authority evidence")

    @classmethod
    def _reservation_identity(
        cls,
        *,
        pool: str,
        strategy_id: str,
        request_id: str,
        instrument_id: str,
        position_side: str,
        order_class: str,
        side: str,
    ) -> tuple[str, str, str, str, str, str, str]:
        return (
            str(pool).strip(),
            str(strategy_id).strip(),
            str(request_id).strip(),
            str(instrument_id).strip(),
            str(position_side).strip().upper(),
            str(order_class).strip().upper(),
            cls._normalize_native_side(side),
        )

    @classmethod
    def _validate_reservation_observation(
        cls,
        decision: dict[str, Any],
        expected_native_side: str,
    ) -> None:
        comparison_fields = (
            "eligible",
            "block_reason",
            "approved_order_quantity",
            "approved_reservation_requirement",
            "native_side",
            "capital_policy_hash",
            "epoch_id",
        )
        missing = [field_name for field_name in comparison_fields if field_name not in decision]
        if missing:
            raise RuntimeError(
                "reservation evaluation omitted comparison fields: " + ", ".join(missing)
            )
        eligible = decision["eligible"]
        if not isinstance(eligible, bool):
            raise RuntimeError("reservation evaluation omitted exact eligibility")
        block_reason = decision["block_reason"]
        if eligible:
            if block_reason is not None:
                raise RuntimeError("eligible reservation evaluation contains a block reason")
        elif not isinstance(block_reason, str) or not block_reason.strip():
            raise RuntimeError("ineligible reservation evaluation omitted its block reason")
        native_side = decision["native_side"]
        if native_side is None:
            if block_reason == "active epoch missing":
                authority_fields = (
                    "approved_order_quantity",
                    "approved_reservation_requirement",
                    "capital_policy_hash",
                    "epoch_id",
                )
                if eligible or any(decision[field] is not None for field in authority_fields):
                    raise RuntimeError(
                        "active-epoch denial returned partial reservation authority"
                    )
            elif (
                block_reason
                == "immutable ENTRY_INTENT identity is missing or contradictory"
            ):
                authority_fields = (
                    "approved_order_quantity",
                    "approved_reservation_requirement",
                    "capital_policy_hash",
                )
                if (
                    eligible
                    or any(decision[field] is not None for field in authority_fields)
                    or decision["epoch_id"] is None
                ):
                    raise RuntimeError(
                        "immutable-intent denial returned partial reservation authority"
                    )
            else:
                raise RuntimeError(
                    "reservation evaluation omitted authoritative native side"
                )
        elif (
            not isinstance(native_side, str)
            or native_side not in {"BUY", "SELL"}
            or native_side != expected_native_side
        ):
            raise RuntimeError(
                "reservation evaluation returned cross-identity native side"
            )
        for field_name in (
            "approved_order_quantity",
            "approved_reservation_requirement",
        ):
            value = decision[field_name]
            if value is None:
                if eligible:
                    raise RuntimeError(
                        f"eligible reservation evaluation omitted exact {field_name}"
                    )
                continue
            try:
                cls._require_decimal(field_name, value, positive=True)
            except (TypeError, ValueError) as exc:
                raise RuntimeError(str(exc)) from exc
        for field_name in ("capital_policy_hash", "epoch_id"):
            value = decision[field_name]
            if value is None:
                if eligible:
                    raise RuntimeError(
                        f"eligible reservation evaluation omitted exact {field_name}"
                    )
                continue
            cls._require_response_identity(decision, field_name)

    @classmethod
    def _validate_reservation_authorization(
        cls,
        decision: dict[str, Any],
        desired_quantity: Decimal,
        expected_native_side: str,
    ) -> None:
        if decision.get("eligible") is not True:
            reason = decision.get("block_reason") or "capital reservation was denied"
            raise CapitalReservationDenied(str(reason))
        if decision.get("block_reason") is not None:
            raise CapitalReservationDenied("eligible reservation contains a block reason")
        native_side = decision.get("native_side")
        if (
            not isinstance(native_side, str)
            or native_side not in {"BUY", "SELL"}
            or native_side != expected_native_side
        ):
            raise CapitalReservationDenied(
                "eligible reservation returned cross-identity native side"
            )
        approved_quantity = decision.get("approved_order_quantity")
        approved_requirement = decision.get("approved_reservation_requirement")
        try:
            approved_quantity = cls._require_decimal(
                "approved_order_quantity",
                approved_quantity,
                positive=True,
            )
            approved_requirement = cls._require_decimal(
                "approved_reservation_requirement",
                approved_requirement,
                positive=True,
            )
        except (TypeError, ValueError) as exc:
            raise CapitalReservationDenied(str(exc)) from exc
        if approved_quantity != desired_quantity:
            raise CapitalReservationDenied(
                "approved order quantity differs from immutable requested quantity"
            )
        for key in (
            "reservation_id",
            "claim_id",
            "epoch_id",
            "capital_policy_hash",
        ):
            try:
                cls._require_response_identity(decision, key)
            except RuntimeError as exc:
                raise CapitalReservationDenied(str(exc)) from exc
        if decision.get("state") != "HELD":
            raise CapitalReservationDenied("eligible reservation is not durably HELD")
        decision["approved_order_quantity"] = approved_quantity
        decision["approved_reservation_requirement"] = approved_requirement

    def evaluate_strategy_capital_reservation(
        self,
        *,
        pool: str,
        request_id: str,
        instrument_id: str,
        position_side: str,
        order_class: str,
        side: str,
        desired_quantity: Decimal,
        authority_epoch_id: str,
        authority_allocation_version: int,
        authority_allocation_config_hash: str,
        authority_capital_adjustment_version: int,
        authority_capital_adjustment_hash: Optional[str],
        authority_frozen_allocated_budget: Decimal,
    ) -> Optional[dict[str, Any]]:
        """Evaluate the exact revision-016 decision without durable state."""
        mode = self._capital_reservation_mode()
        if mode == "off":
            return None
        try:
            normalized_quantity = self._require_decimal(
                "desired_quantity",
                desired_quantity,
                positive=True,
            )
            authority = self._sizing_authority_identity(
                epoch_id=authority_epoch_id,
                allocation_version=authority_allocation_version,
                allocation_config_hash=authority_allocation_config_hash,
                capital_adjustment_version=authority_capital_adjustment_version,
                capital_adjustment_hash=authority_capital_adjustment_hash,
                frozen_allocated_budget=authority_frozen_allocated_budget,
                required=True,
            )
            params = self._reservation_identity(
                pool=pool,
                strategy_id=self.strategy_id,
                request_id=request_id,
                instrument_id=instrument_id,
                position_side=position_side,
                order_class=order_class,
                side=side,
            )
            expected_native_side = params[-1]

            def validate(decision: dict[str, Any]) -> None:
                self._validate_reservation_observation(decision, expected_native_side)
                if decision["eligible"] is True:
                    self._validate_sizing_authority_response(decision, authority)
                if (
                    decision["eligible"] is True
                    and decision["approved_order_quantity"] != normalized_quantity
                ):
                    raise RuntimeError(
                        "eligible reservation evaluation returned cross-quantity evidence"
                    )

            return self._call_reservation_jsonb_function(
                "evaluate_strategy_capital_reservation",
                params,
                commit=False,
                validate=validate,
            )
        except Exception as exc:
            if mode != "observe":
                raise
            _log.warning(
                "[ACCOUNTING] observe reservation evaluation unavailable for %s/%s: %s; "
                "the original quantity remains unchanged",
                self.strategy_id,
                request_id,
                exc,
            )
            return None

    def reserve_strategy_capital(
        self,
        *,
        pool: str,
        request_id: str,
        instrument_id: str,
        position_side: str,
        order_class: str,
        side: str,
        desired_quantity: Decimal,
        expires_at: datetime,
        authority_epoch_id: str,
        authority_allocation_version: int,
        authority_allocation_config_hash: str,
        authority_capital_adjustment_version: int,
        authority_capital_adjustment_hash: Optional[str],
        authority_frozen_allocated_budget: Decimal,
    ) -> Optional[dict[str, Any]]:
        """Acquire one exact enforce-mode hold and provisional claim."""
        if self._capital_reservation_mode() != "enforce":
            return None
        normalized_quantity = self._require_decimal(
            "desired_quantity",
            desired_quantity,
            positive=True,
        )
        expiry = self._require_aware_datetime("expires_at", expires_at)
        try:
            authority = self._sizing_authority_identity(
                epoch_id=authority_epoch_id,
                allocation_version=authority_allocation_version,
                allocation_config_hash=authority_allocation_config_hash,
                capital_adjustment_version=authority_capital_adjustment_version,
                capital_adjustment_hash=authority_capital_adjustment_hash,
                frozen_allocated_budget=authority_frozen_allocated_budget,
                required=True,
            )
            params = self._reservation_identity(
                pool=pool,
                strategy_id=self.strategy_id,
                request_id=request_id,
                instrument_id=instrument_id,
                position_side=position_side,
                order_class=order_class,
                side=side,
            ) + (expiry,)
        except (TypeError, ValueError) as exc:
            raise CapitalReservationDenied(str(exc)) from exc
        expected_native_side = params[-2]

        def validate(decision: dict[str, Any]) -> None:
            self._validate_reservation_authorization(
                decision,
                normalized_quantity,
                expected_native_side,
            )
            self._validate_sizing_authority_response(decision, authority)

        try:
            return self._call_reservation_jsonb_function(
                "reserve_strategy_capital",
                params,
                commit=True,
                validate=validate,
            )
        except CapitalReservationDenied:
            raise
        except (TypeError, ValueError) as exc:
            raise CapitalReservationDenied(str(exc)) from exc

    def prepare_strategy_capital_reservation(
        self,
        *,
        pool: str,
        request_id: str,
        instrument_id: str,
        position_side: str,
        order_class: str,
        side: str,
        desired_quantity: Decimal,
        expires_at: datetime,
        authority_epoch_id: str,
        authority_allocation_version: int,
        authority_allocation_config_hash: str,
        authority_capital_adjustment_version: int,
        authority_capital_adjustment_hash: Optional[str],
        authority_frozen_allocated_budget: Decimal,
    ) -> CapitalReservationPreparation:
        """Apply the immutable Phase-4 mode without changing observe quantity."""
        mode = self._capital_reservation_mode()
        if mode == "off":
            return CapitalReservationPreparation(
                mode="off",
                submitted_quantity=desired_quantity,
            )
        if mode == "observe":
            observation = self.evaluate_strategy_capital_reservation(
                pool=pool,
                request_id=request_id,
                instrument_id=instrument_id,
                position_side=position_side,
                order_class=order_class,
                side=side,
                desired_quantity=desired_quantity,
                authority_epoch_id=authority_epoch_id,
                authority_allocation_version=authority_allocation_version,
                authority_allocation_config_hash=authority_allocation_config_hash,
                authority_capital_adjustment_version=authority_capital_adjustment_version,
                authority_capital_adjustment_hash=authority_capital_adjustment_hash,
                authority_frozen_allocated_budget=authority_frozen_allocated_budget,
            )
            if observation is not None:
                observation = {
                    key: value
                    for key, value in observation.items()
                    if key
                    not in {
                        "reservation_id",
                        "claim_id",
                        "state",
                        "lease_id",
                        "lease_fencing_generation",
                    }
                }
            return CapitalReservationPreparation(
                mode="observe",
                submitted_quantity=desired_quantity,
                observation=observation,
                native_side=(
                    observation.get("native_side") if observation is not None else None
                ),
            )
        authorization = self.reserve_strategy_capital(
            pool=pool,
            request_id=request_id,
            instrument_id=instrument_id,
            position_side=position_side,
            order_class=order_class,
            side=side,
            desired_quantity=desired_quantity,
            expires_at=expires_at,
            authority_epoch_id=authority_epoch_id,
            authority_allocation_version=authority_allocation_version,
            authority_allocation_config_hash=authority_allocation_config_hash,
            authority_capital_adjustment_version=authority_capital_adjustment_version,
            authority_capital_adjustment_hash=authority_capital_adjustment_hash,
            authority_frozen_allocated_budget=authority_frozen_allocated_budget,
        )
        if authorization is None:
            raise CapitalReservationDenied("enforce reservation returned no authorization")
        return CapitalReservationPreparation(
            mode="enforce",
            submitted_quantity=authorization["approved_order_quantity"],
            authorization=authorization,
            approved_reservation_requirement=authorization[
                "approved_reservation_requirement"
            ],
            reservation_id=authorization["reservation_id"],
            claim_id=authorization["claim_id"],
            native_side=authorization["native_side"],
        )

    def _enforce_lifecycle_call(
        self,
        function_name: str,
        params: tuple[Any, ...],
        validate: Callable[[dict[str, Any]], None],
    ) -> Optional[dict[str, Any]]:
        if self._capital_reservation_mode() != "enforce":
            return None
        return self._call_reservation_jsonb_function(
            function_name,
            params,
            commit=True,
            validate=validate,
        )

    def activate_strategy_instrument_claim(
        self,
        reservation_id: str,
        client_order_id: str,
    ) -> Optional[dict[str, Any]]:
        """Atomically activate the claim and durably mark SUBMITTING."""
        if self._capital_reservation_mode() != "enforce":
            return None
        expected_reservation_id = self._normalize_identity(
            "reservation_id",
            reservation_id,
        )
        normalized_client_order_id = self._normalize_identity(
            "client_order_id",
            client_order_id,
        )

        def validate(result: dict[str, Any]) -> None:
            self._require_response_identity(
                result,
                "reservation_id",
                expected=expected_reservation_id,
            )
            self._require_response_identity(result, "claim_id")
            self._require_replayed(result)
            if result.get("state") != "SUBMITTING" or result.get("claim_state") != "ACTIVE":
                raise RuntimeError(
                    "claim activation did not produce exact SUBMITTING evidence"
                )

        return self._enforce_lifecycle_call(
            "activate_strategy_instrument_claim",
            (expected_reservation_id, normalized_client_order_id),
            validate,
        )

    def mark_strategy_reservation_submitting(
        self,
        reservation_id: str,
        client_order_id: str,
    ) -> Optional[dict[str, Any]]:
        """Durably mark SUBMITTING before any venue route attempt."""
        if self._capital_reservation_mode() != "enforce":
            return None
        expected_reservation_id = self._normalize_identity(
            "reservation_id",
            reservation_id,
        )
        normalized_client_order_id = self._normalize_identity(
            "client_order_id",
            client_order_id,
        )

        def validate(result: dict[str, Any]) -> None:
            self._require_response_identity(
                result,
                "reservation_id",
                expected=expected_reservation_id,
            )
            self._require_response_identity(result, "claim_id")
            self._require_replayed(result)
            if result.get("state") != "SUBMITTING" or result.get("claim_state") != "ACTIVE":
                raise RuntimeError(
                    "reservation did not produce exact SUBMITTING evidence"
                )

        return self._enforce_lifecycle_call(
            "mark_strategy_reservation_submitting",
            (expected_reservation_id, normalized_client_order_id),
            validate,
        )

    def mark_strategy_reservation_submitted(
        self,
        reservation_id: str,
        client_order_id: str,
        venue_order_id: str,
    ) -> Optional[dict[str, Any]]:
        if self._capital_reservation_mode() != "enforce":
            return None
        expected_reservation_id = self._normalize_identity(
            "reservation_id",
            reservation_id,
        )
        normalized_client_order_id = self._normalize_identity(
            "client_order_id",
            client_order_id,
        )
        normalized_venue_order_id = self._normalize_identity(
            "venue_order_id",
            venue_order_id,
        )

        def validate(result: dict[str, Any]) -> None:
            self._require_response_identity(
                result,
                "reservation_id",
                expected=expected_reservation_id,
            )
            self._require_replayed(result)
            if result.get("state") != "SUBMITTED":
                raise RuntimeError("reservation did not produce exact SUBMITTED evidence")

        return self._enforce_lifecycle_call(
            "mark_strategy_reservation_submitted",
            (
                expected_reservation_id,
                normalized_client_order_id,
                normalized_venue_order_id,
            ),
            validate,
        )

    def consume_strategy_reservation(
        self,
        reservation_id: str,
        venue_order_id: str,
        venue_fill_id: str,
        filled_requirement: Decimal,
        binance_reflected_at: datetime,
    ) -> Optional[dict[str, Any]]:
        if self._capital_reservation_mode() != "enforce":
            return None
        expected_reservation_id = self._normalize_identity(
            "reservation_id",
            reservation_id,
        )
        normalized_venue_order_id = self._normalize_identity(
            "venue_order_id",
            venue_order_id,
        )
        normalized_venue_fill_id = self._normalize_identity(
            "venue_fill_id",
            venue_fill_id,
        )
        requirement = self._require_decimal(
            "filled_requirement",
            filled_requirement,
            positive=True,
        )
        reflected_at = self._require_aware_datetime(
            "binance_reflected_at",
            binance_reflected_at,
        )

        def validate(result: dict[str, Any]) -> None:
            self._require_response_identity(
                result,
                "reservation_id",
                expected=expected_reservation_id,
            )
            self._require_replayed(result)
            held = result.get("held_quantity")
            committed = result.get("committed_quantity")
            if (
                result.get("state") not in {"PARTIALLY_FILLED", "FILLED"}
                or not isinstance(held, Decimal)
                or held < 0
                or not isinstance(committed, Decimal)
                or committed < 0
            ):
                raise RuntimeError("reservation fill result is incomplete")

        return self._call_reservation_jsonb_function(
            "consume_strategy_reservation",
            (
                expected_reservation_id,
                normalized_venue_order_id,
                normalized_venue_fill_id,
                requirement,
                reflected_at,
            ),
            commit=True,
            validate=validate,
        )

    def amend_strategy_reservation(
        self,
        reservation_id: str,
        expected_held: Decimal,
        new_held: Decimal,
        terminal_venue_proof_at: datetime,
    ) -> Optional[dict[str, Any]]:
        if self._capital_reservation_mode() != "enforce":
            return None
        expected_reservation_id = self._normalize_identity(
            "reservation_id",
            reservation_id,
        )
        expected = self._require_decimal("expected_held", expected_held)
        replacement = self._require_decimal("new_held", new_held)
        proof_at = self._require_aware_datetime(
            "terminal_venue_proof_at",
            terminal_venue_proof_at,
        )

        def validate(result: dict[str, Any]) -> None:
            self._require_response_identity(
                result,
                "reservation_id",
                expected=expected_reservation_id,
            )
            self._require_replayed(result, optional=True)
            held = result.get("held_quantity")
            committed = result.get("committed_quantity")
            if (
                result.get("state") not in {"SUBMITTED", "PARTIALLY_FILLED"}
                or not isinstance(held, Decimal)
                or held < 0
                or not isinstance(committed, Decimal)
                or committed < 0
            ):
                raise RuntimeError("reservation amend result is incomplete")

        return self._call_reservation_jsonb_function(
            "amend_strategy_reservation",
            (expected_reservation_id, expected, replacement, proof_at),
            commit=True,
            validate=validate,
        )

    def read_strategy_reservation_bootstrap(
        self,
        *,
        pool: str,
    ) -> tuple[dict[str, Any], ...]:
        """Read all non-terminal durable claim/reservation bootstrap rows."""
        if self._capital_reservation_mode() != "enforce":
            return ()
        expected_pool = self._normalize_identity("pool", pool)
        expected_strategy = self._normalize_identity("strategy_id", self.strategy_id)
        keys = (
            "claim_id",
            "reservation_id",
            "pool_id",
            "pool_key",
            "epoch_id",
            "strategy_id",
            "instrument_id",
            "position_side",
            "venue_position_id",
            "request_id",
            "claim_lifecycle_state",
            "reservation_state",
            "client_order_id",
            "venue_order_id",
            "held_quantity",
            "committed_quantity",
            "lease_id",
            "lease_fencing_generation",
            "lease_state",
            "lease_expires_at",
        )

        def normalize_row(row: Any) -> dict[str, Any]:
            if hasattr(row, "keys"):
                actual_keys = set(row.keys())
                if actual_keys != set(keys):
                    raise RuntimeError("bootstrap row columns differ from revision-016 contract")
                payload = {key: row[key] for key in keys}
            else:
                if not isinstance(row, (list, tuple)) or len(row) != len(keys):
                    raise RuntimeError("bootstrap row arity differs from revision-016 contract")
                payload = dict(zip(keys, row))
            result = self._normalize_reservation_result(payload)

            pool_key = result.get("pool_key")
            if (
                not isinstance(pool_key, str)
                or pool_key != pool_key.strip()
                or pool_key.lower() != expected_pool.lower()
            ):
                raise RuntimeError("bootstrap row returned cross-identity pool")
            if result.get("strategy_id") != expected_strategy:
                raise RuntimeError("bootstrap row returned cross-identity strategy")

            for identity_key in ("claim_id", "reservation_id", "pool_id", "epoch_id"):
                self._require_response_identity(
                    result,
                    identity_key,
                    allow_uuid=True,
                )
            for text_key in ("instrument_id", "request_id"):
                text_value = result.get(text_key)
                if (
                    not isinstance(text_value, str)
                    or not text_value
                    or text_value != text_value.strip()
                ):
                    raise RuntimeError(f"bootstrap row omitted exact {text_key}")
            for optional_text_key in (
                "venue_position_id",
                "client_order_id",
                "venue_order_id",
            ):
                text_value = result.get(optional_text_key)
                if text_value is not None and (
                    not isinstance(text_value, str)
                    or not text_value
                    or text_value != text_value.strip()
                ):
                    raise RuntimeError(
                        f"bootstrap row returned invalid {optional_text_key}"
                    )
            if result.get("position_side") not in {"LONG", "SHORT", "BOTH"}:
                raise RuntimeError("bootstrap row returned invalid position side")
            if result.get("claim_lifecycle_state") not in {
                "PROVISIONAL",
                "ACTIVE",
                "RELEASING",
                "RECOVERY_REQUIRED",
            }:
                raise RuntimeError("bootstrap row returned invalid claim lifecycle")
            if result.get("reservation_state") not in {
                "HELD",
                "SUBMITTING",
                "SUBMITTED",
                "PARTIALLY_FILLED",
                "FILLED",
                "RELEASE_PENDING",
                "EXPIRED_BLOCKED",
            }:
                raise RuntimeError("bootstrap row returned invalid reservation state")
            for quantity_key in ("held_quantity", "committed_quantity"):
                quantity = result.get(quantity_key)
                if not isinstance(quantity, Decimal) or quantity < 0:
                    raise RuntimeError(
                        f"bootstrap row returned invalid {quantity_key}"
                    )

            lease_id = result.get("lease_id")
            generation = result.get("lease_fencing_generation")
            lease_state = result.get("lease_state")
            lease_expires_at = result.get("lease_expires_at")
            if lease_id is None:
                if any(
                    value is not None
                    for value in (generation, lease_state, lease_expires_at)
                ):
                    raise RuntimeError("bootstrap row returned partial lease identity")
            else:
                self._require_response_identity(
                    result,
                    "lease_id",
                    allow_uuid=True,
                )
                if (
                    isinstance(generation, bool)
                    or not isinstance(generation, int)
                    or generation <= 0
                ):
                    raise RuntimeError("bootstrap row returned invalid lease generation")
                if lease_state not in {
                    "HELD",
                    "MUTATING",
                    "RECOVERY_REQUIRED",
                    "RELEASED",
                }:
                    raise RuntimeError("bootstrap row returned invalid lease state")
                try:
                    self._require_aware_datetime("lease_expires_at", lease_expires_at)
                except (TypeError, ValueError) as exc:
                    raise RuntimeError(str(exc)) from exc
            return result

        connection = None
        try:
            with self._lock:
                connection = self._conn()
                rows = connection.execute(
                    "SELECT * FROM public.read_strategy_reservation_bootstrap(?,?)",
                    (expected_pool, expected_strategy),
                ).fetchall()
                result = tuple(normalize_row(row) for row in rows)
                connection.rollback()
                return result
        except Exception:
            if connection is not None:
                try:
                    connection.rollback()
                except Exception:
                    pass
            raise

    def begin_strategy_instrument_claim_release(
        self,
        reservation_id: str,
    ) -> Optional[dict[str, Any]]:
        if self._capital_reservation_mode() != "enforce":
            return None
        expected_reservation_id = self._normalize_identity(
            "reservation_id",
            reservation_id,
        )

        def validate(result: dict[str, Any]) -> None:
            self._require_response_identity(result, "claim_id")
            self._require_replayed(result)
            if result.get("claim_state") != "RELEASING":
                raise RuntimeError("claim did not enter exact RELEASING state")

        return self._enforce_lifecycle_call(
            "begin_strategy_instrument_claim_release",
            (expected_reservation_id,),
            validate,
        )

    def release_proven_unsubmitted_strategy_reservation(
        self,
        reservation_id: str,
    ) -> Optional[dict[str, Any]]:
        """Release one locally denied entry only through durable no-route proof."""
        if self._capital_reservation_mode() != "enforce":
            return None
        expected_reservation_id = self._normalize_identity(
            "reservation_id",
            reservation_id,
        )

        def validate(result: dict[str, Any]) -> None:
            self._require_response_identity(
                result,
                "reservation_id",
                expected=expected_reservation_id,
            )
            self._require_response_identity(result, "claim_id")
            self._require_replayed(result)
            proof_event_id = result.get("proof_order_event_id")
            if (
                result.get("state") != "RELEASED"
                or result.get("claim_state") not in {"ACTIVE", "RELEASED"}
                or isinstance(proof_event_id, bool)
                or not isinstance(proof_event_id, int)
                or proof_event_id <= 0
            ):
                raise RuntimeError(
                    "proven local denial release returned incomplete evidence"
                )

        return self._enforce_lifecycle_call(
            "release_proven_unsubmitted_strategy_reservation",
            (expected_reservation_id,),
            validate,
        )

    def authorize_symbol_risk_configuration(
        self,
        *,
        reservation_id: str,
        pool: str,
        instrument_id: str,
        owner_instance_id: str,
        expires_at: datetime,
    ) -> Optional[dict[str, Any]]:
        if self._capital_reservation_mode() != "enforce":
            return None
        expected_reservation_id = self._normalize_identity(
            "reservation_id",
            reservation_id,
        )
        normalized_pool = self._normalize_identity("pool", pool)
        normalized_instrument_id = self._normalize_identity(
            "instrument_id",
            instrument_id,
        )
        normalized_owner_instance_id = self._normalize_identity(
            "owner_instance_id",
            owner_instance_id,
        )
        expiry = self._require_aware_datetime("expires_at", expires_at)

        def validate(result: dict[str, Any]) -> None:
            generation = result.get("fencing_generation")
            self._require_response_identity(
                result,
                "reservation_id",
                expected=expected_reservation_id,
            )
            self._require_response_identity(result, "lease_id")
            self._require_replayed(result)
            if (
                result.get("state") != "HELD"
                or isinstance(generation, bool)
                or not isinstance(generation, int)
                or generation <= 0
            ):
                raise RuntimeError("symbol lease authorization is incomplete")

        return self._call_reservation_jsonb_function(
            "authorize_symbol_risk_configuration",
            (
                expected_reservation_id,
                normalized_pool,
                normalized_instrument_id,
                self.strategy_id,
                normalized_owner_instance_id,
                expiry,
            ),
            commit=True,
            validate=validate,
        )

    def validate_symbol_risk_configuration_mutation(
        self,
        *,
        lease_id: str,
        lease_generation: int,
        owner_instance_id: str,
        instrument_id: str,
        mutation_plan: dict[str, Any],
        step_index: int,
    ) -> Optional[dict[str, Any]]:
        if self._capital_reservation_mode() != "enforce":
            return None
        if isinstance(lease_generation, bool) or not isinstance(lease_generation, int):
            raise TypeError("lease_generation must be int")
        if lease_generation <= 0:
            raise ValueError("lease_generation must be positive")
        if isinstance(step_index, bool) or not isinstance(step_index, int):
            raise TypeError("step_index must be int")
        expected_lease_id = self._normalize_identity("lease_id", lease_id)
        normalized_owner_instance_id = self._normalize_identity(
            "owner_instance_id",
            owner_instance_id,
        )
        normalized_instrument_id = self._normalize_identity(
            "instrument_id",
            instrument_id,
        )
        serialized_plan, expected_mutation_kind = self._serialize_symbol_mutation_plan(
            mutation_plan,
            step_index,
        )

        def validate(result: dict[str, Any]) -> None:
            if not isinstance(result.get("authorized"), bool):
                raise RuntimeError("symbol mutation validation omitted authorization")
            self._require_response_identity(
                result,
                "lease_id",
                expected=expected_lease_id,
            )
            generation = result.get("fencing_generation")
            if (
                isinstance(generation, bool)
                or not isinstance(generation, int)
                or generation != lease_generation
            ):
                raise RuntimeError("symbol mutation validation returned a stale fence")
            state = result.get("state")
            if not isinstance(state, str) or not state.strip():
                raise RuntimeError("symbol mutation validation omitted exact state")
            if result["authorized"] is True:
                validated_step = result.get("last_validated_step")
                if (
                    state != "MUTATING"
                    or isinstance(validated_step, bool)
                    or not isinstance(validated_step, int)
                    or validated_step != step_index
                ):
                    raise RuntimeError(
                        "authorized symbol mutation returned stale step evidence"
                    )
                self._require_replayed(result)
                mutation_kind = result.get("mutation_kind")
                if result["replayed"] is False:
                    if mutation_kind != expected_mutation_kind:
                        raise RuntimeError(
                            "authorized symbol mutation returned the wrong mutation kind"
                        )
                elif mutation_kind is not None and mutation_kind != expected_mutation_kind:
                    raise RuntimeError(
                        "replayed symbol mutation returned the wrong mutation kind"
                    )
            else:
                self._require_replayed(result, optional=True)
                block_reason = result.get("block_reason")
                if not isinstance(block_reason, str) or not block_reason.strip():
                    raise RuntimeError("denied symbol mutation omitted its block reason")

        return self._call_reservation_jsonb_function(
            "validate_symbol_risk_configuration_mutation",
            (
                expected_lease_id,
                lease_generation,
                self.strategy_id,
                normalized_owner_instance_id,
                normalized_instrument_id,
                serialized_plan,
                step_index,
            ),
            commit=True,
            validate=validate,
        )

    def complete_symbol_risk_configuration(
        self,
        *,
        lease_id: str,
        lease_generation: int,
        owner_instance_id: str,
        instrument_id: str,
        observed_leverage: Decimal,
        observed_margin_mode: str,
        signed_readback_at: datetime,
    ) -> Optional[dict[str, Any]]:
        """Release one owned Futures lease from exact foreground signed evidence."""
        if self._capital_reservation_mode() != "enforce":
            return None
        if isinstance(lease_generation, bool) or not isinstance(lease_generation, int):
            raise TypeError("lease_generation must be int")
        if lease_generation <= 0:
            raise ValueError("lease_generation must be positive")
        expected_lease_id = self._normalize_identity("lease_id", lease_id)
        owner_instance = self._normalize_identity(
            "owner_instance_id", owner_instance_id,
        )
        instrument = self._normalize_identity("instrument_id", instrument_id)
        leverage = self._require_decimal(
            "observed_leverage", observed_leverage, positive=True,
        )
        if leverage != leverage.to_integral_value() or leverage > 125:
            raise ValueError("observed_leverage must be an integer in [1, 125]")
        if not isinstance(observed_margin_mode, str):
            raise TypeError("observed_margin_mode must be str")
        margin_mode = observed_margin_mode.strip()
        if margin_mode != observed_margin_mode or margin_mode not in {
            "ISOLATED", "CROSSED",
        }:
            raise ValueError("observed_margin_mode must be ISOLATED or CROSSED")
        readback_at = self._require_aware_datetime(
            "signed_readback_at", signed_readback_at,
        )

        def validate(result: dict[str, Any]) -> None:
            self._require_response_identity(
                result, "lease_id", expected=expected_lease_id,
            )
            self._require_response_identity(result, "reservation_id")
            generation = result.get("fencing_generation")
            if (
                isinstance(generation, bool)
                or not isinstance(generation, int)
                or generation != lease_generation
            ):
                raise RuntimeError("symbol completion returned a stale fence")
            self._require_replayed(result)
            state = result.get("state")
            if state == "RELEASED":
                confirmed = result.get("confirmed_at")
                if not isinstance(confirmed, str):
                    raise RuntimeError("symbol completion omitted signed confirmation")
                try:
                    confirmed_at = datetime.fromisoformat(
                        confirmed.replace("Z", "+00:00")
                    )
                except ValueError as exc:
                    raise RuntimeError(
                        "symbol completion returned invalid signed confirmation"
                    ) from exc
                if confirmed_at != readback_at:
                    raise RuntimeError(
                        "symbol completion returned conflicting signed confirmation"
                    )
            elif state == "RECOVERY_REQUIRED":
                reason = result.get("block_reason")
                if not isinstance(reason, str) or not reason.strip():
                    raise RuntimeError("recovery-required completion omitted reason")
            else:
                raise RuntimeError("symbol completion did not reach a terminal fence")

        return self._call_reservation_jsonb_function(
            "complete_symbol_risk_configuration",
            (
                expected_lease_id,
                lease_generation,
                self.strategy_id,
                owner_instance,
                instrument,
                leverage,
                margin_mode,
                readback_at,
            ),
            commit=True,
            validate=validate,
        )

    def _default_entry_time(self) -> str:
        return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")

    @staticmethod
    def _to_nanos(value: Optional[Any]) -> Optional[int]:
        """Convert a timestamp value to BIGINT nanoseconds (RR-W2-005).

        Accepts: int nanos (passthrough if >1e15), float unix seconds,
        ISO string, datetime, or None.
        """
        if value is None:
            return int(time.time() * 1_000_000_000)
        if isinstance(value, int) and value > 1_000_000_000_000_000:
            return value  # already nanoseconds
        if isinstance(value, (int, float)):
            return int(float(value) * 1_000_000_000)
        if isinstance(value, str):
            try:
                dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
                return int(dt.timestamp() * 1_000_000_000)
            except (ValueError, OSError):
                return None
        if hasattr(value, "timestamp"):
            return int(value.timestamp() * 1_000_000_000)
        return None

    def _coerce_unix_ts(self, value: Optional[Any]) -> float:
        if value is None:
            return time.time()
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        if hasattr(value, "timestamp"):
            return float(value.timestamp())
        raise TypeError(f"Unsupported timestamp type: {type(value).__name__}")

    def _init_pg_writer(self) -> None:
        """W2-004: Initialize internal PgTradeWriter for trade write delegation.

        Fire-and-forget: if psycopg2 is missing or DSN absent, _pg_writer
        stays None and report_open_trade / report_closed_trade fall back
        to SQLite (legacy path).
        """
        try:
            from .pg_trade_writer import PgTradeWriter
        except ImportError:
            try:
                from pg_trade_writer import PgTradeWriter
            except ImportError:
                _log.info("[SDK] PgTradeWriter not importable — trade writes stay on SQLite")
                return
        try:
            writer = PgTradeWriter(
                strategy_id=self.strategy_id,
                venue=self.venue or "BINANCE",
            )
            writer.connect()
            if writer.connected:
                self._pg_writer = writer
                _log.info(f"[SDK] PgTradeWriter connected for {self.strategy_id}")
            else:
                _log.info("[SDK] PgTradeWriter no DSN — trade writes stay on SQLite")
        except Exception as exc:
            _log.warning(f"[SDK] PgTradeWriter init failed: {exc}")

    def _exec(self, sql: str, params=()):
        """Execute a single write statement (no return value)."""
        with self._lock:
            conn = self._conn()
            conn.execute(sql, params)
            conn.commit()

    def _resolve_account_type(self) -> str:
        """Return 'spot' or 'futures' (or '' if undetermined).

        Resolution order:
          1. Explicit ``self.account_type`` set at construction or by a prior
             auto-detect call.
          2. ``config_account`` metadata key (written by the strategy via
             ``set_config({"account": ...})``).
          3. Auto-probe via ``venue_binance.fetch_account_summary`` against
             futures first, then spot. Whichever returns a valid summary wins
             and is cached on the instance so subsequent calls don't re-probe.

        Step 3 (added 2026-04-25) closes the silent-failure case where neither
        the runner nor the strategy ever wrote ``account_type`` — the prior
        impl returned "" and ``_maybe_report_account_state`` early-exited,
        leaving ``/api/v1/account-state`` empty and every Portfolio KPI tile
        stuck at $0.
        """
        account_type = str(self.account_type or "").strip().lower()
        if account_type in {"spot", "futures"}:
            return account_type

        try:
            with self._lock:
                row = self._conn().execute(
                    "SELECT value FROM metadata WHERE strategy_id=? AND key='config_account'",
                    (self.strategy_id,),
                ).fetchone()
            if row and row[0]:
                value = str(row[0]).strip().strip('"').lower()
                if value in {"spot", "futures"}:
                    self.account_type = value  # cache — avoids re-query on subsequent calls
                    return value
        except Exception:  # noqa: BLE001 — metadata lookup is advisory only
            pass

        venue = str(self.venue or "").strip().upper()
        if venue == "BINANCE":
            try:
                try:
                    from .venue_binance import fetch_account_summary
                except ImportError:
                    from venue_binance import fetch_account_summary
                for candidate in ("futures", "spot"):
                    try:
                        summary = fetch_account_summary(account_type=candidate)
                        if isinstance(summary, dict) and summary.get("net_capital_usdt") is not None:
                            self.account_type = candidate
                            try:
                                self.set_metadata("config_account", candidate)
                            except Exception:  # noqa: BLE001 — caching only
                                pass
                            return candidate
                    except Exception:  # noqa: BLE001 — this account_type probably not enabled on this key
                        continue
            except Exception:  # noqa: BLE001 — venue_binance unavailable; fall through
                pass

        return ""

    def _maybe_report_account_state(self, force: bool = False) -> None:
        """Publish exchange account-summary truth into strategy metadata.

        This keeps `/api/v1/account-state` populated even when a strategy does
        not explicitly call `report_account_state()` in its own heartbeat path.
        Only Binance spot/futures strategies opt in via `account_type`.
        """
        account_type = self._resolve_account_type()
        venue = str(self.venue or "").strip().upper()
        if venue != "BINANCE" or account_type not in {"spot", "futures"}:
            return

        now = time.time()
        if not force and self.account_summary_interval_s > 0 and now - self._last_account_summary_ts < float(self.account_summary_interval_s):
            return

        try:
            try:
                from .venue_binance import fetch_account_summary
            except ImportError:
                from venue_binance import fetch_account_summary

            summary = fetch_account_summary(account_type=account_type)
            if not isinstance(summary, dict):
                return

            self.report_account_state(
                balance_total=summary.get("net_capital_usdt"),
                balance_free=summary.get("available_capital_usdt"),
                margin_used=summary.get("blocked_capital_usdt"),
                unrealized_pnl=summary.get("unrealized_pnl_usdt"),
                currency=str(summary.get("currency") or "USDT"),
                extra={
                    "source": summary.get("source"),
                    "account_type": summary.get("account_type"),
                    "net_capital_usdt": summary.get("net_capital_usdt"),
                    "available_capital_usdt": summary.get("available_capital_usdt"),
                    "blocked_capital_usdt": summary.get("blocked_capital_usdt"),
                    "cash_usdt": summary.get("cash_usdt"),
                    "position_value_usdt": summary.get("position_value_usdt"),
                    "unrealized_pnl_usdt": summary.get("unrealized_pnl_usdt"),
                    "as_of_ms": summary.get("as_of_ms"),
                    "positions": summary.get("positions"),
                    "dust_positions": summary.get("dust_positions"),
                },
            )
            self._last_account_summary_ts = now
        except Exception as exc:  # noqa: BLE001 — account-state telemetry must never break strategy runtime
            _log.warning("[SDK] account summary publish failed for %s: %s", self.strategy_id, exc)

    # ── Lifecycle ────────────────────────────────────────────────────────────

    def register(self, actor: "Any" = None):
        """
        Call once at strategy startup. Upserts registration row.

        ``actor`` (optional, recommended for new strategies): the NT
        Strategy instance. Passing ``actor=self`` automatically wires
        default V3 command handlers (force_exit, reduce_position,
        resubmit_order) and advertises the matching capability flags so
        the dashboard's row actions work out of the box. Equivalent to
        calling ``set_actor_ref(self)`` after ``register()``. Pre-existing
        strategy callbacks registered with ``set_command_callback()``
        before this call are preserved.

        Registration may refresh config-declared ``initial_equity`` but never
        clears the persisted lifetime ``equity_peak``. A process/container
        restart is not authority to erase historical drawdown evidence.
        """
        cfg_initial = float(self.initial_equity) if self.initial_equity is not None else None
        now = datetime.now(timezone.utc)  # T-P2-05: timestamptz (registered_at + last_heartbeat)
        terminal_latch_paused = False
        with self._lock:
            conn = self._conn()
            conn.execute("""
                INSERT INTO strategies
                    (id, display_name, version, status, mode, venue,
                     initial_equity, equity_peak, peak_seeded_at,
                     last_heartbeat, registered_at, poll_interval_s, data_interval_s)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    display_name    = excluded.display_name,
                    version         = excluded.version,
                    mode            = excluded.mode,
                    venue           = excluded.venue,
                    initial_equity  = COALESCE(excluded.initial_equity, strategies.initial_equity),
                    registered_at   = excluded.registered_at,
                    poll_interval_s = excluded.poll_interval_s,
                    data_interval_s = excluded.data_interval_s,
                    status          = 'online',
                    last_heartbeat  = excluded.last_heartbeat
            """, (
                self.strategy_id, self.display_name, self.version,
                "online", self.mode, self.venue or None,
                cfg_initial, None, None,
                now, now, self.poll_interval_s,
                self.data_interval_s or self.poll_interval_s,
            ))

            # The Docker-side restart guard serializes its POST with the kill
            # writer, but a kill can commit before this newly booted SDK starts.
            # Lock/read the same latch before publishing an online strategy so
            # boot is linearized with the terminal kill transaction.
            terminal_latch_paused = self._terminal_latch_requires_pause(conn, lock=True)
            if terminal_latch_paused:
                conn.execute(
                    "UPDATE strategies SET status='paused' WHERE id=?",
                    (self.strategy_id,),
                )
                conn.execute(
                    "INSERT INTO metadata (strategy_id, key, value, updated_at) "
                    "VALUES (?,?,?,?) "
                    "ON CONFLICT(strategy_id, key) DO UPDATE SET "
                    "value=excluded.value, updated_at=excluded.updated_at",
                    (self.strategy_id, self._PAUSED_METADATA_KEY, "1", now),
                )

            # Plan 14 S3: nui_strategy_events → events(category='nui_strategy').
            conn.execute("""
                INSERT INTO events (category, type, strategy_id, payload)
                VALUES ('nui_strategy', 'started', ?, ?::jsonb)
            """, (self.strategy_id, json.dumps({"version": self.version, "mode": self.mode})))
            conn.commit()

        self.log("INFO", f"[STARTUP] {self.display_name} v{self.version} registered ({self.mode.upper()} mode)")
        self._queue_notification("strategy_up", {
            "strategy": self.display_name,
            "mode":     self.mode,
            "version":  self.version,
        })

        # Phase E.2 (2026-06-07): restore persisted pause state. Default-deny
        # — if the metadata table records this strategy as paused, restore
        # ``self._paused=True`` so the heartbeat loop reports the correct
        # status from the first beat and the entry gates stay closed until
        # explicit /resume. Read AFTER the strategies upsert (which sets
        # status='online') so the next heartbeat re-writes status='paused'
        # cleanly.
        if terminal_latch_paused or self._load_persisted_paused_state():
            self._paused = True
            self.log(
                "INFO",
                "Restored terminal/persisted paused state: entry signals stay "
                "suppressed until explicit reset and /resume.",
            )
            # R2-H2 (2026-06-07): the strategies row was upserted to
            # status='online' moments ago; the dashboard's next read
            # would otherwise show 'online' for the full heartbeat
            # interval (3 min default) until poll() fires. Write the
            # corrected status immediately so the operator-facing view
            # matches the runtime gate state. Fire-and-forget: if the
            # heartbeat write fails, the next scheduled heartbeat picks
            # up the correct status from self._paused.
            try:
                self.heartbeat(status="paused")
            except Exception as exc:  # noqa: BLE001 — cosmetic, not load-bearing
                _log.warning(
                    "Immediate post-restore heartbeat failed for %s: %s "
                    "(non-fatal; next poll will report the correct status). "
                    "| strategy_id=%s component=NautilusUIClient severity=WARNING",
                    self.strategy_id, exc, self.strategy_id,
                )

        # W2-004: Initialize internal PgTradeWriter for trade writes
        self._init_pg_writer()

        # Item 45: snapshot pre-session realized PnL so report_equity can
        # compound across restarts only in the explicit legacy/off mode.
        # Every non-off accounting mode uses epoch journal comparisons and
        # must not reintroduce all-history live_trades PnL.
        if self._strategy_accounting_mode() == "off":
            try:
                try:
                    from .pnl_carryover import load_pre_session_realized_pnl
                except ImportError:
                    try:
                        from nui.sdk.pnl_carryover import load_pre_session_realized_pnl
                    except ImportError:
                        from pnl_carryover import load_pre_session_realized_pnl
                with self._lock:
                    conn = self._conn()
                    carryover = load_pre_session_realized_pnl(conn, self.strategy_id)
                self._pre_session_realized_pnl = carryover.pnl
                try:
                    self.set_metadata("accounting_carryover_source", carryover.source)
                    self.set_metadata("accounting_carryover_rows_counted", carryover.rows_counted)
                    self.set_metadata("accounting_carryover_rows_skipped", carryover.rows_skipped)
                    self.set_metadata("accounting_carryover_schema_mode", carryover.schema_mode)
                except Exception as meta_exc:  # noqa: BLE001 - audit metadata is advisory
                    _log.warning(
                        "[SDK] pre-session realized PnL metadata write failed for %s: %s",
                        self.strategy_id,
                        meta_exc,
                    )
                if self._pre_session_realized_pnl != 0.0:
                    self.log(
                        "INFO",
                        f"[EQUITY] Pre-session realized PnL carryover: "
                        f"${self._pre_session_realized_pnl:+,.2f} "
                        f"(source={carryover.source}, counted={carryover.rows_counted}, "
                        f"skipped={carryover.rows_skipped}, schema={carryover.schema_mode}; "
                        f"banked across previous sessions, will compound into reported equity)"
                    )
            except Exception as exc:
                _log.warning(f"[SDK] pre-session realized PnL snapshot failed for {self.strategy_id}: {exc}")
                self._pre_session_realized_pnl = 0.0
        else:
            self._pre_session_realized_pnl = 0.0
            self.log(
                "INFO",
                "[EQUITY] all-history pnl_carryover disabled for STRATEGY_ACCOUNTING_MODE="
                f"{self._strategy_accounting_mode()}; "
                "epoch journal values remain separate accounting authority",
            )

        # Publish an initial exchange-truth account snapshot when the strategy
        # opts into account telemetry and before the first UI poll lands.
        self._maybe_report_account_state(force=True)

        # Auto-start command polling (system-level, 5s background thread)
        self.start_command_poller()

        # Audit: strategy startup
        self.write_audit(
            source="strategy",
            action="register",
            result="success",
            detail=f"{self.display_name} v{self.version} ({self.mode})",
        )

        # Auto-wire default V3 command handlers when the caller passes
        # the NT Strategy instance. Strategies that have already called
        # set_command_callback(...) for a given command keep their custom
        # handler (setdefault preserves prior registrations).
        if actor is not None:
            try:
                self.set_actor_ref(actor)
            except Exception as exc:
                _log.warning(f"[SDK] set_actor_ref failed during register: {exc}")

    def set_pre_exit_hook(self, fn) -> None:
        """
        Register a callable to run before cooperative shutdown on 'stop' command.
        Used by StrategyRuntime to flush open position state to DB before exit.
        """
        self._pre_exit_hook = fn

    @property
    def shutdown_requested(self) -> bool:
        """True after a stop command requests cooperative process shutdown."""
        return self._shutdown_requested.is_set()

    def _request_shutdown(self) -> None:
        """Run the stop-command shutdown flow without calling sys.exit from a worker thread."""
        if self._pre_exit_hook is not None:
            try:
                self._pre_exit_hook()
            except Exception as _e:  # noqa: BLE001 — user-supplied pre-exit hook; log and continue shutdown
                self.log("ERROR", f"[CMD] Pre-exit flush failed: {_e}")
        self._shutdown_requested.set()
        try:
            self.unregister()
        finally:
            if self._cmd_stop is not None:
                self._cmd_stop.set()

    def unregister(self):
        """Call at clean shutdown."""
        self.stop_command_poller()
        with self._lock:
            conn = self._conn()
            conn.execute(
                "UPDATE strategies SET status='offline' WHERE id=?",
                (self.strategy_id,)
            )
            # Plan 14 S3: nui_strategy_events → events(category='nui_strategy').
            conn.execute("""
                INSERT INTO events (category, type, strategy_id, payload)
                VALUES ('nui_strategy', 'stopped', ?, '{}'::jsonb)
            """, (self.strategy_id,))
            conn.commit()
        self.write_audit(source="strategy", action="unregister", result="success")
        self.log("INFO", f"[SHUTDOWN] {self.display_name} going offline")
        self._close_thread_connections()

    def heartbeat(self, status: str = "online", *, conn=None):
        """
        Call every poll cycle to confirm the strategy is alive.
        Manager marks strategy offline after 2.5 × poll_interval_s of silence.
        """
        sql = "UPDATE strategies SET status=?, last_heartbeat=? WHERE id=?"
        params = (status, datetime.now(timezone.utc), self.strategy_id)
        if conn is None:
            self._exec(sql, params)
            self._maybe_report_account_state()
        else:
            # A reactivation command owns a terminal-latch transaction. Its
            # online status must be part of that transaction, not a nested
            # _exec() commit that would release the latch locks early.
            conn.execute(sql, params)

    def report_data_seen(self, ts: Optional[Any] = None):
        """
        Record the most recent market-data timestamp seen by the strategy.
        This lets the UI distinguish "runtime alive" from "runtime alive but data stale".
        """
        self._exec(
            "UPDATE strategies SET last_data_ts=? WHERE id=?",
            # T-P2-05: timestamptz (last_data_ts) — coerce caller epoch → tz-aware dt
            (datetime.fromtimestamp(self._coerce_unix_ts(ts), tz=timezone.utc), self.strategy_id)
        )

    def poll(
        self,
        equity: float = 0.0,
        open_pnl: float = 0.0,
        open_positions: int = 0,
        drawdown_pct: Optional[float] = None,
        extra: str = "",
    ):
        """
        Universal heartbeat + equity + poll log in one call.

        Strategies call this every heartbeat cycle (default 3 min).
        Combines: heartbeat, report_data_seen, report_equity, and a [POLL] log.

        Args:
            equity:          Current total equity
            open_pnl:        Unrealized PnL
            open_positions:  Number of open positions
            drawdown_pct:    Optional measured drawdown fraction (e.g. -0.05).
                             Omitted means unavailable, not zero.
            extra:           Optional info appended to log (e.g. "regime=C")
        """
        now = time.time()
        now_str = datetime.utcfromtimestamp(now).strftime("%Y-%m-%d %H:%M")

        try:
            # Fix #3: previously hardcoded status="online" overwrote the
            # "paused" state every poll cycle (3 min). The pause command
            # set _paused=True + wrote status="paused" once, then the next
            # heartbeat reset it back to "online" — operator's PAUSE click
            # appeared to never take effect on the dashboard, and the
            # action button never toggled to RESUME. Honour _paused.
            self.heartbeat(status="paused" if self._paused else "online")
        except Exception:  # noqa: BLE001 — heartbeat is fire-and-forget; never block the strategy poll loop
            pass
        try:
            self.report_data_seen(now)
        except Exception:  # noqa: BLE001 — data-seen telemetry is fire-and-forget
            pass
        try:
            self.report_equity(
                equity=equity, open_pnl=open_pnl,
                drawdown_pct=drawdown_pct, open_positions=open_positions,
            )
        except Exception:  # noqa: BLE001 — equity telemetry is fire-and-forget
            pass
        try:
            msg = f"[POLL] {now_str} UTC — open={open_positions}  equity=${equity:,.2f}"
            if extra:
                msg += f"  {extra}"
            self.log("INFO", msg)
        except Exception:  # noqa: BLE001 — log telemetry is fire-and-forget
            pass

    @property
    def is_paused(self) -> bool:
        return self._paused

    # ── Persistent pause state (Phase E.2, 2026-06-07) ──────────────────────
    #
    # Bug pre-fix: kill_switch_daemon writes PAUSE_ENTRIES to nui_commands;
    # `_execute_standard_command("pause")` sets ``self._paused=True`` and
    # writes ``status='paused'`` via heartbeat. On container restart,
    # ``register()`` unconditionally upserts ``status='online'`` and
    # ``_paused`` resets to False (in-memory only) — the operator's pause
    # intent is silently lost.
    #
    # Fix: persist the pause flag in the durable ``metadata`` table
    # (separate from heartbeat-volatile ``strategies.status``). Read on
    # ``register()``; if persisted as ``'1'``, restore ``self._paused=True``
    # BEFORE the heartbeat loop re-writes status. Default-deny: a paused
    # strategy stays paused across restarts until explicit /resume.

    _PAUSED_METADATA_KEY = "paused"
    _PAUSED_PERSIST_MAX_ATTEMPTS = 3
    _PAUSED_PERSIST_BACKOFF_S = 2.0

    def _terminal_latch_requires_pause(self, conn, *, lock: bool = False) -> bool:
        """Return whether the authoritative terminal latch blocks boot entries.

        The caller owns ``conn``. The SECURITY DEFINER reader takes the parent
        strategy/latch locks under the migration owner's privileges, so the SDK
        needs no table UPDATE privilege and the locks survive to the caller's
        registration commit. A missing latch is the compatible NOT_KILLED state;
        malformed values fail closed. Database errors deliberately propagate so
        boot aborts rather than returning an entry-enabled strategy while the
        kill state is unknown.
        """
        # ``lock`` remains a compatible call-site parameter. The database
        # function always takes both required locks; omitting one would reopen
        # the boot-vs-kill race for any future caller.
        del lock
        row = self._read_terminal_latch(conn)
        if row is None:
            return False
        state = str(row["state"] if hasattr(row, "keys") else row[0]).strip()
        version = row["version"] if hasattr(row, "keys") else row[1]
        return (
            state != "NOT_KILLED"
            or not isinstance(version, int)
            or isinstance(version, bool)
            or version <= 0
        )

    def _read_terminal_latch(self, conn):
        """Read the latch only through the strategy_user-safe definer function."""
        return conn.execute(
            "SELECT state, version FROM public.read_strategy_terminal_kill_latch_for_boot(?)",
            (self.strategy_id,),
        ).fetchone()

    def _terminal_latch_reactivation_denial(self, conn, command: str) -> Optional[str]:
        """Return an actionable denial unless the latch explicitly permits reactivation.

        Unlike boot's backward-compatible missing-row behaviour, a command that
        can re-enable entries is default-deny. The enclosing transaction retains
        the parent and latch row locks acquired by the SECURITY DEFINER reader
        until the guarded command has executed and committed or rolled back.
        """
        row = self._read_terminal_latch(conn)
        if row is None:
            return (
                f"terminal latch state is missing; {command} blocked and "
                "strategy remains paused"
            )
        state = str(row["state"] if hasattr(row, "keys") else row[0]).strip()
        version = row["version"] if hasattr(row, "keys") else row[1]
        if not isinstance(version, int) or isinstance(version, bool) or version <= 0:
            return (
                f"terminal latch state is malformed; {command} blocked and "
                "strategy remains paused"
            )
        if state == "KILLED":
            return f"terminal latch is KILLED; {command} blocked and strategy remains paused"
        if state != "NOT_KILLED":
            return (
                f"terminal latch state is unknown ({state!r}); {command} blocked "
                "and strategy remains paused"
            )
        return None

    @staticmethod
    def _rollback_terminal_latch_guard(conn) -> None:
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001 - denial must never leave entries enabled
            pass

    def _fail_closed_terminal_latch_command(self, detail: str) -> tuple[bool, str]:
        """Keep local entry gates closed after an execution-time latch denial."""
        self._paused = True
        try:
            self._persist_paused_state(True)
        except Exception as exc:  # noqa: BLE001 - in-memory pause is load-bearing
            self.log("ERROR", f"[CMD] Could not persist terminal-latch pause: {exc}")
        try:
            self.heartbeat(status="paused")
        except Exception as exc:  # noqa: BLE001 - local entry gate remains closed
            self.log("ERROR", f"[CMD] Could not publish terminal-latch paused status: {exc}")
        self.log("ERROR", f"[CMD] {detail}")
        return False, detail

    def _persist_paused_state(self, paused: bool, *, conn=None) -> bool:
        """Upsert metadata(strategy_id, key='paused', value='1' or '0').

        Called from ``_execute_standard_command`` on pause / resume.
        Delegates to ``set_metadata`` so the SQL/lock contract stays in
        one place. Retries up to 3 times with 2s linear backoff to ride
        out transient PG hiccups (the most likely failure at command-time
        is a brief idle-timeout flap on the command-poller thread's
        connection — exactly the scenario retry catches).

        Returns
        -------
        bool
            True if the write committed; False if all retries failed.
            The caller MUST surface a different operator-facing message
            on False so the operator does not falsely believe PAUSE is
            durable — log monitoring on ERROR alone is insufficient
            because the contradicting INFO/notification overshadows the
            buried failure record.

        Fail mode (R1 + R2 audit 2026-06-07): on persistent write failure
        AFTER all retries, log at ERROR level for the alert pipeline
        AND return False so the caller surfaces the truth to the
        operator. The in-memory flag still flipped, the heartbeat that
        follows still writes ``strategies.status='paused'`` — but the
        DURABLE metadata flag is the only thing that survives container
        restart, so persist failure is the original Phase E.2 bug class
        recurring under PG outage.
        """
        value = "1" if paused else "0"
        last_exc: Optional[Exception] = None
        attempts = 1 if conn is not None else self._PAUSED_PERSIST_MAX_ATTEMPTS
        for attempt in range(1, attempts + 1):
            try:
                self.set_metadata(self._PAUSED_METADATA_KEY, value, conn=conn)
                return True
            except Exception as exc:  # noqa: BLE001 — write is best-effort
                last_exc = exc
                if attempt < attempts:
                    time.sleep(self._PAUSED_PERSIST_BACKOFF_S)
        _log.error(
            "Could not persist paused=%s for %s after %d attempts: %s. "
            "The in-memory flag flipped, but if the strategy restarts "
            "before metadata catches up the prior persisted value wins. "
            "Investigate PG reachability from the strategy container. "
            "| strategy_id=%s error_code=PAUSED_PERSIST_FAILED "
            "component=NautilusUIClient severity=ERROR",
            value, self.strategy_id, attempts,
            last_exc, self.strategy_id,
        )
        return False

    def _load_persisted_paused_state(self) -> bool:
        """Return True iff metadata table records the strategy as paused.

        Called from ``register()`` so the first heartbeat reports the
        correct status. Returns False for ``no row`` (fresh strategy) or
        any explicit non-``'1'`` value. Retries up to 3 times with 2s
        backoff on DB errors.

        Fail mode (R1 audit 2026-06-07): on persistent read failure
        AFTER all retries, returns True (fail-closed = default-deny
        strict). The original Phase E.2 bug class — strategy comes back
        online silently after PAUSE_ENTRIES — must NOT recur under PG
        outage at boot. A brand-new strategy on a freshly-bootstrapped
        PG can't hit this path because a "no row" SELECT does not raise.
        """
        for attempt in range(1, self._PAUSED_PERSIST_MAX_ATTEMPTS + 1):
            try:
                with self._lock:
                    conn = self._conn()
                    row = conn.execute(
                        "SELECT value FROM metadata WHERE strategy_id=? AND key=?",
                        (self.strategy_id, self._PAUSED_METADATA_KEY),
                    ).fetchone()
                if row is None:
                    return False
                # R2-M1 (2026-06-07): psycopg2's DictRow subclasses list,
                # not dict — index 0 works for both tuple and DictRow
                # cursor types. Don't pretend to support a dict-shaped
                # row that real cursors never return.
                value = row[0]
                return str(value).strip() == "1"
            except Exception as exc:  # noqa: BLE001 — retry path
                if attempt < self._PAUSED_PERSIST_MAX_ATTEMPTS:
                    time.sleep(self._PAUSED_PERSIST_BACKOFF_S)
                    continue
                _log.error(
                    "Could not read persisted paused state for %s after "
                    "%d attempts: %s. Failing closed (= staying paused) so "
                    "a PG outage at boot does not silently re-enable entries. "
                    "Investigate PG reachability before sending /resume. "
                    "| strategy_id=%s error_code=PAUSED_READ_FAILED "
                    "component=NautilusUIClient severity=ERROR",
                    self.strategy_id, self._PAUSED_PERSIST_MAX_ATTEMPTS,
                    exc, self.strategy_id,
                )
                return True
        # Unreachable: every iteration either returns or sleeps + continues;
        # the final iteration's except branch returns True (fail-closed).
        raise AssertionError("_load_persisted_paused_state loop fell through")

    # ── Pair locks (entry-only safety gate) ─────────────────────────────────

    def is_pair_locked(self, pair: str, side: str) -> bool:
        """
        Return True when a pair lock is active for this strategy.

        Semantics:
          - locks are an **entry-only** gate (strategy must enforce; exits never blocked)
          - side matching: lock.side ∈ {both,long,short}
          - expiry: locked_until (ISO datetime) must be in the future

        Missing table / DB errors -> False (fail open for trading, but UI controls
        should be capability-gated so this is only relied on when enabled).
        """
        pair_norm = str(pair or "").strip().upper()
        side_norm = str(side or "").strip().lower()
        if not pair_norm:
            return False
        if side_norm not in ("long", "short"):
            side_norm = "both"

        now = time.time()
        try:
            conn = self._conn()
            rows = conn.execute(
                "SELECT pair, side, locked_until FROM pair_locks "
                "WHERE strategy_id=? AND is_active=1",
                (self.strategy_id,),
            ).fetchall()
        except Exception:
            return False

        for r in rows:
            try:
                lock_pair = str(r["pair"] or "").strip().upper()
                lock_side = str(r["side"] or "both").strip().lower()
                locked_until = str(r["locked_until"] or "").strip()
                if lock_pair != pair_norm:
                    continue
                if lock_side not in ("both", side_norm):
                    continue
                until_ts = datetime.fromisoformat(locked_until.replace("Z", "+00:00")).timestamp()
                if until_ts > now:
                    return True
            except Exception:
                continue
        return False

    # ── Logging ──────────────────────────────────────────────────────────────

    def log(self, level: str, message: str):
        """
        level: INFO | WARN | ERROR | DEBUG
        Ring buffer: only the most recent log_buffer_size entries are kept per strategy.
        """
        with self._lock:
            conn = self._conn()
            conn.execute(
                "INSERT INTO nui_logs (strategy_id, ts, level, message) VALUES (?,?,?,?)",
                # T-P2-05: timestamptz (nui_logs.ts)
                (self.strategy_id, datetime.now(timezone.utc), level.upper(), message)
            )
            self._log_write_count += 1
            if self._log_write_count % 100 == 0:
                conn.execute("""
                    DELETE FROM nui_logs
                    WHERE strategy_id = ?
                      AND id NOT IN (
                          SELECT id FROM nui_logs
                          WHERE strategy_id = ?
                          ORDER BY ts DESC
                          LIMIT ?
                      )
                """, (self.strategy_id, self.strategy_id, self.log_buffer_size))
            conn.commit()

    # ── Trade reporting ───────────────────────────────────────────────────────

    def report_open_trade(
        self,
        symbol:          str,
        direction:       str,                # long | short
        entry_price:     float,
        entry_time:      Optional[str]   = None,
        entry_tag:       Optional[str]   = None,
        stake_amount:    Optional[float] = None,
        amount:          Optional[float] = None,
        nt_position_id:  Optional[str]   = None,   # RR-W2-001: NT PositionId for cache correlation
        reason:          Optional[str]   = None,
        opening_order_id: Optional[str]  = None,
        account_id:      Optional[str]   = None,
        declared_position_mode: Optional[str] = None,
        position_mode_source: Optional[str] = None,
        instrument_id:   Optional[str]   = None,
        nt_strategy_id:  Optional[str]   = None,
    ) -> int:
        """
        W2-004: Insert an open trade row into PG live_trades via PgTradeWriter.
        Returns the PG row ID (or 0 if PG write fails / unavailable).

        Falls back to SQLite if PgTradeWriter is not connected.
        Notifications and log entries still go to SQLite.
        """
        resolved_entry_time = entry_time or self._default_entry_time()
        entry_time_ns = self._to_nanos(resolved_entry_time) or int(time.time() * 1_000_000_000)
        qty = float(amount) if amount else (float(stake_amount) / float(entry_price) if stake_amount and entry_price else 0.0)
        trade_id = 0

        # W2-004: Primary path — PG via PgTradeWriter
        if self._pg_writer and self._pg_writer.connected:
            try:
                pg_id = self._pg_writer.log_trade_open(
                    symbol=symbol,
                    direction=direction,
                    entry_price=entry_price,
                    qty=max(qty, 1e-12),  # guard against zero
                    entry_time_ns=entry_time_ns,
                    strategy_version=self.version,
                    month_key="",
                    theta=0.0, alpha=0.0, l_val=0.0,
                    is_sharpe=0.0, weight=0.0,
                    dry_run=(self.mode != "live"),
                    nt_position_id=nt_position_id,
                    entry_tag=entry_tag,
                    stake_amount=stake_amount,
                    reason=reason,
                    opening_order_id=opening_order_id,
                    account_id=account_id,
                    declared_position_mode=declared_position_mode,
                    position_mode_source=position_mode_source,
                    instrument_id=instrument_id,
                    nt_strategy_id=nt_strategy_id,
                )
                if pg_id is not None:
                    trade_id = pg_id
            except Exception as exc:
                _log.warning(f"[SDK] PG report_open_trade({symbol}): {exc}")
        else:
            _log.warning(f"[SDK] report_open_trade({symbol}): PgTradeWriter not connected — trade not recorded")

        self.log("INFO", (
            f"[OPEN] {symbol} {direction.upper()} @ {entry_price:.6f}"
            + (f" tag={entry_tag}" if entry_tag else "")
        ))
        self._queue_notification("trade_open", {
            "symbol":      symbol,
            "direction":   direction,
            "entry_price": entry_price,
            "entry_tag":   entry_tag,
            "strategy":    self.display_name,
            "trade_id":    trade_id,
        })
        return trade_id

    def report_closed_trade(
        self,
        symbol:      str,
        direction:   str,
        entry_price: float,
        exit_price:  float,
        entry_time:  str,
        exit_time:   str,
        pnl_pct:     float,
        hold_bars:   int,
        reason:      str          = "stop",  # stop | force_exit | force_exit_all | partial | month_end | timeout
        pnl_abs:     Optional[float] = None,
        hold_hours:  Optional[float] = None,
        entry_tag:   Optional[str]  = None,
        nt_position_id: Optional[str] = None,
        instrument_id: Optional[str] = None,
        opening_order_id: Optional[str] = None,
    ):
        """
        W2-004: Close an open trade in PG live_trades via PgTradeWriter.
        Falls back to SQLite if PgTradeWriter is not connected.
        Notifications and log entries still go to SQLite.
        """
        entry_time_ns = self._to_nanos(entry_time) or int(time.time() * 1_000_000_000)
        exit_time_ns = self._to_nanos(exit_time) or int(time.time() * 1_000_000_000)

        # W2-004: Primary path — PG via PgTradeWriter
        if self._pg_writer and self._pg_writer.connected:
            try:
                self._pg_writer.log_trade_close(
                    symbol=symbol,
                    entry_time_ns=entry_time_ns,
                    exit_price=exit_price,
                    exit_time_ns=exit_time_ns,
                    exit_reason=reason,
                    pnl_pct=pnl_pct,
                    pnl_abs=pnl_abs,
                    hold_bars=hold_bars,
                    hold_hours=hold_hours,
                    nt_position_id=nt_position_id,
                    account_id=self.runtime_account_id,
                    declared_position_mode=self.runtime_declared_position_mode,
                    position_mode_source=self.runtime_position_mode_source,
                    instrument_id=instrument_id,
                    nt_strategy_id=self.runtime_nt_strategy_id,
                    opening_order_id=opening_order_id,
                )
            except Exception as exc:
                _log.warning(f"[SDK] PG report_closed_trade({symbol}): {exc}")
        else:
            _log.warning(f"[SDK] report_closed_trade({symbol}): PgTradeWriter not connected — close not recorded")

        self.log("INFO", (
            f"[CLOSE] {symbol} {direction.upper()} "
            f"PnL={pnl_pct:+.2%} held={hold_bars}bars reason={reason}"
        ))
        self._queue_notification("trade_close", {
            "symbol":    symbol,
            "direction": direction,
            "pnl_pct":   pnl_pct,
            "hold_bars": hold_bars,
            "reason":    reason,
            "strategy":  self.display_name,
        })

    def heal_pg_orphans(self, nt_position_ids) -> dict:
        """Startup-only, fail-safe ID-based PG orphan healer (C9.7).

        Parameters
        ----------
        nt_position_ids
            Iterable of ``str(PositionId)`` currently in the NT cache AFTER
            the post-restart Binance rehydrate has finished. This is the
            ground truth — any PG ``live_trades`` row with a non-null
            ``nt_position_id`` not in this set is an orphan to be closed.

        Pre-migration rows (``nt_position_id IS NULL``) are never touched;
        they drain via normal close events.

        Returns summary dict (or empty dict on any failure — never raises).
        """
        try:
            from . import pg_healer  # type: ignore
        except ImportError:
            try:
                import pg_healer  # type: ignore
            except ImportError:
                _log.info("[HEAL] pg_healer module not importable — skip")
                return {}
        if not pg_healer.available():
            _log.info("[HEAL] PG not reachable — skip")
            return {}
        try:
            summary = pg_healer.heal(
                strategy_id=self.strategy_id,
                nt_position_ids=nt_position_ids,
            )
        except Exception as exc:  # noqa: BLE001 — healer fan-out; partial failure acceptable, empty summary signals retry next cycle
            _log.warning(f"[HEAL] pg_healer.heal raised: {exc}")
            return {}
        if summary.get("closed"):
            self.log(
                "WARN",
                f"[HEAL] PG closed_orphan x{summary['closed']} "
                f"(checked={summary['checked']} kept={summary['kept']} "
                f"legacy_null_skipped={summary.get('legacy_null_skipped', 0)})",
            )
        elif summary.get("checked"):
            _log.info(
                f"[HEAL] PG clean: checked={summary['checked']} "
                f"kept={summary['kept']} "
                f"legacy_null_skipped={summary.get('legacy_null_skipped', 0)}",
            )
        return summary

    def reconcile_open_trades(self, truth_keys) -> dict:
        """
        W2-004: Deprecated — use heal_pg_orphans() for PG-based reconciliation.

        Legacy SQLite reconciliation: close any SQLite trades table rows marked
        status='open' whose (symbol, direction) pair is NOT in ``truth_keys``.
        Retained as fallback for environments without PG.
        """
        _log.info("[SDK] reconcile_open_trades: prefer heal_pg_orphans() for PG-based reconciliation")
        truth_set = {(str(s).upper(), str(d).lower()) for (s, d) in truth_keys}
        closed = 0
        kept = 0
        now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")
        stale_ids = []
        try:
            with self._lock:
                conn = self._conn()
                rows = conn.execute(
                    "SELECT id, symbol, direction FROM trades "
                    "WHERE strategy_id=? AND status='open'",
                    (self.strategy_id,)
                ).fetchall()
                for r in rows:
                    key = (str(r["symbol"]).upper(), str(r["direction"]).lower())
                    if key in truth_set:
                        kept += 1
                    else:
                        stale_ids.append(int(r["id"]))
                if stale_ids:
                    qmarks = ",".join("?" * len(stale_ids))
                    conn.execute(
                        f"UPDATE trades SET status='closed', reason='reconciled_stale', "
                        f"exit_time=? WHERE id IN ({qmarks})",
                        [now_iso, *stale_ids],
                    )
                    conn.commit()
                    closed = len(stale_ids)
        except Exception as exc:
            _log.warning(f"[SDK] reconcile_open_trades SQLite fallback failed: {exc}")
        if closed:
            self.log("WARN", f"[RECONCILE] closed {closed} stale open trade row(s); kept {kept}")
        return {"closed_stale": closed, "kept": kept}

    # ── Equity snapshots ─────────────────────────────────────────────────────

    def report_equity(
        self,
        equity:         float,
        open_pnl:       float         = 0.0,
        drawdown_pct:   Optional[float] = None,
        open_positions: int           = 0,
    ):
        """Call each poll cycle to build the equity curve and update peak.

        Item 45: adds the pre-session realized PnL carryover only in explicit
        legacy/off mode. Every non-off strategy-accounting mode excludes it so
        pre-reset rows cannot reappear in compared or displayed wallet values.
        """
        carryover = (
            self._pre_session_realized_pnl
            if self._strategy_accounting_mode() == "off"
            else 0.0
        )
        equity = float(equity) + carryover
        # T-P2-04: equity + open_pnl are NUMERIC(20,8) post-migration 004, which REJECTS
        # Infinity (and NaN is a meaningless equity/PnL). A non-finite value would raise
        # `cannot convert infinity to numeric` on INSERT and fail the whole txn (the UPDATE
        # rolls back with it → equity curve stalls → kill-switch reads stale equity). Fail
        # closed: skip this snapshot with a loud warning rather than poison the write path.
        if not (math.isfinite(equity) and math.isfinite(open_pnl)):
            _log.warning(
                "report_equity: non-finite equity=%r / open_pnl=%r for %s — snapshot "
                "SKIPPED (would abort the NUMERIC INSERT). Investigate the equity/PnL calc.",
                equity, open_pnl, self.strategy_id,
            )
            return
        if drawdown_pct is not None:
            try:
                drawdown_pct = float(drawdown_pct)
            except (TypeError, ValueError):
                drawdown_pct = None
            if drawdown_pct is not None and not math.isfinite(drawdown_pct):
                _log.warning(
                    "report_equity: non-finite drawdown_pct=%r for %s — storing NULL "
                    "while preserving the valid equity snapshot.",
                    drawdown_pct, self.strategy_id,
                )
                drawdown_pct = None
        now = time.time()
        now_ns = int(now * 1_000_000_000)
        with self._lock:
            conn = self._conn()
            # T-P2-05: equity_snapshots.ts (float-epoch) is DROPPED by migration 005;
            # ts_ns (BIGINT ns-epoch) is the sole time column. Writing the old `ts`
            # column would raise `column "ts" ... does not exist` post-migration and
            # abort the whole txn (the exact net-zero-rows failure the comment below
            # describes). Write ts_ns only.
            conn.execute("""
                INSERT INTO equity_snapshots
                    (strategy_id, ts_ns, equity, open_pnl, drawdown_pct, open_positions)
                VALUES (?,?,?,?,?,?)
            """, (self.strategy_id, now_ns, equity, open_pnl, drawdown_pct, open_positions))
            # Atomically update high-water mark on strategies row.
            # If equity_peak is NULL (first boot or post-reconcile reset), this
            # call seeds the peak and stamps peak_seeded_at so the kill switch
            # daemon knows the baseline was just re-established.
            #
            # PG-COMPAT 2026-04-26: previous SQL used SQLite's row-wise
            # MAX(a, b) and floated the equity arg directly — both wrong on
            # Postgres. PG's MAX is aggregate-only (use GREATEST). The explicit
            # CAST(? AS NUMERIC) on both operands keeps GREATEST well-typed
            # regardless of the column's storage type. (T-P2-04 / migration 004:
            # equity_peak is now genuinely NUMERIC(20,8), not double precision;
            # the CAST remains correct and harmless — no change required here.)
            # Before the CAST, a plain float param raised
            # `function max(double precision, numeric) does not exist`, so every
            # report_equity() silently failed: equity_snapshots got the INSERT but
            # the UPDATE rolled back the whole txn — net zero rows.
            # T-P2-05: timestamptz (peak_seeded_at) — the bind below is a tz-aware
            # datetime; the float `now`/`now_ns` above still feed equity_snapshots.ts_ns.
            conn.execute("""
                UPDATE strategies
                   SET equity_peak    = GREATEST(COALESCE(equity_peak, CAST(? AS NUMERIC)), CAST(? AS NUMERIC)),
                       peak_seeded_at = COALESCE(peak_seeded_at, ?)
                 WHERE id = ?
            """, (equity, equity, datetime.now(timezone.utc), self.strategy_id))
            conn.commit()

    # ── Metadata ─────────────────────────────────────────────────────────────

    def set_metadata(self, key: str, value: Any, *, conn=None):
        """Store arbitrary key-value for this strategy (e.g. regime_state, atr_rank)."""
        sql = """
            INSERT INTO metadata (strategy_id, key, value, updated_at)
            VALUES (?,?,?,?)
            ON CONFLICT(strategy_id, key) DO UPDATE SET
                value      = excluded.value,
                updated_at = excluded.updated_at
        """
        params = (self.strategy_id, key, str(value), datetime.now(timezone.utc))
        if conn is None:
            self._exec(sql, params)
        else:
            conn.execute(sql, params)

    def report_account_state(
        self,
        balance_total:   Optional[float] = None,
        balance_free:    Optional[float] = None,
        margin_used:     Optional[float] = None,
        unrealized_pnl:  Optional[float] = None,
        leverage:        Optional[float] = None,
        currency:        str = "USDT",
        extra:           Optional[dict] = None,
    ) -> None:
        """RR-W2-002: Publish NT AccountState snapshot to NUI metadata.

        Call periodically (e.g., in heartbeat) to keep the dashboard's
        account state panel up to date. Data published as ``account_*``
        metadata keys, read by ``GET /api/v1/account-state``.
        """
        state = {
            "balance_total": balance_total,
            "balance_free": balance_free,
            "margin_used": margin_used,
            "unrealized_pnl": unrealized_pnl,
            "leverage": leverage,
            "currency": currency,
        }
        if isinstance(extra, dict):
            for key, value in extra.items():
                safe_key = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in str(key or ""))
                if safe_key:
                    state[safe_key] = value
        # Write as individual metadata keys for granular query
        now = datetime.now(timezone.utc)  # T-P2-05: timestamptz (metadata.updated_at)
        with self._lock:
            conn = self._conn()
            for key, value in state.items():
                if value is not None:
                    conn.execute("""
                        INSERT INTO metadata (strategy_id, key, value, updated_at)
                        VALUES (?,?,?,?)
                        ON CONFLICT(strategy_id, key) DO UPDATE SET
                            value=excluded.value, updated_at=excluded.updated_at
                    """, (self.strategy_id, f"account_{key}", json.dumps(value), now))
            conn.commit()

    def declare_metadata_schema(self, schema: dict) -> None:
        """
        Store UI rendering hints for this strategy's metadata keys.
        Called once at startup (after register()) so the dashboard can render
        metadata values schema-driven rather than with hardcoded HTML.

        Schema is stored as metadata key '_schema' (JSON blob).
        The manager's GET /strategies/{sid}/metadata_schema endpoint reads it.

        Example schema:
          {
            "regime_state": {
                "label": "Regime", "type": "enum",
                "values": ["A","B","C","D"],
                "colors": {"A":"#00b894", ...}
            },
            "long_mult": {"label": "Long Mult", "type": "number", "format": "0.0x"},
          }
        """
        self._exec(
            """
            INSERT INTO metadata (strategy_id, key, value, updated_at)
            VALUES (?,?,?,?)
            ON CONFLICT(strategy_id, key) DO UPDATE SET
                value      = excluded.value,
                updated_at = excluded.updated_at
            """,
            # T-P2-05: timestamptz (metadata.updated_at)
            (self.strategy_id, "_schema", __import__("json").dumps(schema), datetime.now(timezone.utc)),
        )

    def set_config(self, config: dict):
        """
        Store strategy running config so /show_config returns it.
        Keys are stored as 'config_{key}' in the metadata table.
        """
        for k, v in config.items():
            self.set_metadata(f"config_{k}", v)

    # ── Command bus ──────────────────────────────────────────────────────────

    def check_commands(self) -> list[dict]:
        """
        Returns all pending commands for this strategy and marks them as processing.
        Call in your poll loop.

        Returns:
            [{"id": int, "command": "...", "payload": {...}, "lease_id": "..."}, ...]

        Each claim mints a fresh ``lease_id`` (uuid4 hex16). Pass it back to
        ``complete_command(..., lease_id=cmd["lease_id"])`` so a status write
        from a previous holder cannot clobber a row the reaper has already
        reset for re-claim (G3 / F7.4).

        Available commands:
          stop           → request cooperative shutdown from the main runtime loop
          pause          → stop new entries; keep managing open positions
          resume         → re-enable entries
          reload_config  → re-read params file
          force_exit     → {"tradeid": int|"all", "ordertype": str, "amount": float, "price": float}
          cancel_order   → {"trade_id": int}
          reload_trade   → {"trade_id": int}
          add_lock       → {"pair": str, "until": str, "reason": str, "side": str}
          delete_lock    → {"lock_id": int}
          modify_stop    → {"trade_id": int, "new_sl": float}       — strategy must amend order
          reduce_position→ {"trade_id": int, "pct": float}         — strategy must partial close
          resubmit_order → {"trade_id": int}                       — strategy must re-place order
          reconcile_now  → {}                                       — trigger manual recon cycle
          recon_adopt    → {"symbol": str, "instrument_id": str}   — adopt unmanaged position
          recon_accept   → {"symbol": str, "instrument_id": str}   — accept drift as correct state
        """
        with self._lock:
            conn = self._conn()
            try:
                now = datetime.now(timezone.utc)  # T-P2-05: timestamptz (acked_at)
                lease_expires = now + timedelta(seconds=120)  # T-P2-05: timestamptz (lease_expires_ts = now + 120)
                # F-003: ATOMIC CLAIM. Previously this did SELECT pending then a
                # separate per-row UPDATE with no `status='pending'` guard — so a
                # concurrent consumer (LISTEN-drain vs the 30s safety poll, the
                # reaper re-queueing an expired lease, or a second instance during
                # a restart overlap) could SELECT the same row and double-dispatch
                # an operator command (kill_switch / force_exit / pause). Now a
                # single `UPDATE ... WHERE status='pending' ... RETURNING` claims
                # all pending rows in one statement: a racing claimer's WHERE no
                # longer matches, so exactly one consumer wins each row (closes
                # the SIMULTANEOUS double-dispatch race). The per-row lease_id is
                # minted in SQL and returned (same shape the bridge fallback poll
                # already uses). issued_at is returned so we preserve oldest-first
                # dispatch order. recon_adopt stays excluded — the bridge actor
                # (with NT cache access) owns it.
                #
                # CANONICAL FIX 2026-06-16 (forensics
                # `_forensics/2026-06-16/FINDING_force_exit_bridge_silent_noop_drift.md`):
                # force_exit is now BRIDGE-EXCLUSIVE, not SDK-claimed. Rationale:
                # the NUIBridgeActor is the in-process, NT-event-loop, lifecycle-
                # coupled component; it claims force_exit and executes it
                # synchronously on the loop via cache.strategy(...).
                # _handle_force_exit_command(). The SDK command poller is a
                # foreign daemon thread (started only if register() succeeded) —
                # the wrong place to submit orders (off-loop) and a single point
                # of failure. By EXCLUDING force_exit here, the bridge is the sole
                # claimer → no SDK-vs-bridge race, no silent no-op, and force_exit
                # availability depends only on the node being alive.
                #
                # recon_adopt and rebind_position_identity stay excluded — the
                # bridge proof orchestrator owns both because they require NT
                # cache/readiness access. The remaining commands the SDK claims
                # (pause/resume/set_risk_state/reload_config/…) are not
                # order-submitting, so the daemon-thread executor is fine for
                # them. The CAS (UPDATE …
                # WHERE status='pending' … RETURNING) still guards reaper-requeue /
                # restart-overlap double-claim within the SDK's own polling.
                rows = conn.execute("""
                    UPDATE nui_commands
                       SET status='processing',
                           lifecycle_state='claimed',
                           acked_at=?,
                           lease_expires_ts=?,
                           lease_id=substring(replace(gen_random_uuid()::text, '-', '') FROM 1 FOR 16)
                     WHERE strategy_id = ? AND status = 'pending'
                       -- I-2 (2026-06-24): lower(command) so an un-normalized
                       -- 'FORCE_EXIT'/'RECON_ADOPT' is still EXCLUDED here and the
                       -- bridge stays the sole force_exit claimer (else the SDK
                       -- grabs it and rejects with "no handler registered").
                       AND lower(command) NOT IN ('recon_adopt', 'force_exit', 'rebind_position_identity')
                    RETURNING id, command, payload, lease_id, issued_at
                """, (now, lease_expires, self.strategy_id)).fetchall()
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                raise

        # F-003 R1: id is the secondary key so same-issued_at ties dispatch in
        # insertion order (UPDATE ... RETURNING has no inherent row order).
        rows = sorted(rows, key=lambda r: (r["issued_at"], r["id"]))
        return [
            {
                "id":       r["id"],
                "command":  r["command"],
                "payload":  json.loads(r["payload"]) if r["payload"] else {},
                "lease_id": r["lease_id"],
            }
            for r in rows
        ]

    def complete_command(
        self,
        command_id: int,
        success: bool,
        error: str = "",
        *,
        lease_id: Optional[str] = None,
    ) -> None:
        """
        Mark a command DONE or FAILED after the strategy finishes executing it.
        Call this after every command returned by check_commands() is handled.

        When ``lease_id`` is provided, the WHERE clause guards on it so this
        write cannot overwrite a row the reaper has already bumped back to
        PENDING (and possibly re-claimed by a fresh poll). 0 rows affected
        in that case is logged but non-fatal — the new claim owns the row
        (G3 / F7.4).

        A PROCESSING row left without completion is intentionally recoverable:
        the manager reaper will reset expired leases back to PENDING.
        """
        status = "done" if success else "failed"
        lifecycle_state = "completed" if success else "failed"
        conn = None
        try:
            with self._lock:
                conn = self._conn()
                if lease_id is not None:
                    cur = conn.execute(
                        "UPDATE nui_commands SET status=?, lifecycle_state=?, completed_at=?, error_detail=? "
                        "WHERE id=? AND lease_id=?",
                        # T-P2-05: timestamptz (completed_at)
                        (status, lifecycle_state, datetime.now(timezone.utc), error or None, command_id, lease_id),
                    )
                    if cur.rowcount == 0:
                        _log.warning(
                            "[CMD] lease lost for cmd_id=%s (reaper re-claimed); "
                            "completion not written",
                            command_id,
                        )
                        try:
                            conn.rollback()
                        except Exception:
                            pass
                        return
                else:
                    conn.execute(
                        "UPDATE nui_commands SET status=?, lifecycle_state=?, completed_at=?, error_detail=? WHERE id=?",
                        # T-P2-05: timestamptz (completed_at)
                        (status, lifecycle_state, datetime.now(timezone.utc), error or None, command_id),
                    )
                conn.commit()
                # Audit-log rows are historical records, NOT mutable state —
                # cmd_received reflects "pending at receipt", web_ui reflects
                # "submitted by operator", and cmd_executed/cmd_failed (written
                # separately after dispatch) carries the resolution. Updating
                # all three by command_id makes every row look like it failed
                # at the moment of receipt. Scope strictly to the cmd_received
                # row written by THIS SDK so the receipt status flips from
                # 'pending' to the final outcome without touching web_ui or
                # the cmd_executed/cmd_failed rows.
                try:
                    conn.execute(
                        "UPDATE nui_audit_log SET result=?, detail=? "
                        "WHERE strategy_id=? AND command_id=? "
                        "AND source=? AND action LIKE 'cmd_received:%'",
                        (status, error or None, self.strategy_id, command_id, "strategy"),
                    )
                    conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    _log.debug(
                        "[CMD] audit receipt update skipped for cmd_id=%s",
                        command_id,
                    )
                    pass
        except Exception as exc:
            if conn is not None:
                try:
                    conn.rollback()
                except Exception:
                    pass
            _log.warning(
                "[CMD] completion write failed for cmd_id=%s: %s",
                command_id,
                exc,
            )
            pass

    def handle_command(self, cmd: dict) -> bool:
        """
        Legacy command handler — called as a last-resort fallback by _dispatch_command.

        Standard commands (pause/resume/stop/reset_halt/set_risk_state) are handled
        by _execute_standard_command. V3 extended commands (force_exit, modify_stop,
        reduce_position, resubmit_order, reload_config, reconcile_now, recon_adopt,
        recon_accept) are handled by _dispatch_command before this method is reached,
        either via set_command_callback or the built-in ack path.

        This method only fires for truly unrecognised commands.

        Usage (strategies that call check_commands() directly, bypassing the poller):
            for cmd in client.check_commands():
                if not client.handle_command(cmd):
                    # Command not recognised — handle strategy-specific logic here.
                    pass
        """
        command = cmd["command"]
        payload = cmd.get("payload") or {}
        command_upper = str(command or "").upper()

        # Some integrations still consume check_commands() directly instead
        # of using _poll_and_dispatch(). Route every entry-enabling legacy
        # command through the same execution-time terminal-latch guard.
        if (
            command_upper in {
                "RESUME", "RESUME_ENTRIES", "START", "RESET_HALT",
                "RESET_CIRCUIT_BREAKER",
            }
            or (
                command_upper == "SET_RISK_STATE"
                and str(payload.get("state", "")).upper() == "ACTIVE"
            )
        ):
            success, detail = self._dispatch_command(command, payload)
            if not success:
                # A claimed reactivation command must become terminal here.
                # Returning False hands it to arbitrary strategy code, which
                # can retry/requeue the exact latch-denied command and bypass
                # this consumer-side safety boundary.
                command_id = cmd.get("id")
                lease_id = cmd.get("lease_id")
                if command_id is not None:
                    try:
                        self.complete_command(
                            command_id,
                            success=False,
                            error=detail,
                            lease_id=lease_id,
                        )
                    except Exception as exc:  # noqa: BLE001 - reaper handles a missed terminal write
                        self.log("ERROR", f"[CMD] Could not fail denied legacy command {command_id}: {exc}")
                    try:
                        self.write_audit(
                            source="strategy",
                            action=f"cmd_failed:{command}",
                            payload=payload,
                            result="failed",
                            detail=detail,
                            command_id=command_id,
                        )
                    except Exception as exc:  # noqa: BLE001 - command failure is already fail-closed
                        self.log("ERROR", f"[CMD] Could not audit denied legacy command {command_id}: {exc}")
                return True
            return True

        standard_detail = self._execute_standard_command(command, payload)
        if standard_detail is not None:
            return True

        self.log("WARN", f"[CMD] Unrecognised command reached handle_command: {command}")
        return False

    # ── Notifications ─────────────────────────────────────────────────────────

    def queue_notification(self, event_type: str, payload: dict):
        """
        Public method to queue a custom notification event
        (e.g. regime_change, error, custom alert).
        """
        self._queue_notification(event_type, payload)

    def _queue_notification(self, event_type: str, payload: dict):
        """Internal — never raises; failure must not interrupt the strategy."""
        try:
            self._exec("""
                INSERT INTO notification_events (strategy_id, event_type, payload, created_at)
                VALUES (?,?,?,?)
            """, (self.strategy_id, event_type, json.dumps(payload), datetime.now(timezone.utc)))  # T-P2-05: timestamptz (notification_events.created_at)
        except Exception:  # noqa: BLE001 — notification queue insert is fire-and-forget; never raises into the strategy
            pass

    # ── Audit log ──────────────────────────────────────────────────────────────

    def write_audit(
        self,
        source:      str,               # telegram | web_ui | system | strategy
        action:      str,               # command name or action type
        actor:       str = "",           # chat_id, IP, "system", strategy_id
        payload:     Optional[dict] = None,
        result:      str = "success",    # pending | success | failed | denied
        detail:      str = "",
        command_id:  Optional[int] = None,
        strategy_id: Optional[str] = None,
    ) -> None:
        """
        Write an audit log entry to both the NUI DB and the strategy trades DB.
        Fire-and-forget — never raises.
        """
        sid = strategy_id or self.strategy_id
        payload_json = json.dumps(payload) if payload else None
        now = time.time()

        try:
            self._exec("""
                INSERT INTO nui_audit_log (ts, source, actor, strategy_id, action, payload, result, detail, command_id)
                VALUES (?,?,?,?,?,?,?,?,?)
            """, (now, source, actor or sid, sid, action, payload_json, result, detail or None, command_id))
        except Exception as exc:
            _log.debug(f"[SDK] nui_audit_log write failed: {exc}")

    # ── Command polling (system-level, background thread) ──────────────────────

    def set_command_callback(self, command: str, callback: Callable[[dict], None]) -> None:
        """
        Register a strategy-specific handler for a command type.

        The callback receives the payload dict and should raise on failure.
        Standard commands (pause/resume/stop) are handled automatically —
        use this for force_exit, reload_config, etc.

        Example:
            client.set_command_callback("force_exit", my_force_exit_fn)
        """
        self._cmd_callbacks[command] = callback
        _log.info(f"[SDK] Command callback registered: {command}")

    def set_actor_ref(self, actor: Any) -> None:
        """
        Provide a reference to the owning NT Strategy actor so the SDK can
        auto-register default handlers for V3 dashboard actions that need
        NT primitives (cache, order_factory, submit_order, close_position).

        After this call, reduce_position / resubmit_order are wired to generic
        NT-API implementations unless the strategy already registered a custom
        callback (setdefault preserves explicit registrations). force_exit is NOT
        wired here (Phase 15 M-CL3) — it is delivered over the in-process msgbus
        topic ``commands.exec.{sid}`` to the shared command-lifecycle subscriber,
        not the daemon command-callback path. Strategies that need leg-aware or
        limit-priced reduce/resubmit should call set_command_callback(...) BEFORE
        set_actor_ref() so their custom logic wins, OR after to override.

        Capability flags (cap_force_exit_all, cap_pause_entries,
        cap_reduce_position, cap_resubmit_order) are advertised so the
        dashboard enables the corresponding row actions.
        """
        self._actor = actor

        # Phase 15 M-CL3: force_exit is NO LONGER wired on the daemon command
        # -callback path. The daemon excludes force_exit from its claim query
        # (check_commands, ~line 1327), so a daemon callback would be dead, and a
        # daemon close would submit UNTAGGED orders the CommandProjection can never
        # complete. force_exit now flows bridge → in-process msgbus
        # `commands.exec.{sid}` → the shared command-lifecycle subscriber
        # (strategies/shared/command_lifecycle.py) → tagged close → projection
        # completion. Only reduce_position / resubmit_order keep a daemon default.
        defaults = {
            "resubmit_order":  self._default_resubmit_order,
        }
        if self._supports_managed_reduce_and_reconciliation():
            defaults["reduce_position"] = self._default_reduce_position
        for cmd, fn in defaults.items():
            self._cmd_callbacks.setdefault(cmd, fn)

        try:
            self.set_metadata("cap_force_exit_all", "true")
            self.set_metadata("cap_pause_entries", "true")
            self.set_metadata("cap_resubmit_order", "true")
            self.set_metadata(
                "cap_reduce_position",
                "true" if self._supports_managed_reduce_and_reconciliation() else "false",
            )
        except Exception as exc:
            _log.debug(f"[SDK] cap flag advertise failed: {exc}")

        if not self._supports_managed_reduce_and_reconciliation():
            _log.warning(
                "[SDK] Managed reduce disabled: NTV3_NT_CORE_BUILD_MODE=%s. "
                "Use a local or release-wheel NT core build for reduce/reconciliation support.",
                self._nt_core_build_mode(),
            )

        _log.info(
            "[SDK] Actor ref set — default handlers wired for: "
            + ", ".join(c for c, fn in defaults.items() if self._cmd_callbacks.get(c) is fn)
        )

    # ── Public position-management API (central, PG-routed) ──────────────
    #
    # close_position / reduce_position / close_all_positions are the
    # canonical helpers strategies should call when they want to flatten
    # or partially close a position. Direction is resolved from
    # ``live_trades.pos_dir`` (the truth source — NT cache is intentionally
    # not consulted for spot strategies because it can mis-model long
    # spot holdings as SHORT, which inverts the close direction).
    #
    # Operators can call these directly from a custom command callback
    # (e.g. ``self._nui_client.close_position(payload["tradeid"], ...)``)
    # to get correct direction routing for free, while keeping any
    # strategy-specific pre-/post-logic. The default V3 handlers wired
    # by ``register(actor=self)`` are thin shims that translate the
    # dashboard payload into a call to these methods.

    def close_position(
        self,
        trade_id: str | int,
        *,
        order_type: str = "market",
        limit_price: Optional[float] = None,
        fraction: float = 1.0,
        reduce_only: bool = True,
        command_id: Optional[int] = None,
    ) -> bool:
        """Close (or partially close) an open position by operator trade reference.

        ``command_id`` (Phase 15 M-CL3) — when set, the submitted close order is
        tagged ``cmd:<command_id>`` so the CommandProjection correlates the
        resulting order/fill/position events back to the originating command and
        drives its lifecycle from REAL events (no optimistic submit-return).

        Looks up the trade in PG ``live_trades`` and submits a market or
        limit order in the opposite direction of ``live_trades.pos_dir``.
        Returns True if an order was submitted, False if the position
        couldn't be resolved.

        ``trade_id``       — ``live_trades.id`` (preferred) or NT/custom
                             ``nt_position_id``.
        ``order_type``     — ``"market"`` or ``"limit"``.
        ``limit_price``    — required when ``order_type="limit"``.
        ``fraction``       — (0, 1]; ``1.0`` = full close, ``0.25`` = reduce 25%.
        ``reduce_only``    — sent on futures, silently dropped on spot.

        Raises on bad arguments (zero qty, missing limit price, etc.).
        Requires ``set_actor_ref()`` (typically via ``register(actor=self)``).
        """
        if self._actor is None:
            raise RuntimeError(
                "close_position: actor ref not set — call register(actor=self) "
                "or set_actor_ref(self) first"
            )
        pg_row = self._lookup_pg_open_trade(trade_id)
        if pg_row is None:
            self.log("WARN", f"[CLOSE] no open live_trades row for trade_id={trade_id}")
            return False
        self._submit_close_via_pg(
            pg_row,
            fraction=fraction,
            reduce_only=reduce_only,
            order_type=order_type,
            limit_price=limit_price,
            command_id=command_id,
        )
        return True

    def reduce_position(self, trade_id: str | int, fraction: float) -> bool:
        """Convenience: ``close_position(trade_id, fraction=fraction, reduce_only=True)``.

        ``fraction`` is in (0, 1]. For spot strategies, reduce_only is
        ignored by the venue but the order quantity is still capped at
        the open position size, so it can't go short.
        """
        if not self._supports_managed_reduce_and_reconciliation():
            raise RuntimeError(
                "reduce_position requires a trusted NT core build (local or release-wheel). "
                "Vendor NT runtime mode disables managed reduce/reconciliation."
            )
        return self.close_position(trade_id, fraction=fraction, reduce_only=True)

    def close_all_positions(
        self,
        *,
        order_type: str = "market",
        symbol: Optional[str] = None,
        command_id: Optional[int] = None,
    ) -> int:
        """Close every open ``live_trades`` row owned by this strategy.

        ``symbol`` (optional, e.g. ``"BTCUSDT"``) filters to a single
        instrument. Returns the number of orders submitted. Failures on
        individual symbols are logged and skipped — the loop never
        raises so a single bad row can't block the rest of the flatten.
        """
        if self._actor is None:
            raise RuntimeError(
                "close_all_positions: actor ref not set — call register(actor=self)"
            )
        sym_filter = self._normalize_symbol(symbol) if symbol else None
        try:
            with self._lock:
                conn = self._conn()
                rows = conn.execute(
                    "SELECT id, symbol, venue, qty, pos_dir, nt_position_id "
                    "FROM live_trades WHERE strategy_id = ? AND status = 'open'",
                    (self.strategy_id,),
                ).fetchall()
        except Exception as exc:
            self.log("ERROR", f"[CLOSE_ALL] live_trades fetch failed: {exc}")
            return 0

        submitted = 0
        for row in rows:
            sym_norm = self._normalize_symbol(str(row["symbol"] or ""))
            if sym_filter and sym_norm != sym_filter:
                continue
            nt_pos_id = str(row["nt_position_id"] or "").strip()
            if not nt_pos_id:
                self.log(
                    "WARN",
                    f"[CLOSE_ALL] skipping {sym_norm}: no nt_position_id "
                    f"(unmanaged row id={row['id']})",
                )
                continue
            try:
                if self.close_position(nt_pos_id, order_type=order_type, command_id=command_id):
                    submitted += 1
            except Exception as exc:
                self.log("ERROR", f"[CLOSE_ALL] {sym_norm} failed: {exc}")
        self.log("INFO", f"[CLOSE_ALL] submitted={submitted} rows={len(rows)}")
        return submitted

    # ── Phase 15 M-CL3: command-lifecycle interface ────────────────────────────
    # Consumed by strategies/shared/command_lifecycle.py, invoked ON THE NT LOOP
    # (via the strategy's commands.exec.{sid} subscription), NOT the SDK daemon
    # thread. Submission therefore happens on the order-safe loop. Completion of a
    # tagged-order command is owned by the CommandProjection — finalize_untracked_
    # command is ONLY for commands that submit no order.

    # lifecycle_state → legacy 4-state `status` mirror (must match command_projection
    # / init 48 vocabulary). cancelled/timed_out/manual_action_required surface as
    # 'failed' so a back-compat consumer treats a non-completion as not-done.
    _LIFECYCLE_STATUS_MIRROR = {
        "completed": "done",
        "failed": "failed",
        "manual_action_required": "failed",
        "cancelled": "failed",
        "timed_out": "failed",
    }

    @staticmethod
    def _is_numeric_tradeid(v) -> bool:
        if isinstance(v, bool):
            return False
        if isinstance(v, int):
            return True
        return isinstance(v, str) and v.strip().lstrip("-").isdigit()

    def resolve_force_exit_targets(self, payload: dict) -> list:
        """Return the nt_position_id(s) a force_exit targets; [] = already flat.

        Raises ValueError on a malformed payload (missing tradeid, or a tradeid
        that is neither 'all' nor an integer) so the caller fails the command
        loudly rather than guessing. 'all' enumerates this strategy's open trades
        (optionally symbol-filtered).

        For a specific tradeid the outcome is four-way (3G-B/3GB-M2). Only a
        genuinely-closed trade is ever reported flat; the destructive path never
        false-succeeds:
          * matched an OPEN, managed trade → [nt_position_id];
          * matched no open row but the trade EXISTS in another status (already
            closed) → [] (the caller completes as an already-flat no-op);
          * matched NO row at all (an unresolvable ref — e.g. the venue trade id)
            → raises ValueError (caller → failed/malformed; operator re-issues
            with the right id);
          * matched an OPEN row with no tracked position id (cannot be closed
            automatically) → raises RuntimeError (caller → manual_action_required).
        A DB error at any step propagates (caller → manual_action_required) —
        fail-closed, never a false 'already flat'."""
        trade_id_or_all = payload.get("tradeid", payload.get("trade_row_id"))
        symbol = payload.get("symbol")
        if trade_id_or_all is None:
            raise ValueError("force_exit payload missing both 'tradeid' and 'trade_row_id'")
        if trade_id_or_all == "all":
            sym_filter = self._normalize_symbol(symbol) if symbol else None
            with self._lock:
                conn = self._conn()
                # pos_dir is selected so the universal-fix cache resolution below
                # knows the closing side per row (the single-tradeid path gets it
                # from _lookup_pg_open_trade).
                rows = conn.execute(
                    "SELECT nt_position_id, symbol, pos_dir FROM live_trades "
                    "WHERE strategy_id=? AND status='open'",
                    (self.strategy_id,),
                ).fetchall()
            out = []
            for r in rows:
                pid = str(r["nt_position_id"] or "").strip()
                if not pid:
                    continue
                sym = str(r["symbol"] or "")
                if sym_filter and self._normalize_symbol(sym) != sym_filter:
                    continue
                # Universal force_exit fix (2026-06-21): resolve the LIVE cache id
                # per row so close-all's target set also matches the projection /
                # 3G-D cancel after a restart re-adoption. instrument_id comes from
                # the cache (by symbol); spot / unresolved fall back to the stored
                # id inside the helper.
                instrument_id = self._resolve_cached_instrument_id(sym)
                out.append(
                    self._resolve_target_cache_position_id(instrument_id, r["pos_dir"], pid)
                )
            return out
        if not self._is_numeric_tradeid(trade_id_or_all):
            raise ValueError(
                f"force_exit 'tradeid' is neither 'all' nor an integer: {trade_id_or_all!r}"
            )
        # raise_on_error=True (3GB-R2-H1): a DB error here must NOT be swallowed
        # to None — that would be mistaken for "no open row" and reported as a
        # false "already flat" on a genuinely-open trade. It propagates instead
        # → caller manual_action_required (fail-closed).
        row = self._lookup_pg_open_trade(trade_id_or_all, raise_on_error=True)
        if row is None:
            # 3G-B: a None from _lookup_pg_open_trade means "no OPEN row" — which
            # conflates two very different cases on a DESTRUCTIVE close:
            #   (a) the trade matched a row but it is already closed → genuinely
            #       already flat; completing the command as a no-op is correct.
            #   (b) the reference matched NO row at all (a wrong id — e.g. the
            #       venue trade id 45506556 instead of the dashboard trade id) →
            #       reporting "already flat, nothing to close" silently swallows
            #       the operator's close. This MUST fail loudly, never succeed.
            # Disambiguate with a status-agnostic existence check. A DB error
            # propagates (NOT caught here) so the caller records
            # manual_action_required rather than a false "already flat".
            if self._pg_trade_exists_any_status(trade_id_or_all):
                _log.info(
                    f"[force_exit] tradeid {trade_id_or_all} matched an "
                    f"already-closed trade — nothing to close"
                )
                return []
            raise ValueError(
                f"force_exit 'tradeid' {trade_id_or_all!r} did not match any open "
                f"or closed trade for this strategy — the close was NOT run. Use "
                f"the trade row id shown in the dashboard (not the exchange trade "
                f"id) and re-issue."
            )
        pid = str(row.get("nt_position_id") or "").strip()
        if not pid:
            # 3GB-M2: an OPEN trade with no tracked position id cannot be closed
            # automatically (the lifecycle has nothing to target). Reporting it as
            # "already flat" would silently swallow a close of a genuinely-open
            # position — the exact fault class 3G-B addresses. Fail loudly →
            # manual_action_required (a non-ValueError routes there in the caller).
            raise RuntimeError(
                f"force_exit matched an open trade (tradeid {trade_id_or_all}) "
                f"with no tracked position id — it cannot be closed automatically. "
                f"Close the position manually on the exchange."
            )
        # Universal force_exit fix (2026-06-21): return the LIVE cache id (not the
        # stored open-time id) for futures so target_position_ids match the
        # PositionClosed event's id in the projection AND the 3G-D protective
        # cancel's cache.position_id(coid). Spot / not-yet-reconciled fall back to
        # the stored id inside the helper.
        return [self._resolve_target_cache_position_id(
            row.get("instrument_id"), row.get("pos_dir"), pid)]

    def set_command_targets(self, command_id: int, target_position_ids: list) -> None:
        """Persist nui_commands.target_position_ids (init 49). Raises on failure so
        the caller fails the command instead of submitting an untrackable close."""
        with self._lock:
            conn = self._conn()
            conn.execute(
                "UPDATE nui_commands SET target_position_ids=? WHERE id=?",
                (list(target_position_ids), command_id),
            )
            conn.commit()

    def has_earlier_inflight_force_exit(self, command_id: int, targets: list) -> bool:
        """A3 (§6a.6 idempotency): True iff an EARLIER (lower-id) non-terminal
        force_exit command already targets one of ``targets`` — i.e. a live
        in-flight operator close is already handling these positions. Two clicks
        straddling the 5s enqueue-idempotency window create two command rows;
        without this the second double-closes (over-closes on the reduce_only=False
        spot/S6/S11 path). The ``id <`` tiebreaker is deliberate: of two concurrent
        duplicates only the EARLIER proceeds (a symmetric `id <>` would let BOTH
        defer and neither close). Best-effort — on any error returns False (submit
        rather than wrongly skip a close)."""
        if not targets:
            return False
        try:
            with self._lock:
                row = self._conn().execute(
                    "SELECT 1 FROM nui_commands "
                    "WHERE lower(command)='force_exit' AND id < ? "  # I-2: case-insensitive dedup
                    "  AND status NOT IN ('done','failed') "
                    "  AND target_position_ids && ? "
                    "LIMIT 1",
                    (command_id, list(targets)),
                ).fetchone()
            return row is not None
        except Exception as exc:  # noqa: BLE001 — guard must not break execution
            self.log("WARN", f"[CMD] has_earlier_inflight_force_exit check failed: {exc}")
            return False

    def submit_force_exit(self, payload: dict, command_id: int) -> int:
        """Default (SDK-only) tagged force_exit submit, used when a strategy injects
        no custom handler. Returns the number of close orders submitted. Each order
        carries tags=[cmd:<command_id>]. Strategy-specific mechanics (e.g. hard-floor
        -stop cancel) belong in the injected handler, not here."""
        trade_id_or_all = payload.get("tradeid", payload.get("trade_row_id"))
        symbol = payload.get("symbol")
        order_type = str(payload.get("order_type", "market") or "market")
        if trade_id_or_all == "all":
            return int(self.close_all_positions(
                order_type=order_type, symbol=symbol, command_id=command_id))
        ok = self.close_position(
            int(str(trade_id_or_all).strip()), order_type=order_type, command_id=command_id)
        return 1 if ok else 0

    def finalize_untracked_command(
        self, command_id: int, *, lifecycle_state: str,
        failure_stage: Optional[str] = None, error: Optional[str] = None,
        next_action: Optional[str] = None, evidence: Optional[dict] = None,
    ) -> None:
        """Write a TERMINAL lifecycle for a command that submitted NO cmd-tagged
        order (already-flat / malformed / unsupported / manual). For tagged-order
        commands completion is owned by the CommandProjection — do NOT call this.
        Raises on the UPDATE failing (caller wraps best-effort); the audit write is
        fire-and-forget and runs OUTSIDE the lock (write_audit re-acquires it).

        A4 (audit 3h): the UPDATE is guarded `status NOT IN ('done','failed')` so a
        late finalize cannot clobber a terminal another writer (the reaper's
        manual_action_required, or the projection) already wrote — the only
        nui_commands writer that previously had no no-clobber guard."""
        status = self._LIFECYCLE_STATUS_MIRROR.get(lifecycle_state, "failed")
        with self._lock:
            conn = self._conn()
            conn.execute(
                "UPDATE nui_commands SET lifecycle_state=?, status=?, completed_at=?, "
                "failure_stage=?, error_detail=COALESCE(?, error_detail), next_action=? "
                "WHERE id=? AND status NOT IN ('done','failed')",
                # T-P2-05: timestamptz (completed_at)
                (lifecycle_state, status, datetime.now(timezone.utc), failure_stage, error,
                 next_action, command_id),
            )
            conn.commit()
        self.write_audit(
            source="strategy", action=f"lifecycle:{lifecycle_state}",
            result=("success" if status == "done" else "failure"),
            detail=(error or next_action), payload=evidence, command_id=command_id,
        )

    def audit_command_event(self, command_id, action: str, *, result: str, detail: str) -> None:
        """Best-effort audit row (used when a command_id cannot be resolved)."""
        self.write_audit(source="strategy", action=action, result=result,
                         detail=detail, command_id=command_id)

    # ── Default V3 command handlers (used when set_actor_ref() is called) ──

    @staticmethod
    def _normalize_symbol(raw: str) -> str:
        """BTCUSDT-PERP.BINANCE → BTCUSDT. Idempotent."""
        s = str(raw or "").upper().strip()
        if "." in s:
            s = s.split(".", 1)[0]
        if s.endswith("-PERP"):
            s = s[:-5]
        return s

    # Quote-asset suffixes recognised by ``_strip_quote_suffix`` and used as
    # the deterministic priority order in ``_resolve_cached_instrument_id``
    # when multiple instruments share the same base (e.g. BTCUSDT vs BTCUSDC).
    # Longer suffixes come first so ``FDUSD``/``BUSD`` are stripped before the
    # shorter ``USD`` fallback.
    _QUOTE_SUFFIXES: tuple = (
        "USDT", "USDC", "BUSD", "FDUSD", "TUSD", "USDP", "USD",
        "BTC", "ETH", "BNB",
    )

    @classmethod
    def _strip_quote_suffix(cls, raw: str) -> str:
        s = str(raw or "").upper().strip()
        for suffix in cls._QUOTE_SUFFIXES:
            if s.endswith(suffix) and len(s) > len(suffix):
                return s[: -len(suffix)]
        return s

    @staticmethod
    def _coerce_trade_row_id(trade_ref: Any) -> Optional[int]:
        raw = str(trade_ref or "").strip()
        if not raw or raw.lower() == "all":
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    def _resolve_cached_instrument_id(self, symbol: str) -> Optional[str]:
        """Return a cached NT InstrumentId string matching a logical symbol.

        When multiple instruments share the same base (e.g. ``BTCUSDT`` and
        ``BTCUSDC``) the result is resolved deterministically using the
        ``_QUOTE_SUFFIXES`` priority order so the same logical symbol always
        maps to the same instrument across calls.
        """
        actor = self._actor
        if actor is None or not symbol:
            return None
        target = self._normalize_symbol(symbol)
        target_base = self._strip_quote_suffix(target)
        try:
            instruments = actor.cache.instruments()
        except Exception:
            return None

        # Exact-match wins unconditionally: if the caller asked for `BTCFDUSD`
        # and a `BTCFDUSD` instrument is in the cache, return it even when
        # `BTCUSDT` is also present (the quote-priority loop below would
        # otherwise prefer USDT and silently route the order to the wrong pair).
        exact_matches: list[str] = []
        base_matches: list[str] = []
        for inst in instruments:
            inst_id = str(getattr(inst, "id", inst))
            inst_norm = self._normalize_symbol(inst_id)
            if inst_norm == target:
                exact_matches.append(inst_id)
            elif self._strip_quote_suffix(inst_norm) == target_base:
                base_matches.append(inst_id)

        if exact_matches:
            if len(exact_matches) == 1:
                return exact_matches[0]
            # Multiple exact normalisations (e.g. spot + perp on different
            # venues normalising the same way): fall through to quote-priority
            # disambiguation against the exact-match set only.
            candidates = exact_matches
        else:
            candidates = base_matches

        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]

        # Quote-priority deterministic resolution: prefer USDT, then USDC, etc.
        # Match either a bare ``...USDT`` suffix on the normalised symbol or a
        # ``USDT-PERP`` / ``USDT.<VENUE>`` form on the raw instrument id string.
        for quote in self._QUOTE_SUFFIXES:
            for cand in candidates:
                cand_upper = cand.upper()
                cand_norm = self._normalize_symbol(cand)
                if (
                    cand_norm.endswith(quote)
                    or f"{quote}-PERP" in cand_upper
                    or f"{quote}." in cand_upper
                ):
                    return cand
        # Fall back to a stable sort so repeated calls still return the same id.
        return sorted(candidates)[0]

    def _lookup_pg_open_trade(self, trade_ref: str | int, *, raise_on_error: bool = False) -> Optional[dict]:
        """Fetch an open ``live_trades`` row by trade-row id or ``nt_position_id``.

        Returned shape: {trade_id, symbol, venue, qty, pos_dir, instrument_id}
        where instrument_id is resolved from actor cache when possible and
        otherwise reconstructed from the ``nt_position_id`` prefix when it
        follows the NT ``<INSTRUMENT_ID>-<actor>-<counter>`` format.

        Used by default reduce/force-exit handlers to resolve spot positions
        that don't appear in NT's cache (NT only tracks futures positions).

        ``raise_on_error`` (3GB-R2-H1): by default a DB error is swallowed to
        ``None`` (back-compat for callers that treat None as "no open trade").
        That is UNSAFE for ``resolve_force_exit_targets`` — a swallowed lookup
        error on a genuinely-OPEN trade would look like "no open row" and, after
        the status-agnostic existence check finds the (open) row, be reported as
        a false "already flat" on a destructive close. The resolver passes
        ``raise_on_error=True`` so a lookup error PROPAGATES (→ caller
        manual_action_required, fail-closed) and ``None`` then unambiguously
        means "no open row."
        """
        raw_ref = str(trade_ref or "").strip()
        if not raw_ref:
            return None
        trade_row_id = self._coerce_trade_row_id(raw_ref)
        try:
            with self._lock:
                conn = self._conn()
                if trade_row_id is not None:
                    row = conn.execute(
                        "SELECT id, symbol, venue, qty, pos_dir, nt_position_id, entry_price FROM live_trades "
                        "WHERE strategy_id = ? AND id = ? "
                        "AND status = 'open' LIMIT 1",
                        (self.strategy_id, trade_row_id),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT id, symbol, venue, qty, pos_dir, nt_position_id, entry_price FROM live_trades "
                        "WHERE strategy_id = ? AND nt_position_id = ? "
                        "AND status = 'open' LIMIT 1",
                        (self.strategy_id, raw_ref),
                    ).fetchone()
        except Exception as exc:
            _log.warning(f"[SDK] live_trades lookup failed for {raw_ref}: {exc}")
            # 3GB-M1: clear the aborted transaction so the thread-local conn is
            # not left poisoned (the very next query — e.g. the 3G-B existence
            # check, or the next poll — would otherwise raise InFailedSqlTransaction).
            try:
                self._conn().rollback()
            except Exception:
                pass
            if raise_on_error:
                raise  # 3GB-R2-H1: resolver must fail-closed, not treat a DB
                       # error as "no open row" → false "already flat".
            return None
        if not row:
            return None
        instrument_id = self._resolve_cached_instrument_id(str(row["symbol"] or ""))
        if instrument_id is None:
            nt_position_id = str(row["nt_position_id"] or "")
            instrument_id = nt_position_id.split("-", 1)[0] if "-" in nt_position_id else None
        return {
            "trade_id":      int(row["id"]),
            "symbol":        row["symbol"],
            "venue":         row["venue"],
            "qty":           float(row["qty"]),
            "pos_dir":       int(row["pos_dir"]) if row["pos_dir"] is not None else 1,
            "nt_position_id": row["nt_position_id"],
            "instrument_id": instrument_id,
        }

    def _pg_trade_exists_any_status(self, trade_ref: str | int) -> bool:
        """Return True iff a ``live_trades`` row for THIS strategy matches
        ``trade_ref`` (by id or ``nt_position_id``) in ANY status — open OR
        closed.

        Used by ``resolve_force_exit_targets`` (3G-B) to tell a genuinely
        already-closed trade (→ force_exit completes as an already-flat no-op)
        apart from an unresolvable reference (→ force_exit must fail loudly,
        never report "already flat" on a destructive close).

        Deliberately does NOT swallow DB errors: a failure propagates so the
        caller records ``manual_action_required`` (system uncertain) rather than
        a false "already flat" — fail-closed for a destructive operation.
        """
        raw_ref = str(trade_ref or "").strip()
        if not raw_ref:
            return False
        trade_row_id = self._coerce_trade_row_id(raw_ref)
        with self._lock:
            conn = self._conn()
            try:
                if trade_row_id is not None:
                    row = conn.execute(
                        "SELECT 1 FROM live_trades WHERE strategy_id = ? AND id = ? LIMIT 1",
                        (self.strategy_id, trade_row_id),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT 1 FROM live_trades WHERE strategy_id = ? AND nt_position_id = ? LIMIT 1",
                        (self.strategy_id, raw_ref),
                    ).fetchone()
            except Exception:
                # Clear the aborted txn before propagating (3GB-M1). We still
                # re-raise: the caller records manual_action_required rather than
                # a false "already flat" (fail-closed for a destructive op).
                try:
                    conn.rollback()
                except Exception:
                    pass
                raise
        return row is not None

    def _resolve_live_cache_position_id(
        self, instrument_id: Any, closing_side: Any, stored_id: str
    ) -> str:
        """Cache-authoritative position id for a FUTURES close.

        Why this exists (the universal 3g force_exit fix, 2026-06-21). The NT
        cache is in-memory with no ``cache.database`` persistence, so on a
        restart NT-core REBUILDS positions from venue PositionStatusReports and
        re-adopts each one under the **venue** PositionId
        (``BCHUSDT-PERP.BINANCE-LONG``). ``external_order_claims`` re-tags the
        position's ``strategy_id`` but NOT its ``position_id``. Meanwhile
        ``live_trades.nt_position_id`` still holds the ORIGINAL open-time
        strategy-namespace id (``S8-ELLIOT-BCHUSDT-PERP-1-LONG``) — every NS
        write is INSERT / ``WHERE nt_position_id=`` / COALESCE-fill-when-empty,
        never an overwrite of a stale-but-non-empty id. force_exit (which trusts
        the stored id) then targets a position the cache no longer has → the
        RiskEngine denies the reduce-only close with "Reduce only order would
        increase position". Right after ANY restart EVERY open futures position
        is in this broken state.

        The NT cache is the live truth for position ids, so resolve the OPEN
        cache position for this strategy whose instrument + side match the close
        and return THAT id. ``closing_side`` is the order side that CLOSES the
        position: ``SELL`` closes a ``LONG``, ``BUY`` closes a ``SHORT``.

        FUTURES (``-PERP``) only. SPOT always keeps ``stored_id`` — NT's cache
        mis-models spot positions (entry SELLs read ``SHORT``), the exact reason
        the close path drops ``reduce_only`` on spot. Falls back to ``stored_id``
        whenever the cache cannot unambiguously resolve a matching open position
        (no actor, NT import failure, not-yet-reconciled, or 0/ambiguous match)
        — preserving every existing fail-mode (a real bug surfaces as before
        rather than being masked by a wrong cache pick).
        """
        stored = str(stored_id or "")
        iid_text = str(instrument_id or "").upper()
        if "-PERP" not in iid_text:
            return stored  # spot: the stored (PG) id is authoritative
        actor = self._actor
        if actor is None:
            return stored
        try:
            from nautilus_trader.model.enums import OrderSide, PositionSide
        except ImportError:
            return stored
        want_side = (
            PositionSide.LONG if closing_side == OrderSide.SELL else PositionSide.SHORT
        )
        try:
            positions = list(actor.cache.positions_open(strategy_id=actor.id))
        except Exception as exc:  # noqa: BLE001 — never break a close on a cache hiccup
            self.log("WARN", f"[CLOSE] cache positions_open lookup failed: {exc}")
            return stored

        matches: list[str] = []
        for pos in positions:
            try:
                pid = str(pos.id.value if hasattr(pos.id, "value") else pos.id)
                # If the stored id is STILL a live cache position (the normal
                # in-session open), it is unambiguously correct — use it as-is
                # and skip the instrument+side heuristic entirely.
                if pid == stored:
                    return stored
                if str(pos.instrument_id).upper() != iid_text:
                    continue
                if pos.side != want_side:
                    continue
                matches.append(pid)
            except Exception:  # noqa: BLE001 — a malformed cache entry must not abort
                continue

        if len(matches) == 1:
            resolved = matches[0]
            if resolved != stored:
                self.log(
                    "INFO",
                    f"[CLOSE] cache-authoritative position id for {iid_text} "
                    f"{want_side}: stored={stored or '∅'} → cache={resolved} "
                    "(re-adopted position — closing under the live cache id)",
                )
            return resolved
        # 0 matches (not yet reconciled) OR >1 same-side matches (cannot
        # disambiguate without the stored id, which the cache lacks) → fall back
        # to the stored id and let the existing fail-modes apply.
        if len(matches) > 1:
            self.log(
                "WARN",
                f"[CLOSE] {len(matches)} open {want_side} cache positions on "
                f"{iid_text} and stored id {stored or '∅'} not among them — "
                "cannot disambiguate; closing under the stored id",
            )
        return stored

    def _resolve_target_cache_position_id(
        self, instrument_id: Any, pos_dir: Any, stored_id: str
    ) -> str:
        """``resolve_force_exit_targets`` adapter: translate a live_trades
        ``pos_dir`` (1=LONG, -1=SHORT) into the order side that CLOSES it
        (LONG→SELL, SHORT→BUY) and resolve the live cache position id via
        ``_resolve_live_cache_position_id``. Falls back to ``stored_id`` on any
        NT import problem so target resolution never raises here (the caller's
        3G-B disambiguation has already run)."""
        try:
            from nautilus_trader.model.enums import OrderSide
        except ImportError:
            return str(stored_id or "")
        try:
            is_long = int(pos_dir if pos_dir is not None else 1) == 1
        except (TypeError, ValueError):
            is_long = True
        closing_side = OrderSide.SELL if is_long else OrderSide.BUY
        return self._resolve_live_cache_position_id(instrument_id, closing_side, stored_id)

    @staticmethod
    def _resolve_reduce_fraction(payload: dict, total_qty: float) -> float:
        """Translate reduce_qty / reduce_pct / pct payload keys into a
        fraction in (0, 1]. ``total_qty`` is the absolute open quantity.
        Raises on invalid inputs.
        """
        if payload.get("reduce_qty") is not None:
            try:
                rq = float(payload["reduce_qty"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"reduce_qty must be numeric: {exc}")
            if rq <= 0.0 or total_qty <= 0.0:
                raise ValueError(f"reduce_qty/total_qty invalid: rq={rq} total={total_qty}")
            frac = min(rq / total_qty, 1.0)
            if frac <= 0.0:
                raise ValueError("reduce_qty resolves to zero fraction")
            return frac
        pct = 0.0
        if payload.get("reduce_pct") is not None:
            try:
                pct = float(payload["reduce_pct"]) / 100.0
            except (TypeError, ValueError):
                pct = 0.0
        elif payload.get("pct") is not None:
            try:
                pct = float(payload["pct"])
            except (TypeError, ValueError):
                pct = 0.0
        if not (0.0 < pct <= 1.0):
            raise ValueError(
                f"reduce_position: pct must be in (0, 1] (or reduce_pct in (0, 100]), got pct={pct}"
            )
        return pct

    def _submit_close_via_pg(
        self,
        pg_row: dict,
        *,
        fraction: float,
        reduce_only: bool,
        order_type: str = "market",
        limit_price: Optional[float] = None,
        command_id: Optional[int] = None,
    ) -> None:
        """Build + submit a close from a live_trades PG row.

        Direction is resolved from ``pg_row["pos_dir"]`` (1=LONG, -1=SHORT)
        — PG live_trades is the authoritative source. NT cache is intentionally
        not consulted because it can mis-model spot positions as SHORT when
        the entry order side was SELL.

        ``fraction`` is in (0, 1]; ``order_type`` is "market" or "limit"
        (limit requires ``limit_price``). ``reduce_only`` is recommended on
        futures, silently dropped on spot if the factory rejects it.
        """
        actor = self._actor
        try:
            from nautilus_trader.model.enums import OrderSide
            from nautilus_trader.model.identifiers import InstrumentId, PositionId
        except ImportError as exc:
            raise RuntimeError(f"NT model imports failed: {exc}")

        if not pg_row.get("instrument_id"):
            raise RuntimeError(
                "close_position: cannot reconstruct instrument_id from "
                "nt_position_id (expected '<INSTRUMENT>-<actor>-<n>' format)"
            )

        instrument_id = InstrumentId.from_str(pg_row["instrument_id"])
        instrument = actor.cache.instrument(instrument_id)
        if instrument is None:
            raise RuntimeError(
                f"close_position: instrument {pg_row['instrument_id']} not in cache"
            )

        if not (0.0 < fraction <= 1.0):
            raise ValueError(f"fraction must be in (0, 1], got {fraction}")
        close_qty_raw = abs(float(pg_row["qty"])) * fraction
        # Floor to size_increment + min_quantity / min_notional gates.
        # See nui/sdk/order_sizing.py — landed 2026-05-04 after BABYUSDT
        # exit-side LOT_SIZE rejections (qty=4186.809, step=1.0).
        # Always rounds DOWN — never sells more than NT thinks we own.
        try:
            ref_price = float(pg_row.get("current_price") or pg_row.get("entry_price") or 0.0)
        except (TypeError, ValueError):
            ref_price = 0.0
        qty = quantize_qty_to_step(close_qty_raw, instrument, price=ref_price)
        if qty is None or float(qty) <= 0.0:
            raise ValueError(
                f"close_position: qty<=0 raw={close_qty_raw} — "
                f"doesn't satisfy LOT_SIZE/min_quantity/min_notional"
            )

        # pos_dir: 1=LONG → SELL to close; -1=SHORT → BUY to close
        opposite_side = OrderSide.SELL if int(pg_row["pos_dir"]) == 1 else OrderSide.BUY

        # reduce_only is a futures concept (Binance perp). On spot, the venue
        # ignores it and NT's RiskEngine consults cache.side to validate the
        # flag — but for spot DCA strategies cache.side reads SHORT (because
        # entry orders were SELLs) while pg_row["pos_dir"]=1 (LONG). A SELL
        # with reduce_only=True is then DENIED with "Reduce only order would
        # increase position" because NT thinks SHORT + SELL = bigger short.
        # Detect spot by absence of -PERP suffix in the instrument id and
        # downgrade to a plain order. Confirmed Apr 27 2026: AUDIO/API3
        # 75% reduces all denied with that exact RiskEngine reason.
        iid_text = str(instrument_id).upper()
        is_spot = "-PERP" not in iid_text
        if reduce_only and is_spot:
            self.log(
                "DEBUG",
                f"[CLOSE] spot {pg_row['symbol']}: dropping reduce_only=True "
                "(NT cache side mis-modelling would deny the order)",
            )
            reduce_only = False

        order_kwargs: dict[str, Any] = dict(
            instrument_id=instrument_id,
            order_side=opposite_side,
            quantity=qty,
        )
        # Phase 15 M-CL3: tag the close order with cmd:<command_id> so the
        # CommandProjection correlates its order/fill/position events back to the
        # originating force_exit command and drives the lifecycle from REAL events.
        # NT OrderFactory.market/limit both accept `tags`; applied to both branches
        # below via order_kwargs. Absent command_id → no tag (autonomous close).
        # Phase I (I-1, LD-I-4): tag every close with the safety marker so the
        # FUTURE RiskEngine never-drop lane (I-1b) / retry backstop (I-1a) will
        # not let a force_exit / close_all / close_position close be
        # throttle-dropped. Combined with the Phase-15 cmd:<id> correlation tag
        # (order-independent membership; see command_projection.extract_command_id).
        _close_tags = [SAFETY_ORDER_TAG]
        if command_id is not None:
            _close_tags.append(f"cmd:{command_id}")
        order_kwargs["tags"] = _close_tags

        order_type_norm = str(order_type or "market").lower().strip()
        if order_type_norm == "limit":
            if limit_price is None or float(limit_price) <= 0.0:
                raise ValueError("close_position: limit order requires limit_price > 0")
            price = instrument.make_price(float(limit_price))
            order_kwargs["price"] = price
            if reduce_only:
                try:
                    order_kwargs["reduce_only"] = True
                    order = actor.order_factory.limit(**order_kwargs)
                except TypeError:
                    order_kwargs.pop("reduce_only", None)
                    order = actor.order_factory.limit(**order_kwargs)
            else:
                order = actor.order_factory.limit(**order_kwargs)
        else:
            if reduce_only:
                try:
                    order_kwargs["reduce_only"] = True
                    order = actor.order_factory.market(**order_kwargs)
                except TypeError:
                    order_kwargs.pop("reduce_only", None)
                    order = actor.order_factory.market(**order_kwargs)
            else:
                order = actor.order_factory.market(**order_kwargs)

        managed_position_id = str(pg_row.get("nt_position_id") or "").strip()
        if not managed_position_id:
            raise RuntimeError(
                "close_position: PG-routed close requires nt_position_id so NT "
                "does not model the close as a new opposite-side spot position"
            )

        # Universal force_exit fix (2026-06-21): on futures the stored
        # nt_position_id can be a stale OPEN-time strategy-namespace id after a
        # restart re-adopted the position under the venue PositionId. Submit
        # under the LIVE cache id so the RiskEngine's reduce-only check sees the
        # real open position (else "would increase position" → DENIED). Spot
        # keeps the stored id (cache mis-models spot side). Falls back to the
        # stored id when the cache can't resolve a match — no behaviour change
        # on the in-session-open / not-yet-reconciled paths.
        managed_position_id = self._resolve_live_cache_position_id(
            instrument_id, opposite_side, managed_position_id
        )

        actor.submit_order(
            order,
            position_id=PositionId(managed_position_id),
            params={"accounting": {"classification": "EXIT_REDUCE"}},
        )
        self.log(
            "INFO",
            f"[CMD] close: {pg_row['symbol']} {opposite_side} qty={qty} "
            f"type={order_type_norm} frac={fraction:.2%} reduce_only={reduce_only} "
            f"position_id={managed_position_id}",
        )

    def _default_reduce_position(self, payload: dict) -> None:
        """Default ``reduce_position`` callback — translates the dashboard
        payload into a ``reduce_position`` call. Direction routing lives
        in the central helper (PG ``live_trades.pos_dir`` is truth).

        Payload (from manager.py reduce_position route):
          * ``trade_id``    — ``live_trades.id`` (preferred) or ``nt_position_id``
          * ``reduce_pct``  — 1..100 percent (preferred, matches backend)
          * ``pct``         — 0..1 (legacy fraction; accepted)
          * ``reduce_qty``  — absolute base-asset qty (overrides pct)
        """
        actor = self._actor
        if actor is None:
            raise RuntimeError("set_actor_ref() not called — default reduce_position unavailable")

        raw_tid = str(
            payload.get(
                "trade_row_id",
                payload.get("trade_id", payload.get("tradeid", "")),
            )
        ).strip()
        if not raw_tid:
            raise ValueError("reduce_position: missing trade_id")

        pg_row = self._lookup_pg_open_trade(raw_tid)
        if pg_row is not None:
            fraction = self._resolve_reduce_fraction(payload, abs(pg_row["qty"]))
            self.reduce_position(raw_tid, fraction)
            return

        # No PG row → NT cache fallback (futures-only strategies that
        # don't write to live_trades). Direction comes from cache here,
        # so this path can mis-route on spot — only triggers when PG
        # has no record at all.
        try:
            from nautilus_trader.model.enums import OrderSide, PositionSide
        except ImportError as exc:
            raise RuntimeError(f"NT enums not importable: {exc}")

        target = None
        for pos in actor.cache.positions_open(strategy_id=actor.id):
            pos_id = str(pos.id.value if hasattr(pos.id, "value") else pos.id)
            if pos_id == raw_tid:
                target = pos
                break
        if target is None:
            tid_norm = self._normalize_symbol(raw_tid)
            for pos in actor.cache.positions_open(strategy_id=actor.id):
                if self._normalize_symbol(str(pos.instrument_id)) == tid_norm:
                    target = pos
                    break
        if target is None:
            raise RuntimeError(f"reduce_position: no open position matching trade_id={raw_tid}")

        instrument = actor.cache.instrument(target.instrument_id)
        if instrument is None:
            raise RuntimeError(f"reduce_position: instrument {target.instrument_id} not in cache")

        fraction = self._resolve_reduce_fraction(payload, abs(float(target.quantity)))
        reduce_qty_raw = abs(float(target.quantity)) * fraction
        # Floor to size_increment + min_quantity / min_notional gates
        # (same LOT_SIZE-step rationale as _submit_close_via_pg).
        ref_price = 0.0
        try:
            avg_open = getattr(target, "avg_px_open", None)
            if avg_open is not None and hasattr(avg_open, "as_double"):
                ref_price = float(avg_open.as_double())
        except Exception:
            ref_price = 0.0
        qty = quantize_qty_to_step(reduce_qty_raw, instrument, price=ref_price)
        if qty is None or float(qty) <= 0.0:
            raise ValueError(
                f"reduce_position: computed qty<=0 raw={reduce_qty_raw} — "
                f"doesn't satisfy LOT_SIZE/min_quantity/min_notional"
            )

        opposite_side = OrderSide.SELL if target.side == PositionSide.LONG else OrderSide.BUY
        order_kwargs: dict[str, Any] = dict(
            instrument_id=target.instrument_id,
            order_side=opposite_side,
            quantity=qty,
            # Phase I (I-1, LD-I-4 / M3=keep): a reduce is position-reducing
            # (risk-down), so it is in the safety class and must not be
            # throttle-dropped (operator decision 2026-06-24). Same cross-process
            # tag as _submit_close_via_pg.
            tags=[SAFETY_ORDER_TAG],
        )
        # Skip reduce_only on spot — RiskEngine denies with "Reduce only
        # order would increase position" when cache.side disagrees with
        # the actual venue position (see _submit_close_via_pg comment).
        is_spot = "-PERP" not in str(target.instrument_id).upper()
        if not is_spot:
            try:
                order_kwargs["reduce_only"] = True
                order = actor.order_factory.market(**order_kwargs)
            except TypeError:
                order_kwargs.pop("reduce_only", None)
                order = actor.order_factory.market(**order_kwargs)
        else:
            order = actor.order_factory.market(**order_kwargs)
        actor.submit_order(
            order,
            params={"accounting": {"classification": "EXIT_REDUCE"}},
        )
        self.log(
            "INFO",
            f"[CMD] reduce_position trade_id={raw_tid} qty={qty} side={opposite_side} (NT-cache fallback)",
        )

    def _default_resubmit_order(self, payload: dict) -> None:
        """
        Generic resubmit for a previously failed entry.

        Payload (from manager.py resubmit_order route):
          * ``symbol`` (BTCUSDT) + ``side`` (buy|sell) + ``qty``
          * ``order_type`` (market|limit) — defaults to market
          * ``limit_price`` — required when order_type=limit

        ``order_event_id`` is accepted by the backend but reconstructing
        the failed order from PG is not yet implemented in the default —
        strategies that need this should register a custom callback.
        """
        actor = self._actor
        if actor is None:
            raise RuntimeError("set_actor_ref() not called — default resubmit_order unavailable")

        if "order_event_id" in payload and not (
            payload.get("symbol") and payload.get("side") and payload.get("qty") is not None
        ):
            raise NotImplementedError(
                "resubmit_order via order_event_id is not implemented in the default handler. "
                "Register a custom resubmit_order callback or pass explicit symbol+side+qty."
            )

        try:
            from nautilus_trader.model.enums import OrderSide
            from nautilus_trader.model.identifiers import PositionId
        except ImportError as exc:
            raise RuntimeError(f"NT model imports failed: {exc}")

        symbol = self._normalize_symbol(payload.get("symbol", ""))
        side_raw = str(payload.get("side", "")).strip().lower()
        order_type = str(payload.get("order_type", "market")).strip().lower()
        try:
            qty_raw = float(payload.get("qty", 0.0))
        except (TypeError, ValueError):
            qty_raw = 0.0

        if not symbol:
            raise ValueError("resubmit_order: missing symbol")
        if side_raw not in ("buy", "long", "sell", "short"):
            raise ValueError(f"resubmit_order: invalid side={side_raw}")
        if qty_raw <= 0.0:
            raise ValueError(f"resubmit_order: qty must be > 0, got {qty_raw}")

        direction = "long" if side_raw in ("buy", "long") else "short"
        side = OrderSide.BUY if direction == "long" else OrderSide.SELL

        instrument = None
        for inst in actor.cache.instruments():
            if self._normalize_symbol(str(inst.id)) == symbol:
                instrument = inst
                break
        if instrument is None:
            raise RuntimeError(f"resubmit_order: no instrument matching symbol={symbol}")

        account_id = self.runtime_account_id
        declared_position_mode = self.runtime_declared_position_mode
        position_mode_source = self.runtime_position_mode_source
        nt_strategy_id = self.runtime_nt_strategy_id
        if (
            type(account_id) is not str
            or not account_id.strip()
            or type(declared_position_mode) is not str
            or declared_position_mode not in {"HEDGING", "NETTING"}
            or type(position_mode_source) is not str
            or position_mode_source != "runner_config"
            or type(nt_strategy_id) is not str
            or not nt_strategy_id.strip()
            or nt_strategy_id != str(actor.id)
        ):
            raise RuntimeError(
                "resubmit_order: complete runtime identity context is required; "
                "refusing to infer account, position mode, or NT StrategyId"
            )
        instrument_id = str(instrument.id)

        # Floor to size_increment + min_quantity / min_notional gates.
        # Operator retries are entries; same LOT_SIZE-step contract as
        # strategy entry sites (commit 63c2d49 + 748248a).
        try:
            ref_price = float(payload.get("limit_price") or 0.0)
        except (TypeError, ValueError):
            ref_price = 0.0
        qty = quantize_qty_to_step(qty_raw, instrument, price=ref_price)
        if qty is None:
            raise ValueError(
                f"resubmit_order: qty_raw={qty_raw} doesn't satisfy "
                f"LOT_SIZE/min_quantity/min_notional"
            )
        position_suffix = "LONG" if direction == "long" else "SHORT"
        operator_position_id = PositionId(
            f"{instrument.id}-{actor.id}-OPERATOR_RETRY-{uuid.uuid4().hex[:10]}-{position_suffix}"
        )
        entry_price = 0.0

        if order_type == "limit":
            try:
                limit_px_raw = float(payload.get("limit_price", 0.0))
            except (TypeError, ValueError):
                limit_px_raw = 0.0
            if limit_px_raw <= 0.0:
                raise ValueError("resubmit_order: limit order requires limit_price > 0")
            entry_price = limit_px_raw
            price = instrument.make_price(limit_px_raw)
            order = actor.order_factory.limit(
                instrument_id=instrument.id,
                order_side=side,
                quantity=qty,
                price=price,
            )
        else:
            order = actor.order_factory.market(
                instrument_id=instrument.id,
                order_side=side,
                quantity=qty,
            )
            for key in ("entry_price", "price", "last_price"):
                try:
                    candidate = float(payload.get(key, 0.0))
                except (TypeError, ValueError):
                    candidate = 0.0
                if candidate > 0.0:
                    entry_price = candidate
                    break

        managed_trade_id = self.report_open_trade(
            symbol=symbol,
            direction=direction,
            entry_price=entry_price,
            entry_tag="operator_retry",
            amount=float(qty),
            nt_position_id=str(operator_position_id),
            reason="operator_retry",
            opening_order_id=str(order.client_order_id),
            account_id=account_id,
            declared_position_mode=declared_position_mode,
            position_mode_source=position_mode_source,
            instrument_id=instrument_id,
            nt_strategy_id=nt_strategy_id,
        )
        if not managed_trade_id:
            raise RuntimeError(
                "resubmit_order: operator_retry live_trades row was not recorded; "
                "refusing to submit an unmanaged retry order"
            )
        actor.submit_order(order, position_id=operator_position_id)
        self.log(
            "INFO",
            f"[CMD] resubmit_order {symbol} {side_raw} qty={qty} type={order_type} "
            f"position_id={operator_position_id} entry_tag=operator_retry",
        )

    def start_command_poller(self, interval_s: Optional[int] = None) -> None:
        """
        Start a background daemon thread that polls for commands every interval_s seconds.
        Called automatically by register() — usually no need to call directly.

        A3.T5-γ: also starts a sibling LISTEN thread that subscribes to the
        ``nui_cmd_pending`` channel and wakes the poll loop on receipt so
        typical command delivery is <100ms. The interval poll remains as a
        safety backstop.
        """
        if self._cmd_thread is not None:
            return  # already running
        self._cmd_stop = threading.Event()
        self._cmd_wakeup = threading.Event()
        interval = interval_s or self.cmd_poll_interval_s
        self._cmd_thread = threading.Thread(
            target=self._command_poll_loop,
            args=(interval,),
            daemon=True,
            name=f"cmd-poll-{self.strategy_id}",
        )
        self._cmd_thread.start()
        self._start_listen_thread()
        _log.info(f"[SDK] Command poller started ({interval}s interval, LISTEN push enabled)")

    def stop_command_poller(self) -> None:
        """Stop the background command polling thread."""
        if self._cmd_stop:
            self._cmd_stop.set()
        if self._cmd_wakeup:
            self._cmd_wakeup.set()
        if self._cmd_thread is not None:
            self._cmd_thread.join(timeout=5)
        self._cmd_thread = None
        self._stop_listen_thread()

    def _command_poll_loop(self, interval_s: int) -> None:
        """Background thread: poll commands and dispatch.

        On connection-shaped errors, drops the thread-local PG handle so the
        next iteration's `_conn()` opens a fresh one. Without this, a single
        PG idle-timeout or container recreate would wedge the strategy into
        an indefinite warning storm (one error every interval_s seconds).

        A3.T5-γ: the wait now wakes either when the safety interval elapses
        OR when the LISTEN thread sets ``_cmd_wakeup`` in response to a
        ``nui_cmd_pending`` notify whose payload matches our strategy_id.
        """
        try:
            while not self._cmd_stop.is_set():
                try:
                    self._poll_and_dispatch()
                except Exception as exc:  # noqa: BLE001 — poll-loop must not die; log and retry next cycle
                    _log.warning(f"[SDK] Command poll error: {exc}")
                    if self._is_connection_error(exc):
                        self._close_thread_connections()
                        _log.info("[SDK] Dropped stale PG connection — will reopen next cycle")
                # Clear the wakeup BEFORE waiting so a notify that arrives
                # while _poll_and_dispatch is running still wakes the next
                # iteration. (set() while clear() races resolve to set.)
                self._cmd_wakeup.clear()
                # Wait either for the safety interval OR a LISTEN wake-up.
                # The wait returns True if woken via wakeup, False on timeout.
                self._cmd_wakeup.wait(interval_s)
        finally:
            self._close_thread_connections()

    def _start_listen_thread(self) -> None:
        """A3.T5-γ: spawn the LISTEN sibling of the command poller."""
        if self._listen_thread is not None:
            return
        self._listen_thread = threading.Thread(
            target=self._listen_loop,
            daemon=True,
            name=f"cmd-listen-{self.strategy_id}",
        )
        self._listen_thread.start()

    def _stop_listen_thread(self) -> None:
        """Signal the LISTEN thread to exit and close its dedicated connection.

        ``_cmd_stop`` is shared with the poll loop; setting it from
        ``stop_command_poller`` is enough to terminate this thread too.
        """
        if self._listen_conn is not None:
            try:
                self._listen_conn.close()
            except Exception:
                pass
            self._listen_conn = None
        if self._listen_thread is not None:
            self._listen_thread.join(timeout=5)
            self._listen_thread = None

    def _listen_loop(self) -> None:
        """Background thread: hold a LISTEN connection and wake the poll loop.

        Owns a dedicated psycopg2 connection in autocommit mode subscribed to
        ``nui_cmd_pending``. On a notify whose payload matches this client's
        strategy_id, sets ``_cmd_wakeup`` so the poll loop drains within ~ms
        instead of waiting up to ``cmd_poll_interval_s``.

        Reconnects after a 30s cooldown on any connection-shaped error so
        the strategy still gets push delivery after a PG container recreate.
        Polling interval inside the loop is 500ms via ``select.select`` —
        this is purely the LISTEN-socket wait, not a command-table poll.
        """
        import select as _select
        try:
            import psycopg2  # noqa: F401 — checked at import time so we fail fast
        except ImportError:
            _log.warning("[SDK] psycopg2 missing — LISTEN push disabled, polling only")
            return

        reconnect_at = 0.0
        while not self._cmd_stop.is_set():
            if self._listen_conn is None:
                now = time.monotonic()
                if now < reconnect_at:
                    self._cmd_stop.wait(min(reconnect_at - now, 2.0))
                    continue
                try:
                    import psycopg2 as _psycopg2
                    self._listen_conn = _psycopg2.connect(self._get_dsn(), connect_timeout=10)
                    self._listen_conn.autocommit = True
                    with self._listen_conn.cursor() as cur:
                        cur.execute("LISTEN nui_cmd_pending")
                    _log.info("[SDK] LISTEN nui_cmd_pending connected")
                    # On (re)connect drain immediately so a notify that
                    # arrived during the outage isn't lost.
                    self._cmd_wakeup.set()
                except Exception as exc:
                    _log.warning(f"[SDK] LISTEN setup failed: {exc} — retry in 30s")
                    self._listen_conn = None
                    reconnect_at = time.monotonic() + 30.0
                    continue
            try:
                ready, _w, _x = _select.select([self._listen_conn], [], [], 0.5)
                if self._cmd_stop.is_set():
                    break
                if not ready:
                    continue
                self._listen_conn.poll()
                wake = False
                while self._listen_conn.notifies:
                    notify = self._listen_conn.notifies.pop(0)
                    if notify.channel != "nui_cmd_pending":
                        continue
                    if (notify.payload or "") == self.strategy_id:
                        wake = True
                if wake:
                    self._cmd_wakeup.set()
            except Exception as exc:
                _log.warning(f"[SDK] LISTEN poll error: {exc} — reconnect in 30s")
                try:
                    if self._listen_conn is not None:
                        self._listen_conn.close()
                except Exception:
                    pass
                self._listen_conn = None
                reconnect_at = time.monotonic() + 30.0

    @staticmethod
    def _is_connection_error(exc: Exception) -> bool:
        """Heuristic: does `exc` indicate a broken DB connection that warrants
        forcing a reconnect on the next call? Catches the psycopg2 string
        signatures we see in the wild ('connection already closed', 'server
        closed the connection unexpectedly', 'SSL connection has been closed
        unexpectedly', 'OperationalError', etc.) plus the explicit exception
        types where they're imported."""
        msg = str(exc).lower()
        for kw in ("connection already closed",
                   "server closed",
                   "ssl connection",
                   "operationalerror",
                   "interfaceerror",
                   "could not translate host",
                   "could not connect",
                   "terminating connection",
                   "broken pipe"):
            if kw in msg:
                return True
        try:
            import psycopg2
            if isinstance(exc, (psycopg2.OperationalError, psycopg2.InterfaceError)):
                return True
        except Exception:
            pass
        return False

    def _poll_and_dispatch(self) -> None:
        """Check for pending commands, execute, and audit-log each one."""
        commands = self.check_commands()
        for cmd in commands:
            cmd_id = cmd["id"]
            command = cmd["command"]
            payload = cmd.get("payload", {})
            lease_id = cmd.get("lease_id")

            log_event(
                _log,
                "info",
                "command_received",
                strategy_id=self.strategy_id,
                command_id=cmd_id,
                command=command,
                component="CommandProcessor",
                payload=payload,
            )

            # Audit: command received
            self.write_audit(
                source="strategy",
                action=f"cmd_received:{command}",
                payload=payload,
                result="pending",
                command_id=cmd_id,
            )

            try:
                success, detail = self._dispatch_command(command, payload)
                self.complete_command(
                    cmd_id,
                    success=success,
                    error=detail if not success else "",
                    lease_id=lease_id,
                )

                # Audit: command completed
                self.write_audit(
                    source="strategy",
                    action=f"cmd_executed:{command}",
                    payload=payload,
                    result="success" if success else "failed",
                    detail=detail,
                    command_id=cmd_id,
                )
                log_event(
                    _log,
                    "info",
                    "command_completed",
                    strategy_id=self.strategy_id,
                    command_id=cmd_id,
                    command=command,
                    component="CommandProcessor",
                    success=success,
                    detail=detail,
                )

            except Exception as exc:  # noqa: BLE001 — user command execution; surface error via audit + complete_command
                log_event(
                    _log,
                    "error",
                    "command_exception",
                    strategy_id=self.strategy_id,
                    command_id=cmd_id,
                    command=command,
                    component="CommandProcessor",
                    error_code="CMD_EXCEPTION",
                    error_description=str(exc),
                    severity="ERROR",
                )
                try:
                    self.complete_command(
                        cmd_id, success=False, error=str(exc), lease_id=lease_id,
                    )
                except Exception:  # noqa: BLE001 — non-fatal: reaper handles missed completions if this write fails
                    pass
                self.write_audit(
                    source="strategy",
                    action=f"cmd_failed:{command}",
                    payload=payload,
                    result="failed",
                    detail=str(exc),
                    command_id=cmd_id,
                )

    def _execute_standard_command(
        self,
        command: str,
        payload: Optional[dict] = None,
        *,
        transaction_conn=None,
        deferred_notifications: Optional[list[tuple[str, dict]]] = None,
    ) -> Optional[str]:
        if command == "pause":
            self._paused = True
            # Phase E.2: persist BEFORE heartbeat so a crash between
            # in-memory flip and heartbeat-status write still survives
            # restart in the paused state (default-deny).
            persisted = self._persist_paused_state(True)
            self.heartbeat(status="paused")
            if persisted:
                self.log(
                    "INFO",
                    "[CMD] Paused — entry signals suppressed, managing open exits",
                )
                ack_detail = "paused"
            else:
                # R2-H1 (2026-06-07): persist failed after all retries.
                # Operator must know the pause is in-memory only; without
                # this distinction the contradicting INFO ack would
                # mislead them into thinking durability is intact.
                self.log(
                    "WARN",
                    "Paused in memory only — durable persistence to PG "
                    "failed. Entry signals are suppressed for this "
                    "session, but the next container restart will start "
                    "in the unpaused state until PG is reachable. "
                    "Investigate now before restarting.",
                )
                ack_detail = "paused (in-memory only; persistence failed)"
            self._queue_notification("command_ack", {
                "command": "pause",
                "strategy": self.display_name,
                "persisted": persisted,
            })
            return ack_detail

        if command == "resume":
            self._paused = False
            if transaction_conn is None:
                # Preserve the non-guarded command path's retry/commit
                # semantics exactly; only latch-guarded resume opts into the
                # supplied transaction.
                persisted = self._persist_paused_state(False)
                self.heartbeat(status="online")
            else:
                persisted = self._persist_paused_state(False, conn=transaction_conn)
                self.heartbeat(status="online", conn=transaction_conn)
            if persisted:
                self.log("INFO", "[CMD] Resumed — entry signals active")
                ack_detail = "resumed"
            else:
                # R2-H1: persist of resume=False failed. The risk here is
                # the inverse of the pause path — next restart restores
                # the stale paused=True and the strategy comes up paused
                # even though the operator explicitly resumed. Loud about
                # it.
                self.log(
                    "WARN",
                    "Resumed in memory only — durable persistence to PG "
                    "failed. Entry signals are active for this session, "
                    "but the next container restart will come up paused "
                    "until PG persistence catches up. Investigate now.",
                )
                ack_detail = "resumed (in-memory only; persistence failed)"
            notification = {
                "command": "resume",
                "strategy": self.display_name,
                "persisted": persisted,
            }
            if deferred_notifications is None:
                self._queue_notification("command_ack", notification)
            else:
                deferred_notifications.append(("command_ack", notification))
            return ack_detail

        if command == "stop":
            self.log("WARN", "[CMD] Stop/restart received — requesting cooperative shutdown")
            self._queue_notification("command_ack", {
                "command": "stop",
                "strategy": self.display_name,
            })
            self._request_shutdown()
            return "shutdown requested"

        if command == "reset_halt":
            self.log("INFO", "[CMD] reset_halt received — target ACTIVE")
            ok, detail = self._set_risk_state("ACTIVE", reason="reset_halt command")
            return detail if ok else f"reset_halt failed: {detail}"

        if command == "set_risk_state":
            target_state = str((payload or {}).get("state", "")).upper()
            ok, detail = self._set_risk_state(
                target_state,
                reason=f"set_risk_state command: {target_state}",
            )
            return detail if ok else f"set_risk_state failed: {detail}"

        return None

    def _dispatch_command(self, command: str, payload: dict) -> tuple:
        """
        Execute a command. Returns (success: bool, detail: str).
        Standard commands handled here; strategy-specific via callbacks.
        """
        # Normalize legacy/upper-case command spellings from older relay writers.
        # Canonical command vocabulary is lowercase (pause/resume/stop/reset_halt/...).
        norm = str(command or "")
        aliases = {
            "PAUSE_ENTRIES": "pause",
            "RESUME_ENTRIES": "resume",
            "STOP_ENTRIES": "pause",
            "RESET_CIRCUIT_BREAKER": "reset_halt",
            "SET_RISK_STATE": "set_risk_state",
            "FORCE_EXIT": "force_exit",
            "CLOSE_ALL": "force_exit",
            "RELOAD_CONFIG": "reload_config",
            "SET_PARAM": "set_param",
            "BLACKLIST": "blacklist",
            "BLACKLIST_DELETE": "blacklist_delete",
        }
        command = aliases.get(norm, norm.lower())

        if self._command_reactivates_entries(command, payload):
            return self._dispatch_reactivation_command(command, payload)
        return self._dispatch_normalized_command(command, payload)

    @staticmethod
    def _command_reactivates_entries(command: str, payload: Optional[dict]) -> bool:
        """Whether a command can reopen entries or clear the circuit breaker."""
        if command in {"resume", "start", "reset_halt"}:
            return True
        return command == "set_risk_state" and str((payload or {}).get("state", "")).upper() == "ACTIVE"

    def _dispatch_reactivation_command(self, command: str, payload: dict) -> tuple:
        """Run a reactivation command while serialized with terminal kill writes."""
        conn = None
        deferred_notifications: list[tuple[str, dict]] = []
        try:
            with self._lock:
                conn = self._conn()
                denial = self._terminal_latch_reactivation_denial(conn, command)
        except Exception as exc:  # noqa: BLE001 - terminal state unknown is a hard deny
            if conn is not None:
                self._rollback_terminal_latch_guard(conn)
            return self._fail_closed_terminal_latch_command(
                f"terminal latch lookup failed; {command} blocked and strategy remains paused: {exc}",
            )

        if denial is not None:
            self._rollback_terminal_latch_guard(conn)
            return self._fail_closed_terminal_latch_command(denial)

        try:
            result = self._dispatch_normalized_command(
                command,
                payload,
                transaction_conn=conn,
                deferred_notifications=deferred_notifications,
            )
        except Exception:
            self._rollback_terminal_latch_guard(conn)
            raise

        # The definer reader acquired the strategy/latch locks in this
        # transaction. Resume's metadata and online-state writes receive this
        # connection explicitly, so they cannot release the locks through
        # _exec(). Re-read immediately before commit as defense-in-depth for
        # future callbacks that may perform their own transaction boundary.
        try:
            final_denial = self._terminal_latch_reactivation_denial(conn, command)
            if final_denial is not None:
                self._rollback_terminal_latch_guard(conn)
                return self._fail_closed_terminal_latch_command(final_denial)
            conn.commit()
        except Exception as exc:  # noqa: BLE001 - the guard transaction is unknown
            self._rollback_terminal_latch_guard(conn)
            return self._fail_closed_terminal_latch_command(
                f"terminal latch guard commit failed; {command} blocked and strategy remains paused: {exc}",
            )
        for event_type, notification in deferred_notifications:
            self._queue_notification(event_type, notification)
        return result

    def _dispatch_normalized_command(
        self,
        command: str,
        payload: dict,
        *,
        transaction_conn=None,
        deferred_notifications: Optional[list[tuple[str, dict]]] = None,
    ) -> tuple:
        """Dispatch a normalized command after any required terminal-latch guard."""

        standard_detail = self._execute_standard_command(
            command,
            payload,
            transaction_conn=transaction_conn,
            deferred_notifications=deferred_notifications,
        )
        if standard_detail is not None:
            return True, standard_detail

        if command == "start":
            self.log("INFO", "[CMD] start received — strategy already running, ack only")
            return True, "start acknowledged; strategy already running"

        # Pair locks are DB-resident; commands are treated as a wake-up/audit signal.
        if command in ("add_lock", "delete_lock"):
            return True, "pair lock update acknowledged"

        # ── Strategy-specific via callbacks ────────────────────────────
        if command in self._cmd_callbacks:
            cb = self._cmd_callbacks[command]
            cb(payload)
            # Differentiate default-handler dispatch (bound method on SDK) from
            # strategy-supplied callback so the audit log makes the source clear.
            is_default = getattr(cb, "__self__", None) is self
            origin = "SDK default" if is_default else "strategy callback"
            return True, f"{command} handled by {origin}"

        # ── V3 extended commands — must FAIL when no callback registered ──
        # Prior behaviour returned (True, "<cmd> acknowledged (no handler)")
        # which wrote a SUCCESS row to the audit log even though the command
        # did nothing. In live trading that's a silent execution failure
        # masquerading as success — operator clicks Force-exit, sees ✅,
        # but the position stays open and capital keeps burning. Always
        # return failure now so the audit log + UI show real status.
        # Strategies that wish to handle these commands must register via
        # set_command_callback(command, handler).
        _V3_COMMANDS = {
            "force_exit":       "force_exit",
            "modify_stop":      "modify_stop",
            "reduce_position":  "reduce_position",
            "resubmit_order":   "resubmit_order",
            "reload_config":    "reload_config",
            "cancel_order":     "cancel_order",
            "reload_trade":     "reload_trade",
        }
        if command in _V3_COMMANDS:
            msg = (
                f"{command} rejected — no handler registered on this strategy. "
                f"Register via set_command_callback('{command}', fn)."
            )
            self.log("ERROR", f"[CMD] {msg}")
            return False, msg

        # recon_adopt is bridge-actor handled — see NUIBridgeActor poll loop.
        # SDK returning False would cause a duplicate failure log; ack as
        # success at SDK level since the bridge owns execution.
        if command == "recon_adopt":
            return True, "recon_adopt deferred to NUIBridgeActor"

        # reconcile_now: SDK-level ack + notification; strategy/actor performs actual recon.
        if command == "reconcile_now":
            self.log("INFO", "[CMD] reconcile_now — acknowledged; strategy recon cycle will pick this up")
            self._queue_notification("command_ack", {
                "command": "reconcile_now",
                "strategy": self.display_name,
            })
            return True, "reconcile_now acknowledged"

        # recon_accept: ack-only — operator confirmed drift as correct state.
        if command == "recon_accept":
            symbol = (payload or {}).get("symbol") or (payload or {}).get("instrument_id", "")
            self.log("INFO", f"[CMD] recon_accept symbol={symbol} — accepted drift as correct state")
            self._queue_notification("command_ack", {
                "command": "recon_accept",
                "strategy": self.display_name,
                "symbol": symbol,
            })
            return True, "recon_accept acknowledged"

        # ── handle_command fallback (legacy compat) ────────────────────
        handled = self.handle_command({"id": 0, "command": command, "payload": payload})
        if handled:
            return True, f"{command} handled by legacy handle_command"
        self.log("WARN", f"[CMD] Unknown/unhandled command: {command}")
        return False, f"unknown command: {command}"

    @staticmethod
    def _import_circuit_breaker():
        """Import circuit-breaker helpers across package layouts."""
        try:
            from strategies.shared.circuit_breaker import (
                get_trading_state_str,
                halt_trading,
                reduce_trading,
                resume_trading,
            )
            return get_trading_state_str, halt_trading, reduce_trading, resume_trading
        except ImportError:
            pass
        try:
            from shared.circuit_breaker import (
                get_trading_state_str,
                halt_trading,
                reduce_trading,
                resume_trading,
            )
            return get_trading_state_str, halt_trading, reduce_trading, resume_trading
        except ImportError:
            pass
        return None

    def _set_risk_state(self, state: str, reason: str) -> tuple[bool, str]:
        imported = self._import_circuit_breaker()
        if imported is None:
            self.log("WARN", "[CMD] circuit_breaker helper not importable — cannot set risk state")
            return False, "circuit_breaker helper not importable"

        get_trading_state_str, halt_trading, reduce_trading, resume_trading = imported
        target = str(state or "").upper()
        current = str(get_trading_state_str() or "UNKNOWN").upper()

        if target == "HALTED":
            changed = halt_trading(reason=reason)
        elif target == "REDUCING":
            changed = reduce_trading(reason=reason)
        elif target == "ACTIVE":
            changed = resume_trading(reason=reason)
        else:
            return False, f"invalid target state: {target}"

        new_state = str(get_trading_state_str() or current).upper()
        if changed:
            self._queue_notification("command_ack", {
                "command": "set_risk_state",
                "strategy": self.display_name,
                "state": new_state,
            })
            self._queue_notification("risk_state_change", {
                "strategy": self.display_name,
                "strategy_id": self.strategy_id,
                "from_state": current,
                "state": new_state,
                "reason": reason,
            })
            return True, f"risk state set to {new_state}"
        if new_state == target:
            return True, f"risk state already {new_state}"
        return False, f"failed to set risk state to {target} (current={new_state})"

    def ensure_reducible_for_force_exit(self) -> None:
        """Make sure the RiskEngine will not DENY a force_exit close.

        A HALTED RiskEngine denies EVERY order submission — including the reduce-only
        force_exit close (``nautilus_trader/risk/engine.pyx`` ``_execution_gateway``).
        Before a force_exit submits its tagged close, move a HALTED strategy to
        REDUCING (blocks new entries but allows reduce-only closes). This runs on the
        SAME consumer thread that submits the close (``command_lifecycle``'s
        ``_execute_force_exit`` dispatch), so the state change is ordered *before* the
        submit — which:

          * eliminates the kill-switch ``halt_flat`` cross-consumer race (the manager
            enqueues ``set_risk_state REDUCING`` and ``CLOSE_ALL`` to two different
            consumers — the SDK daemon and the lifecycle bridge — with no ordering, so
            an already-HALTED strategy could otherwise submit the close before REDUCING
            lands and have it denied), and
          * lets an operator force_exit flatten an already-halted strategy at all
            (previously the close was silently denied under HALTED).

        The strategy is left in REDUCING (entries still blocked); the operator issues a
        plain Halt to return it to HALTED if desired. Best-effort: never raises.
        """
        try:
            imported = self._import_circuit_breaker()
            if imported is None:
                self.log("WARN", "[force_exit] cannot ensure reducible state — circuit_breaker not importable")
                return
            get_trading_state_str, _halt, reduce_trading, _resume = imported
            current = str(get_trading_state_str() or "").upper()
            if current == "HALTED":
                reduce_trading(reason="force_exit close requires a reducible (non-HALTED) state")
                self.log(
                    "INFO",
                    "[force_exit] strategy was HALTED — moved to REDUCING so the reduce-only close is not denied",
                )
        except Exception as exc:  # noqa: BLE001 — never break the close path
            self.log("WARN", f"[force_exit] ensure-reducible-state failed: {exc}")

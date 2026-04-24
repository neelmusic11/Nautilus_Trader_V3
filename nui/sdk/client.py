"""
NautilusUIClient — integrate any Nautilus Trader strategy with the dashboard.

System-level command handling: register() auto-starts a 5s background poller
that picks up commands from the NUI DB (written by telegram-relay / web manager),
executes standard commands (pause/resume/stop), and delegates strategy-specific
commands (force_exit, reload_config) to registered callbacks.

All commands + actions are logged to the ``audit_log`` table in both the NUI DB
and the strategy trades DB for full traceability.

Minimal usage:
    client = NautilusUIClient("v11", "V11 RegimeGuard", db_path="/data/nautilus_ui.sqlite")
    client.register()                  # auto-starts command poller
    client.heartbeat()                 # call periodically from strategy

    # Optional: register strategy-specific command handlers
    client.set_command_callback("force_exit", my_force_exit_handler)
"""
import sqlite3
import time
import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from dataclasses import dataclass, field
from functools import wraps
from typing import Optional, Any, Callable

_log = logging.getLogger("nautilus_ui.sdk")

# ── RR-W2-006: SQLite BUSY retry wrapper ────────────────────────────────────
_BUSY_MAX_RETRIES = 3
_BUSY_INITIAL_DELAY_S = 0.1  # 100ms, doubles each retry


def _retry_on_busy(fn):
    """Retry a method up to 3 times on sqlite3.OperationalError (BUSY/LOCKED).

    Exponential backoff: 100ms → 200ms → 400ms.
    After final retry, raises the original exception.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        delay = _BUSY_INITIAL_DELAY_S
        for attempt in range(_BUSY_MAX_RETRIES + 1):
            try:
                return fn(*args, **kwargs)
            except sqlite3.OperationalError as exc:
                if attempt == _BUSY_MAX_RETRIES or "locked" not in str(exc).lower():
                    raise
                _log.warning(
                    "[SDK] SQLite BUSY on %s (attempt %d/%d) — retrying in %.0fms"
                    " | strategy_id=%s error_code=SQLITE_BUSY component=NautilusUIClient severity=WARNING",
                    fn.__name__, attempt + 1, _BUSY_MAX_RETRIES, delay * 1000, fn.__name__,
                )
                time.sleep(delay)
                delay *= 2
    return wrapper


@dataclass
class NautilusUIClient:
    strategy_id:     str
    display_name:    str
    version:         str  = "unknown"
    mode:            str  = "dry"                      # dry | live
    venue:           str  = ""                         # exchange: BINANCE | BYBIT | OKX | …
    db_path:         str  = "/data/nautilus_ui.sqlite"
    trades_db_path:  str  = ""                         # strategy trades DB — audit_log written here too
    log_buffer_size: int  = 1000
    poll_interval_s: int  = 1800                       # expected heartbeat interval (staleness detection)
    data_interval_s: Optional[int] = None              # expected market-data cadence in seconds
    cmd_poll_interval_s: int = 5                       # command poll interval (seconds)
    account_type:    str  = ""                         # spot | futures (for live account-state telemetry)
    account_summary_interval_s: int = 60               # Binance account-summary refresh cadence
    # Config-declared starting capital — the truth source for the drawdown
    # baseline. When set, register() reconciles this value against the
    # persisted ``strategies.initial_equity`` column; a change resets
    # ``equity_peak`` to NULL so the next report_equity() re-seeds the
    # high-water mark from the new baseline. Strategies that do NOT pass
    # this field retain legacy behaviour (peak preserved via COALESCE).
    initial_equity:  Optional[float] = None

    _lock:            threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _paused:          bool           = field(default=False,                  init=False, repr=False)
    _log_write_count: int            = field(default=0,                      init=False, repr=False)
    _pre_exit_hook:   "Any"          = field(default=None,                   init=False, repr=False)
    _schema_checked:  bool           = field(default=False,                  init=False, repr=False)
    _cmd_thread:      "Any"          = field(default=None,                   init=False, repr=False)
    _cmd_stop:        "Any"          = field(default=None,                   init=False, repr=False)
    _cmd_callbacks:   dict           = field(default_factory=dict,           init=False, repr=False)
    _audit_schema_checked: bool      = field(default=False,                  init=False, repr=False)
    _shutdown_requested: threading.Event = field(default_factory=threading.Event, init=False, repr=False)
    _thread_local:    threading.local = field(default_factory=threading.local, init=False, repr=False)
    _schema_lock:     threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _audit_schema_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _last_account_summary_ts: float = field(default=0.0, init=False, repr=False)
    # W2-004: Internal PgTradeWriter for trade writes (initialized in register())
    _pg_writer:       "Any"          = field(default=None,                   init=False, repr=False)

    # ── Internal DB helpers ──────────────────────────────────────────────────

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._thread_local, "nui_conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self._thread_local.nui_conn = conn
        self._ensure_strategy_schema(conn)
        return conn

    def _trades_conn(self) -> sqlite3.Connection:
        if not self.trades_db_path:
            raise RuntimeError("trades_db_path is not configured")
        conn = getattr(self._thread_local, "trades_conn", None)
        if conn is None:
            conn = sqlite3.connect(self.trades_db_path, timeout=10, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            self._thread_local.trades_conn = conn
        self._ensure_trades_db_audit(conn)
        return conn

    def _close_thread_connections(self) -> None:
        for attr_name in ("nui_conn", "trades_conn"):
            conn = getattr(self._thread_local, attr_name, None)
            if conn is None:
                continue
            try:
                conn.close()
            except Exception:  # noqa: BLE001 — best-effort cleanup of thread-local DB connection on shutdown
                pass
            try:
                delattr(self._thread_local, attr_name)
            except AttributeError:
                pass

    def _ensure_strategy_schema(self, conn: sqlite3.Connection) -> None:
        if self._schema_checked:
            return
        with self._schema_lock:
            if self._schema_checked:
                return
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(strategies)").fetchall()}
            if "last_data_ts" not in cols:
                conn.execute("ALTER TABLE strategies ADD COLUMN last_data_ts REAL")
            if "data_interval_s" not in cols:
                conn.execute("ALTER TABLE strategies ADD COLUMN data_interval_s INTEGER DEFAULT 1800")
            if "venue" not in cols:
                conn.execute("ALTER TABLE strategies ADD COLUMN venue TEXT")
            if "equity_peak" not in cols:
                conn.execute("ALTER TABLE strategies ADD COLUMN equity_peak REAL")
            if "initial_equity" not in cols:
                # Truth-source column for config-declared starting capital.
                # Populated by register() when the strategy passes initial_equity.
                # Used by kill_switch_daemon + queries to detect config drift.
                conn.execute("ALTER TABLE strategies ADD COLUMN initial_equity REAL")
            if "peak_seeded_at" not in cols:
                # Unix timestamp of the report_equity() call that seeded the
                # current equity_peak after a reset. Kill switch uses this to
                # grant a grace window before the first post-reset drawdown check.
                conn.execute("ALTER TABLE strategies ADD COLUMN peak_seeded_at REAL")
            # RR-W2-001: NT PositionId column + RR-W2-005: BIGINT nanosecond columns
            trades_cols = {row["name"] for row in conn.execute("PRAGMA table_info(trades)").fetchall()}
            if "nt_position_id" not in trades_cols:
                conn.execute("ALTER TABLE trades ADD COLUMN nt_position_id TEXT")
            if "entry_time_ns" not in trades_cols:
                conn.execute("ALTER TABLE trades ADD COLUMN entry_time_ns INTEGER")
            if "exit_time_ns" not in trades_cols:
                conn.execute("ALTER TABLE trades ADD COLUMN exit_time_ns INTEGER")
            eq_cols = {row["name"] for row in conn.execute("PRAGMA table_info(equity_snapshots)").fetchall()}
            if "ts_ns" not in eq_cols:
                conn.execute("ALTER TABLE equity_snapshots ADD COLUMN ts_ns INTEGER")
            # Ensure audit_log table exists in NUI DB
            self._ensure_audit_table(conn)
            conn.commit()
            self._schema_checked = True

    def _ensure_audit_table(self, conn: sqlite3.Connection) -> None:
        """Create audit_log table if it doesn't exist (idempotent)."""
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                ts          REAL NOT NULL DEFAULT (unixepoch()),
                source      TEXT NOT NULL,
                actor       TEXT,
                strategy_id TEXT,
                action      TEXT NOT NULL,
                payload     TEXT,
                result      TEXT DEFAULT 'pending',
                detail      TEXT,
                command_id  INTEGER
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_strategy ON audit_log(strategy_id, ts DESC)")

    def _ensure_trades_db_audit(self, conn: Optional[sqlite3.Connection] = None) -> None:
        """Create audit_log table in strategy trades DB if configured."""
        if not self.trades_db_path or self._audit_schema_checked:
            return
        owns_conn = False
        target_conn: Optional[sqlite3.Connection] = conn
        try:
            with self._audit_schema_lock:
                if not self.trades_db_path or self._audit_schema_checked:
                    return
                if target_conn is None:
                    target_conn = sqlite3.connect(self.trades_db_path, timeout=10, check_same_thread=False)
                    target_conn.execute("PRAGMA journal_mode=WAL")
                    owns_conn = True
                self._ensure_audit_table(target_conn)
                target_conn.commit()
                self._audit_schema_checked = True
        except Exception as exc:  # noqa: BLE001 — defensive: audit DDL failures must not prevent strategy startup
            _log.warning(f"[SDK] Failed to create audit_log in trades DB: {exc}")
        finally:
            if owns_conn and target_conn is not None:
                try:
                    target_conn.close()
                except Exception:  # noqa: BLE001 — best-effort close of audit DB connection
                    pass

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

    def _reconcile_equity_peak(
        self, conn: sqlite3.Connection, cfg_initial: Optional[float]
    ) -> bool:
        """Return True if config-declared ``initial_equity`` differs from stored.

        When True, the caller must clear ``equity_peak`` and ``peak_seeded_at``
        so ``report_equity()`` re-seeds the high-water mark from the new
        baseline (kill-switch grants a grace window while seeded_at is NULL).
        Returns False when the caller did not supply a truth source or the
        stored value already matches.
        """
        if cfg_initial is None:
            return False
        row = conn.execute(
            "SELECT initial_equity FROM strategies WHERE id = ?",
            (self.strategy_id,),
        ).fetchone()
        if row is None:
            return True
        stored = row["initial_equity"]
        if stored is None:
            return True
        return abs(float(stored) - cfg_initial) > 1e-9

    @_retry_on_busy
    def register(self):
        """
        Call once at strategy startup. Upserts registration row.

        Capital truth-source reconciliation (see ``_reconcile_equity_peak``):
          * If the caller passes ``initial_equity`` (truth source from the
            strategy config) and it differs from the persisted value,
            clear ``equity_peak`` / ``peak_seeded_at`` so the next
            ``report_equity`` re-seeds the high-water mark from the new
            baseline.
          * If no ``initial_equity`` is provided, preserve legacy behaviour
            (existing peak untouched).
        """
        cfg_initial = float(self.initial_equity) if self.initial_equity is not None else None
        now = time.time()
        with self._lock:
            conn = self._conn()
            config_changed = self._reconcile_equity_peak(conn, cfg_initial)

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

            if config_changed:
                conn.execute(
                    "UPDATE strategies SET equity_peak = NULL, peak_seeded_at = NULL "
                    "WHERE id = ?",
                    (self.strategy_id,),
                )
                _log.warning(
                    f"[SDK] Capital reconciliation for {self.strategy_id}: "
                    f"config initial_equity={cfg_initial:.2f} — equity_peak reset to NULL. "
                    f"Next report_equity() will seed the high-water mark. | strategy_id={self.strategy_id} error_code=EQUITY_PEAK_RESET component=NautilusUIClient severity=WARNING"
                )
            conn.execute("""
                INSERT INTO strategy_events (strategy_id, event, detail)
                VALUES (?, 'started', ?)
            """, (self.strategy_id, json.dumps({"version": self.version, "mode": self.mode})))
            conn.commit()

        self.log("INFO", f"[STARTUP] {self.display_name} v{self.version} registered ({self.mode.upper()} mode)")
        self._queue_notification("strategy_up", {
            "strategy": self.display_name,
            "mode":     self.mode,
            "version":  self.version,
        })

        # Ensure audit_log table in trades DB
        if self.trades_db_path:
            self._ensure_trades_db_audit(self._trades_conn())

        # W2-004: Initialize internal PgTradeWriter for trade writes
        self._init_pg_writer()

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
            conn.execute("""
                INSERT INTO strategy_events (strategy_id, event, detail)
                VALUES (?, 'stopped', NULL)
            """, (self.strategy_id,))
            conn.commit()
        self.write_audit(source="strategy", action="unregister", result="success")
        self.log("INFO", f"[SHUTDOWN] {self.display_name} going offline")
        self._close_thread_connections()

    def heartbeat(self, status: str = "online"):
        """
        Call every poll cycle to confirm the strategy is alive.
        Manager marks strategy offline after 2.5 × poll_interval_s of silence.
        """
        self._exec(
            "UPDATE strategies SET status=?, last_heartbeat=? WHERE id=?",
            (status, time.time(), self.strategy_id)
        )
        self._maybe_report_account_state()

    def report_data_seen(self, ts: Optional[Any] = None):
        """
        Record the most recent market-data timestamp seen by the strategy.
        This lets the UI distinguish "runtime alive" from "runtime alive but data stale".
        """
        self._exec(
            "UPDATE strategies SET last_data_ts=? WHERE id=?",
            (self._coerce_unix_ts(ts), self.strategy_id)
        )

    def poll(
        self,
        equity: float = 0.0,
        open_pnl: float = 0.0,
        open_positions: int = 0,
        drawdown_pct: float = 0.0,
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
            drawdown_pct:    Current drawdown fraction (e.g. -0.05)
            extra:           Optional info appended to log (e.g. "regime=C")
        """
        now = time.time()
        now_str = datetime.utcfromtimestamp(now).strftime("%Y-%m-%d %H:%M")

        try:
            self.heartbeat(status="online")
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
        except sqlite3.OperationalError:
            return False  # table missing on older DBs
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
                "INSERT INTO logs (strategy_id, ts, level, message) VALUES (?,?,?,?)",
                (self.strategy_id, time.time(), level.upper(), message)
            )
            # DB-04: prune old entries every 100 writes (not on every write)
            self._log_write_count += 1
            if self._log_write_count % 100 == 0:
                conn.execute("""
                    DELETE FROM logs
                    WHERE strategy_id = ?
                      AND id NOT IN (
                          SELECT id FROM logs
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
                )
                if pg_id is not None:
                    trade_id = pg_id
            except Exception as exc:
                _log.warning(f"[SDK] PG report_open_trade({symbol}): {exc}")
        else:
            # Fallback: SQLite (legacy path for environments without PG)
            try:
                with self._lock:
                    conn = self._conn()
                    existing = conn.execute(
                        "SELECT id FROM trades WHERE strategy_id=? AND symbol=? AND entry_time=?",
                        (self.strategy_id, symbol, resolved_entry_time)
                    ).fetchone()
                    if existing:
                        trade_id = int(existing["id"])
                    else:
                        cur = conn.execute("""
                            INSERT INTO trades
                                (strategy_id, symbol, direction, entry_price, entry_time,
                                 entry_time_ns, entry_tag, stake_amount, amount,
                                 nt_position_id, status)
                            VALUES (?,?,?,?,?,?,?,?,?,?,'open')
                        """, (
                            self.strategy_id, symbol, direction, entry_price,
                            resolved_entry_time, entry_time_ns,
                            entry_tag, stake_amount, amount, nt_position_id
                        ))
                        conn.commit()
                        trade_id = cur.lastrowid or 0
            except Exception as exc:
                _log.warning(f"[SDK] SQLite report_open_trade({symbol}): {exc}")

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
                )
            except Exception as exc:
                _log.warning(f"[SDK] PG report_closed_trade({symbol}): {exc}")
        else:
            # Fallback: SQLite (legacy path for environments without PG)
            try:
                with self._lock:
                    conn = self._conn()
                    updated = conn.execute("""
                        UPDATE trades
                        SET exit_price = ?, exit_time = ?, exit_time_ns = ?,
                            pnl_pct = ?, pnl_abs = ?,
                            hold_bars  = ?, hold_hours = ?, reason  = ?, status  = 'closed'
                        WHERE strategy_id = ? AND symbol = ? AND direction = ? AND entry_time = ? AND status = 'open'
                    """, (
                        exit_price, exit_time, exit_time_ns, pnl_pct, pnl_abs,
                        hold_bars, hold_hours, reason,
                        self.strategy_id, symbol, direction, entry_time
                    )).rowcount

                    if updated == 0:
                        conn.execute("""
                            INSERT INTO trades
                                (strategy_id, symbol, direction, entry_price, exit_price,
                                 entry_time, exit_time, entry_time_ns, exit_time_ns,
                                 pnl_pct, pnl_abs, hold_bars,
                                 hold_hours, reason, entry_tag, status)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'closed')
                        """, (
                            self.strategy_id, symbol, direction, entry_price, exit_price,
                            entry_time, exit_time, entry_time_ns, exit_time_ns,
                            pnl_pct, pnl_abs, hold_bars,
                            hold_hours, reason, entry_tag
                        ))
                    conn.commit()
            except Exception as exc:
                _log.warning(f"[SDK] SQLite report_closed_trade({symbol}): {exc}")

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
        """Call each poll cycle to build the equity curve and update peak."""
        now = time.time()
        now_ns = int(now * 1_000_000_000)
        with self._lock:
            conn = self._conn()
            conn.execute("""
                INSERT INTO equity_snapshots
                    (strategy_id, ts, ts_ns, equity, open_pnl, drawdown_pct, open_positions)
                VALUES (?,?,?,?,?,?,?)
            """, (self.strategy_id, now, now_ns, equity, open_pnl, drawdown_pct, open_positions))
            # Atomically update high-water mark on strategies row.
            # If equity_peak is NULL (first boot or post-reconcile reset), this
            # call seeds the peak and stamps peak_seeded_at so the kill switch
            # daemon knows the baseline was just re-established.
            conn.execute("""
                UPDATE strategies
                   SET equity_peak    = MAX(COALESCE(equity_peak, ?), ?),
                       peak_seeded_at = COALESCE(peak_seeded_at, ?)
                 WHERE id = ?
            """, (equity, equity, now, self.strategy_id))
            conn.commit()

    # ── Metadata ─────────────────────────────────────────────────────────────

    def set_metadata(self, key: str, value: Any):
        """Store arbitrary key-value for this strategy (e.g. regime_state, atr_rank)."""
        self._exec("""
            INSERT INTO metadata (strategy_id, key, value, updated_at)
            VALUES (?,?,?,?)
            ON CONFLICT(strategy_id, key) DO UPDATE SET
                value      = excluded.value,
                updated_at = excluded.updated_at
        """, (self.strategy_id, key, str(value), time.time()))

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
        now = time.time()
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
            (self.strategy_id, "_schema", __import__("json").dumps(schema), time.time()),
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
        leases: dict[int, str] = {}
        with self._lock:
            conn = self._conn()
            try:
                # THREAD-01: BEGIN IMMEDIATE so SELECT + UPDATE are one atomic step,
                # preventing two processes from claiming the same pending command.
                conn.execute("BEGIN IMMEDIATE")
                rows = conn.execute("""
                    SELECT id, command, payload FROM commands
                    WHERE strategy_id = ? AND status = 'pending'
                    ORDER BY issued_at
                """, (self.strategy_id,)).fetchall()

                if rows:
                    now = time.time()
                    lease_expires = now + 120
                    # Transition PENDING → PROCESSING with a 120s lease and a
                    # per-row monotonic lease_id. Per-row UPDATE keeps the lease_id
                    # column 1:1 with the row (a single batched UPDATE would have
                    # to share one id across the batch, defeating the guard).
                    for r in rows:
                        lease_id = uuid.uuid4().hex[:16]
                        leases[r["id"]] = lease_id
                        conn.execute(
                            "UPDATE commands "
                            "SET status='processing', acked_at=?, "
                            "    lease_expires_ts=?, lease_id=? "
                            "WHERE id=?",
                            (now, lease_expires, lease_id, r["id"]),
                        )
                conn.commit()
            except Exception:  # noqa: BLE001 — rollback-then-re-raise: surface root cause to caller
                try:
                    conn.rollback()
                except Exception:  # noqa: BLE001 — best-effort rollback before re-raising the original error
                    pass
                raise

        return [
            {
                "id":       r["id"],
                "command":  r["command"],
                "payload":  json.loads(r["payload"]) if r["payload"] else {},
                "lease_id": leases.get(r["id"]),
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
        conn: Optional[sqlite3.Connection] = None
        try:
            with self._lock:
                conn = self._conn()
                if lease_id is not None:
                    cur = conn.execute(
                        "UPDATE commands SET status=?, completed_at=?, error_detail=? "
                        "WHERE id=? AND lease_id=?",
                        (status, time.time(), error or None, command_id, lease_id),
                    )
                    if cur.rowcount == 0:
                        _log.warning(
                            "[CMD] lease lost for cmd_id=%s (reaper re-claimed); "
                            "completion not written",
                            command_id,
                        )
                        return
                else:
                    conn.execute(
                        "UPDATE commands SET status=?, completed_at=?, error_detail=? WHERE id=?",
                        (status, time.time(), error or None, command_id),
                    )
                # Keep audit_log in sync so the UI can surface failure reasons
                # (force_exit, pause/resume, etc.) without relying on log scraping.
                try:
                    conn.execute(
                        "UPDATE audit_log SET result=?, detail=? "
                        "WHERE strategy_id=? AND command_id=?",
                        (status, error or None, self.strategy_id, command_id),
                    )
                except Exception:  # noqa: BLE001 — audit update is best-effort
                    pass
                conn.commit()
        except Exception:  # noqa: BLE001 — non-fatal: reaper cleans up missed completions
            pass

    def handle_command(self, cmd: dict) -> bool:
        """
        Default command handler for standard commands.
        Returns True if fully handled, False if the strategy must handle it.

        Usage pattern:
            for cmd in client.check_commands():
                if not client.handle_command(cmd):
                    # Strategy-specific handling
                    if cmd["command"] == "force_exit":
                        close_position(cmd["payload"]["tradeid"])
        """
        command = cmd["command"]
        payload = cmd.get("payload", {})

        standard_detail = self._execute_standard_command(command)
        if standard_detail is not None:
            return True

        if command == "start":
            # Strategy process is already alive (it's polling this queue) — so
            # a `start` command from the UI is a benign ack for already-running
            # strategies. Remote spawn of a stopped process is an orchestration
            # concern (docker/systemd), not an in-process SDK concern.
            self.log("INFO", "[CMD] start received — strategy already running, ack only")
            return True

        if command == "reload_config":
            self.log("INFO", "[CMD] reload_config received — implement _reload_config() in strategy")
            return False  # Strategy must implement this

        if command == "force_exit":
            self.log("WARN", f"[CMD] force_exit received — implement in strategy: {payload}")
            return False  # Strategy must implement this

        if command == "cancel_order":
            self.log("WARN", f"[CMD] cancel_order received — implement in strategy: {payload}")
            return False

        if command == "reload_trade":
            self.log("WARN", f"[CMD] reload_trade received — implement in strategy: {payload}")
            return False

        if command == "add_lock":
            self.log("INFO", f"[CMD] add_lock {payload.get('pair')} until {payload.get('until')}")
            return False  # Strategy should honour this lock

        if command == "delete_lock":
            self.log("INFO", f"[CMD] delete_lock id={payload.get('lock_id')}")
            return False

        if command == "modify_stop":
            # Manager sends {"trade_id": ..., "new_sl": ...}. Keep both names
            # so strategies written against either key continue to work.
            sl = payload.get("new_sl", payload.get("stop_price"))
            self.log("INFO", f"[CMD] modify_stop trade_id={payload.get('trade_id')} new_sl={sl}")
            return False  # Strategy must implement actual order amendment

        if command == "reduce_position":
            self.log("INFO", f"[CMD] reduce_position trade_id={payload.get('trade_id')} pct={payload.get('pct')}")
            return False  # Strategy must implement partial close

        if command == "resubmit_order":
            self.log("INFO", f"[CMD] resubmit_order trade_id={payload.get('trade_id')}")
            return False  # Strategy must re-submit via Actor

        if command == "reconcile_now":
            # SDK-side: log and notify — full reconciliation requires PG access the SDK doesn't own.
            # The nui_bridge_actor handles the actual Binance diff; this ack lets the audit trail complete.
            self.log("INFO", "[CMD] reconcile_now — triggering via callback or strategy recon cycle")
            self._queue_notification("command_ack", {
                "command": "reconcile_now",
                "strategy": self.display_name,
            })
            return False  # Strategy/actor performs the actual recon

        if command == "recon_adopt":
            symbol = payload.get("symbol") or payload.get("instrument_id", "")
            self.log("INFO", f"[CMD] recon_adopt symbol={symbol} — strategy must create live_trades row")
            return False  # Strategy must call report_open_trade() for the adopted position

        if command == "recon_accept":
            symbol = payload.get("symbol") or payload.get("instrument_id", "")
            self.log("INFO", f"[CMD] recon_accept symbol={symbol} — accepted drift as correct state")
            self._queue_notification("command_ack", {
                "command": "recon_accept",
                "strategy": self.display_name,
                "symbol": symbol,
            })
            return True  # Ack-only: no strategy action needed beyond logging

        self.log("WARN", f"[CMD] Unknown command: {command}")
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
            """, (self.strategy_id, event_type, json.dumps(payload), time.time()))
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

        # Write to NUI DB
        try:
            self._exec("""
                INSERT INTO audit_log (ts, source, actor, strategy_id, action, payload, result, detail, command_id)
                VALUES (?,?,?,?,?,?,?,?,?)
            """, (now, source, actor or sid, sid, action, payload_json, result, detail or None, command_id))
        except Exception as exc:  # noqa: BLE001 — audit write failure must not interrupt command dispatch
            _log.debug(f"[SDK] audit_log NUI write failed: {exc}")

        # Write to strategy trades DB (if configured)
        if self.trades_db_path:
            try:
                with self._lock:
                    conn = self._trades_conn()
                    conn.execute("""
                        INSERT INTO audit_log (ts, source, actor, strategy_id, action, payload, result, detail, command_id)
                        VALUES (?,?,?,?,?,?,?,?,?)
                    """, (now, source, actor or sid, sid, action, payload_json, result, detail or None, command_id))
                    conn.commit()
            except Exception as exc:  # noqa: BLE001 — audit write failure must not interrupt command dispatch
                _log.debug(f"[SDK] audit_log trades DB write failed: {exc}")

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

    def start_command_poller(self, interval_s: Optional[int] = None) -> None:
        """
        Start a background daemon thread that polls for commands every interval_s seconds.
        Called automatically by register() — usually no need to call directly.
        """
        if self._cmd_thread is not None:
            return  # already running
        self._cmd_stop = threading.Event()
        interval = interval_s or self.cmd_poll_interval_s
        self._cmd_thread = threading.Thread(
            target=self._command_poll_loop,
            args=(interval,),
            daemon=True,
            name=f"cmd-poll-{self.strategy_id}",
        )
        self._cmd_thread.start()
        _log.info(f"[SDK] Command poller started ({interval}s interval)")

    def stop_command_poller(self) -> None:
        """Stop the background command polling thread."""
        if self._cmd_stop:
            self._cmd_stop.set()
        if self._cmd_thread is not None:
            self._cmd_thread.join(timeout=5)
        self._cmd_thread = None

    def _command_poll_loop(self, interval_s: int) -> None:
        """Background thread: poll commands and dispatch."""
        try:
            while not self._cmd_stop.is_set():
                try:
                    self._poll_and_dispatch()
                except Exception as exc:  # noqa: BLE001 — poll-loop must not die; log and retry next cycle
                    _log.warning(f"[SDK] Command poll error: {exc}")
                self._cmd_stop.wait(interval_s)
        finally:
            self._close_thread_connections()

    def _poll_and_dispatch(self) -> None:
        """Check for pending commands, execute, and audit-log each one."""
        commands = self.check_commands()
        for cmd in commands:
            cmd_id = cmd["id"]
            command = cmd["command"]
            payload = cmd.get("payload", {})
            lease_id = cmd.get("lease_id")

            _log.info(f"[CMD] Received: {command} (id={cmd_id}) payload={json.dumps(payload)}")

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
                _log.info(f"[CMD] Done: {command} (id={cmd_id}) success={success} {detail}")

            except Exception as exc:  # noqa: BLE001 — user command execution; surface error via audit + complete_command
                _log.error(f"[CMD] Exception executing {command}: {exc} | strategy_id={self.strategy_id} error_code=CMD_EXCEPTION component=CommandProcessor error_description={str(exc)} severity=ERROR")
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

    def _execute_standard_command(self, command: str, payload: Optional[dict] = None) -> Optional[str]:
        if command == "pause":
            self._paused = True
            self.heartbeat(status="paused")
            self.log("INFO", "[CMD] Paused — entry signals suppressed, managing open exits")
            self._queue_notification("command_ack", {
                "command": "pause",
                "strategy": self.display_name,
            })
            return "paused"

        if command == "resume":
            self._paused = False
            self.heartbeat(status="online")
            self.log("INFO", "[CMD] Resumed — entry signals active")
            self._queue_notification("command_ack", {
                "command": "resume",
                "strategy": self.display_name,
            })
            return "resumed"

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

        standard_detail = self._execute_standard_command(command, payload)
        if standard_detail is not None:
            return True, standard_detail

        # Pair locks are DB-resident; commands are treated as a wake-up/audit signal.
        if command in ("add_lock", "delete_lock"):
            return True, "pair lock update acknowledged"

        # ── Strategy-specific via callbacks ────────────────────────────
        if command in self._cmd_callbacks:
            self._cmd_callbacks[command](payload)
            return True, f"{command} handled by strategy callback"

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

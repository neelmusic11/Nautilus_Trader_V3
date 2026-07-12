"""
NT-AUDIT-P2-002 / AL-P2-CTRL-001 — PostgreSQL database access layer.

Full SQLite → PostgreSQL cutover. Provides a psycopg2-backed get_db() context
manager with a sqlite3-compatible shim so the rest of manager.py can use
`?` placeholders, row['key'] access, cursor.lastrowid, and db.commit() unchanged.

Architecture:
  PGCursor  — wraps psycopg2 DictCursor; translates ? → %s, appends RETURNING id
              on plain INSERTs so cursor.lastrowid works.
  PGConnection — wraps psycopg2 connection; exposes .execute(), .executemany(),
                 .commit(), .fetchall() / .fetchone() pass-through.
  get_db()  — context manager yielding a PGConnection (auto-commit on clean exit,
              auto-rollback on exception).
  get_db_dsn() — reads DSN from POSTGRES_DSN env or POSTGRES_DSN_FILE secret.
  init_db() — no-op health check (schema lives in postgres/init/*.sql).
"""

import os
import re
import time
import json
import logging
import statistics
from contextlib import contextmanager
from typing import Optional
from collections import defaultdict, deque

import psycopg2
import psycopg2.extras

from fastapi import HTTPException

try:
    from .dsn import resolve_dsn  # AUD-025 canonical DSN resolver (package topology)
except ImportError:
    from dsn import resolve_dsn  # OK: import-tolerance:multi-topology-dsn-fallback — bare-script topology (legacy ops containers)

log = logging.getLogger("nautilus_ui")

# ── DSN resolution ────────────────────────────────────────────────────────────

def get_db_dsn() -> str:
    """Read PostgreSQL DSN via canonical resolver. Raises on miss."""
    return resolve_dsn("trading_ops")


# ── SQL translation ────────────────────────────────────────────────────────────

_PLACEHOLDER_RE = re.compile(r'\?')
_INSERT_RE      = re.compile(r'^\s*INSERT\s+INTO\b', re.IGNORECASE)
_RETURNING_RE   = re.compile(r'\bRETURNING\b', re.IGNORECASE)
_ON_CONFLICT_RE = re.compile(r'\bON\s+CONFLICT\b', re.IGNORECASE)
_EXECUTESCRIPT_RE = re.compile(r';\s*')


def _translate_sql(sql: str) -> str:
    """Translate sqlite3-style ? placeholders to psycopg2-style %s.
    Escapes literal % (e.g. in LIKE patterns) to %% so psycopg2 doesn't
    treat them as parameter markers."""
    sql = sql.replace('%', '%%')
    return _PLACEHOLDER_RE.sub('%s', sql)


# ── PGCursor ──────────────────────────────────────────────────────────────────

class PGCursor:
    """
    Wraps a psycopg2 DictCursor to provide a sqlite3.Cursor-compatible interface.

    Key compatibility points:
      - ? → %s placeholder translation
      - cursor.lastrowid populated via RETURNING id (plain INSERTs only;
        upserts with ON CONFLICT are excluded — metadata table has no id column)
      - row['key'] and row[0] both work (psycopg2 DictRow supports both)
      - cursor.rowcount exposed directly
    """

    def __init__(self, pg_cursor):
        self._cur = pg_cursor
        self.lastrowid: Optional[int] = None
        self.rowcount: int = 0
        self.description = None

    def _execute(self, sql: str, params=()):
        pg_sql = _translate_sql(sql)
        is_insert     = bool(_INSERT_RE.match(pg_sql))
        has_returning = bool(_RETURNING_RE.search(pg_sql))
        has_conflict  = bool(_ON_CONFLICT_RE.search(pg_sql))

        # Append RETURNING id only for plain INSERTs on tables that have an id column.
        # Upserts (ON CONFLICT) are excluded because metadata PK is (strategy_id, key).
        add_returning = is_insert and not has_returning and not has_conflict
        if add_returning:
            pg_sql = pg_sql.rstrip().rstrip(';') + ' RETURNING id'

        self._cur.execute(pg_sql, params if params else None)
        self.description = self._cur.description

        if add_returning:
            row = self._cur.fetchone()
            if row is not None:
                try:
                    self.lastrowid = int(row[0])
                except Exception:
                    self.lastrowid = None
            else:
                self.lastrowid = None
            self.rowcount = 1
        else:
            self.rowcount = self._cur.rowcount if self._cur.rowcount >= 0 else 0

    def execute(self, sql: str, params=()):
        self._execute(sql, params)
        return self

    def executemany(self, sql: str, seq_of_params):
        pg_sql = _translate_sql(sql)
        self._cur.executemany(pg_sql, seq_of_params)
        self.rowcount = self._cur.rowcount

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    def __iter__(self):
        return iter(self._cur)


# ── PGConnection ──────────────────────────────────────────────────────────────

class PGConnection:
    """
    Wraps a psycopg2 connection to provide a sqlite3.Connection-compatible interface.

    Key compatibility points:
      - .execute() and .executemany() return a PGCursor
      - .executescript() splits on ; and runs each statement (used by pg_migrate endpoint)
      - .commit() / .rollback() delegate to psycopg2
      - .fetchall() / .fetchone() on the last cursor (mimic sqlite3 connection-level fetch)
      - Iteration: conn.execute(...) returns cursor — iterate over cursor rows
    """

    def __init__(self, pg_conn):
        self._conn = pg_conn
        self._last_cursor: Optional[PGCursor] = None

    def execute(self, sql: str, params=()) -> 'PGCursor':
        cur = PGCursor(self._conn.cursor(cursor_factory=psycopg2.extras.DictCursor))
        cur.execute(sql, params)
        self._last_cursor = cur
        return cur

    def executemany(self, sql: str, seq_of_params) -> 'PGCursor':
        cur = PGCursor(self._conn.cursor(cursor_factory=psycopg2.extras.DictCursor))
        cur.executemany(sql, seq_of_params)
        self._last_cursor = cur
        return cur

    def executescript(self, script: str) -> None:
        """Execute a multi-statement SQL script (semicolon-separated)."""
        statements = [s.strip() for s in _EXECUTESCRIPT_RE.split(script) if s.strip()]
        cur = self._conn.cursor()
        for stmt in statements:
            try:
                cur.execute(stmt)
            except Exception as exc:
                log.warning(f"executescript statement failed (continuing): {exc!r}\nSQL: {stmt[:120]}")
        cur.close()

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()

    def fetchone(self):
        if self._last_cursor:
            return self._last_cursor.fetchone()
        return None

    def fetchall(self):
        if self._last_cursor:
            return self._last_cursor.fetchall()
        return []


# ── get_db ────────────────────────────────────────────────────────────────────

@contextmanager
def get_db():
    """
    Context manager yielding a PGConnection.
    Auto-commits on clean exit; auto-rolls back and re-raises on exception.
    """
    dsn = get_db_dsn()
    conn = psycopg2.connect(dsn, connect_timeout=10)
    pg_conn = PGConnection(conn)
    try:
        yield pg_conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── init_db ───────────────────────────────────────────────────────────────────

def init_db():
    """
    Connectivity check + Alembic head assertion (A2.T3 / AUD-023).

    Schema is applied by postgres/init/*.sql on first container start; this
    function does NOT modify the schema. It (a) verifies PG is reachable
    and (b) refuses to let the manager serve traffic if the Alembic head
    embedded in the manager image differs from the head recorded in the
    DB's alembic_version table.
    """
    try:
        with get_db() as db:
            db.execute("SELECT 1")
        log.info("PostgreSQL connectivity verified (schema managed by init SQL files)")
    except Exception as exc:
        log.error(f"PostgreSQL connectivity check failed: {exc}")
        raise

    assert_alembic_at_head()


def assert_alembic_at_head() -> None:
    """Refuse to serve if Alembic head differs from DB head.

    Three operator-actionable states (Round-2 audit Lens-4 CRITICAL-3 +
    Lens-5 Scenario D taxonomy):

      - db_head is None
          alembic_version table missing or empty (first-run after A2.T3
          deploy without 02c_alembic_baseline_stamp.sql having applied).
          Tells operator: run `./scripts/init-db.sh` so the stamp lands.
      - db_head not in script.walk_revisions()
          Manager image rolled back past a migration the DB already
          applied. Tells operator: roll image FORWARD or `alembic
          downgrade <expected_head>` to intentionally regress the DB.
      - db_head != expected_head (but is a known revision)
          DB is on a different head than this manager image expects.
          Tells operator: `alembic upgrade head` before booting manager.

    Skip-cleanly if ALEMBIC_CONFIG_PATH points at a non-existent file —
    that path is taken during pytest collection / lint contexts where
    the alembic/ directory may not be mounted into the test venv. The
    manager Dockerfile sets ALEMBIC_CONFIG_PATH=/app/alembic/alembic.ini
    so a real manager boot ALWAYS exercises the check.
    """
    alembic_ini = os.environ.get(
        "ALEMBIC_CONFIG_PATH", "/app/alembic/alembic.ini",
    )
    if not os.path.exists(alembic_ini):
        log.warning(
            "[alembic] config not found at %s — skipping head check "
            "(this is expected in pytest / lint contexts; manager boot "
            "ALWAYS finds it at /app/alembic/alembic.ini)",
            alembic_ini,
        )
        return

    # Lazy imports — alembic + sqlalchemy are in requirements.txt but
    # importing them at module load adds ~80ms to every manager hot path.
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine

    cfg = Config(alembic_ini)
    script = ScriptDirectory.from_config(cfg)
    expected_head = script.get_current_head()

    # Use a short-lived SQLAlchemy engine just for the head probe.
    # MigrationContext.configure() expects a SQLAlchemy connection (it
    # accesses .dialect for the alembic_version table introspection),
    # not a raw psycopg2 cursor.
    engine = create_engine(
        get_db_dsn(),
        connect_args={"connect_timeout": 10},
        # NullPool so the connection is closed immediately on engine.dispose()
        # — we only need it for a single SELECT.
        poolclass=__import__("sqlalchemy.pool", fromlist=["NullPool"]).NullPool,
    )
    try:
        with engine.connect() as connection:
            ctx = MigrationContext.configure(connection)
            db_head = ctx.get_current_revision()
    finally:
        engine.dispose()

    # Case A: alembic_version empty → run init-db.sh (02c_ stamps).
    if db_head is None:
        raise RuntimeError(
            f"[alembic] alembic_version table empty — first-run state "
            f"after A2.T3 deploy. Run `./scripts/init-db.sh` from the "
            f"repo root so postgres/init/02c_alembic_baseline_stamp.sql "
            f"applies; the 'stamp 001_baseline' row will then exist and "
            f"the manager will boot. (expected_head={expected_head!r})"
        )

    # Case B: db_head is a revision unknown to this manager image →
    # image was rolled back past the DB's current migration.
    known_revisions = {rev.revision for rev in script.walk_revisions()}
    if db_head not in known_revisions:
        raise RuntimeError(
            f"[alembic] DB head '{db_head}' is unknown to this manager "
            f"image (expected_head='{expected_head}'). The manager image "
            f"appears to have rolled back past the DB's current migration. "
            f"Either roll the image FORWARD again, or run "
            f"`alembic -c {alembic_ini} downgrade {expected_head}` to "
            f"intentionally regress the DB. DO NOT downgrade unless you "
            f"are certain no prod data depends on the newer schema."
        )

    # Case C: db_head is known but != expected_head → run upgrade.
    if db_head != expected_head:
        raise RuntimeError(
            f"[alembic] DB head '{db_head}' != expected '{expected_head}'. "
            f"Run `alembic -c {alembic_ini} upgrade head` before starting "
            f"the manager (or run `./scripts/init-db.sh` if you're on a "
            f"fresh-volume bootstrap)."
        )

    log.info("[alembic] DB head matches expected: %s", expected_head)


# ── Row helpers ───────────────────────────────────────────────────────────────

def _row_get(row, key: str, default=None):
    if isinstance(row, dict):
        return row.get(key, default)
    try:
        return row[key]
    except Exception:
        return default


def _fmt_ts(ts: float | None) -> str | None:
    if not ts:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _coerce_epoch(v):
    """T-P2-05: strategies.last_heartbeat/last_data_ts/registered_at are timestamptz
    post-migration 005 → psycopg2 returns a tz-aware datetime. This module's health
    math (now - x), _fmt_ts (time.gmtime), and the numeric JSON contract the v3 UI
    expects (nt_data.js does `x * 1000`) all require float epoch SECONDS. Launder at
    the read boundary. Tolerates the pre-migration float (and any SQLite fixture) so
    the same code is correct on both sides of the ALTER."""
    if v is None:
        return None
    if hasattr(v, "timestamp"):  # datetime (timestamptz)
        return v.timestamp()
    return float(v)


def _derive_strategy_health(row, now: float | None = None) -> dict:
    now = time.time() if now is None else float(now)

    raw_status = (_row_get(row, "status", "offline") or "offline").lower()
    last_hb = _coerce_epoch(_row_get(row, "last_heartbeat"))
    last_data_ts = _coerce_epoch(_row_get(row, "last_data_ts"))
    registered_at = _coerce_epoch(_row_get(row, "registered_at"))
    poll_interval_s = int(_row_get(row, "poll_interval_s", 1800) or 1800)
    data_interval_s = int(_row_get(row, "data_interval_s", poll_interval_s) or poll_interval_s)

    hb_age = round(now - last_hb) if last_hb else None
    data_age = round(now - last_data_ts) if last_data_ts else None
    hb_stale = bool(last_hb) and hb_age > int(poll_interval_s * 2.5)
    data_stale = bool(last_data_ts) and data_age > int(data_interval_s * 2.5)

    display_status = raw_status
    status_reason = ""
    action_hint = ""

    if raw_status == "paused":
        display_status = "paused"
        status_reason = "Strategy paused by operator"
        action_hint = "Resume the strategy from the dashboard when ready."
    elif raw_status in {"error", "restarting"}:
        display_status = raw_status
        status_reason = "Strategy reported an execution problem"
        action_hint = "Inspect recent logs before restarting or resuming."
    elif hb_stale:
        display_status = "offline"
        status_reason = "Runtime heartbeat stale"
        action_hint = "Inspect runtime logs and restart the strategy if the heartbeat does not recover."
    elif raw_status == "offline":
        display_status = "offline"
        status_reason = "Strategy stopped"
        action_hint = "Start the strategy runtime to bring it online."
    elif not last_data_ts:
        startup_grace = bool(registered_at) and (now - registered_at) <= int(data_interval_s * 2.5)
        if startup_grace:
            display_status = "starting"
            status_reason = "Waiting for first market data"
            action_hint = "Wait for the first data event or inspect subscriptions if this persists."
        else:
            display_status = "degraded"
            status_reason = "Runtime alive, no market data received yet"
            action_hint = "Inspect exchange connectivity and recent strategy logs."
    elif data_stale:
        display_status = "degraded"
        status_reason = "Runtime alive, market data stale"
        action_hint = "Inspect data subscriptions, venue connectivity, and recent logs."
    else:
        display_status = "online"
        status_reason = "Heartbeat healthy"
        action_hint = "No action needed."

    return {
        "raw_status": raw_status,
        "display_status": display_status,
        "status": display_status,
        "status_reason": status_reason,
        "action_hint": action_hint,
        "last_heartbeat": last_hb,
        "last_heartbeat_human": _fmt_ts(last_hb),
        "last_data_ts": last_data_ts,
        "last_data_human": _fmt_ts(last_data_ts),
        "seconds_since_hb": hb_age,
        "seconds_since_data": data_age,
        "heartbeat_stale": hb_stale,
        "data_stale": data_stale,
        "poll_interval_s": poll_interval_s,
        "data_interval_s": data_interval_s,
    }


_STRATEGY_LOGIC_DEFAULTS = {
    # Item 44: per-strategy logic blurbs surfaced on the Strategy Detail
    # description card. Strategies that publish metadata.logic_summary
    # override this — these defaults make sure the operator always sees
    # something even before a strategy ships its own description.
    "s1_vd_binance_nt": (
        "VisionDonchian V1 — Donchian channel breakout on BTC futures. "
        "Goes long on N-bar high break, exits on opposite Donchian flip "
        "or trailing ATR stop. No shorts. Single position, no pyramiding."
    ),
    "s1_vd_v12_bidir_binance_nt": (
        "VisionDonchian V1.2 Bidir — bidirectional Donchian breakout. "
        "Long on upper-band break, short on lower-band break, with ATR "
        "trailing stop. Regime gate suppresses entries in chop."
    ),
    "at_v11_ho_binance_nt": (
        "AdaptiveTrend V11 HO — multi-symbol regime-conditioned trend "
        "follower (S6 family). Per-symbol stop = ATR × multiplier; "
        "exits on adverse trend break or stop hit. Position sizing scaled "
        "by BTC regime state (A/B/C/D × long/short multipliers)."
    ),
    "ns4dca_ctl_binance_nt": (
        "ns4dca CTL Spot — 4-leg DCA on Binance spot. Triggers on "
        "concentration signal; adds legs on adverse moves with widening "
        "spacing. Exits the basket when realized + uPnL clears the "
        "configured profit target. No per-leg stops; basket-level halt only."
    ),
}


def _decorate_strategy_row(row, now: float | None = None) -> dict:
    out = dict(row)
    # T-P2-05: strategies.last_heartbeat/last_data_ts/registered_at/peak_seeded_at are
    # timestamptz post-migration 005 → raw psycopg2 datetime. This row is emitted (via
    # SELECT *) on /strategies, /strategies/{id} and /portfolio; the v3 dashboard does
    # `x * 1000` on last_heartbeat/registered_at (nt_data.js). Launder to float epoch
    # SECONDS to preserve that numeric JSON contract (the health copy below is separate).
    for _tsk in ("last_heartbeat", "last_data_ts", "registered_at", "peak_seeded_at"):
        if _tsk in out:
            out[_tsk] = _coerce_epoch(out[_tsk])
    health = _derive_strategy_health(row, now=now)
    out.update({
        "health_state": health["display_status"],
        "status_reason": health["status_reason"],
        "action_hint": health["action_hint"],
    })
    # Item 47-B: surface per-strategy capability flags so the UI can gate
    # action buttons it shouldn't show. Missing key reads as false (fail
    # closed). Mirrors _strategy_capability_enabled in commands.py.
    sid = out.get("id")
    caps: dict = {}
    logic_summary: str = ""
    if sid:
        try:
            with get_db() as db:
                cap_rows = db.execute(
                    "SELECT key, value FROM metadata WHERE strategy_id=? AND key LIKE 'cap_%'",
                    (sid,),
                ).fetchall()
                # Item 44: prefer strategy-published logic_summary metadata
                # so each strategy controls its own blurb. Fall back to the
                # canonical catalogue if not published yet.
                logic_row = db.execute(
                    "SELECT value FROM metadata WHERE strategy_id=? AND key=?",
                    (sid, "logic_summary"),
                ).fetchone()
                if logic_row and logic_row["value"]:
                    logic_summary = str(logic_row["value"]).strip()
            for r in cap_rows:
                val = str(r["value"] or "").strip().lower()
                caps[str(r["key"])] = val in ("1", "true", "yes", "on", "enabled")
        except Exception:
            caps = {}
    out["caps"] = caps
    if not logic_summary:
        logic_summary = _STRATEGY_LOGIC_DEFAULTS.get(sid, "")
    out["logic_summary"] = logic_summary
    return out


def _compute_realized_pnl_from_fills(fill_rows) -> float:
    """
    Compute realized PnL from FIFO-matched fills for both long and short trades.

    The manager overview only needs a coarse 30-day realized PnL number. We do
    the FIFO matching in Python so the sign handling is explicit for:
    - long:  buy entry -> sell exit => (exit - entry) * qty
    - short: sell entry -> buy exit  => (entry - exit) * qty
    """
    realized_pnl = 0.0
    open_lots = defaultdict(deque)

    for row in fill_rows:
        symbol = row["symbol"]
        side = str(row["side"]).lower()
        if side not in {"buy", "sell"}:
            continue

        price = float(row["fill_price"] or 0.0)
        qty_remaining = float(row["fill_qty"] or 0.0)
        if qty_remaining <= 0:
            continue

        lots = open_lots[symbol]
        while qty_remaining > 0 and lots and lots[0]["side"] != side:
            entry = lots[0]
            entry_price = float(entry["price"])
            matched_qty = min(float(entry["qty"]), qty_remaining)

            if entry["side"] == "buy":
                realized_pnl += (price - entry_price) * matched_qty
            else:
                realized_pnl += (entry_price - price) * matched_qty

            qty_remaining -= matched_qty
            entry["qty"] = float(entry["qty"]) - matched_qty
            if entry["qty"] <= 1e-12:
                lots.popleft()

        if qty_remaining > 0:
            lots.append({"side": side, "price": price, "qty": qty_remaining})

    return realized_pnl

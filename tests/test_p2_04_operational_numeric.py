"""T-P2-04 — operational money columns in-place float→NUMERIC(20,8).

Q-P2b analog (operator 2026-07-10): MONEY-ONLY. risk_state.peak_equity,
strategies.initial_equity/equity_peak, and equity_snapshots.equity/open_pnl are
converted IN PLACE (ALTER COLUMN TYPE) by migration 004. portfolio_stats.stat_value
(polymorphic ratios/codes/NaN) and quote_snapshots.* (market-data) are EXCLUDED.

Two lenses:
  1. migration 004 content + revision chain (mirrors test_p2_03 test 6) — the exact
     (table, column) scope, the in-place ALTER … TYPE numeric(20,8) USING form, the
     lock_timeout guard, and a symmetric downgrade.
  2. the kill-switch read boundary (ops/telegram-relay/queries.py) launders the
     post-migration Decimal to float so the drawdown daemon's (equity-peak)/peak and
     peak/float(initial) arithmetic never raises Decimal - float. These go RED against
     the pre-fix queries.py (which returned raw Decimal for peak/initial_equity) and
     GREEN once the boundary floats them.

The live column-type flip itself is exercised by the CI alembic-after-initdb replay
(test_initdb_replay.py, T-P2-13) which runs `alembic upgrade head` against a throwaway
initdb; its live effect on the real DB is proven by the dry-run in the FIX_LOG.
"""
from __future__ import annotations

import sys
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RELAY = ROOT / "ops" / "telegram-relay"


# ── 1. migration 004: exact scope, in-place ALTER form, chain, lock_timeout ─────
def test_migration_004_scope_and_form():
    mig = (ROOT / "alembic" / "versions" / "004_operational_money_numeric.py").read_text()

    # revision chain sits directly on 003 (money integrity is a contiguous series).
    assert 'revision = "004_operational_money_numeric"' in mig
    assert 'down_revision = "003_live_trades_numeric"' in mig

    # exactly the five money (table, column) pairs — no more, no less.
    expected = {
        ("risk_state", "peak_equity"),
        ("strategies", "initial_equity"),
        ("strategies", "equity_peak"),
        ("equity_snapshots", "equity"),
        ("equity_snapshots", "open_pnl"),
    }
    for table, col in expected:
        assert f'("{table}", "{col}")' in mig, f"scope must include {table}.{col}"

    # EXCLUDED columns must NOT be converted (operator-confirmed money-only scope).
    assert '"stat_value"' not in mig, "portfolio_stats.stat_value is EXCLUDED (polymorphic)"
    assert '"bid_price"' not in mig and '"ask_price"' not in mig, "quote_snapshots EXCLUDED"
    assert '"drawdown_pct"' not in mig, "drawdown_pct is a ratio, EXCLUDED"

    # in-place ALTER … TYPE numeric(20,8) USING form (not companion columns like 003).
    assert "ALTER COLUMN {col} TYPE numeric(20,8) USING {col}::numeric(20,8)" in mig
    # lock_timeout guard on both directions (fail fast, don't stall the fleet).
    assert mig.count("SET LOCAL lock_timeout = '3s'") >= 2
    # symmetric downgrade back to double precision.
    assert "TYPE double precision USING {col}::double precision" in mig


def test_migration_004_importable_and_chained(monkeypatch):
    """Import the migration module and assert its metadata (catches syntax/typo drift
    the text asserts above would miss). `from alembic import op` needs alembic's runtime
    op proxy, which only exists mid-`alembic upgrade`; stub it for standalone import (the
    real execution path is the container-based test_initdb_replay / live apply)."""
    import importlib.util
    import types

    fake_alembic = types.ModuleType("alembic")
    fake_alembic.op = types.SimpleNamespace(execute=lambda *a, **k: None)
    monkeypatch.setitem(sys.modules, "alembic", fake_alembic)

    path = ROOT / "alembic" / "versions" / "004_operational_money_numeric.py"
    spec = importlib.util.spec_from_file_location("_mig004", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.revision == "004_operational_money_numeric"
    assert mod.down_revision == "003_live_trades_numeric"
    assert len(mod._MONEY_COLS) == 5
    assert ("equity_snapshots", "equity") in mod._MONEY_COLS
    assert ("strategies", "equity_peak") in mod._MONEY_COLS


# ── queries.py boundary test harness (fake cursor yields post-migration Decimals) ─
def _load_queries():
    if str(RELAY) not in sys.path:
        sys.path.insert(0, str(RELAY))
    import queries  # noqa: F401 — relay module, psycopg2-dependent
    return queries


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, *a, **k):
        return None

    def fetchall(self):
        return self._rows

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _patch_pg(queries, rows, monkeypatch):
    @contextmanager
    def _fake_pg(*a, **k):
        yield object()

    monkeypatch.setattr(queries, "_pg", _fake_pg)
    monkeypatch.setattr(queries, "_dict_cursor", lambda conn: _FakeCursor(rows))


# ── 2. get_nui_capital_state launders Decimal → float (the CRITICAL guard) ──────
def test_capital_state_launders_decimal_to_float(monkeypatch):
    pytest.importorskip("psycopg2")
    q = _load_queries()
    rows = [{
        "id": "s8_elliotv5ho_5m_binance_nt",
        "equity_peak":    Decimal("12345.67000000"),
        "initial_equity": Decimal("10000.00000000"),
        "peak_seeded_at": 1_700_000_000.0,
        "equity":         Decimal("11111.11000000"),
    }]
    _patch_pg(q, rows, monkeypatch)

    st = q.get_nui_capital_state()["s8_elliotv5ho_5m_binance_nt"]
    assert isinstance(st["equity"], float), "equity must be laundered to float"
    assert isinstance(st["peak"], float), "peak (equity_peak) must be laundered to float"
    assert isinstance(st["initial_equity"], float), "initial_equity must be float"

    # the exact daemon arithmetic that would raise Decimal - float pre-fix:
    dd = (st["equity"] - st["peak"]) / st["peak"]            # kill_switch_daemon:568
    drift = (st["equity"] - float(st["initial_equity"])) / float(st["initial_equity"])  # :542
    peak_vs_initial = st["peak"] / float(st["initial_equity"])  # :558
    assert dd < 0 and drift is not None and peak_vs_initial > 0


def test_capital_state_handles_null_peak_and_initial(monkeypatch):
    """Pre-seed / legacy rows carry NULL peak + NULL initial_equity; those must stay
    None (the daemon's Case-A/Case-A2 guards depend on the None-ness), not become 0.0."""
    pytest.importorskip("psycopg2")
    q = _load_queries()
    rows = [{
        "id": "s3_machete",
        "equity_peak": None, "initial_equity": None,
        "peak_seeded_at": None, "equity": Decimal("5000.00000000"),
    }]
    _patch_pg(q, rows, monkeypatch)
    st = q.get_nui_capital_state()["s3_machete"]
    assert st["peak"] is None and st["initial_equity"] is None
    assert st["equity"] == 5000.0 and isinstance(st["equity"], float)


# ── 3. get_nui_equity_with_peak launders Decimal → float tuple ──────────────────
def test_equity_with_peak_launders_decimal_to_float(monkeypatch):
    pytest.importorskip("psycopg2")
    q = _load_queries()
    rows = [{"id": "s5", "equity_peak": Decimal("2000.5"), "equity": Decimal("1900.25")}]
    _patch_pg(q, rows, monkeypatch)
    eq, pk = q.get_nui_equity_with_peak()["s5"]
    assert isinstance(eq, float) and isinstance(pk, float)
    assert eq == 1900.25 and pk == 2000.5


# ── 4. get_nui_equity launders Decimal → float (dict[str,float] contract) ───────
def test_nui_equity_launders_decimal_to_float(monkeypatch):
    pytest.importorskip("psycopg2")
    q = _load_queries()
    rows = [{"strategy_id": "s8", "equity": Decimal("7777.777")}]
    _patch_pg(q, rows, monkeypatch)
    out = q.get_nui_equity()
    assert isinstance(out["s8"], float) and out["s8"] == 7777.78  # round(…, 2)

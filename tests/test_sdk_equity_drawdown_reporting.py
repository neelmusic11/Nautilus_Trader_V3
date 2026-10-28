"""SDK equity telemetry preserves lifetime safety and explicit missing values."""
from __future__ import annotations

import math
from pathlib import Path

from nui.sdk.client import NautilusUIClient


ROOT = Path(__file__).resolve().parents[1]


class _Conn:
    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []
        self.commits = 0

    def execute(self, sql, params=()):
        self.calls.append((sql, tuple(params)))
        return self

    def fetchone(self):
        return None

    def commit(self):
        self.commits += 1


def _telemetry_client(monkeypatch) -> tuple[NautilusUIClient, _Conn]:
    client = NautilusUIClient(strategy_id="strategy_1", display_name="S1")
    conn = _Conn()
    monkeypatch.setattr(client, "_conn", lambda: conn)
    return client, conn


def _snapshot_params(conn: _Conn) -> tuple:
    return next(params for sql, params in conn.calls if "INSERT INTO equity_snapshots" in sql)


def test_poll_omitted_drawdown_persists_unavailable_not_zero(monkeypatch):
    client = NautilusUIClient(strategy_id="strategy_1", display_name="S1")
    values: list[object] = []
    monkeypatch.setattr(client, "heartbeat", lambda **_kwargs: None)
    monkeypatch.setattr(client, "report_data_seen", lambda *_args: None)
    monkeypatch.setattr(client, "log", lambda *_args: None)
    monkeypatch.setattr(
        client,
        "report_equity",
        lambda **kwargs: values.append(kwargs["drawdown_pct"]),
    )

    client.poll(equity=1000.0)

    assert values == [None]


def test_explicit_finite_drawdown_is_preserved(monkeypatch):
    client, conn = _telemetry_client(monkeypatch)
    client.report_equity(1000.0, drawdown_pct=-0.125)
    assert _snapshot_params(conn)[4] == -0.125
    assert conn.commits == 1


def test_nonfinite_drawdown_becomes_null_without_dropping_valid_equity(monkeypatch):
    client, conn = _telemetry_client(monkeypatch)

    client.report_equity(1000.0, open_pnl=5.0, drawdown_pct=math.nan)

    assert _snapshot_params(conn)[2] == 1000.0
    assert _snapshot_params(conn)[4] is None
    assert conn.commits == 1


def test_nonfinite_equity_still_rejects_entire_snapshot(monkeypatch):
    client, conn = _telemetry_client(monkeypatch)
    client.report_equity(math.inf)
    assert not conn.calls
    assert conn.commits == 0


def test_equity_carryover_remains_legacy_off_mode_behavior(monkeypatch):
    client, conn = _telemetry_client(monkeypatch)
    client._pre_session_realized_pnl = 7.25
    monkeypatch.setattr(client, "_strategy_accounting_mode", lambda: "off")

    client.report_equity(1000.0)

    assert _snapshot_params(conn)[2] == 1007.25


def test_equity_carryover_is_excluded_from_every_non_off_accounting_mode(monkeypatch):
    for mode in ("shadow", "display"):
        client, conn = _telemetry_client(monkeypatch)
        client._pre_session_realized_pnl = 7.25
        monkeypatch.setattr(client, "_strategy_accounting_mode", lambda mode=mode: mode)

        client.report_equity(1000.0)

        assert _snapshot_params(conn)[2] == 1000.0


def test_register_never_clears_lifetime_high_water_on_config_change():
    source = (ROOT / "nui" / "sdk" / "client.py").read_text(encoding="utf-8")
    register = source[source.index("    def register(") : source.index("    def heartbeat(")]
    assert "equity_peak = NULL" not in register
    assert "peak_seeded_at = NULL" not in register
    assert "equity_peak  = excluded.equity_peak" not in register
    assert "equity_peak = excluded.equity_peak" not in register

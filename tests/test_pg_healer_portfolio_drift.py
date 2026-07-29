from __future__ import annotations


def test_pg_healer_accepts_core_position_evidence_without_changing_close_semantics(monkeypatch):
    from nui.sdk import pg_healer

    rows = [
        {"id": 1, "nt_position_id": "P1", "symbol": "BTC", "pos_dir": 1},
        {"id": 2, "nt_position_id": "P2", "symbol": "ETH", "pos_dir": 1},
    ]
    closed = []

    monkeypatch.setattr(pg_healer, "fetch_open_rows", lambda strategy_id: rows)
    monkeypatch.setattr(pg_healer, "mark_closed_orphan", lambda ids: closed.extend(ids) or len(ids))

    summary = pg_healer.heal(
        strategy_id="S3",
        nt_position_ids=["P1"],
        core_positions=[{"nt_position_id": "P1", "unrealized_pnl": "1.23"}],
    )

    assert summary["closed"] == 1
    assert closed == [2]
    assert summary["kept"] == 1
    assert summary["core_positions_checked"] == 1
    assert summary["divergent"][0]["core_projection_present"] is False


def test_pg_healer_does_not_close_from_core_projection_absence_alone(monkeypatch):
    from nui.sdk import pg_healer

    rows = [{"id": 1, "nt_position_id": "P1", "symbol": "BTC", "pos_dir": 1}]
    closed = []

    monkeypatch.setattr(pg_healer, "fetch_open_rows", lambda strategy_id: rows)
    monkeypatch.setattr(pg_healer, "mark_closed_orphan", lambda ids: closed.extend(ids) or len(ids))

    summary = pg_healer.heal(
        strategy_id="S3",
        nt_position_ids=["P1"],
        core_positions=[],
    )

    assert summary["closed"] == 0
    assert closed == []
    assert summary["kept"] == 1

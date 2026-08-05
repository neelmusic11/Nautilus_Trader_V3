"""NUI core-log display regression gates.

Nautilus core logs are stored as per-strategy JSON/JSONL files and exposed by
the manager through /api/v1/strategies/{sid}/core_logs. The UI must keep that
display separate from the existing Postgres/SSE nui_logs Live logs stream.
"""
from __future__ import annotations

from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
NT_DATA = REPO / "nui" / "manager" / "static" / "v3" / "data" / "nt_data.js"
APP = REPO / "nui" / "manager" / "static" / "v3" / "components" / "v3_app.jsx"
APP_DIST = REPO / "nui" / "manager" / "static" / "v3" / "dist" / "v3_app.js"


def _function_block(text: str, name: str) -> str:
    start = text.find(f"function {name}(")
    assert start >= 0, f"{name} function not found"
    end = text.find("\nfunction ", start + 100)
    if end < 0:
        end = start + 8000
    return text[start:end]


def test_data_layer_fetches_core_logs_from_strategy_endpoint() -> None:
    src = NT_DATA.read_text(encoding="utf-8")

    assert "coreLogs:" in src, "NTStore must own a dedicated coreLogs state object"
    assert "fetchCoreLogs:" in src, "NTBus must expose fetchCoreLogs"
    assert "/api/v1/strategies/" in src
    assert "/core_logs" in src
    for field in (
        "component",
        "command_id",
        "client_order_id",
        "venue_order_id",
        "position_id",
        "instrument_id",
        "contains",
    ):
        assert field in src, f"core log query field missing from data layer: {field}"


def test_logs_reports_page_has_separate_core_logs_tab_and_table() -> None:
    src = APP.read_text(encoding="utf-8")
    logs_page = _function_block(src, "LogsReportsPage")
    core_table = _function_block(src, "CoreLogsTable")

    assert "Core logs" in logs_page
    assert 'tab==="core_logs"' in logs_page
    assert "<CoreLogsTable" in logs_page
    assert "NTBus.fetchCoreLogs" in core_table
    assert "NTData._logBuffer" not in core_table, (
        "CoreLogsTable must not reuse the Postgres/SSE Live logs buffer"
    )
    for label in (
        "component",
        "command_id",
        "client_order_id",
        "position_id",
        "instrument_id",
    ):
        assert label in core_table


def test_compiled_bundle_contains_core_logs_display() -> None:
    dist = APP_DIST.read_text(encoding="utf-8")

    assert "Core logs" in dist
    assert "fetchCoreLogs" in dist
    assert "No Nautilus core logs found" in dist

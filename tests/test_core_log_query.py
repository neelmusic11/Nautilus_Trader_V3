from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STRATEGIES_ROUTER = ROOT / "nui/manager/routers/strategies.py"


def _load_router_module():
    spec = importlib.util.spec_from_file_location("strategies_router_for_test", STRATEGIES_ROUTER)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_core_log_dir_resolves_from_overlay_label_and_volume(tmp_path: Path) -> None:
    module = _load_router_module()
    overlays = tmp_path / "strategies.d"
    logs_root = tmp_path / "logs"
    overlays.mkdir()
    (overlays / "s3.yml").write_text(
        """
services:
  s3:
    volumes:
      - ./logs/s3-machete-v8b:/app/logs:rw
    labels:
      nautilus.strategy_id: "s3_machete_v8b_binance_nt"
""",
    )

    path = module._resolve_core_log_dir(
        "s3_machete_v8b_binance_nt",
        logs_root=logs_root,
        overlays_dir=overlays,
    )

    assert path == logs_root / "s3-machete-v8b" / "nautilus"


def test_core_log_dir_uses_safe_fallback_without_overlay(tmp_path: Path) -> None:
    module = _load_router_module()

    path = module._resolve_core_log_dir(
        "my_strategy",
        logs_root=tmp_path / "logs",
        overlays_dir=tmp_path / "missing",
    )

    assert path == tmp_path / "logs" / "my_strategy" / "nautilus"


def test_read_core_json_logs_filters_structured_rows(tmp_path: Path) -> None:
    module = _load_router_module()
    log_dir = tmp_path / "nautilus"
    log_dir.mkdir()
    (log_dir / "strategy.json").write_text(
        "\n".join(
            [
                json.dumps({
                    "timestamp": "2026-08-05T01:00:00Z",
                    "level": "INFO",
                    "component": "RiskEngine",
                    "message": "event=order_denied client_order_id=NT-S8-1",
                }),
                json.dumps({
                    "timestamp": "2026-08-05T01:01:00Z",
                    "level": "INFO",
                    "component": "ExecEngine",
                    "message": "event=order_submitted client_order_id=NT-S8-2",
                }),
            ]
        )
        + "\n",
    )

    rows = module._read_core_json_logs(
        log_dir,
        limit=10,
        max_bytes=65536,
        filters={"component": "RiskEngine", "client_order_id": "NT-S8-1"},
    )

    assert rows == [
        {
            "timestamp": "2026-08-05T01:00:00Z",
            "level": "INFO",
            "component": "RiskEngine",
            "message": "event=order_denied client_order_id=NT-S8-1",
            "_file": "strategy.json",
        }
    ]


def test_core_log_component_filter_is_exact_for_json_rows(tmp_path: Path) -> None:
    module = _load_router_module()
    log_dir = tmp_path / "nautilus"
    log_dir.mkdir()
    (log_dir / "strategy.json").write_text(
        "\n".join(
            [
                json.dumps({
                    "level": "DEBUG",
                    "component": "MessageBus",
                    "message": "Added handler=<RiskEngine._handle_event>",
                }),
                json.dumps({
                    "level": "INFO",
                    "component": "RiskEngine",
                    "message": "TradingState is ACTIVE",
                }),
                "not-json component=RiskEngine message=raw fallback",
            ]
        )
        + "\n",
    )

    rows = module._read_core_json_logs(
        log_dir,
        limit=10,
        max_bytes=65536,
        filters={"component": "RiskEngine"},
    )

    assert [row["component"] for row in rows if "component" in row] == ["RiskEngine"]
    assert rows[-1]["raw"] == "not-json component=RiskEngine message=raw fallback"


def test_core_log_reader_redacts_sensitive_query_values(tmp_path: Path) -> None:
    module = _load_router_module()
    log_dir = tmp_path / "nautilus"
    log_dir.mkdir()
    (log_dir / "strategy.json").write_text(
        json.dumps({
            "level": "DEBUG",
            "component": "BinanceHttpClient",
            "message": "/fapi/v1/openOrders?timestamp=1&signature=secret-signature&apiKey=secret-key",
        })
        + "\n"
        + "raw url=/fapi/v1/openOrders?signature=raw-secret&X-MBX-APIKEY=raw-key\n",
    )

    rows = module._read_core_json_logs(
        log_dir,
        limit=10,
        max_bytes=65536,
        filters={},
    )

    rendered = json.dumps(rows)
    assert "secret-signature" not in rendered
    assert "secret-key" not in rendered
    assert "raw-secret" not in rendered
    assert "raw-key" not in rendered
    assert "signature=<redacted>" in rendered
    assert "apiKey=<redacted>" in rendered
    assert "X-MBX-APIKEY=<redacted>" in rendered


def test_core_log_reader_samples_head_and_tail_for_large_files(tmp_path: Path) -> None:
    module = _load_router_module()
    log_dir = tmp_path / "nautilus"
    log_dir.mkdir()
    head = json.dumps({
        "level": "INFO",
        "component": "RiskEngine",
        "message": "Set MAX_ORDER_SUBMIT_SAFETY_RATE: 50/s",
    })
    filler = "\n".join(
        json.dumps({
            "level": "INFO",
            "component": "BinanceWebSocketClient",
            "message": f"filler row {i} {'x' * 120}",
        })
        for i in range(80)
    )
    (log_dir / "strategy.json").write_text(head + "\n" + filler + "\n")

    rows = module._read_core_json_logs(
        log_dir,
        limit=10,
        max_bytes=1024,
        filters={"component": "RiskEngine"},
    )

    assert [row["component"] for row in rows] == ["RiskEngine"]
    assert rows[0]["message"] == "Set MAX_ORDER_SUBMIT_SAFETY_RATE: 50/s"


def test_core_log_reader_samples_multiple_rotated_files_within_budget(tmp_path: Path) -> None:
    module = _load_router_module()
    log_dir = tmp_path / "nautilus"
    log_dir.mkdir()
    older = log_dir / "strategy_001.json"
    newer = log_dir / "strategy_002.json"
    older.write_text(
        json.dumps({
            "level": "INFO",
            "component": "RiskEngine",
            "message": "READY",
        })
        + "\n"
        + "\n".join(
            json.dumps({
                "level": "INFO",
                "component": "ExecEngine",
                "message": f"older filler {i} {'x' * 120}",
            })
            for i in range(30)
        )
        + "\n",
    )
    newer.write_text(
        "\n".join(
            json.dumps({
                "level": "INFO",
                "component": "BinanceWebSocketClient",
                "message": f"newer filler {i} {'x' * 120}",
            })
            for i in range(80)
        )
        + "\n",
    )

    rows = module._read_core_json_logs(
        log_dir,
        limit=10,
        max_bytes=2048,
        filters={"component": "RiskEngine"},
    )

    assert [row["component"] for row in rows] == ["RiskEngine"]
    assert rows[0]["_file"] == "strategy_001.json"


def test_read_core_json_logs_bounds_limit_and_preserves_raw_lines(tmp_path: Path) -> None:
    module = _load_router_module()
    log_dir = tmp_path / "nautilus"
    log_dir.mkdir()
    (log_dir / "strategy.json").write_text(
        "not-json component=RiskEngine client_order_id=NT-S8-1\n"
        + json.dumps({"component": "RiskEngine", "message": "second"}) + "\n",
    )

    rows = module._read_core_json_logs(
        log_dir,
        limit=1,
        max_bytes=65536,
        filters={"component": "RiskEngine"},
    )

    assert rows == [
        {
            "component": "RiskEngine",
            "message": "second",
            "_file": "strategy.json",
        }
    ]

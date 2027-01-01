from __future__ import annotations

import importlib.util
import os
import re
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
STRATEGIES_DIR = Path(os.environ.get(
    "NT_V3_NS_STRATEGIES_DIR", ROOT.parent / "Nautilus_Strategies" / "strategies",
))
assert STRATEGIES_DIR.is_absolute() and STRATEGIES_DIR.name == "strategies"
STRATEGIES_ROOT = STRATEGIES_DIR.parent
RUNNER_PATH = STRATEGIES_ROOT / "strategies" / "run.py"

RISK_ENGINE_KEYS = {
    "max_order_submit_rate",
    "max_order_modify_rate",
    "max_notional_per_order",
    "max_order_submit_safety_rate",
    "throttle_exempt_reduce_only",
    "safety_backlog_warning_threshold",
    "safety_backlog_critical_threshold",
    "safety_backlog_max_threshold",
    "safety_backlog_block_non_safety_at_max",
}

DOCUMENTED_UPSTREAM_RISK_ENGINE_KEYS = {
    "bypass",
    "max_order_submit_rate",
    "max_order_modify_rate",
    "max_notional_per_order",
    "debug",
}

ACTIVE_STRATEGY_CONFIGS = [
    STRATEGIES_ROOT / "strategies/S3/S3_MacheteV8b_Binance/strategy_config.yaml",
    STRATEGIES_ROOT / "strategies/S4/S4_RalliV1_Binance/strategy_config.yaml",
    STRATEGIES_ROOT / "strategies/S5/S5_ElliotV5HO_30m_Binance/strategy_config.yaml",
    STRATEGIES_ROOT / "strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/at_v11_ho_nt_config.yaml",
    STRATEGIES_ROOT / "strategies/S8/S8_ElliotV5HO_5m_Binance/strategy_config.yaml",
    STRATEGIES_ROOT / "strategies/S11/S11_ns4dca_Binance/ns4dca_ctl_nt_config.yaml",
]


def _load_runner():
    spec = importlib.util.spec_from_file_location("nt_v3_runner_contract_module", RUNNER_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    sys.path.insert(0, str(STRATEGIES_ROOT))
    spec.loader.exec_module(module)
    return module


def test_risk_engine_source_uses_command_id_available_on_trading_commands():
    engine_source = (ROOT / "nautilus_core/nautilus_trader/risk/engine.pyx").read_text()

    assert "command.command_id" not in engine_source
    assert "command_id={command.id}" in engine_source


def test_submit_order_list_safety_lane_requires_every_leg_to_qualify():
    engine_source = (ROOT / "nautilus_core/nautilus_trader/risk/engine.pyx").read_text()
    match = re.search(
        r"cdef bint _is_safety_command.*?elif isinstance\(command, SubmitOrderList\):(?P<body>.*?)return has_order",
        engine_source,
        re.DOTALL,
    )

    assert match is not None
    body = match.group("body")
    assert "for order in command.order_list.orders:" in body
    assert "return False" in body


def test_non_safety_backlog_block_runs_before_safety_lane_enqueue():
    engine_source = (ROOT / "nautilus_core/nautilus_trader/risk/engine.pyx").read_text()

    block_idx = engine_source.index("Safety order-submit lane backlog at maximum")
    safety_send_idx = engine_source.index("self._order_submit_safety_throttler.send(command)")

    assert block_idx < safety_send_idx


def test_safety_backlog_thresholds_are_checked_after_safety_enqueue():
    engine_source = (ROOT / "nautilus_core/nautilus_trader/risk/engine.pyx").read_text()
    safety_block = engine_source[
        engine_source.index("if is_safety:"):
        engine_source.index("else:", engine_source.index("if is_safety:"))
    ]

    assert safety_block.index("self._order_submit_safety_throttler.send(command)") < safety_block.index(
        "self._handle_safety_backlog_thresholds(command)",
    )


def test_config_pxd_and_engine_share_safety_backlog_contract():
    config_source = (ROOT / "nautilus_core/nautilus_trader/risk/config.py").read_text()
    pxd_source = (ROOT / "nautilus_core/nautilus_trader/risk/engine.pxd").read_text()
    engine_source = (ROOT / "nautilus_core/nautilus_trader/risk/engine.pyx").read_text()

    for key in RISK_ENGINE_KEYS - {
        "max_order_submit_rate",
        "max_order_modify_rate",
        "max_notional_per_order",
    }:
        assert key in config_source
        assert key in engine_source

    for attr in [
        "_order_submit_safety_throttler",
        "_throttle_exempt_reduce_only",
        "_safety_backlog_warning_threshold",
        "_safety_backlog_critical_threshold",
        "_safety_backlog_max_threshold",
        "_safety_backlog_block_non_safety_at_max",
        "_handle_safety_backlog_thresholds",
        "_reset_safety_backlog_alerts",
    ]:
        assert attr in pxd_source
        assert attr in engine_source


def test_local_config_preserves_documented_upstream_risk_engine_surface():
    risk_config_source = (ROOT / "nautilus_core/nautilus_trader/risk/config.py").read_text()
    live_config_source = (ROOT / "nautilus_core/nautilus_trader/live/config.py").read_text()

    assert "class LiveRiskEngineConfig(RiskEngineConfig, frozen=True):" in live_config_source
    for key in DOCUMENTED_UPSTREAM_RISK_ENGINE_KEYS:
        assert re.search(rf"^\s+{key}:", risk_config_source, flags=re.MULTILINE)


def test_runner_live_contract_requires_all_active_safety_risk_keys():
    runner = _load_runner()

    assert set(runner._REQUIRED_LIVE_RISK_KEYS) >= RISK_ENGINE_KEYS
    assert set(runner._ALLOWED_RISK_ENGINE_KEYS) >= RISK_ENGINE_KEYS


@pytest.mark.parametrize("config_path", ACTIVE_STRATEGY_CONFIGS, ids=lambda p: p.parent.name)
def test_active_strategy_yaml_declares_full_safety_risk_contract(config_path):
    import yaml

    raw = yaml.safe_load(config_path.read_text())
    risk_engine = raw["nt"]["risk_engine"]

    missing = sorted(RISK_ENGINE_KEYS - set(risk_engine))
    assert missing == []
    assert risk_engine["bypass"] is False
    assert risk_engine["safety_backlog_warning_threshold"] < risk_engine["safety_backlog_critical_threshold"]
    assert risk_engine["safety_backlog_critical_threshold"] <= risk_engine["safety_backlog_max_threshold"]

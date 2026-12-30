"""PF2.1 tests for the strategy-neutral native NautilusTrader host seam."""

from __future__ import annotations

from dataclasses import replace
import importlib
import inspect

import pytest

try:
    native_host = importlib.import_module("ntv4.runtime.native_host")
except ModuleNotFoundError:
    native_host = None


requires_native_host = pytest.mark.skipif(
    native_host is None,
    reason="PF2.1 native host seam is not implemented yet",
)


def _symbols():
    assert native_host is not None
    return native_host


def test_native_host_module_exists() -> None:
    assert native_host is not None, "PF2.1 native host seam is not implemented"


def _identity():
    return _symbols().NativeSourceIdentity(
        strategy_id="S1_V1C",
        strategy_version="1.0.0",
        strategy_path="strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py",
        strategy_import_path="VisionDonchianV1C_NT:VisionDonchianV1C_NTStrategy",
        config_id="S1_V1C_CONFIG",
        config_path="strategies/S1/S1_VisionDonchian_Binance/s1_vd_nt_config.yaml",
        config_import_path="VisionDonchianV1C_NT:VisionDonchianV1C_NTConfig",
        config_sha256="1" * 64,
        source_commit="2" * 40,
        source_tree="3" * 40,
        source_sha256="4" * 64,
    )


def _config(
    *,
    mode=None,
    account_mode=None,
    account_type: str = "USDT_FUTURES",
    enable_live: bool = False,
    credential_ref: str | None = None,
    native_risk_bypass: bool = False,
    strategy_config: dict[str, object] | None = None,
):
    symbols = _symbols()
    mode = symbols.HostMode.LIVE if mode is None else mode
    account_mode = symbols.AccountMode.HEDGING if account_mode is None else account_mode
    return symbols.NativeHostConfig(
        identity=_identity(),
        account_uid="binance-s1-v1c",
        account_mode=account_mode,
        account_type=account_type,
        credential_version="binance-s1-v1c-2026-12-10",
        livenode_id="NTV4-S1-V1C-001",
        deployment_id="ntv4-s1-v1c-host",
        deployment_digest="5" * 64,
        accounting_epoch="2026-12-10T00:00:00Z",
        desired_state_owner="ntv4-manager",
        fencing_generation=1,
        mode=mode,
        instrument_ids=("BTCUSDT-PERP.BINANCE",),
        strategy_config=strategy_config or {"strategy_id": "S1_V1C"},
        credential_ref=credential_ref,
        enable_live=enable_live,
        native_risk_bypass=native_risk_bypass,
    )


@requires_native_host
def test_native_host_binds_the_frozen_native_engine_and_source_identity() -> None:
    config = _config()

    assert config.native_risk_bypass is False
    assert config.identity.strategy_path.endswith("VisionDonchianV1C_NT.py")
    assert config.identity.config_path.endswith("s1_vd_nt_config.yaml")
    assert config.identity.source_commit == "2" * 40
    assert config.identity.source_tree == "3" * 40
    assert config.identity.config_sha256 == "1" * 64
    assert config.identity.source_sha256 == "4" * 64
    assert _symbols().NATIVE_NAUTILUS_VERSION == "1.224.0"
    assert (
        _symbols().NATIVE_NAUTILUS_COMMIT == "076fe374f769ab65654aa5d472f8970ae47607eb"
    )


@requires_native_host
def test_native_host_rejects_risk_bypass_and_identity_drift() -> None:
    with pytest.raises(ValueError, match="native_risk_bypass"):
        _config(native_risk_bypass=True)

    with pytest.raises(ValueError, match="source_commit"):
        replace(_identity(), source_commit="not-a-git-object-id")

    drifted = replace(_identity(), config_sha256="f" * 64)
    assert drifted != _identity()


@requires_native_host
def test_disabled_live_boot_is_credential_free_and_does_not_build_a_node() -> None:
    receipt = _symbols().NativeHost(_config()).boot()

    assert receipt.status == "DISABLED"
    assert receipt.reason == "live_activation_disabled"
    assert receipt.credentials_contacted is False
    assert receipt.venue_io_started is False
    assert receipt.native_risk_bypass is False

    with pytest.raises(_symbols().NativeHostDisabled, match="disabled"):
        _symbols().NativeHost(_config()).build_live_node()


@requires_native_host
def test_backtest_and_live_paths_are_explicitly_separate() -> None:
    backtest = (
        _symbols()
        .NativeHost(
            _config(
                mode=_symbols().HostMode.BACKTEST,
                account_mode=_symbols().AccountMode.NETTING,
                account_type="SPOT",
            )
        )
        .backtest_plan()
    )

    assert backtest.mode is _symbols().HostMode.BACKTEST
    assert backtest.engine_path == "nautilus_trader.backtest.engine:BacktestEngine"
    assert backtest.risk_engine_path == "nautilus_trader.risk.engine:RiskEngine"
    assert backtest.native_risk_bypass is False
    assert backtest.venue_io_started is False

    with pytest.raises(ValueError, match="BACKTEST"):
        _symbols().NativeHost(_config()).backtest_plan()


@requires_native_host
def test_enabled_live_config_uses_import_identity_and_account_mode() -> None:
    pytest.importorskip(
        "nautilus_trader",
        reason="native config assembly requires the optional Nautilus package",
    )
    config = _config(
        enable_live=True,
        credential_ref="secret://binance/s1-v1c/current",
    )

    node_config = _symbols().NativeHost(config).build_live_node_config()
    strategy = node_config.strategies[0]

    assert strategy.strategy_path == config.identity.strategy_import_path
    assert strategy.config_path == config.identity.config_import_path
    assert strategy.config["oms_type"] == _symbols().AccountMode.HEDGING.value
    assert node_config.data_clients["BINANCE"].account_type.value == "USDT_FUTURES"
    assert node_config.exec_clients["BINANCE"].account_type.value == "USDT_FUTURES"


@requires_native_host
def test_live_assembly_is_native_only_and_never_owns_order_submission() -> None:
    source = inspect.getsource(native_host)

    for required in (
        "TradingNode",
        "TradingNodeConfig",
        "LiveExecEngineConfig",
        "BinanceLiveDataClientFactory",
        "BinanceLiveExecClientFactory",
        "RiskEngine",
    ):
        assert required in source

    for forbidden in (
        "nui",
        "requests",
        "httpx",
        "ccxt",
        "submit_order",
        "create_order",
    ):
        assert forbidden not in source.lower()

    host = _symbols().NativeHost(_config())
    assert not hasattr(host, "submit_order")
    assert not hasattr(host, "create_order")


@requires_native_host
def test_enabled_live_assembly_requires_a_secret_reference_but_never_contains_secret_bytes() -> (
    None
):
    with pytest.raises(ValueError, match="credential_ref"):
        replace(_config(), enable_live=True)

    config = _config(
        enable_live=True,
        credential_ref="secret://binance/s1-v1c/current",
    )
    assert config.credential_ref == "secret://binance/s1-v1c/current"
    assert "binance/s1-v1c/current" in config.credential_ref


def test_strategy_snapshot_is_detached_and_read_only():
    layers = [{"period": 20, "symbols": ["ALPHA", "BETA"]}]
    config = _config(strategy_config={"layers": layers})
    layers[0]["period"] = 99
    layers[0]["symbols"].clear()
    layers.append({"period": 100})
    frozen = config.strategy_config
    assert len(frozen["layers"]) == 1
    assert frozen["layers"][0]["period"] == 20
    assert tuple(frozen["layers"][0]["symbols"]) == ("ALPHA", "BETA")
    with pytest.raises(TypeError):
        frozen["layers"] = ()
    with pytest.raises(TypeError):
        frozen["layers"][0]["period"] = 1
    with pytest.raises(TypeError):
        frozen["layers"][0]["symbols"][0] = "changed"
    assert replace(config, fencing_generation=2).strategy_config == frozen


@pytest.mark.parametrize("field", [
    "api_key", "API_SECRET", "secret", "password", "Token", "apiKey", "api-secret",
    "private_key", "accessToken", "client_secret", "secretKey", "passphrase",
    "refresh_token", "api_secret_key", "api_passphrase", "api.secret",
])
def test_strategy_snapshot_checks_nested_credential_fields(field):
    with pytest.raises(ValueError, match="credential material") as exc:
        _config(strategy_config={"layers": [{"nested": {field: "synthetic-marker"}}]})
    assert "synthetic-marker" not in str(exc.value)


@pytest.mark.parametrize("value", [
    {1: False}, {"": True}, {" token ": None}, {1, 2}, bytearray(), object(),
    float("nan"), float("inf"),
])
def test_strategy_snapshot_rejects_ambiguous_values(value):
    with pytest.raises((ValueError, TypeError), match="strategy_config"):
        _config(strategy_config={"nested": value})


def test_strategy_snapshot_limits_repeated_alias_expansion():
    # A small input graph must not expand without bound during copying.
    tree = [0]
    for _ in range(16):
        tree = [tree, tree]
    with pytest.raises(ValueError, match="strategy_config"):
        _config(strategy_config={"nested": tree})


def test_strategy_snapshot_allows_small_shared_values():
    from decimal import Decimal
    from types import MappingProxyType

    data = {"limit": Decimal("1.2300")}
    shared = MappingProxyType(data)
    config = _config(strategy_config={"a": shared, "b": shared})
    data.clear()
    assert config.strategy_config["a"]["limit"] == Decimal("1.2300")
    assert config.strategy_config["b"]["limit"] == Decimal("1.2300")


def test_strategy_snapshot_rejects_cycles():
    items = []
    items.append(items)
    with pytest.raises(ValueError, match="strategy_config"):
        _config(strategy_config={"nested": items})


def test_strategy_snapshot_independent_native_config_copies():
    from decimal import Decimal

    pytest.importorskip("nautilus_trader")
    amount = Decimal("1.23000000000000000100")
    host = _symbols().NativeHost(_config(
        enable_live=True, credential_ref="secret://synthetic/reference",
        strategy_config={
            "layers": [{"period": 20, "enabled": False, "weight": 0.5, "amount": amount}],
        },
    ))
    first = host.build_live_node_config().strategies[0].config
    first["layers"][0]["period"] = 90
    first["layers"].clear()
    second = host.build_live_node_config().strategies[0].config
    layer, = second["layers"]
    assert layer == {"period": 20, "enabled": False, "weight": 0.5, "amount": amount}
    assert type(layer["period"]) is int and type(layer["weight"]) is float
    assert layer["enabled"] is False
    assert type(layer["amount"]) is Decimal and layer["amount"].as_tuple() == amount.as_tuple()
    assert second["oms_type"] == "HEDGING"
    assert host.config.strategy_config["layers"][0]["period"] == 20


@requires_native_host
def test_strategy_config_cannot_carry_credential_material() -> None:
    with pytest.raises(ValueError, match="credential material"):
        _config(strategy_config={"strategy_id": "S1_V1C", "api_secret": "raw"})


@requires_native_host
def test_unsupported_binance_account_mode_pair_is_rejected() -> None:
    with pytest.raises(ValueError, match="account_type/account_mode"):
        _config(account_mode=_symbols().AccountMode.NETTING)


@pytest.mark.parametrize("field,width", [
    ("source_commit", 40), ("source_tree", 40), ("config_sha256", 64),
    ("source_sha256", 64), ("deployment_digest", 64),
])
@pytest.mark.parametrize("placeholder", [True, False])
def test_host_reference_requires_nonzero_identity(field, width, placeholder):
    original = _config() if field == "deployment_digest" else _identity()
    before = getattr(original, field)
    candidate = "0" * (width - 1) + ("0" if placeholder else "1")
    if placeholder:
        with pytest.raises(ValueError, match=field):
            replace(original, **{field: candidate})
    else:
        updated = replace(original, **{field: candidate})
        assert getattr(updated, field) == candidate
    assert getattr(original, field) == before


@pytest.mark.parametrize("field", ["strategy_path", "config_path"])
@pytest.mark.parametrize("path", [
    ".", "./a.py", "/a.py", "dir//a.py", "dir/./a.py", "dir/../a.py",
    "dir/", "C:/a.py", "dir\\a.py", "a\nb.py",
])
def test_host_input_requires_literal_relative_path(field, path):
    with pytest.raises(ValueError, match=field):
        replace(_identity(), **{field: path})


@pytest.mark.parametrize("field", ["strategy_import_path", "config_import_path"])
@pytest.mark.parametrize("path", [
    "module", "module:a:b", "a..b:C", "a.:C", ".a:C", "a:b.c", "a b:C", "a:b c",
    "a\\b:C", "a:b/c", "a:", ":C",
])
def test_host_input_requires_one_module_and_class(field, path):
    with pytest.raises(ValueError, match=field):
        replace(_identity(), **{field: path})


@pytest.mark.parametrize("value", [" uid", "uid ", "uid\n", "a\x00b", "a\u200bb"])
def test_host_input_does_not_rewrite_identity(value):
    with pytest.raises(ValueError, match="account_uid"):
        replace(_config(), account_uid=value)
    with pytest.raises(ValueError, match="strategy_id"):
        replace(_identity(), strategy_id=value)


@pytest.mark.parametrize("values", [
    "XYZ", b"", {"X": 1}, {"X"}, iter(["X"]), ["X", "X"], (" Y",), ("X\nY",),
])
def test_host_input_requires_ordered_instruments(values):
    with pytest.raises(ValueError, match="instrument_ids"):
        replace(_config(), instrument_ids=values)


def test_host_input_preserves_exact_generic_references():
    identity = replace(
        _identity(), strategy_id="Δ-test", strategy_path="local tests/Δ.py",
        strategy_import_path="local_tests.Δ:Strategy",
    )
    values = ["Z.XEUR", "A.XEUR"]
    config = replace(_config(), identity=identity, instrument_ids=values)
    values.clear()
    assert config.instrument_ids == ("Z.XEUR", "A.XEUR")
    assert config.identity.strategy_id == "Δ-test"
    assert config.identity.strategy_path == "local tests/Δ.py"
    assert config.identity.strategy_import_path == "local_tests.Δ:Strategy"
    assert replace(config, instrument_ids=[]).instrument_ids == ()


@pytest.mark.parametrize("product,mode,instruments", [
    ("SPOT", "NETTING", ("BTCUSDT.BINANCE", "ETHBTC.BINANCE")),
    ("USDT_FUTURES", "HEDGING", ("BTCUSDT-PERP.BINANCE", "1000SHIBUSDT-PERP.BINANCE")),
])
def test_native_providers_load_only_bound_instruments(product, mode, instruments):
    pytest.importorskip("nautilus_trader")
    from nautilus_trader.model.identifiers import InstrumentId

    config = replace(
        _config(enable_live=True, credential_ref="secret://synthetic/fixture"),
        account_type=product, account_mode=mode, instrument_ids=instruments,
    )
    node = _symbols().NativeHost(config).build_live_node_config()
    expected = frozenset(InstrumentId.from_str(value) for value in instruments)
    for clients in (node.data_clients, node.exec_clients):
        provider = clients["BINANCE"].instrument_provider
        assert provider.load_all is False
        assert provider.load_ids == expected
        assert isinstance(provider.load_ids, frozenset)
    # Selecting instruments must not hide other account exposure at restart.
    assert node.exec_engine.reconciliation is True
    assert node.exec_engine.reconciliation_instrument_ids is None
    assert node.risk_engine.bypass is False


@pytest.mark.parametrize("product,instruments", [
    ("SPOT", ()),
    ("USDT_FUTURES", ()),
    ("SPOT", ("BTCUSDT-PERP.BINANCE",)),
    ("SPOT", ("BTCUSDT.BINANCE", "BTC/USDT.BINANCE")),
    ("SPOT", ("BTCUSDT_260327.BINANCE",)),
    ("SPOT", ("btcUSDT.BINANCE",)),
    ("SPOT", ("BTCUSDT.XEUR",)),
    ("USDT_FUTURES", ("BTCUSDT.BINANCE",)),
    ("USDT_FUTURES", ("BTCUSD-PERP.BINANCE",)),
    ("USDT_FUTURES", ("USDT-PERP.BINANCE",)),
    ("USDT_FUTURES", ("BTCUSDT-PERP.BINANCE", "BTCUSDT-PERP.OTHER")),
    ("USDT_FUTURES", ("BTCUSDT-PERP.binance",)),
    ("USDT_FUTURES", ("BTC USDT-PERP.BINANCE",)),
])
def test_native_providers_reject_unbound_instruments(product, instruments):
    pytest.importorskip("nautilus_trader")
    config = replace(
        _config(enable_live=True, credential_ref="secret://synthetic/fixture"),
        account_type=product, account_mode="NETTING" if product == "SPOT" else "HEDGING",
        instrument_ids=instruments,
    )
    with pytest.raises(ValueError, match="instrument_ids"):
        _symbols().NativeHost(config).build_live_node_config()

"""A disabled-by-default, native NautilusTrader V4 host seam.

This module assembles native configuration only after an explicit activation
decision. It owns no venue protocol, order path, account book, or risk model.
Those remain NautilusTrader responsibilities.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
import math
import re
from types import MappingProxyType
from typing import Any


NATIVE_NAUTILUS_VERSION = "1.224.0"
NATIVE_NAUTILUS_COMMIT = "076fe374f769ab65654aa5d472f8970ae47607eb"
NATIVE_EXECUTION_OWNER = "nautilus_trader"
NATIVE_RISK_ENGINE_PATH = "nautilus_trader.risk.engine:RiskEngine"

_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_SHA64 = re.compile(r"^[0-9a-f]{64}$")
_ACCOUNT_TYPES = frozenset({"SPOT", "USDT_FUTURES"})
_SECRET_CONFIG_KEYS = frozenset(
    {
        "apikey", "apisecret", "password", "secret", "token",
        "privatekey", "accesstoken", "clientsecret", "secretkey", "passphrase",
        "refreshtoken", "apisecretkey", "apipassphrase",
    }
)


def _freeze_config(value: Any) -> Any:
    """Bound expanded work as well as depth: YAML aliases can share subtrees."""
    remaining = 100_000

    def snapshot(value: Any, depth: int) -> Any:
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            raise ValueError("strategy_config exceeds expanded size limit")
        if depth > 64:
            raise ValueError("strategy_config is cyclic or too deep")
        if value is None or type(value) in (str, int, bool):
            return value
        if type(value) is float and math.isfinite(value):
            return value
        if type(value) is Decimal and value.is_finite():
            return value
        if type(value) in (list, tuple):
            return tuple(snapshot(item, depth + 1) for item in value)
        if type(value) in (dict, MappingProxyType):
            frozen = {}
            for key, item in value.items():
                if type(key) is not str or not key or key != key.strip():
                    raise ValueError("invalid strategy_config field")
                if re.sub(r"[-._\s]", "", key.casefold()) in _SECRET_CONFIG_KEYS:
                    raise ValueError("strategy_config cannot contain credential material")
                frozen[key] = snapshot(item, depth + 1)
            return MappingProxyType(frozen)
        raise TypeError("unsupported strategy_config value")

    return snapshot(value, 0)


def _native_config_copy(value: Any) -> Any:
    """Native configuration owns fresh, plain containers on every assembly."""
    if type(value) is MappingProxyType:
        return {key: _native_config_copy(item) for key, item in value.items()}
    if type(value) is tuple:
        return [_native_config_copy(item) for item in value]
    return value


class HostMode(str, Enum):
    """Execution mode with deliberately separate live and backtest paths."""

    BACKTEST = "BACKTEST"
    LIVE = "LIVE"


class AccountMode(str, Enum):
    """Native order-management mode required by the account binding."""

    HEDGING = "HEDGING"
    NETTING = "NETTING"


_SUPPORTED_ACCOUNT_BINDINGS = frozenset(
    {
        ("USDT_FUTURES", AccountMode.HEDGING),
        ("SPOT", AccountMode.NETTING),
    }
)


class NativeHostDisabled(RuntimeError):
    """Raised when an effect-bearing native host path is not enabled."""


def _required_text(value: object, field_name: str) -> str:
    if type(value) is not str or not value or not value.isprintable() or value != value.strip():
        raise ValueError(f"{field_name} must be non-empty, printable and unpadded")
    return value


def _relative_path(value: object, field_name: str) -> str:
    path = _required_text(value, field_name)
    # Inspect the original spelling before any path normalization.
    if "\\" in path or ":" in path or any(p in {"", ".", ".."} for p in path.split("/")):
        raise ValueError(f"{field_name} must be a relative source path")
    return path


def _import_path(value: object, field_name: str) -> str:
    path = _required_text(value, field_name)
    # Dotted module and one class token, without attempting an import.
    if not re.fullmatch(r"[^.:/\\\s]+(?:\.[^.:/\\\s]+)*:[^.:/\\\s]+", path):
        raise ValueError(f"{field_name} must be a module:Class import path")
    return path


def _git_object_id(value: object, field_name: str) -> str:
    value = _required_text(value, field_name)
    if not _SHA40.fullmatch(value) or value == "0" * 40:
        raise ValueError(f"{field_name} must be a nonzero lowercase 40-character Git object ID")
    return value


def _sha256(value: object, field_name: str) -> str:
    value = _required_text(value, field_name)
    if not _SHA64.fullmatch(value) or value == "0" * 64:
        raise ValueError(f"{field_name} must be a nonzero lowercase 64-character SHA-256")
    return value


@dataclass(frozen=True, slots=True)
class NativeSourceIdentity:
    """The exact strategy executable and configuration binding."""

    strategy_id: str
    strategy_version: str
    strategy_path: str
    strategy_import_path: str
    config_id: str
    config_path: str
    config_import_path: str
    config_sha256: str
    source_commit: str
    source_tree: str
    source_sha256: str

    def __post_init__(self) -> None:
        for field_name in ("strategy_id", "strategy_version", "config_id"):
            _required_text(getattr(self, field_name), field_name)
        _relative_path(self.strategy_path, "strategy_path")
        _import_path(self.strategy_import_path, "strategy_import_path")
        _relative_path(self.config_path, "config_path")
        _import_path(self.config_import_path, "config_import_path")
        _sha256(self.config_sha256, "config_sha256")
        _git_object_id(self.source_commit, "source_commit")
        _git_object_id(self.source_tree, "source_tree")
        _sha256(self.source_sha256, "source_sha256")


@dataclass(frozen=True, slots=True)
class NativeHostConfig:
    """Immutable account, deployment, epoch, and native-host identity."""

    identity: NativeSourceIdentity
    account_uid: str
    account_mode: AccountMode
    account_type: str
    credential_version: str
    livenode_id: str
    deployment_id: str
    deployment_digest: str
    accounting_epoch: str
    desired_state_owner: str
    fencing_generation: int
    mode: HostMode
    instrument_ids: tuple[str, ...] = ()
    strategy_config: Mapping[str, Any] = field(default_factory=dict)
    credential_ref: str | None = None
    enable_live: bool = False
    native_risk_bypass: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.identity, NativeSourceIdentity):
            raise TypeError("identity must be NativeSourceIdentity")
        try:
            mode = self.mode if isinstance(self.mode, HostMode) else HostMode(self.mode)
        except (TypeError, ValueError) as exc:
            raise ValueError("mode must be BACKTEST or LIVE") from exc
        object.__setattr__(self, "mode", mode)
        try:
            account_mode = (
                self.account_mode
                if isinstance(self.account_mode, AccountMode)
                else AccountMode(self.account_mode)
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("account_mode must be HEDGING or NETTING") from exc
        object.__setattr__(self, "account_mode", account_mode)
        for field_name in (
            "account_uid",
            "credential_version",
            "livenode_id",
            "deployment_id",
            "accounting_epoch",
            "desired_state_owner",
        ):
            _required_text(getattr(self, field_name), field_name)
        if self.account_type not in _ACCOUNT_TYPES:
            raise ValueError("account_type must be SPOT or USDT_FUTURES")
        if (self.account_type, self.account_mode) not in _SUPPORTED_ACCOUNT_BINDINGS:
            raise ValueError("unsupported account_type/account_mode binding")
        _sha256(self.deployment_digest, "deployment_digest")
        if type(self.fencing_generation) is not int or self.fencing_generation < 1:
            raise ValueError("fencing_generation must be a positive integer")
        if type(self.native_risk_bypass) is not bool:
            raise TypeError("native_risk_bypass must be bool")
        if self.native_risk_bypass:
            raise ValueError("native_risk_bypass must remain false")
        if type(self.instrument_ids) not in (list, tuple):
            raise ValueError("instrument_ids must be a list or tuple")
        instruments = tuple(
            _required_text(value, "instrument_ids entry")
            for value in self.instrument_ids
        )
        if len(set(instruments)) != len(instruments):
            raise ValueError("instrument_ids must be unique")
        object.__setattr__(self, "instrument_ids", instruments)
        if type(self.strategy_config) not in (dict, MappingProxyType):
            raise TypeError("strategy_config must be a mapping")
        object.__setattr__(self, "strategy_config", _freeze_config(self.strategy_config))
        if self.credential_ref is not None:
            credential_ref = _required_text(self.credential_ref, "credential_ref")
            if not credential_ref.startswith("secret://"):
                raise ValueError("credential_ref must be an opaque secret:// reference")
            object.__setattr__(self, "credential_ref", credential_ref)
        if type(self.enable_live) is not bool:
            raise TypeError("enable_live must be bool")
        if self.mode is HostMode.BACKTEST and (self.enable_live or self.credential_ref):
            raise ValueError("BACKTEST cannot enable live execution or credentials")
        if self.enable_live and self.mode is not HostMode.LIVE:
            raise ValueError("enable_live requires LIVE mode")
        if self.enable_live and self.credential_ref is None:
            raise ValueError(
                "credential_ref is required when live activation is enabled"
            )


@dataclass(frozen=True, slots=True)
class NativeBootReceipt:
    """Effect boundary evidence returned by the disabled boot path."""

    status: str
    reason: str
    credentials_contacted: bool
    venue_io_started: bool
    native_risk_bypass: bool


@dataclass(frozen=True, slots=True)
class BacktestHostPlan:
    """A native backtest plan; it cannot be used as a live node config."""

    mode: HostMode
    engine_path: str
    risk_engine_path: str
    native_risk_bypass: bool
    venue_io_started: bool


class NativeHost:
    """Owns only native assembly and effect-boundary checks."""

    def __init__(self, config: NativeHostConfig) -> None:
        if not isinstance(config, NativeHostConfig):
            raise TypeError("config must be NativeHostConfig")
        self.config = config

    def boot(self) -> NativeBootReceipt:
        """Return an isolated boot receipt without contacting credentials or venues."""
        if self.config.mode is HostMode.LIVE and not self.config.enable_live:
            return NativeBootReceipt(
                status="DISABLED",
                reason="live_activation_disabled",
                credentials_contacted=False,
                venue_io_started=False,
                native_risk_bypass=False,
            )
        if self.config.mode is HostMode.BACKTEST:
            return NativeBootReceipt(
                status="BACKTEST_READY",
                reason="native_backtest_plan_only",
                credentials_contacted=False,
                venue_io_started=False,
                native_risk_bypass=False,
            )
        return NativeBootReceipt(
            status="LIVE_READY_TO_ASSEMBLE",
            reason="explicit_activation_reference_present",
            credentials_contacted=False,
            venue_io_started=False,
            native_risk_bypass=False,
        )

    def backtest_plan(self) -> BacktestHostPlan:
        """Describe the native backtest path without creating a live node."""
        if self.config.mode is not HostMode.BACKTEST:
            raise ValueError("backtest_plan requires BACKTEST mode")
        return BacktestHostPlan(
            mode=HostMode.BACKTEST,
            engine_path="nautilus_trader.backtest.engine:BacktestEngine",
            risk_engine_path=NATIVE_RISK_ENGINE_PATH,
            native_risk_bypass=False,
            venue_io_started=False,
        )

    def build_live_node_config(self) -> Any:
        """Assemble native live config; no clients are built or started here."""
        self._require_live_activation()

        from nautilus_trader.adapters.binance import BINANCE
        from nautilus_trader.adapters.binance import BinanceAccountType
        from nautilus_trader.adapters.binance import BinanceDataClientConfig
        from nautilus_trader.adapters.binance import BinanceExecClientConfig
        from nautilus_trader.adapters.binance.common.enums import BinanceEnvironment
        from nautilus_trader.config import ImportableStrategyConfig
        from nautilus_trader.config import InstrumentProviderConfig
        from nautilus_trader.config import LiveExecEngineConfig
        from nautilus_trader.config import LiveRiskEngineConfig
        from nautilus_trader.config import TradingNodeConfig
        from nautilus_trader.model.identifiers import InstrumentId
        from nautilus_trader.model.identifiers import TraderId

        account_type = BinanceAccountType[self.config.account_type]
        # Reject aliases before the adapter can normalize them. These are the
        # launch product spellings, not proof of listing or trading authority.
        pattern = (
            r"[A-Z0-9]+\.BINANCE"
            if account_type is BinanceAccountType.SPOT
            else r"[A-Z0-9]+USDT-PERP\.BINANCE"
        )
        instruments = self.config.instrument_ids
        if not instruments or any(not re.fullmatch(pattern, value) for value in instruments):
            raise ValueError("instrument_ids must be explicit Binance IDs for this product")
        provider = InstrumentProviderConfig(
            load_all=False,
            load_ids=frozenset(InstrumentId.from_str(value) for value in instruments),
        )
        strategy_values = _native_config_copy(self.config.strategy_config)
        configured_oms_type = strategy_values.get("oms_type")
        if (
            configured_oms_type is not None
            and configured_oms_type != self.config.account_mode.value
        ):
            raise ValueError("strategy_config oms_type does not match account_mode")
        strategy_values["oms_type"] = self.config.account_mode.value
        strategy = ImportableStrategyConfig(
            strategy_path=self.config.identity.strategy_import_path,
            config_path=self.config.identity.config_import_path,
            config=strategy_values,
        )
        data_config = BinanceDataClientConfig(
            instrument_provider=provider,
            api_key=None,
            api_secret=None,
            account_type=account_type,
            environment=BinanceEnvironment.LIVE,
        )
        exec_config = BinanceExecClientConfig(
            instrument_provider=provider,
            api_key=None,
            api_secret=None,
            account_type=account_type,
            environment=BinanceEnvironment.LIVE,
        )
        return TradingNodeConfig(
            trader_id=TraderId(self.config.livenode_id),
            strategies=[strategy],
            data_clients={BINANCE: data_config},
            exec_clients={BINANCE: exec_config},
            exec_engine=LiveExecEngineConfig(reconciliation=True),
            risk_engine=LiveRiskEngineConfig(),
        )

    def build_live_node(self) -> Any:
        """Create the native node and register only Nautilus Binance factories."""
        self._require_live_activation()

        from nautilus_trader.adapters.binance import BINANCE
        from nautilus_trader.adapters.binance import BinanceLiveDataClientFactory
        from nautilus_trader.adapters.binance import BinanceLiveExecClientFactory
        from nautilus_trader.live.node import TradingNode

        node = TradingNode(config=self.build_live_node_config())
        node.add_data_client_factory(BINANCE, BinanceLiveDataClientFactory)
        node.add_exec_client_factory(BINANCE, BinanceLiveExecClientFactory)
        return node

    def _require_live_activation(self) -> None:
        if self.config.mode is not HostMode.LIVE:
            raise ValueError("live assembly requires LIVE mode")
        if not self.config.enable_live:
            raise NativeHostDisabled("live host activation is disabled")

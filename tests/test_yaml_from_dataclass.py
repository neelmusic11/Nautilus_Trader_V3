"""B.1.T3 — yaml_from_dataclass helper tests.

Behavioural per `feedback_test_gates_must_be_behavioral.md`: each test
constructs a real msgspec.Struct subclass, calls the helper, and
asserts the runtime behaviour. No AST inspection of the helper code;
the contract is what the helper RETURNS, not how it's written.

Per the B.0.2 post-mortem (revert NS PR #18): unit tests that use
input shapes matching the implementation's mental model can validate
the model rather than the contract. This suite is built to fail
when:
  - msgspec.Struct API changes
  - a non-msgspec class is accepted
  - required fields are silently filled with None
  - tuple/set/dict coercion regresses
  - the diff helper conflates ordering vs value drift
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import msgspec

from nui.sdk.yaml_from_dataclass import (
    REQUIRED,
    dataclass_to_yaml_dict,
    diff_dataclass_vs_yaml,
    is_msgspec_struct,
)


# ─────────────────────────────────────────────────────────────────────────────
# Test fixtures — small msgspec.Struct classes for each shape
# ─────────────────────────────────────────────────────────────────────────────

class _Empty(msgspec.Struct, frozen=True):
    pass


class _Scalars(msgspec.Struct, frozen=True):
    name: str = "demo"
    count: int = 42
    rate: float = 0.005
    enabled: bool = True
    optional_str: str | None = None


class _Collections(msgspec.Struct, frozen=True):
    universe: tuple[str, ...] = ()
    pair_map: dict[str, str] = {}
    blacklist: frozenset[str] = frozenset({"LUNA", "USTC", "BNB"})
    plain_list: list[int] = []


class _RequiredAndOptional(msgspec.Struct, frozen=True):
    # msgspec requires required fields to come BEFORE optional fields.
    required_id: str
    required_count: int
    optional_name: str = "default_name"


class _Nested(msgspec.Struct, frozen=True):
    weights: tuple[tuple[str, float], ...] = ()
    settings: dict[str, dict[str, int]] = {}


# ─────────────────────────────────────────────────────────────────────────────
# is_msgspec_struct
# ─────────────────────────────────────────────────────────────────────────────

def test_is_msgspec_struct_true_for_subclass() -> None:
    assert is_msgspec_struct(_Empty) is True
    assert is_msgspec_struct(_Scalars) is True


def test_is_msgspec_struct_false_for_plain_class() -> None:
    class _Plain:
        pass
    assert is_msgspec_struct(_Plain) is False


def test_is_msgspec_struct_false_for_instance() -> None:
    """Only classes, not instances. Catches callers who pass cls() by mistake."""
    assert is_msgspec_struct(_Scalars()) is False


def test_is_msgspec_struct_false_for_dataclass() -> None:
    """A plain @dataclass class doesn't have __struct_fields__."""
    from dataclasses import dataclass

    @dataclass
    class _DC:
        x: int = 1
    assert is_msgspec_struct(_DC) is False


# ─────────────────────────────────────────────────────────────────────────────
# dataclass_to_yaml_dict — happy path
# ─────────────────────────────────────────────────────────────────────────────

def test_empty_struct_returns_empty_dict() -> None:
    assert dataclass_to_yaml_dict(_Empty) == {}


def test_scalar_defaults_pass_through() -> None:
    out = dataclass_to_yaml_dict(_Scalars)
    assert out == {
        "name": "demo",
        "count": 42,
        "rate": 0.005,
        "enabled": True,
        "optional_str": None,
    }


def test_field_order_matches_declaration_order() -> None:
    """YAML diffs are easier to read when keys are in declaration order.
    msgspec.Struct __struct_fields__ preserves this; helper must too."""
    out = dataclass_to_yaml_dict(_Scalars)
    assert list(out.keys()) == ["name", "count", "rate", "enabled", "optional_str"]


# ─────────────────────────────────────────────────────────────────────────────
# Type coercion
# ─────────────────────────────────────────────────────────────────────────────

def test_tuples_become_lists() -> None:
    """YAML reads back into lists, so emit lists. The strategy config
    declares `tuple[str, ...]` but msgspec accepts a list at load time."""
    out = dataclass_to_yaml_dict(_Collections)
    assert out["universe"] == []
    assert isinstance(out["universe"], list)


def test_frozensets_become_sorted_lists() -> None:
    """Deterministic ordering for reproducible YAML output. A reorder
    of frozenset literal sources would otherwise produce gratuitous
    YAML diffs."""
    out = dataclass_to_yaml_dict(_Collections)
    assert out["blacklist"] == ["BNB", "LUNA", "USTC"]


def test_dicts_pass_through_as_dicts() -> None:
    out = dataclass_to_yaml_dict(_Collections)
    assert out["pair_map"] == {}
    assert isinstance(out["pair_map"], dict)


def test_plain_lists_stay_lists() -> None:
    out = dataclass_to_yaml_dict(_Collections)
    assert out["plain_list"] == []


def test_nested_tuples_recursively_coerced() -> None:
    """tuple-of-tuples → list-of-lists, not list-of-tuples."""
    class _C(msgspec.Struct, frozen=True):
        pairs: tuple[tuple[str, float], ...] = (
            ("BTC", 0.5),
            ("ETH", 0.3),
        )
    out = dataclass_to_yaml_dict(_C)
    assert out["pairs"] == [["BTC", 0.5], ["ETH", 0.3]]
    assert all(isinstance(p, list) for p in out["pairs"])


def test_unexpected_type_coerces_to_str_with_warning(caplog) -> None:
    """A datetime / pathlib.Path / custom object as a default would
    surface a warning. The default is stringified so YAML serializes
    cleanly."""
    from datetime import date

    class _C(msgspec.Struct, frozen=True):
        seed_date: date = date(2026, 1, 1)
    with caplog.at_level("WARNING", logger="nui.sdk.yaml_from_dataclass"):
        out = dataclass_to_yaml_dict(_C)
    assert out["seed_date"] == "2026-01-01"
    assert any(
        "coercing" in r.getMessage() and "date" in r.getMessage()
        for r in caplog.records
    )


# ─────────────────────────────────────────────────────────────────────────────
# Required fields (no default)
# ─────────────────────────────────────────────────────────────────────────────

def test_required_field_marked_with_sentinel() -> None:
    """Fields without a default must NOT silently become None — that
    would cause the YAML to write None for a required field and the
    runtime to accept it. Mark explicitly so a serializer can emit
    a comment or fail loud."""
    out = dataclass_to_yaml_dict(_RequiredAndOptional)
    assert out["required_id"] == REQUIRED
    assert out["required_count"] == REQUIRED
    assert out["optional_name"] == "default_name"


def test_required_sentinel_is_a_known_string() -> None:
    """REQUIRED is a string with a recognizable marker so a YAML
    serializer can either render it as a comment or substitute a
    placeholder. The exact text is part of the API."""
    assert isinstance(REQUIRED, str)
    assert "REQUIRED" in REQUIRED


def test_only_optional_fields_when_all_have_defaults() -> None:
    """No REQUIRED sentinels when every field has a default."""
    out = dataclass_to_yaml_dict(_Scalars)
    assert REQUIRED not in out.values()


# ─────────────────────────────────────────────────────────────────────────────
# Input validation
# ─────────────────────────────────────────────────────────────────────────────

def test_rejects_non_struct_class() -> None:
    """A plain Python class with no __struct_fields__ must loud-fail."""
    class _Plain:
        pass
    with pytest.raises(TypeError, match="msgspec.Struct"):
        dataclass_to_yaml_dict(_Plain)


def test_rejects_struct_instance() -> None:
    """Passing an instance instead of the class is a common typo;
    catch it loud."""
    with pytest.raises(TypeError, match="msgspec.Struct"):
        dataclass_to_yaml_dict(_Scalars())


def test_rejects_dataclass_class() -> None:
    """A stdlib @dataclass has different introspection (dataclasses.
    fields). The helper must not accept it and silently fail."""
    from dataclasses import dataclass

    @dataclass
    class _DC:
        x: int = 1
    with pytest.raises(TypeError, match="msgspec.Struct"):
        dataclass_to_yaml_dict(_DC)


# ─────────────────────────────────────────────────────────────────────────────
# diff_dataclass_vs_yaml — drift detection
# ─────────────────────────────────────────────────────────────────────────────

def test_diff_empty_when_yaml_matches_dataclass() -> None:
    """The happy path — a freshly-generated YAML should diff clean
    against the dataclass it came from."""
    expected = dataclass_to_yaml_dict(_Scalars)
    diff = diff_dataclass_vs_yaml(_Scalars, expected)
    assert diff == {}


def test_diff_catches_missing_yaml_field() -> None:
    """The dataclass adds a new field but nobody updated the YAML."""
    yaml_dict = {
        "name": "demo",
        "count": 42,
        "rate": 0.005,
        # "enabled" missing
        "optional_str": None,
    }
    diff = diff_dataclass_vs_yaml(_Scalars, yaml_dict)
    assert "enabled" in diff
    assert diff["enabled"][0] == "missing_in_yaml"
    assert diff["enabled"][1] is True  # dataclass default


def test_diff_catches_extra_yaml_field() -> None:
    """The YAML has a key the dataclass doesn't declare — a typo or
    a leftover from a removed feature. forbid_unknown_fields=True
    would catch it at load time, but the lint catches it pre-merge."""
    yaml_dict = {
        "name": "demo",
        "count": 42,
        "rate": 0.005,
        "enabled": True,
        "optional_str": None,
        "stale_knob": "ghost",  # extra
    }
    diff = diff_dataclass_vs_yaml(_Scalars, yaml_dict)
    assert "stale_knob" in diff
    assert diff["stale_knob"][0] == "extra_in_yaml"
    assert diff["stale_knob"][2] == "ghost"


def test_diff_catches_value_mismatch() -> None:
    """Most common drift: someone updated the YAML default but not the
    dataclass (or vice versa)."""
    yaml_dict = {
        "name": "demo",
        "count": 99,  # dataclass says 42
        "rate": 0.005,
        "enabled": True,
        "optional_str": None,
    }
    diff = diff_dataclass_vs_yaml(_Scalars, yaml_dict)
    assert "count" in diff
    assert diff["count"] == ("value_mismatch", 42, 99)


def test_diff_treats_required_field_as_yaml_authoritative() -> None:
    """A REQUIRED field in the dataclass means the YAML supplies the
    value. The YAML having a value is correct behaviour, not drift."""
    yaml_dict = {
        "required_id": "S99",
        "required_count": 10,
        "optional_name": "default_name",
    }
    diff = diff_dataclass_vs_yaml(_RequiredAndOptional, yaml_dict)
    assert diff == {}


def test_diff_ignore_keys_skips_runner_fields() -> None:
    """The runner-level keys (strategy_path, nt, symbol_map) are not
    in the dataclass. They MUST not appear as 'extra_in_yaml' drift."""
    yaml_dict = {
        "name": "demo",
        "count": 42,
        "rate": 0.005,
        "enabled": True,
        "optional_str": None,
        "strategy_path": "Demo:DemoStrategy",  # runner
        "nt": {"oms_type": "HEDGING"},
        "symbol_map": {"PEPE": "1000PEPE"},
    }
    diff = diff_dataclass_vs_yaml(
        _Scalars, yaml_dict,
        ignore_keys=frozenset({"strategy_path", "nt", "symbol_map"}),
    )
    assert diff == {}


# ─────────────────────────────────────────────────────────────────────────────
# Round-trip with the real DemoStrategyConfig (integration smoke)
# ─────────────────────────────────────────────────────────────────────────────

def test_demo_strategy_config_extracts_field_set(monkeypatch) -> None:
    """Smoke test against the actual fleet's demo strategy config.
    Doesn't assert specific values (those drift legitimately as the
    template evolves); asserts the helper extracts a non-trivial
    field set without raising."""
    NS_REPO = Path("/home/neelesh/Nautilus_Strategies")
    if not (NS_REPO / "strategies" / "demo_strategy").is_dir():
        pytest.skip("Nautilus_Strategies/strategies/demo_strategy not on this host")

    monkeypatch.syspath_prepend(str(NS_REPO))
    monkeypatch.syspath_prepend(str(NS_REPO / "strategies" / "demo_strategy"))
    try:
        import importlib
        mod = importlib.import_module("DemoStrategy_NT")
    except ImportError as exc:
        pytest.skip(
            f"DemoStrategy_NT not importable from this host: {exc}. "
            "Helper has been tested against synthetic structs above."
        )

    DemoStrategyConfig = getattr(mod, "DemoStrategyConfig", None)
    if DemoStrategyConfig is None:
        pytest.skip("DemoStrategyConfig not in DemoStrategy_NT module")

    out = dataclass_to_yaml_dict(DemoStrategyConfig)
    # Non-trivial field set
    assert len(out) > 5, f"expected > 5 fields, got {len(out)}: {list(out.keys())}"
    # Has at least the documented canonical fields
    for canonical_field in ("universe", "venue", "initial_equity", "dry_run"):
        assert canonical_field in out, (
            f"DemoStrategyConfig must declare {canonical_field}; got fields: "
            f"{list(out.keys())[:20]}"
        )

"""B.1.T3 — yaml_from_dataclass helper tests.

Behavioural per `feedback_test_gates_must_be_behavioral.md`: each test
constructs a real msgspec.Struct subclass, calls the helper, and
asserts the runtime behaviour. No AST inspection.

Coverage includes the 19-finding adversarial audit follow-ups:
  - bool/int silent collision in diff equality (#1, #11)
  - REQUIRED sentinel as singleton, not string-comparable (#3)
  - kw_only=True alignment (#5)
  - yaml_dict None / non-Mapping rejected loud (#6)
  - smoke test against real YAML, not just dataclass shape (#8)
  - one-sided ignore_keys (#9)
  - float epsilon (#10)
  - Enum / Path / Decimal coercion (#4)
  - round-trip via yaml.safe_dump+load (#7)
"""
from __future__ import annotations

import enum
import importlib.util
import logging
import pathlib
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import msgspec

from nui.sdk.yaml_from_dataclass import (
    REQUIRED,
    STATUS_EXTRA_IN_YAML,
    STATUS_MISSING_IN_YAML,
    STATUS_MISSING_REQUIRED_IN_YAML,
    STATUS_REQUIRED_NOT_FILLED,
    STATUS_VALUE_MISMATCH,
    dataclass_to_yaml_dict,
    diff_dataclass_vs_yaml,
    format_diff,
    is_msgspec_struct,
    to_yaml_serializable,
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
    # Positional msgspec.Struct requires non-default before default.
    required_id: str
    required_count: int
    optional_name: str = "default_name"


class _Nested(msgspec.Struct, frozen=True):
    weights: tuple[tuple[str, float], ...] = ()
    settings: dict[str, dict[str, int]] = {}


class _KwOnly(msgspec.Struct, kw_only=True, frozen=True):
    """kw_only=True is what nautilus_trader.config.StrategyConfig uses.
    Required and optional fields can interleave."""
    required_first: str
    optional_with_default: int = 42
    required_third: bool
    optional_fourth: float = 0.5


class _Mode(enum.Enum):
    DEMO = "demo"
    LIVE = "live"


class _IntMode(enum.IntEnum):
    OFF = 0
    ON = 1


class _WithEnum(msgspec.Struct, frozen=True):
    mode: _Mode = _Mode.DEMO
    flag: _IntMode = _IntMode.ON


class _WithPath(msgspec.Struct, frozen=True):
    db_path: pathlib.PurePosixPath = pathlib.PurePosixPath("/var/lib/data.db")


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
    assert is_msgspec_struct(_Scalars()) is False


def test_is_msgspec_struct_false_for_dataclass() -> None:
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


def test_scalar_types_preserved_not_just_equal() -> None:
    """Audit finding #11: `True == 1` is True in Python. The helper
    must preserve types so downstream diff comparisons can distinguish
    them. Identity check on bool is the load-bearing assertion."""
    out = dataclass_to_yaml_dict(_Scalars)
    assert out["enabled"] is True  # not 1
    assert type(out["count"]) is int  # not bool
    assert type(out["rate"]) is float  # not int


def test_field_order_matches_declaration_order() -> None:
    out = dataclass_to_yaml_dict(_Scalars)
    assert list(out.keys()) == ["name", "count", "rate", "enabled", "optional_str"]


# ─────────────────────────────────────────────────────────────────────────────
# Type coercion
# ─────────────────────────────────────────────────────────────────────────────

def test_tuples_become_lists() -> None:
    out = dataclass_to_yaml_dict(_Collections)
    assert out["universe"] == []
    assert isinstance(out["universe"], list)


def test_frozensets_become_sorted_lists() -> None:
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
    class _C(msgspec.Struct, frozen=True):
        pairs: tuple[tuple[str, float], ...] = (
            ("BTC", 0.5),
            ("ETH", 0.3),
        )
    out = dataclass_to_yaml_dict(_C)
    assert out["pairs"] == [["BTC", 0.5], ["ETH", 0.3]]
    assert all(isinstance(p, list) for p in out["pairs"])


def test_enum_default_uses_value_not_repr() -> None:
    """Audit #4: Enum is a likely real-world default. Strategy configs
    in the fleet use mode strings (BinanceMarginType, etc.) that may
    become Enums during Phase B mixin retrofits. Helper must extract
    the underlying primitive value."""
    out = dataclass_to_yaml_dict(_WithEnum)
    assert out["mode"] == "demo"  # _Mode.DEMO.value
    assert out["flag"] == 1  # _IntMode.ON.value
    # NOT "_Mode.DEMO" / "<_Mode.DEMO: 'demo'>"
    assert "_Mode" not in str(out["mode"])


def test_intenum_treated_as_enum_not_int() -> None:
    """IntEnum is also int — the Enum branch must come BEFORE the
    scalar branch in _coerce_value or IntEnum would be passed through
    as the IntEnum instance (which yaml would serialize as the int but
    confusingly — better to strip to the primitive at this layer)."""
    out = dataclass_to_yaml_dict(_WithEnum)
    assert type(out["flag"]) is int
    # The value MUST equal the underlying int, NOT the Enum identity
    assert out["flag"] == 1


def test_pathlib_path_default_serializes_as_str() -> None:
    out = dataclass_to_yaml_dict(_WithPath)
    assert out["db_path"] == "/var/lib/data.db"
    assert isinstance(out["db_path"], str)


def test_unexpected_type_coerces_to_str_with_warning(caplog) -> None:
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
# kw_only=True alignment (audit finding #5)
# ─────────────────────────────────────────────────────────────────────────────

def test_kw_only_required_and_optional_interleaved() -> None:
    """StrategyConfig is kw_only=True. msgspec encodes such structs
    with NODEFAULT markers inside __struct_defaults__ for required
    fields that appear after an optional field. The helper must
    correctly report all required fields as REQUIRED regardless of
    their position relative to optional fields."""
    out = dataclass_to_yaml_dict(_KwOnly)
    assert out["required_first"] is REQUIRED
    assert out["optional_with_default"] == 42
    assert out["required_third"] is REQUIRED
    assert out["optional_fourth"] == 0.5


def test_kw_only_all_required() -> None:
    class _AllRequired(msgspec.Struct, kw_only=True, frozen=True):
        a: str
        b: int
    out = dataclass_to_yaml_dict(_AllRequired)
    assert out["a"] is REQUIRED
    assert out["b"] is REQUIRED


def test_kw_only_all_optional() -> None:
    class _AllOptional(msgspec.Struct, kw_only=True, frozen=True):
        a: str = "x"
        b: int = 1
    out = dataclass_to_yaml_dict(_AllOptional)
    assert out["a"] == "x"
    assert out["b"] == 1


# ─────────────────────────────────────────────────────────────────────────────
# REQUIRED sentinel — singleton, not string (audit finding #3)
# ─────────────────────────────────────────────────────────────────────────────

def test_required_is_singleton_object_not_string() -> None:
    """The first-ship REQUIRED was a string. A config field that
    legitimately defaulted to that string would have collided with the
    sentinel and silently confused diff logic. Now it's a singleton
    object, compared via `is`."""
    assert REQUIRED is REQUIRED
    assert REQUIRED is not "<REQUIRED — no default; YAML must supply>"
    # Different invocations return the same instance
    from nui.sdk.yaml_from_dataclass import REQUIRED as REQUIRED_AGAIN
    assert REQUIRED is REQUIRED_AGAIN


def test_required_sentinel_is_falsy() -> None:
    """`if expected[key]: ...` should behave the same as `if value is
    REQUIRED: ...` is False — i.e. REQUIRED reads as falsy in a
    boolean context. Prevents accidental "field is set" inferences."""
    assert not REQUIRED
    assert bool(REQUIRED) is False


def test_required_used_for_no_default_field() -> None:
    out = dataclass_to_yaml_dict(_RequiredAndOptional)
    assert out["required_id"] is REQUIRED
    assert out["required_count"] is REQUIRED
    assert out["optional_name"] == "default_name"


def test_string_equal_to_old_sentinel_does_not_collide() -> None:
    """If a field LEGITIMATELY defaults to a string that contains
    'REQUIRED', the diff's `expected is REQUIRED` check still
    distinguishes them. Pre-fix, the `==` check would have falsely
    treated this string as a no-default marker."""
    class _C(msgspec.Struct, frozen=True):
        notice: str = "REQUIRED — operator must update this template comment"
    out = dataclass_to_yaml_dict(_C)
    assert out["notice"] is not REQUIRED
    assert out["notice"] == "REQUIRED — operator must update this template comment"


# ─────────────────────────────────────────────────────────────────────────────
# Input validation
# ─────────────────────────────────────────────────────────────────────────────

def test_rejects_non_struct_class() -> None:
    class _Plain:
        pass
    with pytest.raises(TypeError, match="msgspec.Struct"):
        dataclass_to_yaml_dict(_Plain)


def test_rejects_struct_instance() -> None:
    with pytest.raises(TypeError, match="msgspec.Struct"):
        dataclass_to_yaml_dict(_Scalars())


def test_rejects_dataclass_class() -> None:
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
    expected = dataclass_to_yaml_dict(_Scalars)
    diff = diff_dataclass_vs_yaml(_Scalars, expected)
    assert diff == {}


def test_diff_catches_missing_yaml_field() -> None:
    yaml_dict = {
        "name": "demo",
        "count": 42,
        "rate": 0.005,
        # "enabled" missing
        "optional_str": None,
    }
    diff = diff_dataclass_vs_yaml(_Scalars, yaml_dict)
    assert diff["enabled"] == (STATUS_MISSING_IN_YAML, True, None)


def test_diff_catches_missing_required_separately() -> None:
    """Audit #13: a missing optional field vs a missing required field
    must surface with different statuses so CI output is actionable.
    Pre-fix, both used the same status (`missing_in_yaml`) which
    confused operators triaging YAML lint failures."""
    yaml_dict = {
        # "required_id" missing — this is fatal
        "required_count": 5,
        "optional_name": "default_name",
    }
    diff = diff_dataclass_vs_yaml(_RequiredAndOptional, yaml_dict)
    assert diff["required_id"] == (STATUS_MISSING_REQUIRED_IN_YAML, REQUIRED, None)


def test_diff_catches_extra_yaml_field() -> None:
    yaml_dict = {
        "name": "demo",
        "count": 42,
        "rate": 0.005,
        "enabled": True,
        "optional_str": None,
        "stale_knob": "ghost",
    }
    diff = diff_dataclass_vs_yaml(_Scalars, yaml_dict)
    assert diff["stale_knob"] == (STATUS_EXTRA_IN_YAML, None, "ghost")


def test_diff_catches_value_mismatch() -> None:
    yaml_dict = {
        "name": "demo",
        "count": 99,
        "rate": 0.005,
        "enabled": True,
        "optional_str": None,
    }
    diff = diff_dataclass_vs_yaml(_Scalars, yaml_dict)
    assert diff["count"] == (STATUS_VALUE_MISMATCH, 42, 99)


# ─────────────────────────────────────────────────────────────────────────────
# bool/int + numeric type collision (audit findings #1, #11)
# ─────────────────────────────────────────────────────────────────────────────

def test_diff_catches_bool_vs_int_drift() -> None:
    """`True == 1` is True in Python. Pre-fix the diff missed YAML
    drift where a `bool: True` dataclass field had been silently
    rewritten to `1` in the YAML. msgspec strict typing then rejects
    the `1` at runtime — drift the lint was supposed to catch."""
    yaml_dict = {
        "name": "demo",
        "count": 42,
        "rate": 0.005,
        "enabled": 1,  # int, not bool!
        "optional_str": None,
    }
    diff = diff_dataclass_vs_yaml(_Scalars, yaml_dict)
    assert "enabled" in diff
    assert diff["enabled"][0] == STATUS_VALUE_MISMATCH


def test_diff_catches_int_vs_float_drift() -> None:
    """1 == 1.0 in Python; the diff must flag type narrowing/widening."""
    yaml_dict = {
        "name": "demo",
        "count": 42.0,  # float, not int!
        "rate": 0.005,
        "enabled": True,
        "optional_str": None,
    }
    diff = diff_dataclass_vs_yaml(_Scalars, yaml_dict)
    assert "count" in diff
    assert diff["count"][0] == STATUS_VALUE_MISMATCH


def test_diff_float_tol_relaxes_float_precision_wiggle() -> None:
    """A YAML round-trip can produce `0.0050000001` vs `0.005`. With
    float_tol>0, that benign difference doesn't flag drift."""
    yaml_dict = {
        "name": "demo",
        "count": 42,
        "rate": 0.0050000001,  # 1e-10 perturbation
        "enabled": True,
        "optional_str": None,
    }
    # Strict (default): flags drift
    diff_strict = diff_dataclass_vs_yaml(_Scalars, yaml_dict)
    assert "rate" in diff_strict
    # Lenient: ignores tiny float wiggle
    diff_lenient = diff_dataclass_vs_yaml(_Scalars, yaml_dict, float_tol=1e-6)
    assert "rate" not in diff_lenient


def test_diff_float_tol_does_not_mask_real_drift() -> None:
    """float_tol must still flag drift that's outside the tolerance."""
    yaml_dict = {
        "name": "demo",
        "count": 42,
        "rate": 0.01,  # 100% off, way past tolerance
        "enabled": True,
        "optional_str": None,
    }
    diff = diff_dataclass_vs_yaml(_Scalars, yaml_dict, float_tol=1e-6)
    assert "rate" in diff


# ─────────────────────────────────────────────────────────────────────────────
# required_not_filled status (audit finding #3)
# ─────────────────────────────────────────────────────────────────────────────

def test_diff_flags_required_field_with_unfilled_placeholder() -> None:
    """Operator copies a fresh helper-generated template (which
    serializes REQUIRED as `str(REQUIRED)`) and forgets to overwrite
    the placeholder before deploying. The diff surfaces this as
    `required_not_filled`, NOT `value_mismatch`, so the CI failure
    points at the right action.

    Per audit-2 F-5: the trigger is now EXACT match against
    `str(REQUIRED)` (not the previous substring "REQUIRED" heuristic),
    so legitimate values containing the substring no longer
    false-positive."""
    yaml_dict = {
        "required_id": str(REQUIRED),  # operator forgot to fill
        "required_count": 5,
        "optional_name": "default_name",
    }
    diff = diff_dataclass_vs_yaml(_RequiredAndOptional, yaml_dict)
    assert "required_id" in diff
    assert diff["required_id"][0] == STATUS_REQUIRED_NOT_FILLED


def test_diff_required_field_with_legitimate_value_containing_word_REQUIRED() -> None:
    """Audit-2 F-5: prior substring check would have false-positived
    on operator-supplied values like `TEST_REQUIRED_GATE` or any
    log/audit string mentioning REQUIRED. New exact-match
    semantics: only the literal `str(REQUIRED)` triggers
    required_not_filled. Real values pass clean."""
    legitimate_values_that_contain_the_word_required = [
        "TEST_REQUIRED_GATE",
        "GATE_REQUIRED_DEMO",
        "operator notice: REQUIRED reading on Tuesday",
        "REQUIRED",  # bare word, no template surrounding
        "<REQUIRED>",  # angle-only template (NOT the actual sentinel str)
    ]
    for v in legitimate_values_that_contain_the_word_required:
        yaml_dict = {
            "required_id": v,
            "required_count": 5,
            "optional_name": "default_name",
        }
        diff = diff_dataclass_vs_yaml(_RequiredAndOptional, yaml_dict)
        assert diff == {}, (
            f"Legitimate value {v!r} should not trigger "
            f"required_not_filled. Got diff: {diff}"
        )


def test_diff_required_field_with_real_value_passes() -> None:
    """An operator-supplied value for a REQUIRED field is the correct
    behaviour, not drift."""
    yaml_dict = {
        "required_id": "S99",
        "required_count": 10,
        "optional_name": "default_name",
    }
    diff = diff_dataclass_vs_yaml(_RequiredAndOptional, yaml_dict)
    assert diff == {}


# ─────────────────────────────────────────────────────────────────────────────
# ignore_keys (audit finding #9)
# ─────────────────────────────────────────────────────────────────────────────

def test_diff_ignore_keys_strips_only_from_yaml_side() -> None:
    """Per audit #9: pre-fix, ignore_keys stripped from both sides. A
    caller who passed `ignore_keys={"universe"}` to silence one spurious
    YAML key would ALSO silence the dataclass `universe` field — so a
    truly-missing universe in the YAML became invisible.

    Now ignore_keys is YAML-side only. A dataclass field name in
    ignore_keys still appears as missing/value_mismatch if dropped
    from the YAML."""
    yaml_dict = {
        # "universe" is the dataclass field; absent from YAML.
        "pair_map": {},
        "blacklist": ["BNB", "LUNA", "USTC"],
        "plain_list": [],
    }
    diff = diff_dataclass_vs_yaml(
        _Collections, yaml_dict, ignore_keys=frozenset({"universe"}),
    )
    # universe MUST still be reported as missing — the caller's
    # ignore_keys doesn't get to silence dataclass-declared fields
    assert "universe" in diff
    assert diff["universe"][0] == STATUS_MISSING_IN_YAML


def test_diff_ignore_keys_skips_runner_extras() -> None:
    """The intended use case for ignore_keys: silence YAML keys that
    the runner injects (strategy_path / nt / symbol_map) and the
    dataclass doesn't declare."""
    yaml_dict = {
        "name": "demo",
        "count": 42,
        "rate": 0.005,
        "enabled": True,
        "optional_str": None,
        "strategy_path": "Demo:DemoStrategy",
        "nt": {"oms_type": "HEDGING"},
    }
    diff = diff_dataclass_vs_yaml(
        _Scalars, yaml_dict,
        ignore_keys=frozenset({"strategy_path", "nt"}),
    )
    assert diff == {}


# ─────────────────────────────────────────────────────────────────────────────
# yaml_dict input validation (audit finding #6)
# ─────────────────────────────────────────────────────────────────────────────

def test_diff_rejects_none_yaml_dict_loud() -> None:
    """`yaml.safe_load('')` returns None. Pre-fix the helper did
    `dict(None)` which raised an unhelpful TypeError from inside.
    Now we raise a clear error at the boundary."""
    with pytest.raises(TypeError, match="empty file"):
        diff_dataclass_vs_yaml(_Scalars, None)


def test_diff_rejects_non_mapping_yaml_dict_loud() -> None:
    """Top-level YAML list or scalar is not a config shape."""
    with pytest.raises(TypeError, match="Mapping"):
        diff_dataclass_vs_yaml(_Scalars, [1, 2, 3])  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="Mapping"):
        diff_dataclass_vs_yaml(_Scalars, "not a dict")  # type: ignore[arg-type]


# ─────────────────────────────────────────────────────────────────────────────
# format_diff helper (audit finding #17)
# ─────────────────────────────────────────────────────────────────────────────

def test_format_diff_empty_is_empty_string() -> None:
    assert format_diff({}) == ""


def test_format_diff_renders_each_finding_on_its_own_line() -> None:
    diff = {
        "name": (STATUS_VALUE_MISMATCH, "demo", "production"),
        "count": (STATUS_MISSING_IN_YAML, 42, None),
    }
    out = format_diff(diff)
    lines = out.split("\n")
    assert "YAML drift detected (2 findings)" in lines[0]
    # one line per finding + the header = 3 total
    assert len(lines) == 3
    # Both fields appear in output
    assert any("name" in line for line in lines[1:])
    assert any("count" in line for line in lines[1:])


# ─────────────────────────────────────────────────────────────────────────────
# Round-trip via yaml.safe_dump + safe_load (audit finding #7)
# ─────────────────────────────────────────────────────────────────────────────

def test_round_trip_via_yaml_safe_dump_and_load_scalars() -> None:
    """Dataclass → helper → yaml.safe_dump → yaml.safe_load →
    reconstruct dataclass. The reconstructed instance must equal a
    freshly-constructed default instance."""
    try:
        import yaml
    except ImportError:
        pytest.skip("PyYAML not installed in this test environment")

    out = dataclass_to_yaml_dict(_Scalars)
    yaml_text = yaml.safe_dump(out, sort_keys=False)
    reloaded = yaml.safe_load(yaml_text)
    reconstructed = _Scalars(**reloaded)
    expected = _Scalars()  # default instance
    assert reconstructed == expected


def test_round_trip_collections_exposes_type_narrowing_limitation() -> None:
    """Audit-2 F-4: msgspec's Struct(**dict) construction does NOT
    auto-coerce list→tuple or list→frozenset. The previous round-
    trip test only compared dicts (the helper's output), not the
    reconstructed instance. This test now reconstructs and asserts
    the BROKEN types — the operator must SEE the limitation to know
    to handle it (e.g. in their strategy's __post_init__).

    If this test ever starts FAILING in the "fixed direction" (i.e.
    reconstructed type IS tuple/frozenset), the round-trip is now
    correct and the helper docstring's caveat should be removed."""
    try:
        import yaml
    except ImportError:
        pytest.skip("PyYAML not installed")

    out = dataclass_to_yaml_dict(_Collections)
    yaml_text = yaml.safe_dump(out, sort_keys=False)
    reloaded = yaml.safe_load(yaml_text)
    assert reloaded["universe"] == []
    assert reloaded["pair_map"] == {}
    assert reloaded["blacklist"] == ["BNB", "LUNA", "USTC"]
    assert reloaded["plain_list"] == []

    # Reconstruct and observe the type narrowing.
    instance = _Collections(**reloaded)
    # tuple[str, ...] annotation → list at runtime (limitation):
    assert isinstance(instance.universe, list), (
        "If this fails, msgspec started coercing list→tuple at "
        "Struct construction — the helper's docstring caveat can "
        "be removed and this test rewritten."
    )
    # frozenset[str] annotation → list at runtime (limitation):
    assert isinstance(instance.blacklist, list), (
        "If this fails, msgspec started coercing list→frozenset — "
        "the helper's docstring caveat can be removed."
    )
    # dict / list pass through correctly (no narrowing):
    assert isinstance(instance.pair_map, dict)
    assert isinstance(instance.plain_list, list)


def test_required_sentinel_blocks_direct_yaml_dump() -> None:
    """Helper output containing the REQUIRED singleton CANNOT be passed
    DIRECTLY to yaml.safe_dump — PyYAML's SafeDumper raises
    RepresenterError on a non-builtin object. The caller must run
    the output through `to_yaml_serializable` first."""
    try:
        import yaml
    except ImportError:
        pytest.skip("PyYAML not installed")
    out = dataclass_to_yaml_dict(_RequiredAndOptional)
    assert out["required_id"] is REQUIRED
    with pytest.raises(yaml.representer.RepresenterError):
        yaml.safe_dump(out, sort_keys=False)


def test_to_yaml_serializable_round_trip_with_required_field() -> None:
    """The canonical caller workflow:
        out  = dataclass_to_yaml_dict(MyConfig)
        text = yaml.safe_dump(to_yaml_serializable(out))
    must succeed AND the round-tripped REQUIRED placeholder must be
    detectable by `diff_dataclass_vs_yaml` as
    STATUS_REQUIRED_NOT_FILLED — closing the loop so the operator's
    'forgot to fill the template' mistake is caught by CI."""
    try:
        import yaml
    except ImportError:
        pytest.skip("PyYAML not installed")

    out = dataclass_to_yaml_dict(_RequiredAndOptional)
    safe = to_yaml_serializable(out)

    # The substitution preserves shape: REQUIRED → str(REQUIRED),
    # everything else unchanged.
    assert safe["required_id"] == str(REQUIRED)
    assert safe["required_count"] == str(REQUIRED)
    assert safe["optional_name"] == "default_name"

    # Now yaml-dumps cleanly:
    yaml_text = yaml.safe_dump(safe, sort_keys=False)
    reloaded = yaml.safe_load(yaml_text)
    assert reloaded == safe

    # And the diff helper STILL detects unfilled REQUIRED:
    diff = diff_dataclass_vs_yaml(_RequiredAndOptional, reloaded)
    assert diff["required_id"][0] == STATUS_REQUIRED_NOT_FILLED
    assert diff["required_count"][0] == STATUS_REQUIRED_NOT_FILLED


def test_to_yaml_serializable_preserves_non_required_values() -> None:
    """Values that aren't REQUIRED pass through unchanged in both
    type and value."""
    out = dataclass_to_yaml_dict(_Scalars)
    safe = to_yaml_serializable(out)
    assert safe == out  # value equality
    # And identity preservation (REQUIRED-free dict is a copy with
    # same scalar values):
    assert safe is not out  # new dict (no mutation of caller's input)
    for k in out:
        assert type(safe[k]) is type(out[k])


def test_to_yaml_serializable_recurses_into_nested_structures() -> None:
    """Defence-in-depth: if a future caller composes its own nested
    dict containing REQUIRED (e.g. building a runner-level YAML
    block that embeds the helper output), the substitution must
    reach those nested instances too."""
    composed = {
        "strategy_path": "Demo:DemoStrategy",
        "strategy_config": dataclass_to_yaml_dict(_RequiredAndOptional),
        "nested_list": [REQUIRED, "literal", 42],
        "nested_tuple": (REQUIRED, "x"),
        "deep": {"a": {"b": REQUIRED}},
    }
    safe = to_yaml_serializable(composed)
    assert safe["strategy_config"]["required_id"] == str(REQUIRED)
    assert safe["nested_list"] == [str(REQUIRED), "literal", 42]
    assert safe["nested_tuple"] == (str(REQUIRED), "x")
    assert safe["deep"]["a"]["b"] == str(REQUIRED)


def test_to_yaml_serializable_rejects_non_mapping_input() -> None:
    """Operator-friendly loud-fail when called with the wrong type
    (e.g. passing the dataclass class itself instead of the helper
    output)."""
    with pytest.raises(TypeError, match="Mapping"):
        to_yaml_serializable("not a dict")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="Mapping"):
        to_yaml_serializable([1, 2, 3])  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="Mapping"):
        to_yaml_serializable(_Scalars)  # the class, not its dict


def test_to_yaml_serializable_does_not_mutate_input() -> None:
    """Caller's original dict must be untouched. Critical for
    pipelines that call both diff_dataclass_vs_yaml (needs REQUIRED
    identity) and yaml.safe_dump (needs substitution) on the same
    helper output."""
    out = dataclass_to_yaml_dict(_RequiredAndOptional)
    out_before_id = id(out)
    out_required_id_before = id(out["required_id"])

    safe = to_yaml_serializable(out)

    # Original dict not mutated
    assert id(out) == out_before_id
    assert out["required_id"] is REQUIRED
    assert id(out["required_id"]) == out_required_id_before
    # New dict is a different object
    assert safe is not out


# ─────────────────────────────────────────────────────────────────────────────
# _unwrap_factory tight-check (audit finding #2)
# ─────────────────────────────────────────────────────────────────────────────

def test_unwrap_factory_does_not_call_non_msgspec_factory() -> None:
    """Audit-1 #2: any object with a `.factory` callable attribute
    would be unwrapped. A trading-domain class with a factory
    classmethod (`InstrumentId.from_str` etc.) would be silently
    called with no args — exception swallowed by bare-except,
    original returned.

    Audit-2 F-3: tightened the duck-test to also require the class's
    `__qualname__` is exactly "Factory". This test ALSO exercises
    the (module + qualname) tight-check by using a user class
    LITERALLY named "Factory" — module path differs from msgspec, so
    must still be rejected."""
    from nui.sdk.yaml_from_dataclass import _is_msgspec_factory, _unwrap_factory

    class _LooksLikeFactory:
        """Module path is this test file's, NOT msgspec. Must NOT be
        unwrapped even though qualname matches partially."""
        @classmethod
        def factory(cls):
            raise RuntimeError(
                "If _unwrap_factory called this, the tight check failed"
            )

    obj = _LooksLikeFactory()
    assert _is_msgspec_factory(obj) is False
    assert _unwrap_factory(obj) is obj  # returned unchanged

    # Audit-2 F-3 specifically: even a user class NAMED `Factory` in
    # the wrong module must not match.
    class Factory:  # noqa: N801 — intentional collision with msgspec name
        @classmethod
        def factory(cls):
            raise RuntimeError("Wrong module — must not be called")

    sneaky = Factory()
    assert _is_msgspec_factory(sneaky) is False
    assert _unwrap_factory(sneaky) is sneaky


def test_unwrap_factory_does_call_real_msgspec_factory() -> None:
    """Sanity: the real msgspec.Factory unwrap path still works.
    Audit-2 F-3: verifies the module + qualname tight-check matches
    the actual msgspec class."""
    from nui.sdk.yaml_from_dataclass import _is_msgspec_factory, _unwrap_factory

    class _C(msgspec.Struct, frozen=True):
        d: dict = {}
    factory = _C.__struct_defaults__[0]
    cls = type(factory)
    assert cls.__module__.startswith("msgspec")
    assert cls.__qualname__ == "Factory"
    assert _is_msgspec_factory(factory) is True
    assert _unwrap_factory(factory) == {}


# ─────────────────────────────────────────────────────────────────────────────
# Real-world smoke against the live fleet
# (audit finding #8: don't silently skip)
# ─────────────────────────────────────────────────────────────────────────────

NS_REPO = Path("/home/neelesh/Nautilus_Strategies")
# Per audit-2 F-1: the original parametrize only covered demo/S4/S5
# (the scalar-heavy easy strategies), repeating the audit-1 anti-
# pattern of testing only the cases that already pass. The full
# fleet must be exercised so any per-strategy config shape that the
# helper mishandles surfaces at CI time, not at the first per-strategy
# regen-yaml attempt.
#
# Config class names cross-referenced from each strategy file's
# `class <X>Config(StrategyConfig, ...)` declaration. The
# `min_fields` value asserts the helper extracts at LEAST that many
# fields, replacing the original `> 5` blanket smoke gate. Numbers
# pulled from the fleet-coverage script that established the post-fix
# baseline (2026-06-03).
REAL_STRATEGY_PATHS = [
    ("demo",  NS_REPO / "strategies/demo_strategy/DemoStrategy_NT.py",                                "DemoStrategyConfig",                30),
    ("S1V1",  NS_REPO / "strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1C_NT.py",            "VisionDonchianV1C_NTConfig",        50),
    ("S1V12", NS_REPO / "strategies/S1/S1_VisionDonchian_Binance/VisionDonchianV1_2_NT.py",           "VisionDonchianV1_2_NTConfig",       30),
    ("S2",    NS_REPO / "strategies/S2/S2_ZvwapStrategy_Binance/ZvwapStrategy_NT.py",                 "ZvwapStrategyConfig",               30),
    ("S3",    NS_REPO / "strategies/S3/S3_MacheteV8b_Binance/MacheteV8b_NT.py",                       "MacheteV8bConfig",                  30),
    ("S4",    NS_REPO / "strategies/S4/S4_RalliV1_Binance/RalliV1_NT.py",                             "RalliV1_NTConfig",                  50),
    ("S5",    NS_REPO / "strategies/S5/S5_ElliotV5HO_30m_Binance/ElliotV5HO_30m_NT.py",               "ElliotV5HO_30m_NTConfig",           50),
    ("S6",    NS_REPO / "strategies/S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py",       "AdaptiveTrendV11_NTConfig",         50),
    ("S7",    NS_REPO / "strategies/S7/S7_VisionDonchianChand_Binance/VisionDonchianChand_NT.py",     "VisionDonchianV1_2_Chand_NTConfig", 30),
    ("S8",    NS_REPO / "strategies/S8/S8_ElliotV5HO_5m_Binance/ElliotV5HO_5m_NT.py",                 "ElliotV5HOConfig",                  50),
    ("S11",   NS_REPO / "strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py",                 "Newstrategy4dcaCTL_NTConfig",       30),
]


def _load_strategy_module(path: Path):
    """Load a strategy file. Returns (module, error) tuple.

    Per audit #8: don't silently skip. If the operator's host has the
    NS repo present (the canonical operator path), the test must
    EXECUTE. The legitimate skip is only "NS repo not present at all"
    which is a host without the strategies fleet — in that case the
    smoke test is structurally unmeaningful.
    """
    if not NS_REPO.is_dir():
        return None, "ns_repo_absent"
    if not path.exists():
        return None, f"strategy_file_absent:{path}"
    # Need to stub sdk.* modules (live in strategy container only)
    import types as _types
    for stub_name in ("sdk", "sdk.client", "sdk.pg_trade_writer"):
        if stub_name not in sys.modules:
            sys.modules[stub_name] = _types.ModuleType(stub_name)
    if not hasattr(sys.modules["sdk.client"], "NautilusUIClient"):
        sys.modules["sdk.client"].NautilusUIClient = type("NautilusUIClient", (), {})
    if not hasattr(sys.modules["sdk.pg_trade_writer"], "PgTradeWriter"):
        sys.modules["sdk.pg_trade_writer"].PgTradeWriter = type("PgTradeWriter", (), {})

    sys.path.insert(0, str(NS_REPO))
    sys.path.insert(0, str(path.parent))
    try:
        spec = importlib.util.spec_from_file_location(path.stem, path)
        if spec is None or spec.loader is None:
            return None, "spec_failed"
        mod = importlib.util.module_from_spec(spec)
        # Pre-register so stdlib dataclasses.KW_ONLY introspection works
        sys.modules[path.stem] = mod
        spec.loader.exec_module(mod)
        return mod, None
    except Exception as exc:  # noqa: BLE001
        return None, f"import_failed:{type(exc).__name__}:{exc}"


@pytest.mark.skipif(not NS_REPO.is_dir(), reason="Nautilus_Strategies repo not present")
@pytest.mark.parametrize("slot,path,cls_name,min_fields", REAL_STRATEGY_PATHS)
def test_real_strategy_config_extracts_per_strategy_field_floor(slot, path, cls_name, min_fields) -> None:
    """Smoke against the actual fleet configs. Audit-2 F-1: the
    parametrize now covers 8 strategies (was demo/S4/S5), and the
    field-count floor is per-strategy rather than a blanket `> 5`
    (which would have passed even on a 6-field config from a helper
    regression that silently dropped half the fields).

    Per audit #8: the smoke must not silently skip when the NS repo
    IS present. The skip-decorator above is on `NS_REPO not is_dir`
    only (legitimate: stripped CI runner without the strategies
    fleet); a strategy-file-missing or import-failed scenario fails
    LOUD via assert."""
    mod, err = _load_strategy_module(path)
    if err == "ns_repo_absent":
        pytest.skip("NS repo not present")  # legitimate skip
    assert mod is not None, (
        f"Failed to import {path}: {err}. If you're on the operator's "
        f"host this is a real failure; if you're on a stripped CI "
        f"runner, ensure the strategy file is bind-mounted."
    )
    cfg = getattr(mod, cls_name, None)
    assert cfg is not None, f"{cls_name} not in {path.name}"
    out = dataclass_to_yaml_dict(cfg)
    assert len(out) >= min_fields, (
        f"{cls_name} extracted only {len(out)} fields, expected at "
        f"least {min_fields}. Either the strategy lost fields or the "
        f"helper regressed."
    )
    # No "<factory>" leakage (the bug caught in first ship)
    assert "<factory>" not in str(out.values())
    # No raw <NODEFAULT> str-coerce leakage (audit-2 F-2 regression check)
    assert "<NODEFAULT>" not in str(out.values()), (
        f"<NODEFAULT> string leaked into output — likely the audit-2 F-2 "
        f"hardening regressed (helper hit the str fallback for NODEFAULT)"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Module exports
# ─────────────────────────────────────────────────────────────────────────────

def test_module_exports_canonical_api() -> None:
    """__all__ must include every documented public symbol."""
    import nui.sdk.yaml_from_dataclass as mod
    expected_symbols = {
        "REQUIRED",
        "STATUS_MISSING_IN_YAML",
        "STATUS_MISSING_REQUIRED_IN_YAML",
        "STATUS_EXTRA_IN_YAML",
        "STATUS_VALUE_MISMATCH",
        "STATUS_REQUIRED_NOT_FILLED",
        "is_msgspec_struct",
        "dataclass_to_yaml_dict",
        "diff_dataclass_vs_yaml",
        "format_diff",
        "to_yaml_serializable",
    }
    assert set(mod.__all__) == expected_symbols

"""Behavioural tests for `ntv3 strategy gen-template` (B.1.T3) + the
nui.sdk.config_superset native helpers.

Integration tests drive the real CLI against the real fleet (writing only to a
tmp --out so the committed template is never disturbed); unit tests cover the
native helpers in isolation.
"""
from __future__ import annotations

import enum
from pathlib import Path

import msgspec
import pytest
import yaml

from ntv3.cli import main
from nui.sdk import config_superset as cs


# ── unit: native field introspection ────────────────────────────────────────

class _Color(enum.Enum):
    RED = "red"


class _Cfg(msgspec.Struct):
    req: int                       # required, no default
    n: int = 5
    flag: bool = False
    items: tuple = ()              # factory-ish default
    color: _Color = _Color.RED


def test_field_default_native_required_and_defaults():
    fields = {f.name: f for f in msgspec.structs.fields(_Cfg)}
    assert cs.field_default(fields["req"]) == cs.REQUIRED
    assert cs.field_default(fields["n"]) == 5
    assert cs.field_default(fields["flag"]) is False
    # tuple coerced to list (YAML-safe); enum coerced to its value
    assert cs.field_default(fields["items"]) == []
    assert cs.field_default(fields["color"]) == "red"


def test_config_field_names_and_unknown_keys():
    names = cs.config_field_names(_Cfg)
    assert names == {"req", "n", "flag", "items", "color"}
    assert cs.unknown_yaml_keys(_Cfg, {"n": 1, "flag": True}) == []
    assert cs.unknown_yaml_keys(_Cfg, {"n": 1, "typo_xyz": 9, "bad": 0}) == ["bad", "typo_xyz"]


def test_extract_override_block_strategy_and_config_and_missing():
    assert cs.extract_override_block({"strategy": {"a": 1}}) == ("strategy", {"a": 1})
    assert cs.extract_override_block({"config": {"b": 2}}) == ("config", {"b": 2})
    assert cs.extract_override_block({"nui": {}}) == (None, {})
    assert cs.extract_override_block(["not", "a", "dict"]) == (None, {})


def test_render_superset_tiers_shared_vs_specific():
    # two fake configs: 'shared' in both, 'only_a' in one.
    class A(msgspec.Struct):
        shared: int = 1
        only_a: int = 2

    class B(msgspec.Struct):
        shared: int = 1
        only_b: int = 3

    text = cs.render_superset([(A, "S1"), (B, "S2")])
    lines = text.splitlines()
    # shared field is active (uncommented); strategy-specific are commented.
    assert any(ln.startswith("shared:") for ln in lines)
    assert any(ln.startswith("#only_a:") and "used by: S1" in ln for ln in lines)
    assert any(ln.startswith("#only_b:") and "used by: S2" in ln for ln in lines)
    # the active subset parses as valid YAML
    active = "\n".join(ln for ln in lines if ln and not ln.lstrip().startswith("#"))
    assert yaml.safe_load(active) == {"shared": 1}


def test_render_superset_divergent_field_is_commented_not_active():
    """A field in ALL strategies but with DIFFERENT defaults must NOT be active
    (R1 audit H3) — it is commented with a per-strategy annotation."""
    class A(msgspec.Struct):
        floor: float = 0.12

    class B(msgspec.Struct):
        floor: float = 0.2

    text = cs.render_superset([(A, "S1"), (B, "S2")])
    lines = text.splitlines()
    # 'floor' is in both but divergent → commented, with the per-strategy values.
    assert not any(ln.startswith("floor:") for ln in lines), "divergent field must not be active"
    assert any(ln.startswith("#floor:") and "varies by strategy" in ln for ln in lines)
    assert "0.12" in text and "0.2" in text
    # the active subset is empty (no uniform shared field here)
    active = "\n".join(ln for ln in lines if ln and not ln.lstrip().startswith("#"))
    assert yaml.safe_load(active) in (None, {})


def test_render_superset_two_configs_same_tag_both_values_in_note():
    """A tag with TWO Config classes (real fleet: S1, S11) must show BOTH
    sibling values in the divergence note, not last-seen-per-tag (R2 audit
    F-R2-1)."""
    class A(msgspec.Struct):
        x: int = 1
        sid: str = "a"

    class B(msgspec.Struct):
        x: int = 1
        sid: str = "b"

    class C(msgspec.Struct):
        x: int = 1
        sid: str = "c"

    # A and B both tagged S1 (two configs, one strategy); C is S2.
    text = cs.render_superset([(A, "S1"), (B, "S1"), (C, "S2")])
    note = next(ln for ln in text.splitlines() if ln.startswith("#sid:"))
    # both S1 sibling values present, plus S2's.
    assert "'a'=S1" in note and "'b'=S1" in note and "'c'=S2" in note
    # 'x' is uniform across all configs/tags → active.
    assert any(ln.startswith("x: 1") for ln in text.splitlines())


# ── integration: the CLI verb against the real fleet ─────────────────────────

def test_gen_template_writes_valid_superset(tmp_path, capsys):
    out = tmp_path / "superset.yaml"
    rc = main(["strategy", "gen-template", "--out", str(out)])
    msg = capsys.readouterr().out
    assert rc == 0
    assert out.exists()
    assert "canonical config superset" in msg
    text = out.read_text()
    assert text.startswith("# ===== CANONICAL STRATEGY CONFIG SUPERSET")
    # parses as YAML; has an active shared core + commented specific lines.
    doc = yaml.safe_load(text)
    assert isinstance(doc, dict) and len(doc) >= 20
    assert any(ln.startswith("#") and "used by:" in ln for ln in text.splitlines())
    # H3: uniqueness-critical / divergent-default fields must NOT be in the
    # active (copy-verbatim) tier — they vary by strategy and are commented.
    assert "nui_strategy_id" not in doc, "nui_strategy_id must never be an active shared default"
    assert "hard_floor_pct" not in doc, "hard_floor_pct diverges across strategies; must be commented"
    # The divergent tier annotates per-strategy values.
    assert any("varies by strategy" in ln for ln in text.splitlines())


def test_gen_template_check_up_to_date_then_stale(tmp_path, capsys):
    out = tmp_path / "superset.yaml"
    main(["strategy", "gen-template", "--out", str(out)])
    capsys.readouterr()
    # fresh → exit 0
    assert main(["strategy", "gen-template", "--out", str(out), "--check"]) == 0
    capsys.readouterr()
    # mutate → stale → exit 1
    out.write_text(out.read_text() + "\nextra_drift: 1\n")
    rc = main(["strategy", "gen-template", "--out", str(out), "--check"])
    err = capsys.readouterr().err
    assert rc == 1
    assert "STALE" in err


def test_gen_template_check_missing_file_exits_1(tmp_path, capsys):
    rc = main(["strategy", "gen-template", "--out", str(tmp_path / "nope.yaml"), "--check"])
    err = capsys.readouterr().err
    assert rc == 1
    assert "does not exist" in err


def test_gen_template_unresolvable_repo_exits_2(capsys, monkeypatch):
    """When no strategies repo resolves, gen-template exits 2 with a clear
    message. (`_resolve_strategies_repo` is a fallback chain that lands on the
    canonical default in this env, so we patch it to None to exercise the
    not-found branch gen-template owns.)"""
    from ntv3.strategy import gen_template as gt
    monkeypatch.setattr(gt, "_resolve_strategies_repo", lambda _x: None)
    rc = main(["strategy", "gen-template"])
    err = capsys.readouterr().err
    assert rc == 2
    assert "Could not find the Nautilus_Strategies repo" in err

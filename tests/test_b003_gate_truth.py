"""B-003 / E-004 — gate-truth reporter.

Proves the offline (AST-read + AST-field-enum) classifier maps each YAML gate to
the right truth state, and FAILS only on the dangerous MISLEADING case: an
active-valued gate that no code STATICALLY reads and that isn't documented as a
no-op. Includes the adversarial fixtures that broke the first (regex) version:
comment/string/dict-literal false-reads, nested keys, no-`_enabled` gate names,
quoted-`#`, and dynamic `getattr` access.
"""
from __future__ import annotations

from pathlib import Path

from nui.sdk.gate_truth import (
    GateState,
    analyze_source_reads,
    build_gate_truth_report,
    extract_dataclass_fields,
    failures,
    parse_yaml_gate_lines,
    report_from_paths,
)

_CONFIG = """
from something import Base

class MyConfig(Base):
    reg_v11_enabled: bool = False
    reg_v11: bool = False
    sl_gate_enabled: bool = True
    rc1_enabled: bool = False
    leftover_enabled: bool = False
    ghost_gate: bool = False
    lookback: int = 200
"""

# strategy source: genuinely reads sl_gate_enabled (attribute) + lookback only.
# It MENTIONS ghost_gate in a comment, a string, and a dict literal — none of
# which is a real read.
_SOURCE = '''
class Strat:
    """Docstring mentions ghost_gate but never reads it."""
    def on_bar(self):
        if self.cfg.sl_gate_enabled:          # genuine attribute read
            x = self.cfg.lookback
        # TODO: wire self.cfg.ghost_gate later
        labels = {"ghost_gate": True}          # dict literal key — NOT a read
        note = "ghost_gate"                    # string literal — NOT a read
'''

_YAML = """
sl_gate_enabled: true            # wired gate, on
reg_v11_enabled: true            # MISLEADING: active but nothing reads it
reg_v11: true                    # MISLEADING even without the _enabled suffix
ghost_gate: true                 # MISLEADING: only mentioned in comment/str/dict
rc1_enabled: false               # DEFERRED Phase 2 (table not ready)
leftover_enabled: false          # inert: off and unread, no doc
lookback: 200
unknown_enabled: true            # no matching dataclass field
risk:
  nested_gate: true              # nested — must use dotted path, leaf lookup
"""


def _by_key(findings):
    return {f.key: f for f in findings}


def test_states_are_classified_correctly():
    f = _by_key(build_gate_truth_report(_YAML, _CONFIG, [_SOURCE]))
    assert f["sl_gate_enabled"].state is GateState.ACTIVE
    assert f["reg_v11_enabled"].state is GateState.MISLEADING
    assert f["rc1_enabled"].state is GateState.DOCUMENTED_NOOP
    assert f["leftover_enabled"].state is GateState.INERT
    assert f["unknown_enabled"].state is GateState.NO_FIELD


def test_comment_string_and_dict_mentions_are_not_reads():
    # B003-1 (CRITICAL regression guard): ghost_gate is named only in a comment,
    # a string, and a dict-literal key — a real MISLEADING gate must NOT be
    # downgraded to ACTIVE by a text match.
    f = _by_key(build_gate_truth_report(_YAML, _CONFIG, [_SOURCE]))
    assert f["ghost_gate"].state is GateState.MISLEADING
    assert f["ghost_gate"].read_by_code is False


def test_gate_without_enabled_suffix_is_caught():
    # B003-2: reg_v11 (no _enabled) set true + unread must still be MISLEADING.
    f = _by_key(build_gate_truth_report(_YAML, _CONFIG, [_SOURCE]))
    assert f["reg_v11"].state is GateState.MISLEADING


def test_nested_key_uses_dotted_path_and_leaf_lookup():
    # B003-3: nested under `risk:` — leaf key matches the field, path is dotted.
    findings = build_gate_truth_report(_YAML, _CONFIG, [_SOURCE])
    nested = [x for x in findings if x.key == "nested_gate"]
    # no matching dataclass field for nested_gate → NO_FIELD, but the PATH must
    # be dotted (proves indentation tracking worked, not a flat misparse).
    assert nested and nested[0].path == "risk.nested_gate"


def test_dynamic_getattr_access_yields_indeterminate_not_failure():
    # B003-5: if the strategy reads config dynamically we cannot prove a field
    # is unread → INDETERMINATE (warning), never MISLEADING (false CI failure).
    dyn_source = """
class Strat:
    def on_bar(self):
        for name in self.gate_names:
            if getattr(self.cfg, name):
                pass
"""
    f = _by_key(build_gate_truth_report(_YAML, _CONFIG, [dyn_source]))
    assert f["reg_v11_enabled"].state is GateState.INDETERMINATE
    assert not f["reg_v11_enabled"].is_failure


def test_attribute_collision_on_unrelated_object_is_not_a_read():
    # R2-1 guard: reg_v11_enabled accessed on `self.regime` (NOT the config)
    # must NOT count as reading the config gate → stays MISLEADING.
    src = """
class Strat:
    def on_bar(self):
        if self.regime.reg_v11_enabled:   # unrelated object, not self.cfg
            pass
"""
    f = _by_key(build_gate_truth_report(_YAML, _CONFIG, [src]))
    assert f["reg_v11_enabled"].state is GateState.MISLEADING


def test_non_config_dynamic_access_does_not_neuter_detection():
    # R2-2 guard (the one that made the tool useless on the fleet): a shared
    # mixin using getattr(self, x) + asdict(meta) — dynamic access on NON-config
    # objects — must NOT flip every gate to INDETERMINATE. ghost_gate (genuinely
    # unread) stays MISLEADING.
    mixin = """
from dataclasses import asdict
class OrderLifecycleMixin:
    def _dispatch(self, meta):
        v = getattr(self, "_some_attr")     # dynamic on self, not cfg
        return asdict(meta)                  # asdict of meta, not cfg
"""
    findings = build_gate_truth_report(_YAML, _CONFIG, [_SOURCE, mixin])
    fail_keys = sorted(x.key for x in failures(findings))
    assert "ghost_gate" in fail_keys and "reg_v11_enabled" in fail_keys, fail_keys


def test_bare_local_named_cfg_is_not_assumed_to_be_the_config():
    # R3-1 guard (false-ACTIVE direction): a local `cfg` bound to a NON-config
    # object (e.g. a parsed YAML dict) must NOT count `cfg["reg_v11_enabled"]` as
    # reading the strategy config gate → the unwired gate stays MISLEADING.
    src = """
import yaml
class Strat:
    def load(self, f):
        cfg = yaml.safe_load(f)        # NOT the strategy config
        return cfg["reg_v11_enabled"]   # reading the parsed dict, not the gate
"""
    f = _by_key(build_gate_truth_report(_YAML, _CONFIG, [src]))
    assert f["reg_v11_enabled"].state is GateState.MISLEADING


def test_config_param_read_counts():
    # `def f(cfg): cfg.field` — config passed as a parameter is a real read.
    src = """
def apply_gate(cfg):
    return cfg.sl_gate_enabled
"""
    f = _by_key(build_gate_truth_report(_YAML, _CONFIG, [src]))
    assert f["sl_gate_enabled"].state is GateState.ACTIVE


def test_config_alias_read_counts():
    # `c = self.cfg; c.sl_gate_enabled` — read via a local alias of the config.
    src = """
class Strat:
    def on_bar(self):
        c = self.cfg
        if c.sl_gate_enabled:
            pass
"""
    f = _by_key(build_gate_truth_report(_YAML, _CONFIG, [src]))
    assert f["sl_gate_enabled"].state is GateState.ACTIVE


def test_genuine_dynamic_config_access_is_indeterminate():
    # getattr(self.cfg, name) — dynamic on the CONFIG itself → can't prove unread.
    src = """
class Strat:
    def on_bar(self):
        for name in self.gate_names:
            if getattr(self.cfg, name):
                pass
"""
    f = _by_key(build_gate_truth_report(_YAML, _CONFIG, [src]))
    assert f["reg_v11_enabled"].state is GateState.INDETERMINATE
    assert not f["reg_v11_enabled"].is_failure


def test_only_misleading_is_a_failure():
    findings = build_gate_truth_report(_YAML, _CONFIG, [_SOURCE])
    fail_keys = sorted(x.key for x in failures(findings))
    assert fail_keys == ["ghost_gate", "reg_v11", "reg_v11_enabled"], fail_keys


def test_documented_no_op_marker_suppresses_failure():
    yaml = "reg_v11_enabled: true   # DISABLED 2026-06-08, silently blocked entries\n"
    f = _by_key(build_gate_truth_report(yaml, _CONFIG, [_SOURCE]))
    assert f["reg_v11_enabled"].state is GateState.DOCUMENTED_NOOP
    assert not f["reg_v11_enabled"].is_failure


def test_quoted_hash_in_value_is_not_split_as_comment():
    # B003-4: a `#` inside a quoted value is not a comment.
    lines = {k: (v, c) for _p, k, v, c in parse_yaml_gate_lines('mode: "x # y"  # real\n')}
    val, comment = lines["mode"]
    assert val == '"x # y"' and comment == "# real"


def test_analyze_source_reads_ast_truth():
    reads, dynamic = analyze_source_reads(_SOURCE)
    assert "sl_gate_enabled" in reads and "lookback" in reads
    assert "ghost_gate" not in reads  # comment/string/dict mentions excluded
    assert dynamic is False


def test_extract_dataclass_fields_is_ast_based_no_import():
    fields = extract_dataclass_fields(_CONFIG)
    assert {"reg_v11_enabled", "sl_gate_enabled", "lookback"} <= fields


def test_report_from_paths_roundtrip(tmp_path: Path):
    (tmp_path / "config.py").write_text(_CONFIG, encoding="utf-8")
    (tmp_path / "strat.py").write_text(_SOURCE, encoding="utf-8")
    (tmp_path / "overlay.yaml").write_text(_YAML, encoding="utf-8")
    findings = report_from_paths(
        tmp_path / "overlay.yaml", tmp_path / "config.py", [tmp_path / "strat.py"]
    )
    assert any(f.key == "ghost_gate" and f.is_failure for f in findings)

"""B-003 / E-004 — config gate-truth reporter.

Maps each gate-like key in a strategy's overlay/config YAML to:
  (1) whether a matching dataclass field exists (AST-enumerated, no import — so
      this runs offline without nautilus/msgspec),
  (2) whether any code in the strategy's source actually READS that field
      (AST — a genuine attribute / subscript / getattr load, NOT a mere mention
      in a comment, string, or dict-literal key), and
  (3) the gate's truth state — active / documented-no-op / inert / indeterminate
      / MISLEADING.

The dangerous state this catches is **MISLEADING**: a gate set to an active
value (e.g. `reg_v11_enabled: true`) that NO code reads and that is NOT
documented as a deliberate no-op — i.e. an operator believes a gate is on but
nothing consumes it (the chronic-zero-trade / silent-no-trade failure family).

Read detection is AST-based ON PURPOSE: a text/regex match counts a field named
in a `# TODO wire self.x` comment or a `{"x": True}` literal as a "read", which
would silently downgrade a real MISLEADING gate to ACTIVE — the exact bug the
tool exists to catch. When a source uses dynamic config access (`getattr(cfg,
name)` with a computed name, `**asdict(cfg)`, `vars(cfg)`) we cannot statically
prove a field is unread, so the gate is classified INDETERMINATE (a warning),
never MISLEADING (a failure) — no false CI failures.

Per B-003 the first version is REPORT-ONLY: it FAILS only on MISLEADING gates;
everything else (documented no-ops, inert, indeterminate) is a warning. The
import-based class-truth cross-check (validate.py checks 2-5, which need
nautilus) layers on at Re-Arm; this module is the offline, static half.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class GateState(str, Enum):
    ACTIVE = "active"            # field read by code — wired
    INERT = "inert"             # off (falsey) and unread — harmless but noted
    DOCUMENTED_NOOP = "documented_no_op"  # unread, but YAML comment says so
    INDETERMINATE = "indeterminate"  # dynamic config access — can't prove unread
    MISLEADING = "misleading"   # active value, statically unread, NOT documented — FAIL
    NO_FIELD = "no_field"       # YAML key has no matching dataclass field


@dataclass(frozen=True)
class GateFinding:
    key: str            # leaf key (matches the dataclass field name)
    path: str           # full dotted YAML path (for reporting nested keys)
    value: str
    has_field: bool
    read_by_code: bool
    documented_no_op: bool
    dynamic_access: bool
    state: GateState

    @property
    def is_failure(self) -> bool:
        return self.state is GateState.MISLEADING


# Comment markers that flag a gate as a deliberate, documented no-op.
_NOOP_MARKERS = re.compile(
    r"\b(disabled|deferred|unwired|not\s+wired|no[\s-]?op|not\s+ready|"
    r"placeholder|reserved|todo|wip)\b",
    re.IGNORECASE,
)
# Values that look like an *active* gate (truthy enable).
_ACTIVE_VALUES = {"true", "yes", "on", "1", "enabled"}


def extract_dataclass_fields(source_text: str) -> set[str]:
    """AST-enumerate field names from every class body in a Python source — no
    import, so this works without the class's (nautilus) dependencies. Covers
    annotated fields (`x: int = ...`) and plain assignments (`x = ...`)."""
    fields: set[str] = set()
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return fields
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    fields.add(stmt.target.id)
                elif isinstance(stmt, ast.Assign):
                    for t in stmt.targets:
                        if isinstance(t, ast.Name):
                            fields.add(t.id)
    return fields


def _const_str(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    # py3.8 Index wrapper
    if isinstance(node, ast.Index):  # pragma: no cover - legacy
        return _const_str(node.value)
    return None


# Names/attributes that denote the strategy's CONFIG object. Reads + dynamic
# access only count when bound to one of these — otherwise `self.regime.enabled`
# (an unrelated object that happens to share a field name) would be miscounted
# as reading the config gate, and a `getattr(self, attr)` / `asdict(meta)` in a
# shared mixin (every strategy has these) would neuter the whole detection.
_CONFIG_SELF_ATTRS = {"cfg", "_cfg", "config", "_config"}
# Bare local/param names that *look* like the config. These are treated as the
# config receiver ONLY when proven — a function parameter or an assigned alias of
# `self.cfg` — never unconditionally: an unconditional `cfg`/`config` short-
# circuit would count `cfg = yaml.safe_load(...)  # NOT the strategy config`
# then `cfg["gate"]` as a real read and HIDE an unwired gate (false ACTIVE — the
# dangerous direction). R3-1.
_CONFIG_PARAM_NAMES = {"cfg", "_cfg", "config", "_config"}


def _is_config_receiver(node, aliases: set[str]) -> bool:
    if isinstance(node, ast.Name):
        return node.id in aliases
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
    ):
        return node.attr in _CONFIG_SELF_ATTRS
    return False


def _collect_config_aliases(tree) -> set[str]:
    """Names that denote the config: (a) function parameters named cfg/config/
    _cfg/_config (the `def f(cfg): cfg.field` pattern), plus (b) locals bound to
    a config receiver (`c = self.cfg`). Iterated to a fixpoint so an alias chain
    in any order resolves (R3-2). A bare `cfg = yaml.safe_load(...)` is neither a
    param nor an alias-of-self.cfg, so it is NOT treated as the config."""
    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = node.args
            for arg in (*a.posonlyargs, *a.args, *a.kwonlyargs):
                if arg.arg in _CONFIG_PARAM_NAMES:
                    aliases.add(arg.arg)
    # Fixpoint over assignment aliases (order-independent).
    changed = True
    while changed:
        changed = False
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id not in aliases
                and _is_config_receiver(node.value, aliases)
            ):
                aliases.add(node.targets[0].id)
                changed = True
    return aliases


def analyze_source_reads(source_text: str) -> tuple[set[str], bool]:
    """Return (statically_read_config_field_names, has_dynamic_config_access).

    A field is counted READ only when the AST shows a genuine load **on the
    config object** (self.cfg / self._cfg / config / cfg / an alias of one):
      * attribute load   `cfg.field`           -> ast.Attribute(ctx=Load)
      * subscript        `cfg["field"]`         -> constant str key
      * getattr          `getattr(cfg, "field")`
    Reads on OTHER objects, comments, docstrings, string literals, and
    dict-LITERAL keys are NOT reads. Dynamic access ON THE CONFIG
    (`getattr(cfg, var)`, `cfg[var]`, `**asdict(cfg)`, `vars(cfg)`,
    `cfg.__dict__`, `**cfg`) sets the dynamic flag — we then cannot prove a
    config field is unread, so callers must not flag MISLEADING. Dynamic access
    on non-config objects (e.g. `getattr(self, attr)`, `asdict(meta)`) does NOT
    set it.
    """
    reads: set[str] = set()
    dynamic = False
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        # Can't analyze → be conservative: treat as dynamic (never false-fail).
        return reads, True
    aliases = _collect_config_aliases(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            if _is_config_receiver(node.value, aliases):
                if node.attr == "__dict__":
                    dynamic = True
                else:
                    reads.add(node.attr)
        elif isinstance(node, ast.Subscript) and _is_config_receiver(node.value, aliases):
            k = _const_str(node.slice)
            if k is not None:
                reads.add(k)
            else:
                dynamic = True  # cfg[computed]
        elif isinstance(node, ast.Call):
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else None
            if name == "getattr" and len(node.args) >= 2 and _is_config_receiver(node.args[0], aliases):
                k = _const_str(node.args[1])
                if k is not None:
                    reads.add(k)
                else:
                    dynamic = True  # getattr(cfg, computed_name)
            elif (
                name in ("asdict", "vars", "astuple")
                and node.args
                and _is_config_receiver(node.args[0], aliases)
            ):
                dynamic = True
        elif (
            isinstance(node, ast.keyword)
            and node.arg is None
            and _is_config_receiver(node.value, aliases)
        ):
            dynamic = True  # **cfg
    return reads, dynamic


def _split_value_comment(rest: str) -> tuple[str, str]:
    """Split a YAML scalar `value [# comment]`, respecting a leading quoted
    string so a `#` INSIDE the quotes is not treated as a comment."""
    rest = rest.strip()
    if rest[:1] in ("'", '"'):
        q = rest[0]
        end = rest.find(q, 1)
        if end != -1:
            value = rest[: end + 1]
            tail = rest[end + 1:].lstrip()
            return value, (tail if tail.startswith("#") else "")
    if "#" in rest:
        i = rest.index("#")
        return rest[:i].strip(), rest[i:]
    return rest, ""


def parse_yaml_gate_lines(yaml_text: str) -> list[tuple[str, str, str, str]]:
    """Indentation-aware scan returning (dotted_path, leaf_key, value, comment)
    for every scalar `key: value [# comment]` line. Mapping headers (`risk:`
    with no scalar) push the parent stack so nested keys get a dotted path and
    are NOT misread as top-level gates. Deliberately line-based (not yaml.load)
    because the inline COMMENT — carrying the 'documented no-op' intent — is
    dropped by yaml.safe_load."""
    out: list[tuple[str, str, str, str]] = []
    stack: list[tuple[int, str]] = []  # (indent, key)
    key_re = re.compile(r"^(\s*)([A-Za-z_][\w-]*)\s*:\s*(.*)$")
    for raw in yaml_text.splitlines():
        if not raw.strip() or raw.lstrip().startswith(("#", "-")):
            continue
        m = key_re.match(raw)
        if not m:
            continue
        indent = len(m.group(1))
        key, rest = m.group(2), m.group(3)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        value, comment = _split_value_comment(rest)
        if value == "":  # mapping header → descend
            stack.append((indent, key))
            continue
        path = ".".join(k for _i, k in stack)
        path = f"{path}.{key}" if path else key
        out.append((path, key, value, comment))
    return out


def _norm_value(value: str) -> str:
    return value.strip().strip("'\"").lower()


def classify(
    has_field: bool,
    value: str,
    read_by_code: bool,
    documented_no_op: bool,
    dynamic_access: bool,
) -> GateState:
    if not has_field:
        return GateState.NO_FIELD
    if read_by_code:
        return GateState.ACTIVE
    if documented_no_op:
        return GateState.DOCUMENTED_NOOP
    if dynamic_access:
        # The strategy reads config dynamically somewhere; we cannot statically
        # prove THIS field is unread, so never fail — just flag for review.
        return GateState.INDETERMINATE
    if _norm_value(value) in _ACTIVE_VALUES:
        return GateState.MISLEADING
    return GateState.INERT


def build_gate_truth_report(
    yaml_text: str,
    dataclass_source: str,
    strategy_source_texts: list[str],
) -> list[GateFinding]:
    """Offline gate-truth report. `dataclass_source` is the config module text;
    `strategy_source_texts` are the strategy + shared-mixin module texts that
    might read a field. All inputs are TEXT so the caller controls IO (and tests
    feed fixtures)."""
    fields = extract_dataclass_fields(dataclass_source)
    reads: set[str] = set()
    dynamic = False
    for src in strategy_source_texts:
        r, dyn = analyze_source_reads(src)
        reads |= r
        dynamic = dynamic or dyn

    findings: list[GateFinding] = []
    for path, key, value, comment in parse_yaml_gate_lines(yaml_text):
        has_field = key in fields
        read = has_field and key in reads
        documented = bool(_NOOP_MARKERS.search(comment))
        state = classify(has_field, value, read, documented, dynamic)
        findings.append(
            GateFinding(key, path, value, has_field, read, documented, dynamic, state)
        )
    return findings


def report_from_paths(
    yaml_path: Path, dataclass_path: Path, source_paths: list[Path]
) -> list[GateFinding]:
    """Path-based convenience wrapper around build_gate_truth_report."""
    return build_gate_truth_report(
        yaml_path.read_text(encoding="utf-8"),
        dataclass_path.read_text(encoding="utf-8"),
        [p.read_text(encoding="utf-8") for p in source_paths if p.is_file()],
    )


def failures(findings: list[GateFinding]) -> list[GateFinding]:
    """The MISLEADING gates — the only state B-003 v1 fails on."""
    return [f for f in findings if f.is_failure]

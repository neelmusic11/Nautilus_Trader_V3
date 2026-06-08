"""Canonical strategy-config **superset** generation (B.1.T3).

Builds one template that is the union of every fleet strategy's config fields,
introspected **natively** from the `msgspec.Struct` config classes via the
public `msgspec.structs.fields()` API (NT-core's own primitive — version-stable,
no private dunders). Each strategy config is a *subset* of this superset.

Design: docs/CANONICAL_CONFIG_SUPERSET_DESIGN.md (signed off 2026-06-08).

The master template is a **generated build artifact** (regenerate wholesale,
never hand-edited) so there are no operator comments to preserve. Per-strategy
configs are hand-maintained subsets that this module does NOT touch.

Tiered format: fields declared by ALL strategies are emitted active
(uncommented); every other field is commented-out (disabled by default) with a
`# used by: <strategies>` provenance annotation.
"""
from __future__ import annotations

import enum
import subprocess
import sys
from pathlib import Path
from typing import Any

import msgspec
import yaml

NS_REPO_DEFAULT = Path("/home/neelesh/Nautilus_Strategies")

# Placeholder emitted for a required field that has no default — the operator
# must fill it in their subset.
REQUIRED = "REQUIRED"


class FleetDiscoveryError(Exception):
    """Raised when the git-tracked fleet config set cannot be determined.

    Fail CLOSED rather than silently rendering/linting from an unverified set
    (which would let untracked scratch scaffolds leak in). R1 audit H2/F1.
    """


def _ensure_ns_on_path(ns_repo: Path) -> None:
    if str(ns_repo) not in sys.path:
        sys.path.insert(0, str(ns_repo))


def _git_tracked_yamls(ns_repo: Path) -> set[Path] | None:
    """Set of git-tracked file paths under ``strategies/`` (absolute), or None
    if git is unavailable. Used to exclude untracked scratch scaffolds (e.g. a
    leftover ``S99/doomed`` from a `strategy new` trial) from the fleet."""
    try:
        r = subprocess.run(
            ["git", "-C", str(ns_repo), "ls-files", "strategies"],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return {ns_repo / line for line in r.stdout.splitlines() if line.strip()}


def discover_fleet_config_yamls(
    ns_repo: Path = NS_REPO_DEFAULT,
) -> list[tuple[Path, type, str]]:
    """Like :func:`discover_fleet_configs` but also returns the YAML path:
    ``[(yaml_path, config_class, strategy_tag), ...]``. The per-strategy T3.c
    lint needs the YAML to read its override block."""
    _ensure_ns_on_path(ns_repo)
    from strategies.shared.validate_yamls import (  # type: ignore
        discover_yamls,
        resolve_config_class,
    )

    tracked = _git_tracked_yamls(ns_repo)
    if tracked is None:
        raise FleetDiscoveryError(
            f"Could not determine the git-tracked config set under {ns_repo} "
            f"(git unavailable or not a repository). Refusing to render/lint "
            f"from an unverified fleet set — run inside the strategies git repo. "
            f"(R1 audit H2: failing closed rather than leaking untracked scratch.)"
        )
    out: list[tuple[Path, type, str]] = []
    strategies_root = ns_repo / "strategies"
    for yaml_path in discover_yamls(ns_repo):
        if yaml_path not in tracked:
            continue
        doc = yaml.safe_load(yaml_path.read_text()) or {}
        if not isinstance(doc, dict):
            continue
        cfg_path = str(doc.get("config_path") or "").strip().strip("'\"")
        if not cfg_path:
            continue
        try:
            cls = resolve_config_class(yaml_path, cfg_path, ns_repo)
        except Exception:
            continue
        try:
            tag = yaml_path.relative_to(strategies_root).parts[0]
        except ValueError:
            tag = yaml_path.parent.name
        # Dedup on the YAML path (each is unique); no class-name keying so two
        # same-named classes never shadow each other (R1 audit F4).
        out.append((yaml_path, cls, tag))
    return out


def discover_fleet_configs(
    ns_repo: Path = NS_REPO_DEFAULT,
) -> list[tuple[type, str]]:
    """Return ``[(config_class, strategy_tag), ...]`` for every PRODUCTION fleet
    config YAML.

    ``strategy_tag`` is the top-level strategy directory (``S1`` … ``S11``). The
    same class may appear under multiple tags (a class shared by two slots);
    duplicates of the exact ``(class, tag)`` pair are collapsed. Reuses the
    NS-side discovery + resolver so this never drifts from how the runner loads
    configs.

    Only **git-tracked** configs count — untracked scratch scaffolds (a leftover
    ``S99/doomed`` from a `strategy new` trial) are excluded so the superset
    reflects the real fleet. The ``demo_strategy`` template is excluded by the
    upstream ``S*`` discovery glob (it is the scaffolding source, not a fleet
    member; its fields are a subset of production).

    A config that won't resolve is skipped (the forbid/MRO/strategy_id gates
    flag those) rather than crashing the whole template.
    """
    return [(cls, tag) for (_, cls, tag) in discover_fleet_config_yamls(ns_repo)]


def config_field_names(cls: Any) -> set[str]:
    """The declared field names of a strategy Config, via the native
    ``msgspec.structs.fields`` API."""
    return {f.name for f in msgspec.structs.fields(cls)}


def extract_override_block(doc: Any) -> tuple[str | None, dict[str, Any]]:
    """Return ``(override_key, block)`` for a strategy YAML doc.

    8 strategies nest their dataclass fields under ``strategy:``; S4/S5 use
    ``config:``. Returns ``(None, {})`` if neither is present as a mapping.
    """
    if isinstance(doc, dict):
        for candidate in ("strategy", "config"):
            v = doc.get(candidate)
            if isinstance(v, dict):
                return candidate, v
    return None, {}


def unknown_yaml_keys(cls: Any, override: dict[str, Any]) -> list[str]:
    """YAML override-block keys the Config dataclass does not declare (sorted).

    The per-strategy T3.c lint: every operator-editable key must map to a real
    dataclass field — the static, CI-time mirror of the runtime
    ``forbid_unknown_fields`` contract.
    """
    return sorted(set(override) - config_field_names(cls))


def field_default(field: Any) -> Any:
    """Native default for a `msgspec.structs.Field`, coerced YAML-safe.

    Order: explicit ``.default`` → ``.default_factory()`` → ``REQUIRED`` (the
    field is required with no default). Tuples/sets become lists and enums
    become their value so `yaml.safe_dump` can emit them.
    """
    if field.default is not msgspec.NODEFAULT:
        value = field.default
    elif field.default_factory is not msgspec.NODEFAULT:
        try:
            value = field.default_factory()
        except Exception as e:  # noqa: BLE001
            # A factory that raises is a real defect in the source Config — warn
            # loudly rather than silently masking it as REQUIRED (R1 audit M5).
            print(
                f"warning: default_factory for field '{field.name}' raised "
                f"{type(e).__name__}: {e}; emitting REQUIRED in the template.",
                file=sys.stderr,
            )
            return REQUIRED
    else:
        return REQUIRED
    return _yaml_safe(value)


def _yaml_safe(value: Any) -> Any:
    if isinstance(value, enum.Enum):
        return value.value
    # Sets are unordered — sort so the render is byte-stable across hash seeds
    # (R1 audit H1: otherwise `--check` flags spurious staleness).
    if isinstance(value, (set, frozenset)):
        return sorted((_yaml_safe(v) for v in value), key=repr)
    if isinstance(value, tuple):
        return [_yaml_safe(v) for v in value]
    if isinstance(value, list):
        return [_yaml_safe(v) for v in value]
    if isinstance(value, dict):
        return {k: _yaml_safe(v) for k, v in value.items()}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    # Complex default (nested msgspec.Struct, datetime, bytes, …): convert via
    # msgspec's own builtins coercion so it round-trips instead of stringifying
    # into garbage (R1 audit L6). Stringify only if even that fails.
    try:
        return _yaml_safe(msgspec.to_builtins(value))
    except Exception:  # noqa: BLE001
        return str(value)


def build_field_table(
    configs: list[tuple[type, str]],
) -> tuple[dict[str, set[str]], dict[str, Any], list[str]]:
    """From ``[(cls, tag)]`` return:

    - ``provenance``: ``{field_name: {tags that declare it}}``
    - ``values``:     ``{field_name: [(tag, yaml-safe default), ...]}`` — ONE
      entry per config that declares the field (a tag with two Config classes,
      e.g. S1/S11, contributes two entries) so a fleet-uniform field is
      distinguishable from a divergent one AND the divergence note shows every
      config's value, not last-seen-per-tag (R1 audit H3 + R2 audit F-R2-1).
    - ``all_tags``:   sorted list of every distinct strategy tag
    """
    provenance: dict[str, set[str]] = {}
    values: dict[str, list[tuple[str, Any]]] = {}
    all_tags: set[str] = set()
    for cls, tag in configs:
        all_tags.add(tag)
        for f in msgspec.structs.fields(cls):
            provenance.setdefault(f.name, set()).add(tag)
            values.setdefault(f.name, []).append((tag, field_default(f)))
    return provenance, values, sorted(all_tags)


def _values_uniform(items: list[tuple[str, Any]]) -> bool:
    """True iff every config declares the same default for this field."""
    vals = [v for _tag, v in items]
    return all(v == vals[0] for v in vals[1:])


def _most_common_value(items: list[tuple[str, Any]]) -> Any:
    """The most frequently-declared default (representative placeholder for a
    divergent, commented field). Insertion order (deterministic, sorted by
    discovery) breaks ties stably."""
    counts: dict[str, int] = {}
    for _tag, v in items:
        counts[repr(v)] = counts.get(repr(v), 0) + 1
    top = max(counts, key=lambda r: counts[r])
    for _tag, v in items:
        if repr(v) == top:
            return v
    return items[0][1]


def _divergence_note(items: list[tuple[str, Any]]) -> str:
    """`varies by strategy ...: 0.12=S2,S3; 0.2=S1` — per-value tag groups.

    A tag with two divergent Config classes appears under both values (e.g.
    ``0.001=S11; 0.0004=S11``), which truthfully shows the strategy carries two
    configs that disagree."""
    groups: dict[str, tuple[Any, list[str]]] = {}
    for tag, val in items:
        groups.setdefault(repr(val), (val, []))[1].append(tag)
    parts = []
    for vr in sorted(groups):
        val, tags = groups[vr]
        parts.append(f"{val!r}={','.join(sorted(tags))}")
    return "varies by strategy (keep each strategy's own): " + "; ".join(parts)


def _emit_field(name: str, value: Any, comment: str, *, commented: bool) -> list[str]:
    """Render one field as YAML lines (yaml handles scalar escaping), with the
    provenance comment on the first line; prefix every line with ``#`` when the
    field is disabled-by-default.
    """
    block = yaml.safe_dump({name: value}, default_flow_style=False, sort_keys=False).rstrip("\n")
    lines = block.split("\n")
    if len(lines) == 1:
        lines[0] = f"{lines[0]}   # {comment}"
    else:
        # Multi-line value: comment on its own line above it, else it would be
        # absorbed into the multi-line scalar (R1 audit M4).
        lines = [f"# {comment}"] + lines
    if commented:
        lines = [("#" + ln if ln else "#") for ln in lines]
    return lines


def render_superset(configs: list[tuple[type, str]]) -> str:
    """Render the tiered canonical superset template (a string).

    Active tier = fields declared by ALL strategy tags; commented tier =
    everything else, disabled-by-default with `# used by:` provenance. Within
    each tier, fields are alphabetical for a stable diff.
    """
    provenance, values, all_tags = build_field_table(configs)
    n = len(all_tags)

    in_all = [f for f in provenance if len(provenance[f]) == n]
    shared = sorted(f for f in in_all if _values_uniform(values[f]))
    divergent = sorted(f for f in in_all if not _values_uniform(values[f]))
    specific = sorted(f for f in provenance if len(provenance[f]) < n)

    out: list[str] = [
        "# ===== CANONICAL STRATEGY CONFIG SUPERSET (generated — do not hand-edit) =====",
        "# Source of truth: the live strategy Config dataclasses "
        "(msgspec.structs.fields).",
        "# Regenerate: ntv3 strategy gen-template",
        f"# Strategies covered ({n}): {', '.join(all_tags)}",
        f"# Fields: {len(provenance)} total - {len(shared)} shared+uniform (active), "
        f"{len(divergent)} shared-but-divergent (commented), "
        f"{len(specific)} strategy-specific (commented).",
        "# Each strategy config is a SUBSET of this template: copy it, then keep "
        "the lines you need.",
        "",
        "# ---- Shared core: declared by ALL strategies, same default - active ----",
    ]
    for f in shared:
        out += _emit_field(f, values[f][0][1], "all strategies", commented=False)

    out += [
        "",
        "# ---- Shared but DIVERGENT defaults: commented so each strategy keeps "
        "its own value ----",
    ]
    for f in divergent:
        out += _emit_field(
            f, _most_common_value(values[f]), _divergence_note(values[f]), commented=True
        )

    out += [
        "",
        "# ---- Strategy-specific: commented = disabled; uncomment to use ----",
    ]
    for f in specific:
        used = ", ".join(sorted(provenance[f]))
        out += _emit_field(f, values[f][0][1], f"used by: {used}", commented=True)

    return "\n".join(out) + "\n"

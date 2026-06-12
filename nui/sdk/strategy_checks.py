"""nui.sdk.strategy_checks — the 6 strategy authoring checks, as reusable functions.

Single source of truth for the LD-18 strategy authoring/validation checks
(canonical plan §5.1.2, B.1.T2.b). Both the NT-V3 CI gates
(``tests/test_w_*.py`` and friends) AND ``ntv3 strategy validate`` call into
these functions, so the operator gets the same feedback locally that CI gives
at merge time.

The 6 checks (canonical plan §5.1.2):

==  ============================  ============  =====================================================
#   Check                         Scope         What it asserts
==  ============================  ============  =====================================================
1   gate uniformity               alias-scoped  every canonical gate toggle is present in the YAML
2   strategy_id derivation        alias-scoped  strategy_id agrees across the 4 in-tree sources
3   MRO snapshot                  alias-scoped  strategy matches the canonical 4-mixin chain
4   forbid_unknown_fields         alias-scoped  the Config sets ``forbid_unknown_fields=True``
5   mixin signature snapshot      fleet-wide    shared-mixin signatures match the committed snapshot
6   DSN-loader uniqueness         fleet-wide    every PG service provisions the DSN uniformly
==  ============================  ============  =====================================================

Checks 5 and 6 are **fleet-wide invariants** — they validate shared
infrastructure, not one strategy. ``ntv3 strategy validate <alias>`` runs them
too, but labels them as fleet-wide in its output so the operator understands a
failure there is not specific to the strategy being authored.

Design notes
============
- Every check function takes **explicit inputs** (paths, classes) and returns a
  :class:`CheckResult`. No pytest, no import-time fleet discovery, no environment
  side-effects. The CI gate tests keep their own fleet inventories (the list of
  10 strategies, etc.) and the ``test_all_ten_*`` sanity tests; they call these
  functions per item. ``ntv3 strategy validate`` resolves a single alias and
  calls the same functions for that alias plus the two fleet-wide ones.
- The canonical constants (the 15 gate toggles, the canonical MRO tail, the
  shared-mixin class set, the DSN provisioning targets) live here so the gate
  and the CLI never drift apart.

Citation: canonical plan §5.1.2 (B1.T2 — the 6 LD-18-aligned checks).
"""
from __future__ import annotations

import importlib
import inspect
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# --------------------------------------------------------------------------- #
# Default repo roots. Callers may override; these match the existing CI gates. #
# --------------------------------------------------------------------------- #

# nui/sdk/strategy_checks.py → parents[2] is the NT-V3 repo root.
NT_V3_ROOT_DEFAULT: Path = Path(__file__).resolve().parents[2]
NS_REPO_DEFAULT: Path = Path("/home/neelesh/Nautilus_Strategies")


def _ensure_ns_on_path(ns_repo: Path) -> None:
    """Make ``from strategies.shared.* import ...`` resolvable (idempotent)."""
    if str(ns_repo) not in sys.path:
        sys.path.insert(0, str(ns_repo))


# --------------------------------------------------------------------------- #
# Result type                                                                  #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class CheckResult:
    """The outcome of a single authoring check.

    ``name``    — human-readable check name (e.g. "gate uniformity").
    ``scope``   — "alias" (about one strategy) or "fleet" (a shared invariant).
    ``passed``  — True if the check holds.
    ``summary`` — one-line result, suitable for a single console line.
    ``details`` — extra lines elaborating a failure (empty on pass). These carry
                  the actionable remediation text the operator needs at 3 AM.
    """

    name: str
    scope: str
    passed: bool
    summary: str
    details: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.scope not in ("alias", "fleet"):
            raise ValueError(f"scope must be 'alias' or 'fleet'; got {self.scope!r}")


# --------------------------------------------------------------------------- #
# Canonical constants (single source of truth shared by gates + CLI)           #
# --------------------------------------------------------------------------- #

# Canonical 15-toggle gate set per GATE_REGISTRY.md table. `g7_volume_sort`
# is the canonical name (no `_enabled` suffix). See test_w_gate_registry_
# uniformity.py header for the history of the 15-vs-16 count.
CANONICAL_GATE_TOGGLES: frozenset[str] = frozenset({
    "g1_enabled",
    "g2_enabled",
    "g9_enabled",
    "g9_liq_enabled",
    "g7_volume_sort",
    "rc1_enabled",
    "reg_v11_enabled",
    "s13_enabled",
    "s14_enabled",
    "vscore_enabled",
    "gamma_enabled",
    "g2_ho_enabled",
    "gvwap_macro_enabled",
    "gvwap_dev_enabled",
    "gvwap_width_enabled",
})

# Canonical 4-mixin MRO chain per strategies/shared/MIXIN_ORDER.md.
CANONICAL_MRO_TAIL: tuple[str, ...] = (
    "OrderLifecycleMixin",
    "PositionMetadataMixin",
    "SLGateMixin",
    "DailyPnLKillMixin",
    "Strategy",
)

# The 4 shared mixin classes whose public signatures are snapshot-frozen.
SHARED_MIXIN_CLASSES: tuple[str, ...] = (
    "strategies.shared.sl_gate_mixin:SLGateMixin",
    "strategies.shared.position_metadata_mixin:PositionMetadataMixin",
    "strategies.shared.order_lifecycle_mixin:OrderLifecycleMixin",
    "strategies.shared.daily_pnl_kill_mixin:DailyPnLKillMixin",
)

# Documented public-by-convention method prefixes on the shared mixins.
_MIXIN_CONTRACT_PREFIXES: tuple[str, ...] = (
    "_sl_", "_pnl_", "_olm_", "_pmm_", "_daily_pnl_kill_",
)

# PG-touching ops services that must each provision a DSN. (service, env var,
# secret name) — see test_dsn_provisioning.py / AUD-025.
DSN_PROVISIONING_TARGETS: tuple[tuple[str, str, str], ...] = (
    ("manager",              "POSTGRES_DSN_FILE",      "pg_dsn"),
    ("telegram-relay",       "TRADING_OPS_DSN_FILE",   "pg_dsn"),
    ("health-monitor",       "POSTGRES_DSN_FILE",      "pg_dsn"),
    ("binance-data-updater", "PG_MARKETDATA_DSN_FILE", "pg_dsn"),
)

# Container-side prefix used in overlay `command:` --config paths.
_CONTAINER_STRATEGIES_PREFIX = "/app/strategies/"


# --------------------------------------------------------------------------- #
# Small shared YAML / class helpers                                            #
# --------------------------------------------------------------------------- #


def read_yaml(path: Path) -> dict[str, Any]:
    """Load a YAML file into a dict (empty dict for empty files)."""
    with path.open() as f:
        return yaml.safe_load(f) or {}


def flatten_keys(node: Any, out: set[str]) -> None:
    """Walk a YAML tree, collecting every mapping key (any nesting depth).

    Tolerates ``strategy.g1_enabled`` and a top-level ``g1_enabled`` alike —
    what matters is whether the key appears anywhere in the document.
    """
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str):
                out.add(k)
            flatten_keys(v, out)
    elif isinstance(node, list):
        for item in node:
            flatten_keys(item, out)


def import_class(spec: str, ns_repo: Path = NS_REPO_DEFAULT) -> type:
    """Import a class given a ``module.path:ClassName`` dotted spec."""
    _ensure_ns_on_path(ns_repo)
    module_path, _, class_name = spec.partition(":")
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def filtered_mro_names(cls: type) -> list[str]:
    """Return ``cls.__mro__[1:]`` truncated at (and including) ``Strategy``.

    Anything below ``Strategy`` (Actor / Component / object) is NT-core base
    infrastructure and is not part of the canonical-chain contract.
    """
    names = [c.__name__ for c in cls.__mro__[1:]]
    if "Strategy" not in names:
        raise AssertionError(
            f"{cls.__name__} bases {names!r} do not contain 'Strategy'"
        )
    return names[: names.index("Strategy") + 1]


# --------------------------------------------------------------------------- #
# Overlay / strategy_id extraction helpers (shared by check #2 + alias resolve)#
# --------------------------------------------------------------------------- #


def single_service(compose_doc: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Each overlay is single-service by convention; return (name, svc_dict)."""
    if not isinstance(compose_doc, dict):
        raise AssertionError(
            f"Overlay must be a YAML mapping; got {type(compose_doc).__name__}"
        )
    services = compose_doc.get("services") or {}
    if len(services) != 1:
        raise AssertionError(
            f"Overlay must declare exactly one service; got {len(services)}: "
            f"{sorted(services)}"
        )
    name, svc = next(iter(services.items()))
    return name, svc


def extract_env_strategy_id(svc: dict[str, Any]) -> str:
    env = svc.get("environment") or {}
    if isinstance(env, list):
        for item in env:
            if isinstance(item, str) and item.startswith("NAUTILUS_UI_STRATEGY_ID="):
                return item.split("=", 1)[1].strip()
        return ""
    return str(env.get("NAUTILUS_UI_STRATEGY_ID", "")).strip()


def extract_label_strategy_id(svc: dict[str, Any]) -> str:
    labels = svc.get("labels") or {}
    if isinstance(labels, list):
        for item in labels:
            if isinstance(item, str) and item.startswith("nautilus.strategy_id="):
                return item.split("=", 1)[1].strip()
        return ""
    return str(labels.get("nautilus.strategy_id", "")).strip()


def extract_config_path_from_command(
    svc: dict[str, Any], ns_strategies_dir: Path
) -> Path:
    """Parse ``--config /app/strategies/<rel>`` from the overlay command and
    rewrite the container prefix to the host strategies-repo path.
    """
    cmd = svc.get("command")
    if isinstance(cmd, str):
        tokens = cmd.split()
    elif isinstance(cmd, list):
        tokens = [str(t) for t in cmd]
    else:
        raise AssertionError(
            f"Overlay command must be str or list; got {type(cmd).__name__}"
        )

    container_path: str | None = None
    for i, tok in enumerate(tokens):
        if tok == "--config" and i + 1 < len(tokens):
            container_path = tokens[i + 1]
            break
    if not container_path:
        raise AssertionError("Overlay command lacks `--config <path>`")
    if not container_path.startswith(_CONTAINER_STRATEGIES_PREFIX):
        raise AssertionError(
            f"Overlay --config path must start with {_CONTAINER_STRATEGIES_PREFIX!r}; "
            f"got {container_path!r}"
        )
    rel = container_path[len(_CONTAINER_STRATEGIES_PREFIX):]
    host_path = ns_strategies_dir / rel
    if not host_path.exists():
        raise AssertionError(
            f"Strategy YAML referenced by overlay does not exist on host: {host_path}"
        )
    return host_path


def extract_yaml_strategy_id(strat_yaml: dict[str, Any]) -> str:
    nui = strat_yaml.get("nui") or {}
    return str(nui.get("strategy_id", "")).strip()


def extract_dataclass_strategy_id(
    strat_yaml_path: Path, strat_yaml: dict[str, Any], ns_repo: Path
) -> str:
    """Import the Config class via ``config_path`` and read ``nui_strategy_id``.

    msgspec.Struct defaults live in ``__struct_defaults__`` aligned with
    ``__struct_fields__``; fall back to attribute access for non-msgspec.
    """
    config_path = strat_yaml.get("config_path")
    if not config_path:
        raise AssertionError(f"{strat_yaml_path}: missing `config_path` key")

    _ensure_ns_on_path(ns_repo)
    from strategies.shared.validate_yamls import resolve_config_class  # type: ignore

    cls = resolve_config_class(strat_yaml_path, str(config_path), ns_repo)
    fields = getattr(cls, "__struct_fields__", None)
    defaults = getattr(cls, "__struct_defaults__", None)
    if fields and defaults:
        try:
            idx = fields.index("nui_strategy_id")
        except ValueError:
            raise AssertionError(f"{cls.__name__}: no `nui_strategy_id` field")
        return str(defaults[idx]).strip()
    val = getattr(cls, "nui_strategy_id", None)
    if val is None:
        raise AssertionError(f"{cls.__name__}: no `nui_strategy_id` default")
    return str(val).strip()


# --------------------------------------------------------------------------- #
# Mixin-signature snapshot helpers (shared by check #5)                        #
# --------------------------------------------------------------------------- #


def is_contract_method(name: str) -> bool:
    """True if ``name`` is part of the shared-mixin public contract surface.

    Includes any non-underscore method plus the documented ``_sl_`` / ``_pnl_``
    / ``_olm_`` / ``_pmm_`` / ``_daily_pnl_kill_`` prefixes (these are called by
    name from strategies). Excludes dunders and plain one-underscore privates.
    """
    if name.startswith("__") and name.endswith("__"):
        return False
    if not name.startswith("_"):
        return True
    return any(name.startswith(p) for p in _MIXIN_CONTRACT_PREFIXES)


def signature_str(method: object) -> str:
    """Stable string form of a method signature, e.g.
    ``(self, high: float, low: float) -> None``.
    """
    try:
        sig = inspect.signature(method)  # type: ignore[arg-type]
    except (ValueError, TypeError) as e:
        return f"<unintrospectable: {type(e).__name__}: {e}>"
    return str(sig)


def build_mixin_snapshot(ns_repo: Path = NS_REPO_DEFAULT) -> dict[str, dict[str, str]]:
    """Build the current shared-mixin signature snapshot.

    Shape: ``{ "<module>:<Class>": { "<method>": "<signature>", ... }, ... }``.
    Only methods defined on the mixin itself (not inherited) and only contract
    methods (per :func:`is_contract_method`) are captured.
    """
    out: dict[str, dict[str, str]] = {}
    for spec in SHARED_MIXIN_CLASSES:
        cls = import_class(spec, ns_repo)
        members: dict[str, str] = {}
        for name in sorted(vars(cls)):
            if not is_contract_method(name):
                continue
            attr = getattr(cls, name)
            if not callable(attr):
                continue
            members[name] = signature_str(attr)
        out[spec] = members
    return out


def diff_mixin_snapshots(
    current: dict[str, dict[str, str]], snapshot: dict[str, dict[str, str]]
) -> list[str]:
    """Return a human-readable list of ADDED / REMOVED / CHANGED signature
    lines between ``current`` and ``snapshot`` (empty when they agree).
    """
    diff_lines: list[str] = []
    for cls_spec in sorted(set(current) | set(snapshot)):
        cur_methods = current.get(cls_spec, {})
        snap_methods = snapshot.get(cls_spec, {})
        for m in sorted(set(cur_methods) | set(snap_methods)):
            cur_sig = cur_methods.get(m)
            snap_sig = snap_methods.get(m)
            if cur_sig == snap_sig:
                continue
            if snap_sig is None:
                diff_lines.append(f"  ADDED    {cls_spec}::{m}{cur_sig}")
            elif cur_sig is None:
                diff_lines.append(f"  REMOVED  {cls_spec}::{m}{snap_sig}")
            else:
                diff_lines.append(
                    f"  CHANGED  {cls_spec}::{m}\n"
                    f"    snapshot: {snap_sig}\n"
                    f"    current : {cur_sig}"
                )
    return diff_lines


# --------------------------------------------------------------------------- #
# The 6 checks                                                                 #
# --------------------------------------------------------------------------- #


def check_gate_uniformity(strategy_yaml_path: Path) -> CheckResult:
    """Check #1 — every canonical gate toggle is present in the strategy YAML."""
    name = "gate uniformity"
    if not strategy_yaml_path.exists():
        return CheckResult(
            name, "alias", False,
            f"strategy YAML not found: {strategy_yaml_path}",
        )
    present: set[str] = set()
    flatten_keys(read_yaml(strategy_yaml_path), present)
    missing = CANONICAL_GATE_TOGGLES - present
    if not missing:
        return CheckResult(
            name, "alias", True,
            f"all {len(CANONICAL_GATE_TOGGLES)} canonical gate toggles present",
        )
    return CheckResult(
        name, "alias", False,
        f"missing {len(missing)} canonical gate toggle(s)",
        (
            f"missing: {sorted(missing)}",
            "Add each missing key with a `false` default to the YAML AND the "
            "matching Config dataclass field (GATE_REGISTRY.md §'Adding a new "
            "gate to the canonical schema'). Defaults MUST be false to preserve "
            "current behaviour (LD-36).",
        ),
    )


def check_strategy_id_agreement(
    overlay_path: Path,
    ns_repo: Path = NS_REPO_DEFAULT,
) -> CheckResult:
    """Check #2 — strategy_id agrees across the 4 in-tree sources.

    Sources: overlay env ``NAUTILUS_UI_STRATEGY_ID``, overlay label
    ``nautilus.strategy_id``, strategy YAML ``nui.strategy_id``, and the Config
    dataclass ``nui_strategy_id`` default.
    """
    name = "strategy_id derivation"
    ns_strategies_dir = ns_repo / "strategies"
    overlay = read_yaml(overlay_path)
    svc_name, svc = single_service(overlay)

    env_sid = extract_env_strategy_id(svc)
    label_sid = extract_label_strategy_id(svc)
    if not env_sid:
        return CheckResult(name, "alias", False,
                           "overlay NAUTILUS_UI_STRATEGY_ID env is empty")
    if not label_sid:
        return CheckResult(name, "alias", False,
                           "overlay nautilus.strategy_id label is empty")

    strat_yaml_path = extract_config_path_from_command(svc, ns_strategies_dir)
    strat_yaml = read_yaml(strat_yaml_path)
    yaml_sid = extract_yaml_strategy_id(strat_yaml)
    if not yaml_sid:
        return CheckResult(name, "alias", False,
                           f"{strat_yaml_path.name}: nui.strategy_id missing/empty")

    dataclass_sid = extract_dataclass_strategy_id(strat_yaml_path, strat_yaml, ns_repo)
    if not dataclass_sid:
        return CheckResult(name, "alias", False,
                           "dataclass `nui_strategy_id` default is empty")

    sources = {
        "env (NAUTILUS_UI_STRATEGY_ID)": env_sid,
        "label (nautilus.strategy_id)": label_sid,
        "yaml (nui.strategy_id)":        yaml_sid,
        "dataclass (nui_strategy_id)":   dataclass_sid,
    }
    if len(set(sources.values())) == 1:
        return CheckResult(name, "alias", True,
                           f"strategy_id agrees across all 4 sources ({env_sid})")
    return CheckResult(
        name, "alias", False,
        f"strategy_id disagrees across 4 sources ({svc_name})",
        tuple(f"  {k:32s} = {v!r}" for k, v in sources.items())
        + ("Resolve per docs/STRATEGY_DEPLOYMENT.md 'Strategy ID propagation'.",),
    )


def check_canonical_mro(strategy_cls: type) -> CheckResult:
    """Check #3 — the strategy class matches the canonical 4-mixin MRO chain,
    OR (B-006+) is a composed-service migration that has left the mixin chain."""
    name = "MRO snapshot"
    actual = tuple(filtered_mro_names(strategy_cls))

    # B-006 (M5) onward: a strategy that declares `_NTV3_COMPOSED_SERVICES` has
    # migrated off the 4-mixin chain to composed services. For it the canonical
    # contract is INVERTED — it must NOT still inherit any deprecated mixin.
    # Behavior preservation is proven separately by the per-strategy LD-22 parity
    # gate (tests/migration/test_<alias>_parity.py).
    composed = getattr(strategy_cls, "_NTV3_COMPOSED_SERVICES", None)
    if composed:
        deprecated = {
            "OrderLifecycleMixin", "PositionMetadataMixin",
            "SLGateMixin", "DailyPnLKillMixin",
        }
        leaked = [m for m in actual if m in deprecated]
        if leaked:
            return CheckResult(
                name, "alias", False,
                f"{strategy_cls.__name__}: composed-service migration still "
                f"inherits deprecated mixin(s) {leaked}",
                (
                    f"  declared services: {list(composed)}",
                    f"  residual mixins:   {leaked}",
                    "Remove the mixin inheritance — the service holds the behavior.",
                ),
            )
        return CheckResult(
            name, "alias", True,
            f"composed-service migration ({', '.join(composed)}); off the mixin chain",
        )

    if actual == CANONICAL_MRO_TAIL:
        return CheckResult(name, "alias", True,
                           "matches the canonical 4-mixin chain")
    return CheckResult(
        name, "alias", False,
        f"{strategy_cls.__name__}: MRO drift from canonical chain",
        (
            f"  expected: {list(CANONICAL_MRO_TAIL)}",
            f"  actual:   {list(actual)}",
            "See strategies/shared/MIXIN_ORDER.md for the canonical order. If a "
            "new mixin was added intentionally, update MIXIN_ORDER.md AND "
            "CANONICAL_MRO_TAIL in nui/sdk/strategy_checks.py in the same PR.",
        ),
    )


def check_forbid_unknown_fields(config_cls: type) -> CheckResult:
    """Check #4 — the Config declares ``forbid_unknown_fields=True``."""
    name = "forbid_unknown_fields"
    struct_config = getattr(config_cls, "__struct_config__", None)
    if struct_config is None:
        return CheckResult(
            name, "alias", False,
            f"{config_cls.__name__} has no __struct_config__ "
            f"(is it a msgspec.Struct subclass?)",
        )
    actual = getattr(struct_config, "forbid_unknown_fields", None)
    if actual is True:
        return CheckResult(name, "alias", True,
                           "Config sets forbid_unknown_fields=True")
    return CheckResult(
        name, "alias", False,
        f"{config_cls.__name__} declares forbid_unknown_fields={actual!r}; expected True",
        (
            "Add `forbid_unknown_fields=True` to the class declaration "
            "(alongside `frozen=True`), per AUD-035 / W1.T1. A typo or stale "
            "YAML key would otherwise be silently dropped instead of failing "
            "boot loudly with the offending key named.",
        ),
    )


def check_mixin_signatures(
    snapshot: dict[str, dict[str, str]],
    ns_repo: Path = NS_REPO_DEFAULT,
) -> CheckResult:
    """Check #5 (fleet-wide) — shared-mixin signatures match the committed snapshot.

    ``snapshot`` is the committed ground truth (load it from
    ``tests/snapshots/mixin_signatures.json``). An empty snapshot is treated as
    a failure here (the CLI/gate should surface "no committed snapshot"); the
    bootstrap-write path stays in the test, not in this pure check.
    """
    name = "mixin signature snapshot"
    if not snapshot:
        return CheckResult(
            name, "fleet", False,
            "no committed shared-mixin signature snapshot found",
            (
                "Bootstrap it once via the CI gate "
                "(tests/test_shared_mixin_signatures.py) and commit the JSON.",
            ),
        )
    current = build_mixin_snapshot(ns_repo)
    diff_lines = diff_mixin_snapshots(current, snapshot)
    if not diff_lines:
        return CheckResult(name, "fleet", True,
                           f"all {len(SHARED_MIXIN_CLASSES)} shared mixins match the snapshot")
    return CheckResult(
        name, "fleet", False,
        "shared-mixin signature drift detected",
        tuple(diff_lines)
        + (
            "Strategies call these methods by name; renaming or changing a "
            "signature is a breaking change. If intentional, regenerate the "
            "snapshot in the same PR that updates the call sites:",
            "  UPDATE_MIXIN_SIGNATURE_SNAPSHOT=1 python3 -m pytest "
            "tests/test_shared_mixin_signatures.py",
            "Otherwise, revert the change.",
        ),
    )


def check_dsn_service_provisioning(
    compose: dict[str, Any], service: str, env_var: str, secret_name: str
) -> CheckResult:
    """One PG service declares its ``*_DSN_FILE`` env var AND mounts the secret.

    Takes an already-loaded compose dict so a caller checking many services
    parses the file once. Returns a per-service :class:`CheckResult`.
    """
    name = f"DSN provisioning ({service})"
    services = compose.get("services", {})
    svc = services.get(service)
    if svc is None:
        return CheckResult(name, "fleet", False, f"service '{service}' missing from compose")

    problems: list[str] = []
    env = svc.get("environment", {})
    if isinstance(env, list):
        env_keys = {item.split("=", 1)[0] for item in env if isinstance(item, str)}
    else:
        env_keys = set(env.keys())
    if env_var not in env_keys:
        problems.append(
            f"  service '{service}' missing env var '{env_var}' "
            f"(canonical DSN resolver, AUD-025)"
        )

    secrets = svc.get("secrets", [])
    if isinstance(secrets, list):
        secret_names = {
            (item if isinstance(item, str) else item.get("source", ""))
            for item in secrets
        }
    else:
        secret_names = set()
    if secret_name not in secret_names:
        problems.append(
            f"  service '{service}' missing secret '{secret_name}' "
            f"(canonical DSN resolver, AUD-025)"
        )

    if not problems:
        return CheckResult(name, "fleet", True,
                           f"service '{service}' provisions {env_var} + {secret_name}")
    return CheckResult(name, "fleet", False,
                       f"service '{service}' DSN provisioning incomplete", tuple(problems))


def check_dsn_pg_secret_defined(compose: dict[str, Any]) -> CheckResult:
    """The ``pg_dsn`` secret is declared in compose's top-level ``secrets:``."""
    name = "DSN top-level secret"
    if "pg_dsn" in (compose.get("secrets", {}) or {}):
        return CheckResult(name, "fleet", True, "top-level 'secrets:' declares 'pg_dsn'")
    return CheckResult(name, "fleet", False,
                       "top-level 'secrets:' must declare 'pg_dsn'")


def check_dsn_provisioning(
    compose_file: Path,
    targets: tuple[tuple[str, str, str], ...] = DSN_PROVISIONING_TARGETS,
) -> CheckResult:
    """Check #6 (fleet-wide) — every PG-touching service provisions the DSN.

    Aggregates :func:`check_dsn_service_provisioning` over every target plus
    :func:`check_dsn_pg_secret_defined` into one fleet result. This is the
    holistic form ``ntv3 strategy validate`` calls; the CI gate calls the
    granular forms above to keep its per-service test granularity.
    """
    name = "DSN-loader uniqueness"
    if not compose_file.exists():
        return CheckResult(name, "fleet", False,
                           f"compose file not found: {compose_file}")
    compose = read_yaml(compose_file)

    problems: list[str] = []
    for service, env_var, secret_name in targets:
        r = check_dsn_service_provisioning(compose, service, env_var, secret_name)
        if not r.passed:
            problems.extend(r.details or (r.summary,))
    secret_r = check_dsn_pg_secret_defined(compose)
    if not secret_r.passed:
        problems.append(f"  {secret_r.summary}")

    if not problems:
        return CheckResult(
            name, "fleet", True,
            f"all {len(targets)} PG services provision the DSN uniformly",
        )
    return CheckResult(name, "fleet", False,
                       f"{len(problems)} DSN provisioning problem(s)",
                       tuple(problems))


# --------------------------------------------------------------------------- #
# Alias resolution (for `ntv3 strategy validate <alias>`)                      #
# --------------------------------------------------------------------------- #


class AliasResolutionError(Exception):
    """Raised when an alias cannot be resolved to a strategy's artifacts."""


@dataclass(frozen=True)
class ResolvedStrategy:
    """Everything the alias-scoped checks need, derived from one overlay."""

    alias: str
    overlay_path: Path
    strategy_yaml_path: Path
    strategy_cls: type
    config_cls: type


def resolve_alias(
    alias: str,
    nt_v3_root: Path = NT_V3_ROOT_DEFAULT,
    ns_repo: Path = NS_REPO_DEFAULT,
) -> ResolvedStrategy:
    """Resolve a strategy alias to its overlay, YAML, strategy class, Config class.

    The alias is the overlay stem in ``strategies.d/`` (== container name), e.g.
    ``s2-zvwap-strategy``. From the overlay's ``--config`` we find the strategy
    YAML; from the YAML's ``strategy_path`` / ``config_path`` we import both
    classes. Raises :class:`AliasResolutionError` with operator-readable text on
    any failure.
    """
    overlay_path = nt_v3_root / "strategies.d" / f"{alias}.yml"
    if not overlay_path.exists():
        available = sorted(
            p.stem for p in (nt_v3_root / "strategies.d").glob("*.yml")
            if not p.name.startswith("_")
        )
        raise AliasResolutionError(
            f"No overlay for alias '{alias}' at {overlay_path}.\n"
            f"Known aliases: {', '.join(available)}"
        )

    try:
        overlay = read_yaml(overlay_path)
        _, svc = single_service(overlay)
        strategy_yaml_path = extract_config_path_from_command(svc, ns_repo / "strategies")
        strat_yaml = read_yaml(strategy_yaml_path)
    except (AssertionError, yaml.YAMLError) as e:
        raise AliasResolutionError(str(e)) from e

    if not isinstance(strat_yaml, dict):
        raise AliasResolutionError(
            f"{strategy_yaml_path.name}: strategy YAML must be a mapping; "
            f"got {type(strat_yaml).__name__}"
        )

    strategy_path = strat_yaml.get("strategy_path")
    config_path = strat_yaml.get("config_path")
    if not strategy_path:
        raise AliasResolutionError(
            f"{strategy_yaml_path.name}: missing `strategy_path` "
            f"(needed to import the strategy class for the MRO check)"
        )
    if not config_path:
        raise AliasResolutionError(
            f"{strategy_yaml_path.name}: missing `config_path` "
            f"(needed to import the Config class)"
        )

    _ensure_ns_on_path(ns_repo)
    from strategies.shared.validate_yamls import resolve_config_class  # type: ignore

    try:
        strategy_cls = resolve_config_class(strategy_yaml_path, str(strategy_path), ns_repo)
        config_cls = resolve_config_class(strategy_yaml_path, str(config_path), ns_repo)
    except Exception as e:  # noqa: BLE001 — a strategy module may raise anything
        # at import time (RuntimeError, KeyError from os.environ, a module-level
        # assert, etc.). Whatever it is, it means "could not load this strategy"
        # → a clean operator-readable AliasResolutionError, not a raw traceback.
        raise AliasResolutionError(
            f"Could not import strategy/config class for '{alias}': "
            f"{type(e).__name__}: {e}"
        ) from e

    return ResolvedStrategy(
        alias=alias,
        overlay_path=overlay_path,
        strategy_yaml_path=strategy_yaml_path,
        strategy_cls=strategy_cls,
        config_cls=config_cls,
    )

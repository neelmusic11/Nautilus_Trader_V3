"""A1.T4 / AUD-040 CI gate — strategy_id 4-source in-tree agreement.

For every overlay in `strategies.d/*.yml`, assert the strategy identifier
agrees across the 4 in-tree sources:

  1. Overlay env  — `services.<svc>.environment.NAUTILUS_UI_STRATEGY_ID`
  2. Overlay label — `services.<svc>.labels.nautilus.strategy_id`
  3. Strategy YAML — `nui.strategy_id`
  4. Dataclass default — `<Config>.nui_strategy_id`

The 5th source (PG `strategies.id` runtime UPSERT) is deferred until
testcontainers-python lands in Phase A.1 per LD-33. Live PG agreement was
verified out-of-band by the 2026-05-20 audit
(`AUDIT_NT-V3_2026_05_20_VERIFIED.md:362-370`); this gate covers the
sources that diverge silently at *deploy time* — which is what FM-03
(strategy_id 5-place agreement) actually catches.

Citation:
- `AUDIT_NT-V3_2026_05_20_VERIFIED.md:391-393` (AUD-040 VERIFIED HIGH)
- `docs/audit_2026_05_20/22_wiring_verification.md:305-376`
- Canonical plan §4.2.1 A1.T4

Per LD-18 (b) this gate is one of the 4 mandatory CI gates from
Phase A.1 onward.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

# Repo roots.
NT_V3_ROOT = Path(__file__).resolve().parent.parent
NS_REPO = Path("/home/neelesh/Nautilus_Strategies")
NS_STRATEGIES_DIR = NS_REPO / "strategies"

# Reuse the validate_yamls helper that W1.T1 shipped — it already
# resolves `<module>:<ClassName>` against the directory of the YAML.
if str(NS_REPO) not in sys.path:
    sys.path.insert(0, str(NS_REPO))

OVERLAY_DIR = NT_V3_ROOT / "strategies.d"

# Container-side prefix used in overlay `command:` --config paths.
CONTAINER_STRATEGIES_PREFIX = "/app/strategies/"


def _discover_overlays() -> list[Path]:
    """Return overlay YAMLs to gate — skips README + the template example."""
    out: list[Path] = []
    for p in sorted(OVERLAY_DIR.glob("*.yml")):
        if p.name.startswith("_"):
            continue
        out.append(p)
    return out


OVERLAYS = _discover_overlays()


def _single_service(compose_doc: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Each overlay is single-service by convention; return (svc_name, svc_dict)."""
    services = compose_doc.get("services") or {}
    if len(services) != 1:
        raise AssertionError(
            f"Overlay must declare exactly one service; got {len(services)}: "
            f"{sorted(services)}"
        )
    name, svc = next(iter(services.items()))
    return name, svc


def _extract_env_strategy_id(svc: dict[str, Any]) -> str:
    env = svc.get("environment") or {}
    # Compose accepts both dict and list-of-"KEY=value" forms; production
    # overlays all use the dict form, but handle both for robustness.
    if isinstance(env, list):
        for item in env:
            if isinstance(item, str) and item.startswith("NAUTILUS_UI_STRATEGY_ID="):
                return item.split("=", 1)[1].strip()
        return ""
    val = env.get("NAUTILUS_UI_STRATEGY_ID", "")
    return str(val).strip()


def _extract_label_strategy_id(svc: dict[str, Any]) -> str:
    labels = svc.get("labels") or {}
    if isinstance(labels, list):
        for item in labels:
            if isinstance(item, str) and item.startswith("nautilus.strategy_id="):
                return item.split("=", 1)[1].strip()
        return ""
    return str(labels.get("nautilus.strategy_id", "")).strip()


def _extract_config_path_from_command(svc: dict[str, Any]) -> Path:
    """Parse `--config /app/strategies/<rel>` out of the overlay command.

    Rewrites the container prefix to the host strategies-repo path so we can
    read the strategy YAML directly from the test process.
    """
    cmd = svc.get("command")
    if isinstance(cmd, str):
        tokens = cmd.split()
    elif isinstance(cmd, list):
        tokens = [str(t) for t in cmd]
    else:
        raise AssertionError(f"Overlay command must be str or list; got {type(cmd).__name__}")

    # Find `--config <path>`.
    container_path: str | None = None
    for i, tok in enumerate(tokens):
        if tok == "--config" and i + 1 < len(tokens):
            container_path = tokens[i + 1]
            break
    if not container_path:
        raise AssertionError("Overlay command lacks `--config <path>`")
    if not container_path.startswith(CONTAINER_STRATEGIES_PREFIX):
        raise AssertionError(
            f"Overlay --config path must start with {CONTAINER_STRATEGIES_PREFIX!r}; "
            f"got {container_path!r}"
        )
    rel = container_path[len(CONTAINER_STRATEGIES_PREFIX):]
    host_path = NS_STRATEGIES_DIR / rel
    if not host_path.exists():
        raise AssertionError(
            f"Strategy YAML referenced by overlay does not exist on host: {host_path}"
        )
    return host_path


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open() as f:
        return yaml.safe_load(f) or {}


def _extract_yaml_strategy_id(strat_yaml: dict[str, Any]) -> str:
    nui = strat_yaml.get("nui") or {}
    return str(nui.get("strategy_id", "")).strip()


def _extract_dataclass_default(strat_yaml_path: Path, strat_yaml: dict[str, Any]) -> str:
    """Import the Config class via validate_yamls.resolve_config_class and read
    `nui_strategy_id` default.
    """
    config_path = strat_yaml.get("config_path")
    if not config_path:
        raise AssertionError(f"{strat_yaml_path}: missing `config_path` key")

    # validate_yamls is a sibling module installed alongside the repo helper.
    from strategies.shared.validate_yamls import resolve_config_class  # type: ignore

    cls = resolve_config_class(strat_yaml_path, str(config_path), NS_REPO)
    # msgspec.Struct: defaults live in __struct_defaults__ aligned with
    # __struct_fields__. Fall back to getattr for dataclass-like access.
    fields = getattr(cls, "__struct_fields__", None)
    defaults = getattr(cls, "__struct_defaults__", None)
    if fields and defaults:
        try:
            idx = fields.index("nui_strategy_id")
        except ValueError:
            raise AssertionError(
                f"{cls.__name__}: no `nui_strategy_id` field"
            )
        val = defaults[idx]
        return str(val).strip()
    # Fallback for non-msgspec.
    val = getattr(cls, "nui_strategy_id", None)
    if val is None:
        raise AssertionError(f"{cls.__name__}: no `nui_strategy_id` default")
    return str(val).strip()


@pytest.mark.parametrize("overlay_path", OVERLAYS, ids=lambda p: p.stem)
def test_strategy_id_agrees_across_four_in_tree_sources(overlay_path: Path) -> None:
    overlay = _read_yaml(overlay_path)
    svc_name, svc = _single_service(overlay)

    env_sid = _extract_env_strategy_id(svc)
    label_sid = _extract_label_strategy_id(svc)
    assert env_sid, f"{overlay_path.name}: NAUTILUS_UI_STRATEGY_ID env is empty"
    assert label_sid, f"{overlay_path.name}: nautilus.strategy_id label is empty"

    strat_yaml_path = _extract_config_path_from_command(svc)
    strat_yaml = _read_yaml(strat_yaml_path)
    yaml_sid = _extract_yaml_strategy_id(strat_yaml)
    assert yaml_sid, f"{strat_yaml_path}: nui.strategy_id missing/empty"

    dataclass_sid = _extract_dataclass_default(strat_yaml_path, strat_yaml)
    assert dataclass_sid, (
        f"{strat_yaml_path}: dataclass `nui_strategy_id` default is empty"
    )

    sources = {
        "env (NAUTILUS_UI_STRATEGY_ID)": env_sid,
        "label (nautilus.strategy_id)": label_sid,
        "yaml (nui.strategy_id)":        yaml_sid,
        "dataclass (nui_strategy_id)":   dataclass_sid,
    }
    distinct = set(sources.values())
    assert len(distinct) == 1, (
        f"{overlay_path.name} ({svc_name}): strategy_id disagrees across 4 sources.\n"
        + "\n".join(f"  {k:32s} = {v!r}" for k, v in sources.items())
        + "\n\nResolve per docs/STRATEGY_DEPLOYMENT.md \"Strategy ID propagation\"."
    )


def test_all_ten_overlays_discovered() -> None:
    """Sanity: 10 production overlays. If this count changes, update the audit
    baseline and the W-6/W-8 wiring annex.
    """
    assert len(OVERLAYS) == 10, (
        f"Expected 10 production overlays; discovered {len(OVERLAYS)}: "
        f"{[p.name for p in OVERLAYS]}"
    )

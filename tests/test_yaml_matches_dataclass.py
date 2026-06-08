"""B.1.T3.c CI gate — every strategy YAML key maps to a dataclass field.

Per-strategy: every key in a strategy's operator-editable override block
(`strategy:` for 8 strategies, `config:` for S4/S5) MUST be a declared field of
that strategy's own `Config` dataclass. This is the static, CI-time mirror of
the runtime `forbid_unknown_fields` contract — it catches a typo'd or stale YAML
key in NT-V3 CI BEFORE the strategy boots, exactly as
`test_forbid_unknown_fields_coverage.py` mirrors the NS-side forbid gate.

Native: field names come from `msgspec.structs.fields` (NT-core's own
primitive), not a custom helper. Proven clean fleet-wide at authoring time
(canonical plan §5.1.3 / B.1.T3).

Citation:
- Canonical plan §5.1.3 (B1.T3, LD-10); `06_comparison_matrix.md §2 FM-04`.
- docs/CANONICAL_CONFIG_SUPERSET_DESIGN.md §7.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from nui.sdk.config_superset import (
    discover_fleet_config_yamls,
    extract_override_block,
    unknown_yaml_keys,
)

NS_REPO = Path("/home/neelesh/Nautilus_Strategies")

# (yaml_path, config_class, tag) for every tracked production fleet config.
_FLEET = discover_fleet_config_yamls(NS_REPO)


@pytest.mark.parametrize(
    "yaml_path,cls,tag",
    _FLEET,
    ids=[f"{tag}:{cls.__name__}" for (_p, cls, tag) in _FLEET],
)
def test_override_keys_are_known_dataclass_fields(yaml_path: Path, cls, tag: str) -> None:
    doc = yaml.safe_load(yaml_path.read_text()) or {}
    # F6: a YAML must carry exactly ONE override block, not both — otherwise
    # `config:`'s keys would silently escape linting.
    blocks_present = [k for k in ("strategy", "config") if isinstance(doc.get(k), dict)]
    assert len(blocks_present) == 1, (
        f"{yaml_path.relative_to(NS_REPO)}: expected exactly one override block "
        f"(`strategy:` or `config:`); found {blocks_present}"
    )
    override_key, override = extract_override_block(doc)
    assert override_key is not None, (
        f"{yaml_path.relative_to(NS_REPO)}: no `strategy:`/`config:` override "
        f"block found"
    )
    unknown = unknown_yaml_keys(cls, override)
    assert not unknown, (
        f"{yaml_path.relative_to(NS_REPO)} ({cls.__name__}): the override block "
        f"declares key(s) the dataclass does not have: {unknown}.\n"
        f"Either the key is a typo, or it is stale (the field was renamed/removed "
        f"in the Config). Fix the YAML, or update the Config in the same PR. "
        f"(This is the static mirror of the runtime forbid_unknown_fields check.)"
    )


# The exact production fleet tag set. An exact assertion (not a >= floor)
# catches BOTH under-inclusion (a dropped strategy) AND over-inclusion (an
# untracked scratch scaffold leaking in — R1 audit F2). Update deliberately
# when the fleet roster genuinely changes.
_EXPECTED_TAGS = {"S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S11"}


def test_fleet_discovery_matches_expected_roster() -> None:
    """Discovery resolves exactly the production fleet — no empty/vacuous
    parametrization, no scratch over-inclusion, no silently-dropped strategy."""
    tags = {tag for (_p, _c, tag) in _FLEET}
    assert tags == _EXPECTED_TAGS, (
        f"Fleet roster drift: discovered tags {sorted(tags)} != expected "
        f"{sorted(_EXPECTED_TAGS)}. If the fleet genuinely changed, update "
        f"_EXPECTED_TAGS; otherwise discovery is broken (e.g. git-tracked "
        f"filter, or a scratch scaffold leaked in)."
    )

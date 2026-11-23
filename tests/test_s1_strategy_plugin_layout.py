"""
S1 — Shipped docker-compose.yml is platform-only; strategies are plugins.

Verifies:
  - docker-compose.yml has zero strategy services
  - docker-compose.yml has zero /home/neelesh paths
  - strategies.d/README.md is committed (not gitignored)
  - strategies.d/*.yml are gitignored
"""
import os
from pathlib import Path
import subprocess

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE = REPO_ROOT / "docker-compose.yml"
STRAT_DIR = REPO_ROOT / "strategies.d"
GITIGNORE = REPO_ROOT / ".gitignore"


def _read(p: Path) -> str:
    return p.read_text()


def test_compose_has_no_strategy_services():
    """Shipped compose must contain only platform services (no strategies).

    Strategies are characterized by the nt-v3-nautilus-runner image, the
    /app/strategies mount, or the nautilus.strategy_id label. None of these
    may appear in the shipped compose (they belong in strategies.d/*.yml).
    """
    text = _read(COMPOSE)
    services_section = text.split("\nservices:", 1)[1].split("\nvolumes:", 1)[0]
    assert "nt-v3-nautilus-runner" not in services_section, (
        "Shipped compose references the strategy runner image — strategies belong in strategies.d/"
    )
    assert "/app/strategies:" not in services_section
    assert "/app/strategies/" not in services_section, (
        "Shipped compose mounts /app/strategies — strategies belong in strategies.d/"
    )
    assert "nautilus.strategy_id" not in services_section, (
        "Shipped compose carries a strategy_id label — strategies belong in strategies.d/"
    )

    # Whitelist: only the known platform services may be present. Update this
    # list as new platform services land (B1 telegram-relay, B2 health-monitor,
    # B4 docker-socket-proxy).
    import re
    service_names = re.findall(r"^  ([a-z][a-z0-9_-]*):\s*$", services_section, flags=re.M)
    PLATFORM_SERVICES = {
        "postgres",
        "manager",
        "binance-data-updater",   # B3
        "health-monitor",         # B2
        "docker-socket-proxy",    # B4
        "telegram-relay",         # B1
        "backup-scheduler",       # WS-1 Stage 3 v2.6 — Docker-native scheduler container
        "backup-socket-proxy",    # WS-1 Stage 3 v2.6 — dedicated EXEC=1 proxy on internal backup-net
        "redis",                  # NT-core MessageBus stream broker (cdc-translator projector removed — Plan 14 S6)
        "instrument-provider",    # A-6 (Phase A.4) — shared Binance /exchangeInfo cache (mTLS sidecar)
        "accounting-coordinator", # Phase 1 signed read-only account observer
        "spot-accounting-coordinator",  # Spot pool observer; platform service
    }
    extras = set(service_names) - PLATFORM_SERVICES
    assert not extras, (
        f"Unknown service(s) in shipped compose: {extras}. If these are platform "
        f"services, add them to PLATFORM_SERVICES whitelist. If strategies, move "
        f"them to strategies.d/."
    )


def test_compose_has_no_home_neelesh_paths():
    """Personal paths must not ship in compose."""
    assert "/home/neelesh" not in _read(COMPOSE), (
        "docker-compose.yml still references /home/neelesh — should be parameterized via env"
    )


def test_strategies_d_dir_exists():
    assert STRAT_DIR.is_dir(), "strategies.d/ directory missing"


def test_strategies_d_readme_present():
    readme = STRAT_DIR / "README.md"
    assert readme.exists(), "strategies.d/README.md is the operator-facing contract — must be committed"
    content = readme.read_text()
    assert "BYOS" in content or "operator-supplied" in content or "plugin" in content.lower(), (
        "strategies.d/README.md should explain the platform/strategy plugin contract"
    )


def test_strategies_d_yml_is_gitignored():
    """Operator overlay yamls must be gitignored so personal deployments don't ship."""
    gi = _read(GITIGNORE)
    assert "strategies.d/*.yml" in gi, (
        "Add `strategies.d/*.yml` to .gitignore so operator-specific overlays don't ship"
    )


def test_compose_config_validates_with_all_overlays():
    """The merged compose (platform + every overlay in strategies.d/) must be valid YAML
    and resolvable (env vars, secrets, networks). This catches typos in overlays."""
    args = ["docker", "compose", "-f", str(COMPOSE)]
    for overlay in sorted(STRAT_DIR.glob("*.yml")):
        args.extend(["-f", str(overlay)])
    args.extend(["config", "--quiet"])
    # The overlays mount strategies via ${STRATEGIES_DIR}:/app/strategies:ro
    # (enforced by test_overlay_uses_env_var_for_strategies_dir). The real deploy
    # exports STRATEGIES_DIR; when it is unset (CI, fresh clone) compose resolves
    # the bind spec to ":/app/strategies:ro" and `config` fails with
    # "invalid spec: empty section between colons" — which is an env-not-set
    # artifact, not an overlay defect. Provide a placeholder so the merge is
    # validated for YAML/spec correctness (config does not require the path to
    # exist). Respect a real STRATEGIES_DIR if the caller already set one.
    env = {**os.environ}
    env.setdefault("STRATEGIES_DIR", "/opt/nt-strategies")
    result = subprocess.run(
        args, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=30, env=env
    )
    assert result.returncode == 0, (
        f"Merged compose invalid:\nSTDOUT: {result.stdout}\nSTDERR: {result.stderr}"
    )


def test_overlay_uses_env_var_for_strategies_dir():
    """Every overlay must use ${STRATEGIES_DIR}, not a hardcoded path."""
    for overlay in STRAT_DIR.glob("*.yml"):
        text = overlay.read_text()
        assert "/home/neelesh" not in text, (
            f"{overlay} hardcodes /home/neelesh — should use ${{STRATEGIES_DIR}}"
        )
        assert "${STRATEGIES_DIR}" in text, (
            f"{overlay} should mount strategies via ${{STRATEGIES_DIR}}:/app/strategies:ro"
        )

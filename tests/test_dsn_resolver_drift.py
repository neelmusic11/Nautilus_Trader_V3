"""AUD-025 drift gate: nui/sdk/dsn.py byte-identical to all 4 deployment copies.

The canonical DSN resolver lives at nui/sdk/dsn.py. Because each ops container
has a narrow Docker build context, we maintain byte-identical copies at each
deployment path:
  - nui/manager/dsn.py
  - ops/telegram-relay/dsn.py
  - ops/health-monitor/dsn.py
  - ops/binance-data-updater/scripts/dsn.py

This test asserts all 5 are SHA256-identical. If drift is detected, run:
    bash scripts/sync_dsn_resolver.sh

Or install the pre-commit hook so syncing happens automatically:
    pip install pre-commit && pre-commit install
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CANONICAL = REPO_ROOT / "nui" / "sdk" / "dsn.py"
DEPLOYMENT_COPIES = [
    REPO_ROOT / "nui" / "manager" / "dsn.py",
    REPO_ROOT / "ops" / "telegram-relay" / "dsn.py",
    REPO_ROOT / "ops" / "health-monitor" / "dsn.py",
    REPO_ROOT / "ops" / "binance-data-updater" / "scripts" / "dsn.py",
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_canonical_dsn_resolver_exists():
    assert CANONICAL.is_file(), f"canonical source missing: {CANONICAL}"


@pytest.mark.parametrize("deployed", DEPLOYMENT_COPIES, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_deployment_copy_matches_canonical(deployed: Path):
    assert deployed.is_file(), (
        f"deployment copy missing: {deployed}. "
        f"Run `bash scripts/sync_dsn_resolver.sh` to regenerate."
    )
    canonical_hash = _sha256(CANONICAL)
    deployed_hash = _sha256(deployed)
    assert deployed_hash == canonical_hash, (
        f"DSN resolver drift detected: {deployed.relative_to(REPO_ROOT)} "
        f"diverged from canonical {CANONICAL.relative_to(REPO_ROOT)}. "
        f"Regenerate via `bash scripts/sync_dsn_resolver.sh`."
    )


def test_deployment_copy_count_is_4():
    """Sanity guard: if a new ops container is added, its dsn.py path must be
    added to scripts/sync_dsn_resolver.sh AND DEPLOYMENT_COPIES here."""
    assert len(DEPLOYMENT_COPIES) == 4

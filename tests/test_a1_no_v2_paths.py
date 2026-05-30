"""
A1 — V3 must not reference V2 directory paths.

Verifies: docker-compose.yml secrets section uses only ./secrets/ paths,
not /home/neelesh/Nautilus_Trader_V2_Dev_nt_core_integration/.
"""
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE = REPO_ROOT / "docker-compose.yml"
SECRETS_DIR = REPO_ROOT / "secrets"

V2_PATH_TOKEN = "/home/neelesh/Nautilus_Trader_V2"


def _require_secrets_dir() -> None:
    """Tests that inspect ./secrets/* must skip on a fresh clone where the
    operator hasn't run init-secrets.sh yet."""
    if not SECRETS_DIR.is_dir():
        pytest.skip("secrets/ not yet generated — run ./scripts/init-secrets.sh first")
    # CI runners may have an empty secrets/ dir (e.g. created by a workflow
    # step) without any actual secret files. Skip in that case — the tests
    # are designed for operator setup, not unattended CI.
    if not any(SECRETS_DIR.glob("*.secret")):
        pytest.skip("secrets/ exists but is empty — operator hasn't populated yet")


def _read_compose() -> str:
    return COMPOSE.read_text()


def test_compose_secrets_section_has_no_v2_paths():
    """Lines 36–61 (the secrets: section) must use only ./secrets/ paths."""
    text = _read_compose()
    secrets_section = text.split("services:", 1)[0]
    assert V2_PATH_TOKEN not in secrets_section, (
        "docker-compose.yml secrets: section still references V2 directory. "
        "All secret files must be under ./secrets/."
    )


def test_binance_demo_secret_files_present():
    _require_secrets_dir()
    for name in ("binance_demo_api_key", "binance_demo_api_secret"):
        f = REPO_ROOT / "secrets" / f"{name}.secret"
        assert f.exists(), f"Missing required secret file: {f}"
        assert f.stat().st_size > 0, f"Demo secret {f} is empty — populate before running"


def test_binance_live_secret_files_present_even_if_empty():
    """Live keys must exist as files (possibly empty) so compose can mount them."""
    _require_secrets_dir()
    for name in ("binance_live_api_key", "binance_live_api_secret"):
        f = REPO_ROOT / "secrets" / f"{name}.secret"
        assert f.exists(), f"Missing live secret placeholder: {f} (touch it empty if not using live)"


def test_binance_secret_file_permissions():
    """Secret files must be 0600 (owner read/write only)."""
    _require_secrets_dir()
    for name in ("binance_demo_api_key", "binance_demo_api_secret",
                 "binance_live_api_key", "binance_live_api_secret"):
        f = REPO_ROOT / "secrets" / f"{name}.secret"
        if not f.exists():
            continue   # operator opted out of this slot
        mode = f.stat().st_mode & 0o777
        assert mode == 0o600, f"{f} has mode {oct(mode)} — must be 0o600"

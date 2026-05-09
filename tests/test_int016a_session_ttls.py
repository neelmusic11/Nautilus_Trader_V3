"""INT-016A regression — session and refresh TTLs are env-overridable with
sane defaults and bounds. Source-only (no manager run required)."""
from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
AUTH_PY = REPO / "nui" / "manager" / "auth.py"


def _reload_auth(env_overrides=None):
    # Apply overrides, then force a fresh module import so module-level constants
    # re-read environment.
    saved = {}
    for k in ("NAUTILUS_UI_ACCESS_TTL_S", "NAUTILUS_UI_REFRESH_TTL_S"):
        saved[k] = os.environ.pop(k, None)
    if env_overrides:
        os.environ.update(env_overrides)
    import sys
    for mod_name in ("auth", "nui.manager.auth"):
        if mod_name in sys.modules:
            del sys.modules[mod_name]
    sys.path.insert(0, str(REPO / "nui" / "manager"))
    try:
        auth = importlib.import_module("auth")
    finally:
        sys.path.pop(0)
    # Restore env
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    return auth


def test_default_access_ttl_900():
    a = _reload_auth()
    assert a._ACCESS_TOKEN_TTL == 900


def test_default_refresh_ttl_30d():
    a = _reload_auth()
    assert a._REFRESH_TOKEN_TTL == 86400 * 30


def test_env_override_access():
    a = _reload_auth({"NAUTILUS_UI_ACCESS_TTL_S": "1800"})
    assert a._ACCESS_TOKEN_TTL == 1800


def test_env_override_refresh():
    a = _reload_auth({"NAUTILUS_UI_REFRESH_TTL_S": "604800"})
    assert a._REFRESH_TOKEN_TTL == 604800


def test_invalid_value_falls_back_to_default():
    a = _reload_auth({"NAUTILUS_UI_ACCESS_TTL_S": "not-a-number"})
    assert a._ACCESS_TOKEN_TTL == 900


def test_out_of_range_low_falls_back():
    # 30s is below the 60s lower bound for access.
    a = _reload_auth({"NAUTILUS_UI_ACCESS_TTL_S": "30"})
    assert a._ACCESS_TOKEN_TTL == 900


def test_out_of_range_high_falls_back():
    # 1 year is above the 24h upper bound for access.
    a = _reload_auth({"NAUTILUS_UI_ACCESS_TTL_S": str(86400 * 365)})
    assert a._ACCESS_TOKEN_TTL == 900


def test_helper_script_exists_and_executable():
    s = REPO / "scripts" / "rotate_nui_password.sh"
    assert s.exists(), "rotate_nui_password.sh helper script must exist"
    assert s.stat().st_mode & 0o111, "rotate_nui_password.sh must be executable"


def test_doc_exists():
    d = REPO / "docs" / "SESSION_AND_PASSWORD.md"
    assert d.exists()
    body = d.read_text()
    assert "rotate_nui_password.sh" in body
    assert "NAUTILUS_UI_ACCESS_TTL_S" in body
    assert "NAUTILUS_UI_REFRESH_TTL_S" in body


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

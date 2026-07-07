from __future__ import annotations

from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def test_ns4dca_overlay_mounts_marketdata_dsn_secret():
    overlay = yaml.safe_load((ROOT / "strategies.d" / "ns4dca-ctl.yml").read_text())
    service = overlay["services"]["ns4dca-ctl"]

    assert service["environment"]["PG_MARKETDATA_DSN_FILE"] == "/run/secrets/pg_marketdata_dsn"
    assert "pg_marketdata_dsn" in service["secrets"]


def test_ns4dca_overlay_is_gitignore_exception():
    gitignore = (ROOT / ".gitignore").read_text()

    assert "strategies.d/*.yml" in gitignore
    assert "!strategies.d/ns4dca-ctl.yml" in gitignore

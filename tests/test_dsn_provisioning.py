"""AUD-025 companion: every PG-touching docker-compose service has DSN provisioning.

Asserts that the 4 ops services known to need a PostgreSQL DSN each declare:
  1. A *_DSN_FILE environment variable pointing at the secret mount
  2. The corresponding Docker secret mounted into the container

Catches misconfiguration at code-review time before it reaches CI gate /
production. If a new PG-touching service is added to docker-compose.yml,
add it to the EXPECTED dict below.
"""

from __future__ import annotations

from pathlib import Path

import pytest

# The check logic + the PG-service inventory are the single source of truth in
# nui/sdk/strategy_checks.py (B.1.T2.b), shared with `ntv3 strategy validate`.
from nui.sdk.strategy_checks import (
    DSN_PROVISIONING_TARGETS,
    check_dsn_pg_secret_defined,
    check_dsn_service_provisioning,
    read_yaml,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = REPO_ROOT / "docker-compose.yml"
PROVISION_SCRIPT = REPO_ROOT / "scripts" / "provision-db-credentials.sh"

# (service_name, expected_env_dsn_file_var, expected_secret_name)
EXPECTED = DSN_PROVISIONING_TARGETS


@pytest.mark.parametrize("service,env_var,secret_name", EXPECTED,
                         ids=[s[0] for s in EXPECTED])
def test_service_has_dsn_env_and_secret(service: str, env_var: str, secret_name: str):
    compose = read_yaml(COMPOSE_FILE)
    result = check_dsn_service_provisioning(compose, service, env_var, secret_name)
    assert result.passed, f"{result.summary}\n" + "\n".join(result.details)


def test_pg_dsn_secret_defined_at_top_level():
    """The pg_dsn secret must exist in compose's top-level `secrets:` section."""
    compose = read_yaml(COMPOSE_FILE)
    result = check_dsn_pg_secret_defined(compose)
    assert result.passed, result.summary


def test_role_provisioning_uses_configured_database_bootstrap_superuser():
    src = PROVISION_SCRIPT.read_text(encoding="utf-8")

    assert 'PG_BOOTSTRAP_USER="${PG_BOOTSTRAP_USER:-nt_trading_ops}"' in src
    assert 'psql -U "$PG_BOOTSTRAP_USER" -v ON_ERROR_STOP=1' in src


def test_accounting_role_has_dedicated_provisioning_slot():
    src = PROVISION_SCRIPT.read_text(encoding="utf-8")
    assert "accounting_coordinator|accounting_dsn|" in src
    assert "accounting_manager|accounting_manager_dsn|" in src

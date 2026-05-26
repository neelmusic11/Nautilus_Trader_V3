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
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = REPO_ROOT / "docker-compose.yml"

# (service_name, expected_env_dsn_file_var, expected_secret_name)
EXPECTED: list[tuple[str, str, str]] = [
    ("manager",              "POSTGRES_DSN_FILE",      "pg_dsn"),
    ("telegram-relay",       "TRADING_OPS_DSN_FILE",   "pg_dsn"),
    ("health-monitor",       "POSTGRES_DSN_FILE",      "pg_dsn"),
    ("binance-data-updater", "PG_MARKETDATA_DSN_FILE", "pg_dsn"),
]


def _load_compose() -> dict:
    with COMPOSE_FILE.open() as f:
        return yaml.safe_load(f)


@pytest.mark.parametrize("service,env_var,secret_name", EXPECTED,
                         ids=[s[0] for s in EXPECTED])
def test_service_has_dsn_env_and_secret(service: str, env_var: str, secret_name: str):
    compose = _load_compose()
    services = compose.get("services", {})
    assert service in services, f"service '{service}' missing from {COMPOSE_FILE.name}"
    svc = services[service]

    # Env var presence — compose accepts either dict or list[str] form.
    env = svc.get("environment", {})
    if isinstance(env, list):
        env_keys = {item.split("=", 1)[0] for item in env if isinstance(item, str)}
    else:
        env_keys = set(env.keys())
    assert env_var in env_keys, (
        f"service '{service}' missing env var '{env_var}' "
        f"(needed for canonical DSN resolver per AUD-025)"
    )

    # Secret mount presence.
    secrets = svc.get("secrets", [])
    if isinstance(secrets, list):
        # secrets: can be either ['name', ...] or [{'source': 'name', ...}, ...]
        secret_names = {
            (item if isinstance(item, str) else item.get("source", ""))
            for item in secrets
        }
    else:
        secret_names = set()
    assert secret_name in secret_names, (
        f"service '{service}' missing secret '{secret_name}' "
        f"(needed for canonical DSN resolver per AUD-025)"
    )


def test_pg_dsn_secret_defined_at_top_level():
    """The pg_dsn secret must exist in compose's top-level `secrets:` section."""
    compose = _load_compose()
    top_secrets = compose.get("secrets", {})
    assert "pg_dsn" in top_secrets, (
        f"top-level 'secrets:' section in {COMPOSE_FILE.name} must declare 'pg_dsn'"
    )

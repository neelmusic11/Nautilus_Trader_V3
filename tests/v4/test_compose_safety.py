from __future__ import annotations

from copy import deepcopy
import os
import subprocess
from pathlib import Path

import yaml


REPO = Path(__file__).resolve().parents[2]
COMPOSE = REPO / "deploy" / "v4" / "compose.dev.yml"
VALIDATION_ENV = REPO / "deploy" / "v4" / "env" / "validation.env"
CI = REPO / ".github" / "workflows" / "ci.yml"
PROJECT_NAME = "ntv4-m2a-validation"
EXPECTED_ENV = {
    "NTV4_VALIDATION_POSTGRES_IMAGE": (
        "nt-v3-postgres@sha256:"
        "9f5b9d1cc185fbee14dec615be629093d6ef374cd988e984d54bc4b0a166decd"
    ),
    "NTV4_VALIDATION_MANAGER_IMAGE": (
        "nt-v3-manager@sha256:"
        "a0ab4e818341f21ccc22c877137eea0364bb5b87cda0ed3ea675f6a61920eda3"
    ),
    "NTV4_VALIDATION_DB": "nt_trading",
    "NTV4_VALIDATION_USER": "nt_trading_ops",
}
EXPECTED_TEST_PATHS = {
    "tests/v4/test_source_lock.py",
    "tests/v4/test_nautilus_patch_audit.py",
    "tests/v4/test_compose_safety.py",
    "tests/test_build_provenance.py",
}


def _load_yaml(path: Path) -> dict:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _load_workflow() -> dict:
    loaded = yaml.load(CI.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert isinstance(loaded, dict)
    return loaded


def _validation_env() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in VALIDATION_ENV.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, value = stripped.partition("=")
        assert separator == "=", f"invalid validation env line: {line!r}"
        assert key and key not in values
        assert value and "${" not in value
        values[key] = value
    return values


def _render_compose() -> dict:
    environment = os.environ.copy()
    for key in EXPECTED_ENV:
        environment.pop(key, None)
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--project-name",
            PROJECT_NAME,
            "--env-file",
            str(VALIDATION_ENV.relative_to(REPO)),
            "-f",
            str(COMPOSE.relative_to(REPO)),
            "--profile",
            "validation",
            "config",
        ],
        cwd=REPO,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    rendered = yaml.safe_load(result.stdout)
    assert isinstance(rendered, dict)
    return rendered


def _rendered_capability_surface(rendered: dict) -> str:
    portable = deepcopy(rendered)
    for service in portable.get("services", {}).values():
        for mount in service.get("volumes", []):
            if mount.get("type") == "bind":
                mount["source"] = "<repository-bind-source>"
    return yaml.safe_dump(portable).lower()


def _m2a_route_step() -> dict:
    workflow = _load_workflow()
    route_steps = [
        step
        for step in workflow["jobs"]["baseline-route"]["steps"]
        if step.get("name") == "Classify M2A validation route"
    ]
    assert len(route_steps) == 1
    return route_steps[0]


def _run_m2a_route(**event_environment: str) -> str:
    environment = os.environ.copy()
    environment.update(
        {
            "EVENT_NAME": "",
            "EVENT_REF": "",
            "EVENT_REPOSITORY": "",
            "PR_HEAD_REF": "",
            "PR_HEAD_REPOSITORY": "",
            "GITHUB_OUTPUT": "/dev/stdout",
        }
    )
    environment.update(event_environment)
    result = subprocess.run(
        ["bash", "-c", _m2a_route_step()["run"]],
        cwd=REPO,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def test_validation_env_is_explicit_checked_in_and_non_secret():
    assert VALIDATION_ENV.is_file()
    assert _validation_env() == EXPECTED_ENV

    lowered = VALIDATION_ENV.read_text(encoding="utf-8").lower()
    for forbidden in ("password", "secret", "token", "credential", "binance", "api_key"):
        assert forbidden not in lowered


def test_compose_is_standalone_validation_only_model():
    assert COMPOSE.is_file()
    raw = _load_yaml(COMPOSE)

    assert raw["name"] == PROJECT_NAME
    assert set(raw) == {"name", "services", "networks", "volumes"}
    assert set(raw["services"]) == {
        "v3-schema-validation",
        "v3-schema-upgrade",
    }
    for service in raw["services"].values():
        assert service["profiles"] == ["validation"]
        assert service["pull_policy"] == "never"
        assert "build" not in service
        assert "extends" not in service
        assert "ports" not in service
        assert "secrets" not in service
        assert "container_name" not in service
        assert "network_mode" not in service
        assert "privileged" not in service
        assert service.get("restart") == "no"
        assert service["networks"] == ["validation-internal"]

    assert raw["services"]["v3-schema-validation"]["image"] == (
        "${NTV4_VALIDATION_POSTGRES_IMAGE:?set in deploy/v4/env/validation.env}"
    )
    assert raw["services"]["v3-schema-upgrade"]["image"] == (
        "${NTV4_VALIDATION_MANAGER_IMAGE:?set in deploy/v4/env/validation.env}"
    )

    assert raw["networks"] == {
        "validation-internal": {"driver": "bridge", "internal": True}
    }
    assert raw["volumes"] == {"schema-data": {}}


def test_bind_mounts_are_read_only_repository_schema_sources():
    raw = _load_yaml(COMPOSE)
    expected = {
        "v3-schema-validation": {
            "type": "bind",
            "source": "../../postgres/init",
            "target": "/docker-entrypoint-initdb.d",
            "read_only": True,
        },
        "v3-schema-upgrade": {
            "type": "bind",
            "source": "../../alembic",
            "target": "/app/alembic",
            "read_only": True,
        },
    }
    expected_sources = {
        "v3-schema-validation": REPO / "postgres" / "init",
        "v3-schema-upgrade": REPO / "alembic",
    }
    for service_name, expected_mount in expected.items():
        service = raw["services"][service_name]
        bind_mounts = [
            mount for mount in service["volumes"] if mount["type"] == "bind"
        ]
        assert bind_mounts == [expected_mount]

        source = Path(expected_mount["source"])
        assert not source.is_absolute()
        resolved = (COMPOSE.parent / source).resolve(strict=True)
        expected_source = expected_sources[service_name].resolve(strict=True)
        assert resolved == expected_source
        assert resolved.is_relative_to(REPO.resolve(strict=True))
        assert not resolved.is_relative_to(REPO / "data")
        assert not resolved.is_relative_to(REPO / "secrets")


def test_postgres_readiness_proves_all_v3_init_ledger_rows():
    raw = _load_yaml(COMPOSE)
    service = raw["services"]["v3-schema-validation"]
    healthcheck = service["healthcheck"]

    assert healthcheck["test"][0] == "CMD-SHELL"
    readiness = healthcheck["test"][1]
    assert "SELECT count(*) FROM schema_migrations" in readiness
    assert ' = "57"' in readiness


def test_upgrade_is_one_shot_alembic_only_with_passwordless_validation_dsn():
    raw = _load_yaml(COMPOSE)
    service = raw["services"]["v3-schema-upgrade"]

    assert service["depends_on"] == {
        "v3-schema-validation": {"condition": "service_healthy"}
    }
    assert service["entrypoint"] == ["alembic"]
    assert service["command"] == [
        "-c",
        "/app/alembic/alembic.ini",
        "upgrade",
        "head",
    ]
    assert service["environment"] == {
        "TRADING_OPS_DSN": (
            "postgresql://${NTV4_VALIDATION_USER}@"
            "v3-schema-validation:5432/${NTV4_VALIDATION_DB}"
        ),
        "TRADING_OPS_DSN_FILE": "",
        "POSTGRES_DSN_FILE": "",
    }
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert all(mount["type"] != "volume" for mount in service["volumes"])


def test_resolved_compose_is_project_scoped_and_has_no_execution_capability():
    rendered = _render_compose()
    assert rendered["name"] == PROJECT_NAME
    assert set(rendered["services"]) == {
        "v3-schema-validation",
        "v3-schema-upgrade",
    }

    for service in rendered["services"].values():
        assert service["profiles"] == ["validation"]
        assert service["pull_policy"] == "never"
        assert set(service["networks"]) == {"validation-internal"}
        assert "build" not in service
        assert "ports" not in service
        assert "secrets" not in service
        assert "devices" not in service
        assert "privileged" not in service

    database = rendered["services"]["v3-schema-validation"]
    upgrade = rendered["services"]["v3-schema-upgrade"]
    assert database["image"] == EXPECTED_ENV["NTV4_VALIDATION_POSTGRES_IMAGE"]
    assert upgrade["image"] == EXPECTED_ENV["NTV4_VALIDATION_MANAGER_IMAGE"]
    assert upgrade["entrypoint"] == ["alembic"]
    assert upgrade["command"] == [
        "-c",
        "/app/alembic/alembic.ini",
        "upgrade",
        "head",
    ]
    assert upgrade["environment"] == {
        "POSTGRES_DSN_FILE": "",
        "TRADING_OPS_DSN": (
            "postgresql://nt_trading_ops@v3-schema-validation:5432/nt_trading"
        ),
        "TRADING_OPS_DSN_FILE": "",
    }
    assert "/var/run/docker.sock" not in COMPOSE.read_text(encoding="utf-8")

    assert rendered["networks"]["validation-internal"]["internal"] is True
    assert rendered["networks"]["validation-internal"]["name"].startswith(
        f"{PROJECT_NAME}_"
    )
    assert rendered["volumes"]["schema-data"] == {
        "name": f"{PROJECT_NAME}_schema-data"
    }

    serialized = _rendered_capability_surface(rendered)
    for forbidden in (
        "binance",
        "credential",
        "api_key",
        "api_secret",
        "docker.sock",
        "runner",
        "observer",
        "exchange",
        "alembic/versions",
    ):
        assert forbidden not in serialized


def test_capability_scan_ignores_only_environment_specific_bind_sources():
    rendered = {
        "services": {
            "v3-schema-validation": {
                "profiles": ["validation"],
                "volumes": [
                    {
                        "type": "bind",
                        "source": "/home/runner/work/project/postgres/init",
                        "target": "/docker-entrypoint-initdb.d",
                    }
                ],
            }
        }
    }

    assert "runner" not in _rendered_capability_surface(rendered)
    rendered["services"]["v3-schema-validation"]["profiles"] = ["runner"]
    assert "runner" in _rendered_capability_surface(rendered)


def test_ci_does_not_route_later_v4_wildcard_branch_as_m2a():
    assert _run_m2a_route(
        EVENT_NAME="push",
        EVENT_REF="refs/heads/codex/nt-v4-m2b",
        EVENT_REPOSITORY="neelmusic11/Nautilus_Trader_V3",
    ) == "m2a_route=false"


def test_ci_does_not_route_foundation_pr_from_fork_as_m2a():
    assert _run_m2a_route(
        EVENT_NAME="pull_request",
        EVENT_REF="refs/pull/412/merge",
        EVENT_REPOSITORY="neelmusic11/Nautilus_Trader_V3",
        PR_HEAD_REF="codex/nt-v4-foundation",
        PR_HEAD_REPOSITORY="outside-contributor/Nautilus_Trader_V3",
    ) == "m2a_route=false"


def test_ci_routes_m2a_to_only_focused_validation_checks():
    workflow = _load_workflow()
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["on"]["pull_request"]["branches"] == [
        "main",
        "maintenance/v3",
        "release/v3.*",
        "release/v4.*",
    ]
    assert "codex/nt-v4-*" in workflow["on"]["push"]["branches"]

    jobs = workflow["jobs"]
    assert {job["name"] for job in jobs.values()} >= {
        "Classify baseline v2 CI route",
        "Lint scripts + compose",
        "Migration test suite",
        "Accounting release contract",
    }
    baseline = jobs["baseline-route"]
    assert "m2a_route" in baseline["outputs"]
    route_step = _m2a_route_step()
    assert route_step["env"]["EVENT_REPOSITORY"] == "${{ github.repository }}"
    assert route_step["env"]["PR_HEAD_REPOSITORY"] == (
        "${{ github.event.pull_request.head.repo.full_name }}"
    )
    assert "refs/heads/codex/nt-v4-foundation" in route_step["run"]
    assert "refs/heads/codex/nt-v4-*" not in route_step["run"]
    assert "codex/nt-v4-*" not in route_step["run"]
    assert _run_m2a_route(
        EVENT_NAME="push",
        EVENT_REF="refs/heads/codex/nt-v4-foundation",
        EVENT_REPOSITORY="neelmusic11/Nautilus_Trader_V3",
    ) == "m2a_route=true"
    assert _run_m2a_route(
        EVENT_NAME="pull_request",
        EVENT_REF="refs/pull/413/merge",
        EVENT_REPOSITORY="neelmusic11/Nautilus_Trader_V3",
        PR_HEAD_REF="codex/nt-v4-foundation",
        PR_HEAD_REPOSITORY="neelmusic11/Nautilus_Trader_V3",
    ) == "m2a_route=true"

    classifier = next(step for step in baseline["steps"] if step.get("id") == "classify")
    assert classifier["env"]["M2A_ROUTE"] == "${{ steps.m2a-route.outputs.m2a_route }}"
    assert classifier["run"].index("if m2a_route:") < classifier["run"].index(
        "if not nonzero_sha(before)"
    )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    classifier_environment = os.environ.copy()
    classifier_environment.update(
        {
            "EVENT_NAME": "push",
            "EVENT_REF": "refs/heads/codex/nt-v4-foundation",
            "EVENT_REPOSITORY": "neelmusic11/Nautilus_Trader_V3",
            "EVENT_BEFORE": "0" * 40,
            "EVENT_AFTER": head,
            "PR_BASE_REF": "",
            "PR_BASE_SHA": "",
            "PR_BASE_REPOSITORY": "",
            "PR_HEAD_REF": "",
            "PR_HEAD_SHA": "",
            "PR_HEAD_REPOSITORY": "",
            "M2A_ROUTE": "true",
            "GITHUB_OUTPUT": "/dev/stdout",
        }
    )
    classifier_result = subprocess.run(
        ["bash", "-c", classifier["run"]],
        cwd=REPO,
        env=classifier_environment,
        check=True,
        capture_output=True,
        text=True,
    )
    assert classifier_result.stdout.strip() == "static_route=false"

    migration = jobs["test"]
    m2a_steps = [step for step in migration["steps"] if step.get("name") == "Run M2A foundation tests"]
    assert len(m2a_steps) == 1
    m2a_step = m2a_steps[0]
    assert "m2a_route == 'true'" in m2a_step["if"]
    for path in EXPECTED_TEST_PATHS:
        assert path in m2a_step["run"]

    lint = jobs["lint"]
    compose_steps = [step for step in lint["steps"] if step.get("name") == "Validate M2A Compose safety"]
    assert len(compose_steps) == 1
    compose_step = compose_steps[0]
    assert "m2a_route == 'true'" in compose_step["if"]
    assert (
        "docker compose --project-name ntv4-m2a-validation "
        "--env-file deploy/v4/env/validation.env "
        "-f deploy/v4/compose.dev.yml --profile validation config --quiet"
    ) in " ".join(compose_step["run"].split())

    for job in (lint, migration, jobs["accounting-contract"]):
        assert job["if"] == "${{ always() }}"

    broad_step_names = {
        "docker compose config validation",
        "bash -n every shell script",
        "shellcheck (advisory)",
        "Run static-only migration tests",
        "Install Python test dependencies",
        "Install Playwright test dependencies",
        "Assert accounting source and schema reuse boundaries",
        "Run the accounting release lane",
        "Run the Phase 2 accounting release lane",
        "Retain revision-labelled accounting evidence",
    }
    for job in (lint, migration, jobs["accounting-contract"]):
        for step in job["steps"]:
            if step.get("name") in broad_step_names:
                assert "m2a_route != 'true'" in step["if"], step["name"]

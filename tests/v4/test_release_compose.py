"""Offline PF10.1 topology contract. Never load a host env or invoke Docker."""

from pathlib import Path

import yaml


COMPOSE = Path(__file__).resolve().parents[2] / "deploy/v4/compose.release.yml"
REPOSITORIES = {
    "postgres": "postgres",
    "migrate": "manager",
    "manager": "manager",
    "supervisor": "manager",
    "recovery-worker": "manager",
    "strategy": "runner",
    "ingestion": "ingestion",
    "binance-data-updater": "binance-data-updater",
    "instrument-provider": "instrument-provider",
    "accounting-coordinator": "accounting-coordinator",
    "spot-accounting-coordinator": "accounting-coordinator",
    "backup-scheduler": "backup-scheduler",
    "health-monitor": "health-monitor",
    "telegram-relay": "telegram-relay",
    "redis": "redis",
}
# PF6.4 uses these exact Compose service names, not repository names.
WRITERS = {
    "manager", "supervisor", "strategy", "recovery-worker", "ingestion",
    "accounting-coordinator", "spot-accounting-coordinator", "backup-scheduler",
}
MOUNTS = {
    "postgres": ["pgdata:/var/lib/postgresql/data"],
    "ingestion": ["catalog:/var/lib/nt-v4/catalog"],
    "strategy": ["catalog:/var/lib/nt-v4/catalog:ro"],
    "backup-scheduler": ["backups:/var/backups/nt-v4"],
}


class _UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep=deep)
        assert len(mapping) == len(node.value), "duplicate Compose key"
        return mapping


def _model():
    assert COMPOSE.is_file() and not COMPOSE.is_symlink(), "missing standalone template"
    return yaml.load(COMPOSE.read_text(encoding="utf-8"), Loader=_UniqueLoader)


def test_exact_service_to_required_digest_bindings():
    services = _model()["services"]
    assert services.keys() == REPOSITORIES.keys()
    for name, suffix in REPOSITORIES.items():
        variable = "NTV4_" + suffix.upper().replace("-", "_") + "_SHA256"
        assert services[name]["image"] == (
            f"ghcr.io/neelmusic11/nt-v4-{suffix}@sha256:${{{variable}:?required}}"
        ), name


def test_isolated_source_free_model_and_storage():
    model = _model()
    assert set(model) == {"services", "networks", "volumes"}
    assert model["networks"] == {"synthetic": {"internal": True}}
    assert model["volumes"] == {"pgdata": {}, "catalog": {}, "backups": {}}
    # Closed surface: no includes, builds, host bindings, sockets, ports,
    # env inheritance, credentials, privileges or alternate network paths.
    for name, service in model["services"].items():
        assert set(service) <= {
            "image", "pull_policy", "networks", "entrypoint", "command",
            "restart", "user", "read_only", "cap_drop", "security_opt",
            "volumes", "tmpfs", "labels", "depends_on", "healthcheck",
        }, name
        assert service["networks"] == ["synthetic"]
        assert service["pull_policy"] == "never"
        assert service["read_only"] is True
        assert service["user"] == "10001:10001"
        assert service["cap_drop"] == ["ALL"]
        assert service["security_opt"] == ["no-new-privileges:true"]
        assert service.get("volumes", []) == MOUNTS.get(name, [])
        assert service["tmpfs"] == (["/tmp", "/data"] if name == "redis" else ["/tmp"])


def test_role_and_probe_are_direct_exec_without_live_or_shell_fallback():
    for name, service in _model()["services"].items():
        assert service["restart"] == "no"
        assert service["entrypoint"] == ["/opt/nt-v4/bin/ntv4-role"]
        args = [name, "--synthetic-only"]
        if name in {"strategy", "supervisor"}:
            args.append("--desired-state=DISABLED")
        assert service["command"] == args, name
        assert service["healthcheck"] == {
            "test": ["CMD", "/opt/nt-v4/bin/ntv4-health", name, "--readiness"],
            "interval": "10s", "timeout": "3s", "retries": 3,
        }, name


def test_restore_fences_exact_pf6_writers():
    services = _model()["services"]
    assert {name: s["labels"] for name, s in services.items() if "labels" in s} == {
        name: {"nt.v4.restore.writer": "true"} for name in WRITERS
    }


def test_migration_completion_and_service_readiness_gates():
    healthy = {
        "migrate": ["postgres"],
        "manager": ["redis"],
        "supervisor": ["manager"],
        "strategy": ["supervisor", "ingestion", "instrument-provider"],
        "ingestion": ["binance-data-updater", "instrument-provider"],
        "binance-data-updater": ["instrument-provider"],
    }
    for name, service in _model()["services"].items():
        gates = {dep: {"condition": "service_healthy"} for dep in healthy.get(name, [])}
        if name in WRITERS:
            gates["migrate"] = {"condition": "service_completed_successfully"}
        assert service.get("depends_on", {}) == gates, name

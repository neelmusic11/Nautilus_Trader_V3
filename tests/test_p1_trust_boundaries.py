"""T-P1-02 — compose trust-boundary invariants (backstops THREAT_MODEL_v2.md).

The composed system's security rests on a handful of docker-compose invariants:
the general docker-socket-proxy must not allow shell exec, the backup network
must be internal, only the two backup services may attach to it, and no Binance
credential may be mounted on a service that never trades. Nothing else stops a
future compose edit from silently widening one of these boundaries.

Each invariant has TWO tests: it holds on the real committed compose file, AND a
checker that flags a deliberately MUTATED copy — so the test fails first if the
check is a no-op (per feedback_test_gates_must_be_behavioral; the plan requires
each assertion fail-first against a mutated fixture, never trivially pass).

Pure yaml.safe_load — no docker daemon needed.
"""
from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
COMPOSE = REPO / "docker-compose.yml"

# Backup network invariants (docker-compose.yml:31-46 topology).
_BACKUP_NET = "backup-net"
_BACKUP_NET_MEMBERS = {"backup-socket-proxy", "backup-scheduler"}
# Services that never place orders. The manager's explicit accounting-reset
# capability may mount only the same accounting credential pair as coordinator.
_NON_TRADING_SERVICES = ("manager", "telegram-relay", "health-monitor")
_APPROVED_MANAGER_BINANCE_SECRETS = {
    "accounting_binance_api_key", "accounting_binance_api_secret",
}


def _load(text: str | None = None) -> dict:
    if text is None:
        text = COMPOSE.read_text(encoding="utf-8")
    return yaml.safe_load(text)


def _service_networks(svc: dict) -> list[str]:
    nets = svc.get("networks") or []
    return list(nets) if isinstance(nets, (dict, list)) else []


def _service_env(svc: dict) -> dict:
    env = svc.get("environment") or {}
    if isinstance(env, list):  # "KEY=VAL" list form
        return dict(x.split("=", 1) for x in env if "=" in x)
    return dict(env)


def _secret_names(svc: dict) -> list[str]:
    out = []
    for s in svc.get("secrets") or []:
        out.append(s if isinstance(s, str) else s.get("source"))
    return [s for s in out if s]


# ── invariant checkers: return a violation string, or None if the boundary holds ──

def check_docker_socket_proxy_no_exec(c: dict) -> str | None:
    svc = c["services"].get("docker-socket-proxy")
    if svc is None:
        return "docker-socket-proxy service is missing"
    exec_val = _service_env(svc).get("EXEC")
    # EXEC must be an explicit deny. backup-socket-proxy is allowed EXEC=1 by
    # design (pg_dump) — this checks the general proxy only. Normalize the
    # off/deny truthiness so a YAML-boolean form (EXEC: no/false -> Python
    # False) reads as deny, not a false violation (audit P1-02-1). A missing
    # EXEC is a violation on purpose: the guard must be explicit.
    _DENY = {"0", "false", "no", "off"}
    if str(exec_val).strip().lower() not in _DENY:
        return f"docker-socket-proxy EXEC must be an explicit deny (0), is {exec_val!r}"
    return None


def check_backup_net_internal(c: dict) -> str | None:
    net = (c.get("networks") or {}).get(_BACKUP_NET)
    if net is None:
        return f"{_BACKUP_NET} network is missing"
    if net.get("internal") is not True:
        return f"{_BACKUP_NET} must be internal: true, is {net.get('internal')!r}"
    return None


def check_backup_net_membership(c: dict) -> str | None:
    members = {
        n for n, s in c["services"].items()
        if _BACKUP_NET in _service_networks(s)
    }
    if members != _BACKUP_NET_MEMBERS:
        return (f"{_BACKUP_NET} members must be exactly {_BACKUP_NET_MEMBERS}, "
                f"are {members}")
    return None


def check_no_binance_secret_on_non_trading(c: dict) -> str | None:
    for name in _NON_TRADING_SERVICES:
        svc = c["services"].get(name, {})
        binance = {s for s in _secret_names(svc) if "binance" in s.lower()}
        if name == "manager":
            binance -= _APPROVED_MANAGER_BINANCE_SECRETS
        if binance:
            return f"{name} mounts an unapproved Binance secret, has {sorted(binance)}"
    return None


def check_instrument_provider_restarts(c: dict) -> str | None:
    svc = c["services"].get("instrument-provider")
    if svc is None:
        return "instrument-provider service is missing"
    if svc.get("restart") != "unless-stopped":
        return (f"instrument-provider must restart: unless-stopped (sidecar "
                f"SPOF), is {svc.get('restart')!r}")
    return None


_CHECKS = {
    "docker_socket_proxy_no_exec": check_docker_socket_proxy_no_exec,
    "backup_net_internal": check_backup_net_internal,
    "backup_net_membership": check_backup_net_membership,
    "no_binance_secret_on_non_trading": check_no_binance_secret_on_non_trading,
    "instrument_provider_restarts": check_instrument_provider_restarts,
}


# A mutation per invariant that VIOLATES it — proves each checker is load-bearing.
def _mutate_socket_proxy_exec(c):
    c["services"]["docker-socket-proxy"]["environment"]["EXEC"] = 1

def _mutate_backup_net_internal(c):
    c["networks"][_BACKUP_NET]["internal"] = False

def _mutate_backup_net_membership(c):
    # widen: attach the general manager to the backup network
    c["services"]["manager"].setdefault("networks", [])
    c["services"]["manager"]["networks"].append(_BACKUP_NET)

def _mutate_binance_secret(c):
    c["services"]["manager"].setdefault("secrets", []).append("binance_live_api_key")

def _mutate_instrument_provider_restart(c):
    c["services"]["instrument-provider"].pop("restart", None)

_MUTATIONS = {
    "docker_socket_proxy_no_exec": _mutate_socket_proxy_exec,
    "backup_net_internal": _mutate_backup_net_internal,
    "backup_net_membership": _mutate_backup_net_membership,
    "no_binance_secret_on_non_trading": _mutate_binance_secret,
    "instrument_provider_restarts": _mutate_instrument_provider_restart,
}


@pytest.fixture(scope="module")
def compose() -> dict:
    return _load()


@pytest.mark.parametrize("name", sorted(_CHECKS))
def test_invariant_holds_on_real_compose(name: str, compose: dict) -> None:
    violation = _CHECKS[name](compose)
    assert violation is None, f"real docker-compose.yml violates {name}: {violation}"


@pytest.mark.parametrize("name", sorted(_CHECKS))
def test_checker_catches_mutation(name: str, compose: dict) -> None:
    """Fail-first proof: the checker must flag a compose copy mutated to
    violate exactly this invariant. A no-op checker fails here."""
    mutated = copy.deepcopy(compose)
    _MUTATIONS[name](mutated)
    violation = _CHECKS[name](mutated)
    assert violation is not None, (
        f"{name} checker did NOT catch a mutation that violates it — the check "
        f"is a no-op and would not stop a real compose regression."
    )


def test_all_checkers_have_a_mutation() -> None:
    """Guard against adding a checker without its fail-first mutation."""
    assert set(_CHECKS) == set(_MUTATIONS)


def test_backup_net_membership_catches_shrink(compose: dict) -> None:
    """Fail-first, SHRINK direction (audit P1-02-2): dropping a legitimate
    member must also be caught, not just widening the set."""
    mutated = copy.deepcopy(compose)
    mutated["services"]["backup-scheduler"]["networks"].remove(_BACKUP_NET)
    assert check_backup_net_membership(mutated) is not None

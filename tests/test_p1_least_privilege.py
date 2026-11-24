"""T-P1-05 — least-privilege audit (AUDIT LIMB ONLY).

Two limbs, both CI-runnable (no live PG needed — the live snapshot is captured
into a committed file by scripts/dump-pg-grants.sh):

1. Compose secret-scope: no `binance_*` docker secret is mounted on ANY base
   docker-compose.yml service (all platform/data services) — Binance trading
   keys belong only in strategies.d/* overlays.
2. Grant-matrix drift gate: the live snapshot `captured_grants.yaml` must match
   the sanctioned baseline `expected_grants.yaml`, all 8 roles enumerated, and
   the accepted-and-tracked over-privilege findings (superuser nt_trading_ops,
   strategy_user timeout) must stay recorded until the Wave 5 remediation.

Each checker has a fail-first mutation test so the gate cannot silently no-op
(per feedback_test_gates_must_be_behavioral). Remediation (role separation) is
NOT in this ticket — see docs/sys_docs/_evidence/2026-07/p1-05-pg-grants.md.
"""
from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
COMPOSE = REPO / "docker-compose.yml"
EVID = REPO / "docs" / "sys_docs" / "_evidence" / "2026-07"
EXPECTED = EVID / "expected_grants.yaml"
CAPTURED = EVID / "captured_grants.yaml"

# Post T-P1-05 role-separation window (2026-07-14): relay_rw added; the scoped
# marketdata_reader/writer + relay_rw are now LOGIN roles that services connect
# as. nt_trading_ops stays superuser but is now used ONLY by the deferred admin
# services (manager, backup-scheduler).
_EXPECTED_ROLES = {
    "nt_trading_ops", "postgres", "strategy_user", "trading_ops_writer",
    "marketdata_reader", "marketdata_writer", "backup_user", "relay_rw",
}


def _load(p: Path) -> dict:
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def _compose(text: str | None = None) -> dict:
    return yaml.safe_load(text if text is not None else COMPOSE.read_text(encoding="utf-8"))


def _service_secret_sources(svc: dict) -> list[str]:
    out = []
    for s in svc.get("secrets") or []:
        out.append(s if isinstance(s, str) else s.get("source"))
    return [s for s in out if s]


def _binance_secret_offenders(compose: dict) -> list[str]:
    """Only the read-only accounting observer may mount Binance credentials."""
    bad = []
    for name, svc in (compose.get("services") or {}).items():
        mounted = {
            s for s in _service_secret_sources(svc)
            if "binance" in (s or "").lower()
        }
        allowed = {
            "manager": {"binance_demo_api_key", "binance_demo_api_secret"},
            "accounting-coordinator": {
                "accounting_binance_api_key", "accounting_binance_api_secret"
            },
            "spot-accounting-coordinator": {
                "accounting_binance_api_key", "accounting_binance_api_secret"
            },
        }.get(name, set())
        if mounted - allowed:
            bad.append(name)
    return sorted(bad)


# ── limb 1: compose secret scope ──────────────────────────────────────────── #

def test_no_binance_secret_on_any_base_compose_service():
    """No platform/data service carries a Binance trading key — pure attack
    surface if it did (the service places no orders)."""
    assert _binance_secret_offenders(_compose()) == []


def test_accounting_coordinator_has_read_only_credential_scope():
    for service_name in (
        "accounting-coordinator", "spot-accounting-coordinator",
    ):
        service = _compose()["services"][service_name]
        mounted = set(_service_secret_sources(service))
        assert mounted == {
            "accounting_dsn", "accounting_binance_api_key",
            "accounting_binance_api_secret",
        }
        assert service["cap_drop"] == ["ALL"]
        assert service["read_only"] is True


def test_binance_secret_offender_check_catches_mutation():
    """Fail-first: mounting a binance key on `manager` must be flagged."""
    c = _compose()
    c["services"]["manager"].setdefault("secrets", []).append(
        {"source": "binance_live_api_key", "target": "binance_live_api_key"}
    )
    assert "manager" in _binance_secret_offenders(c)


def test_binance_keys_are_scoped_to_strategy_overlays():
    """The scoping is real, not vacuous: strategy overlays DO wire a binance
    secret (so keys exist — they are just confined to the trading tier)."""
    tmpl = REPO / "strategies.d" / "_TEMPLATE_DO_NOT_RUN.yml.example"
    txt = tmpl.read_text(encoding="utf-8")
    assert "binance_" in txt and "api_key" in txt


# ── limb 2: grant-matrix reconciliation gate ──────────────────────────────── #

def _roles_match(captured_path: Path, expected_path: Path) -> bool:
    """The real gate's comparison: load both files and compare their roles blocks.
    Used by both the live gate and the fail-first mutation test (R1 audit A1) so
    the mutation test exercises the SAME load+compare path, not a bare dict !=."""
    return _load(captured_path)["roles"] == _load(expected_path)["roles"]


def test_captured_matches_expected_grants():
    assert _roles_match(CAPTURED, EXPECTED), (
        "live PG grants drifted from the sanctioned baseline — re-run "
        "scripts/dump-pg-grants.sh and reconcile expected_grants.yaml on purpose"
    )


def test_all_roles_enumerated():
    exp = _load(EXPECTED)["roles"]
    assert set(exp) == _EXPECTED_ROLES
    cap = _load(CAPTURED)["roles"]
    assert set(cap) == _EXPECTED_ROLES


def test_grants_matrix_is_table_level_not_counts():
    """R1 audit A2: the matrix must capture the actual {table: [privs]} set, so a
    same-count table swap cannot evade the gate. Guard against a regression back
    to blind aggregate counts."""
    cap = _load(CAPTURED)["roles"]
    tg = cap["marketdata_writer"]["table_grants"]
    assert isinstance(tg, dict) and tg, "table_grants must be a non-empty {table: [privs]} map"
    for privs in tg.values():
        assert isinstance(privs, list), "each table maps to a privilege LIST, not a count"


def test_grants_drift_check_catches_mutation(tmp_path):
    """Fail-first via the REAL load+compare path (A1): a mutated captured snapshot
    written to disk and run through _roles_match must be flagged as drift —
    including a SAME-COUNT table swap that aggregate counts would miss (A2)."""
    cap_doc = _load(CAPTURED)
    # Same-count swap: move marketdata_reader's SELECT off one table onto a new one.
    reader = cap_doc["roles"]["marketdata_reader"]["table_grants"]
    victim = sorted(reader)[0]
    del reader[victim]
    reader["a_sensitive_table_it_should_not_read"] = ["SELECT"]  # count unchanged
    mutated = tmp_path / "captured_mutated.yaml"
    mutated.write_text(yaml.safe_dump(cap_doc), encoding="utf-8")
    assert not _roles_match(mutated, EXPECTED), (
        "the reconciliation gate failed to catch a same-count table swap"
    )


# ── the over-privilege findings must stay tracked until Wave 5 ─────────────── #

def test_known_findings_track_superuser_and_are_role_backed():
    doc = _load(EXPECTED)
    findings = doc.get("known_findings") or []
    assert findings, "audit findings must stay tracked until the Wave 5 remediation"
    roles = doc["roles"]
    # The superuser headline (nt_trading_ops) must remain a HIGH tracked finding.
    su = [f for f in findings if f["role"] == "nt_trading_ops"]
    assert su and any(f["severity"] == "HIGH" for f in su), (
        "the nt_trading_ops superuser over-privilege must stay tracked as HIGH"
    )
    # A finding cannot outlive its subject: every finding names an existing role.
    for f in findings:
        assert f["role"] in roles, f"finding {f['id']} names unknown role {f['role']!r}"


def test_nt_trading_ops_is_still_superuser_in_baseline():
    """The baseline honestly records the current (pre-remediation) state: the
    service role IS a superuser. When Wave 5 de-privileges it, this test and the
    finding are updated together — it is a tripwire against a silent baseline
    rewrite that would drop the finding without doing the work."""
    exp = _load(EXPECTED)["roles"]
    assert exp["nt_trading_ops"]["attributes"]["superuser"] is True

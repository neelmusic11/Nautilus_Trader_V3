"""PF6.4 static/non-live restore contract tests."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess


REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests/v4/fixtures/restore_cases.json"
SPEC = REPO / "docs/superpowers/specs/2026-12-21-v4-pf6-restore-contract.md"
RESTORE_SCRIPT = REPO / "scripts/restore.sh"
CONTRACT_MARKER = "NT_V4_PF64_RESTORE_CONTRACT_V1"

EXPECTED_CASE_IDS = {
    "restore.stop_every_writer",
    "restore.isolated_copy",
    "restore.checksum_schema_verification",
    "restore.rebuild_projections",
    "restore.detect_uncertain_commands",
    "restore.post_backup_venue_delta_tieout",
    "restore.preserve_paused_killed",
    "restore.failure_stays_stopped_or_reducing",
}

EXPECTED_WRITERS = {
    "manager",
    "supervisor",
    "strategy",
    "recovery-worker",
    "ingestion",
    "accounting-coordinator",
    "spot-accounting-coordinator",
    "backup-scheduler",
}

EXPECTED_DELTA_COMPONENTS = {
    "orders",
    "fills",
    "fees",
    "funding",
    "cashflows",
    "assets",
    "wallets",
}


def _strict_json_loads(text: str) -> dict:
    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(text, object_pairs_hook=reject_duplicate_keys)


def _fixture() -> dict:
    payload = _strict_json_loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(payload) == {"schema_version", "task", "status", "contract", "cases"}
    assert payload["schema_version"] == "nt-v4-pf6-restore-cases/v1"
    assert payload["task"] == "V4-PF6.4"
    assert payload["status"] == "offline_static_non_live_only"
    return payload


def _contract_from_spec() -> dict:
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {CONTRACT_MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {CONTRACT_MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, f"expected one {CONTRACT_MARKER} JSON block"
    return _strict_json_loads(matches[0])


def test_pf64_fixture_is_complete_and_fail_closed() -> None:
    payload = _fixture()
    contract = payload["contract"]

    assert contract["runtime_effect"] is False
    assert contract["venue_mutation"] is False
    assert contract["database_execution"] is False
    assert contract["writers"] == sorted(EXPECTED_WRITERS)
    assert contract["venue_delta_components"] == sorted(EXPECTED_DELTA_COMPONENTS)
    assert contract["failure_states"] == ["STOPPED", "REDUCING"]
    assert contract["entry_admission_on_failure"] == "DENY"
    assert contract["writer_inventory"] == "required_and_exact"
    assert contract["receipt_binding"] == "sha256_bound_to_attempt_target_and_backup"
    assert set(contract["required_receipts"]) == {
        "backup_checksum",
        "schema_revision",
        "migration_compatibility",
        "projection_rebuild_receipt",
        "uncertain_command_classification",
        "complete_venue_delta",
        "venue_delta_tieout",
        "durable_lifecycle_state",
        "restore_receipt",
        "writer_inventory",
        "receipt_binding",
    }
    assert contract["required_bindings"] == [
        "binding_integrity",
        "restore_attempt_id",
        "active_database",
        "target_database",
        "source_identity",
        "accounting_epoch",
        "v3_processes",
        "restart_policy_fenced",
        "credential_revocation",
        "backup_file_sha256",
        "writer_inventory_sha256",
        "schema_manifest_sha256",
        "lifecycle_state_sha256",
        "uncertain_commands_sha256",
        "projection_receipt_sha256",
        "venue_delta_receipt_sha256",
        "receipt_sha256",
        "backup_manifest_sha256",
        "backup_snapshot_sha256",
    ]

    cases = {case["id"]: case for case in payload["cases"]}
    assert set(cases) == EXPECTED_CASE_IDS
    for case in payload["cases"]:
        assert set(case) == {
            "id",
            "required_evidence",
            "outcome",
            "must_not",
            "requirements",
            "mutates_venue",
            "auto_remediation",
        }
        assert case["required_evidence"]
        assert case["outcome"]
        assert case["mutates_venue"] is False
        assert case["auto_remediation"] is False


def test_pf64_spec_is_machine_readable_and_matches_fixture() -> None:
    payload = _fixture()
    contract = _contract_from_spec()

    assert contract["schema_version"] == "nt-v4-pf6-restore-contract/v1"
    assert contract["task"] == "V4-PF6.4"
    assert contract["verification_scope"] == "static_non_live"
    assert contract["runtime_effect"] is False
    assert contract["venue_mutation"] is False
    assert contract["database_execution"] is False
    assert set(contract["case_ids"]) == EXPECTED_CASE_IDS
    assert contract["writers"] == payload["contract"]["writers"]
    assert contract["venue_delta_components"] == payload["contract"]["venue_delta_components"]
    assert contract["required_bindings"] == payload["contract"]["required_bindings"]
    assert contract["controls"]["required_receipts"] == payload["contract"]["required_receipts"]
    assert contract["controls"]["receipt_binding"] == payload["contract"]["receipt_binding"]
    assert contract["controls"]["writer_inventory"] == payload["contract"]["writer_inventory"]


def test_restore_script_is_fail_closed_and_isolated() -> None:
    text = RESTORE_SCRIPT.read_text(encoding="utf-8")

    for required in (
        "set -euo pipefail",
        "NT_V4_RESTORE_APPROVAL",
        "NT_V4_RESTORE_TARGET_DB",
        "NT_V4_RESTORE_BACKUP_MANIFEST",
        "NT_V4_RESTORE_SCHEMA_MANIFEST",
        "NT_V4_RESTORE_LIFECYCLE_STATE",
        "NT_V4_RESTORE_UNCERTAIN_COMMANDS",
        "NT_V4_RESTORE_PROJECTION_RECEIPT",
        "NT_V4_RESTORE_VENUE_DELTA_RECEIPT",
        "NT_V4_RESTORE_WRITER_INVENTORY",
        "NT_V4_RESTORE_RECEIPT_BINDING",
        "NT_V4_RESTORE_ATTEMPT_ID",
        "restore_attempt_id",
        "backup_file_sha256",
        "writer_inventory_sha256",
        "receipt_sha256",
        "target_database",
        "NT_V4_RESTORE_RECEIPT",
        "NT_V4_RESTORE_SOURCE_IDENTITY",
        "NT_V4_RESTORE_ACCOUNTING_EPOCH",
        "nt.v4.restore.writer",
        "BACKUP_SNAPSHOT",
        "backup_snapshot_sha256",
        "backup_manifest_sha256",
        "final_snapshot_digest",
        "BACKUP_DIGEST",
        "POST_BACKUP_DELTA_TIEOUT=VERIFIED",
        "STOPPED",
        "REDUCING",
        "sha256sum",
        "schema_revision",
        "projection_rebuild_receipt",
        "complete_venue_delta",
        "PAUSED",
        "KILLED",
    ):
        assert required in text, required

    for writer in EXPECTED_WRITERS:
        assert writer in text, writer

    assert '[[ "$TARGET_DB" != "$ACTIVE_DB" ]]' in text
    assert 'docker compose "${COMPOSE_ARGS[@]}" stop "${RESTORE_WRITERS[@]}"' in text
    assert "WRITERS_FENCED=true" in text
    assert "--filter 'label=nt.v4.restore.writer'" in text
    assert "--format '{{.ID}}|{{.Label \"com.docker.compose.service\"}}'" in text
    assert 'require_binding_value "binding_integrity" "verified"' in text
    assert "sort \"$WRITER_INVENTORY\"" in text
    assert "require_bound_hash" in text
    assert "RESTORE_NOT_READY_UNTIL_POST_BACKUP_DELTA_TIES_OUT" not in text
    assert "READINESS=DENY" in text

    required_binding_keys = (
        "binding_integrity",
        "restore_attempt_id",
        "active_database",
        "target_database",
        "source_identity",
        "accounting_epoch",
        "v3_processes",
        "restart_policy_fenced",
        "credential_revocation",
        "backup_file_sha256",
        "writer_inventory_sha256",
        "schema_manifest_sha256",
        "lifecycle_state_sha256",
        "uncertain_commands_sha256",
        "projection_receipt_sha256",
        "venue_delta_receipt_sha256",
        "receipt_sha256",
        "backup_manifest_sha256",
        "backup_snapshot_sha256",
    )
    for key in required_binding_keys:
        assert f'require_binding_value "{key}"' in text or f'require_bound_hash "{key}"' in text, key

    assert text.index("docker compose \"${COMPOSE_ARGS[@]}\" stop") < text.index(
        "mandatory pre-restore snapshot"
    )
    assert text.index("mandatory pre-restore snapshot") < text.index(
        "verifying immutable backup and schema evidence"
    )
    assert text.index("verifying immutable backup and schema evidence") < text.index(
        "loading backup into isolated target only"
    )
    assert 'require_receipt_line "$RESTORE_RECEIPT"' in text
    assert text.index('require_receipt_line "$RESTORE_RECEIPT"') < text.index(
        "stopping every V4 writer"
    )
    assert text.index("backup checksum manifest does not bind") < text.index(
        "BACKUP_SNAPSHOT="
    )
    assert text.index("BACKUP_SNAPSHOT=") < text.index("loading backup into isolated target only")
    assert text.index("final_snapshot_digest") < text.index(
        'if ! gunzip -c "$BACKUP_FILE"'
    )
    assert text.index("isolated target existence could not be verified") < text.index(
        "CREATE DATABASE"
    )
    assert text.index("venue_delta_tieout") < text.index("POST_BACKUP_DELTA_TIEOUT=VERIFIED")
    assert '*) failure_state="REDUCING" ;;' in text
    assert text.index("loading backup into isolated target only") < text.index(
        "projection_rebuild_receipt"
    )

    forbidden = (
        "DROP DATABASE",
        "docker compose \"${COMPOSE_ARGS[@]}\" up",
        "|| true",
        "Continue anyway",
        "read -rp",
        "read -r confirm",
        "restore with active writer",
    )
    for unsafe in forbidden:
        assert unsafe not in text, unsafe


def test_restore_script_passes_bash_syntax_without_executing_it() -> None:
    result = subprocess.run(
        ["bash", "-n", str(RESTORE_SCRIPT)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr

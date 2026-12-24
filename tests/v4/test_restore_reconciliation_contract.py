"""Static checks for PF1.3 restore and reconciliation controls."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[2]
SPEC = REPO / "docs/superpowers/specs/2026-12-08-v4-pf1-operational-control-contract.md"
CONTRACT_MARKER = "PF1_OPERATIONAL_CONTROL_CONTRACT_V1"

EXPECTED_CASE_IDS = {
    "restore.stop_every_writer",
    "restore.isolated_copy",
    "restore.checksum_and_schema",
    "restore.rebuild_projections",
    "restore.detect_uncertain_commands",
    "restore.post_backup_venue_delta_tieout",
    "restore.preserve_paused_killed",
    "restore.failure_stays_stopped_or_reducing",
}

EXPECTED_CASES = {
    "restore.stop_every_writer": {
        "required_evidence": [
            "writer_inventory",
            "every_writer_stopped",
            "accounting_writers_stopped",
            "backup_scheduler_stopped",
            "isolated_restore_lock",
        ],
        "outcome": "RESTORE_BLOCKED_UNTIL_EVERY_WRITER_IS_STOPPED",
    },
    "restore.isolated_copy": {
        "required_evidence": [
            "isolated_restore_target",
            "source_immutable",
            "restore_attempt_id",
        ],
        "outcome": "RESTORE_ONLY_IN_ISOLATED_TARGET",
    },
    "restore.checksum_and_schema": {
        "required_evidence": [
            "backup_checksum",
            "schema_revision",
            "migration_compatibility",
        ],
        "outcome": "RESTORE_REJECTED_BEFORE_PROJECTION_REBUILD",
    },
    "restore.rebuild_projections": {
        "required_evidence": [
            "projection_rebuild_receipt",
            "row_or_event_counts",
            "checksum_or_tieout",
        ],
        "outcome": "RESTORE_NOT_READY_FOR_ENTRIES",
    },
    "restore.detect_uncertain_commands": {
        "required_evidence": [
            "command_intent",
            "dispatch_receipt",
            "uncertain_classification",
        ],
        "outcome": "UNCERTAIN_COMMAND_REQUIRES_RECONCILIATION",
    },
    "restore.post_backup_venue_delta_tieout": {
        "required_evidence": [
            "backup_boundary",
            "complete_venue_delta",
            "journal_ingestion",
            "tieout",
        ],
        "outcome": "RESTORE_NOT_READY_UNTIL_POST_BACKUP_DELTA_TIES_OUT",
    },
    "restore.preserve_paused_killed": {
        "required_evidence": ["durable_lifecycle_state", "state_hash_or_version"],
        "outcome": "PAUSED_OR_KILLED_STATE_IS_PRESERVED",
    },
    "restore.failure_stays_stopped_or_reducing": {
        "required_evidence": [
            "failure_reason",
            "open_state_classification",
            "entry_admission_denial",
        ],
        "outcome": "STOPPED_WHEN_FLAT_OR_REDUCING_WHEN_OPEN_PROTECTED_OR_UNCERTAIN",
    },
}

EXPECTED_GUARDS = {
    "restore.stop_every_writer": {
        "must_not": ["dispatch_new_entry", "auto_resume", "restore_with_active_writer"],
        "requirements": ["REC-01", "DB-01", "INF-01"],
    },
    "restore.isolated_copy": {
        "must_not": ["dispatch_new_entry", "auto_resume", "overwrite_source_backup"],
        "requirements": ["REC-01", "DB-01", "SEC-01"],
    },
    "restore.checksum_and_schema": {
        "must_not": ["dispatch_new_entry", "auto_resume", "accept_checksum_mismatch"],
        "requirements": ["DB-01", "REC-01"],
    },
    "restore.rebuild_projections": {
        "must_not": ["dispatch_new_entry", "auto_resume", "serve_unrebuilt_projection"],
        "requirements": ["DB-01", "API-01", "REC-01"],
    },
    "restore.detect_uncertain_commands": {
        "must_not": ["dispatch_new_entry", "auto_resume", "blind_retry"],
        "requirements": ["REC-01", "EXEC-01"],
    },
    "restore.post_backup_venue_delta_tieout": {
        "must_not": ["dispatch_new_entry", "auto_resume", "discard_post_backup_delta"],
        "requirements": ["REC-01", "ACCT-01", "RECON-01"],
    },
    "restore.preserve_paused_killed": {
        "must_not": ["dispatch_new_entry", "auto_resume", "clear_operator_stop"],
        "requirements": ["STR-02", "REC-01"],
    },
    "restore.failure_stays_stopped_or_reducing": {
        "must_not": [
            "dispatch_new_entry",
            "auto_resume",
            "resume_after_restore_failure",
        ],
        "requirements": ["REC-01", "EXEC-01", "POS-01"],
    },
}


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        assert key not in result, f"duplicate PF1.3 JSON key: {key}"
        result[key] = value
    return result


def _contract() -> dict[str, Any]:
    assert SPEC.is_file(), f"missing PF1.3 contract: {SPEC.relative_to(REPO)}"
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {CONTRACT_MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {CONTRACT_MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, f"expected one {CONTRACT_MARKER} JSON block"
    return json.loads(matches[0], object_pairs_hook=_no_duplicate_keys)


def test_restore_reconciliation_controls_are_fail_closed() -> None:
    restore = _contract()["restore_reconciliation"]

    assert restore["controls"] == {
        "stop_every_writer": True,
        "isolated_restore": True,
        "checksum_and_schema_verification": True,
        "projection_rebuild": True,
        "uncertain_command_detection": True,
        "post_backup_venue_delta_ingestion": True,
        "post_backup_venue_delta_tieout": True,
        "preserve_states": ["PAUSED", "KILLED"],
        "failure_states": ["STOPPED", "REDUCING"],
        "entry_admission_on_failure": "DENY",
        "writers": [
            "manager",
            "supervisor",
            "strategy",
            "recovery_worker",
            "ingestion",
            "accounting_coordinator_futures",
            "accounting_coordinator_spot",
            "backup_scheduler",
        ],
        "venue_delta_components": [
            "orders",
            "fills",
            "fees",
            "funding",
            "cashflows",
            "assets",
            "wallets",
        ],
    }

    cases = restore["cases"]
    assert len(cases) == len(EXPECTED_CASE_IDS)
    assert {case["id"] for case in cases} == EXPECTED_CASE_IDS
    for case in cases:
        assert set(case) == {
            "id",
            "trigger",
            "required_evidence",
            "outcome",
            "input",
            "expected",
            "must_not",
            "requirements",
            "mutates_venue",
            "auto_remediation",
        }
        expected = EXPECTED_CASES[case["id"]]
        assert case["required_evidence"] == expected["required_evidence"]
        assert case["outcome"] == expected["outcome"]
        assert case["input"] == {"trigger": case["trigger"]}
        assert case["expected"] == {
            "entry_admission": "DENY",
            "outcome": expected["outcome"],
        }
        guard = EXPECTED_GUARDS[case["id"]]
        assert case["must_not"] == guard["must_not"]
        assert case["requirements"] == guard["requirements"]
        assert set(case["requirements"]) <= set(
            _contract()["authority"]["requirements"]
        )
        assert case["mutates_venue"] is False
        assert case["auto_remediation"] is False

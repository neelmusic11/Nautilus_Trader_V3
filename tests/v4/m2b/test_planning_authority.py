from __future__ import annotations

import hashlib
import re
import stat
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]

AUTHORITY_SHA256 = {
    "docs/superpowers/plans/2026-12-04-v4-m2b1-modular-validation-and-s11-simulation.md": (
        "601b0256cbfef0a9dc8d16666aa9a9a4362f0a247d297645f148262384ed5c81"
    ),
    "docs/superpowers/plans/2026-12-04-v4-m2b2-modular-restart-readiness.md": (
        "d309f102b7d39803cde4eea46a4764166d3c687bbe4d3a729d9219b9c4326ae1"
    ),
    "docs/superpowers/plans/2026-12-06-v4-m2b1-trusted-source-completion-and-github-sync-amendment.md": (
        "0ffdb198ab8736d9c7483d3fb52463e11da83740a237c9c1eb3ede7955359589"
    ),
    "docs/superpowers/plans/2026-12-07-v4-m2b1-task13-storage-estimation-correction.md": (
        "f4bb76e983333bb5716086bf5c7d56e4a3a9f2656e565987e350c89ce80952ea"
    ),
    "docs/superpowers/specs/2026-12-04-v4-m2b-s11-reuse-first-validation-design.md": (
        "e2a661faddfa04e4585add9d2f37aa5411734bab9dcc6965e7796d477bcf9fb5"
    ),
    "docs/superpowers/specs/2026-12-07-v4-m2b1-evidence-based-storage-estimation-design.md": (
        "9429f394979c026c92a60d0f33a93737f5a009a0944eb960d84305e9ddeb3a48"
    ),
    "docs/superpowers/startup/v4-m2b/INITIAL_EXECUTION_CHECKLIST.md": (
        "cd440934f0cd20190152043ea0eae40158c65197cd21cb725d7170bb5a143562"
    ),
    "docs/superpowers/startup/v4-m2b/PROJECT_STARTUP_RECORD.md": (
        "1c8c5d8e137ba035718466db30ffed9e3f951beb5d3fd8d12a9565603e3a600c"
    ),
    "docs/superpowers/startup/v4-m2b/RISK_SNAPSHOT.md": (
        "6aab19eccdccfe14c8d21642b74d14a063e1b0f7f5f6d242a9185b81c4b6d043"
    ),
}


def _authority_documents() -> dict[str, bytes]:
    missing: list[str] = []
    non_regular: list[str] = []
    for path in AUTHORITY_SHA256:
        authority_path = REPO_ROOT / path
        try:
            file_mode = authority_path.lstat().st_mode
        except FileNotFoundError:
            missing.append(path)
            continue
        if not stat.S_ISREG(file_mode):
            non_regular.append(path)

    assert not missing, f"missing V4 M2B authority documents: {missing}"
    assert not non_regular, f"non-regular V4 M2B authority documents: {non_regular}"
    return {path: (REPO_ROOT / path).read_bytes() for path in AUTHORITY_SHA256}


def _normalized_markdown(document: bytes) -> str:
    return " ".join(document.decode("utf-8").split())


def test_planning_and_startup_authority_matches_reviewed_source_bytes() -> None:
    assert list(AUTHORITY_SHA256) == sorted(AUTHORITY_SHA256)
    documents = _authority_documents()

    actual_sha256 = {
        path: hashlib.sha256(document).hexdigest()
        for path, document in documents.items()
    }

    assert actual_sha256 == AUTHORITY_SHA256


def test_authority_semantically_enables_only_b1_development_and_branch_sync() -> None:
    documents = _authority_documents()
    checklist = documents[
        "docs/superpowers/startup/v4-m2b/INITIAL_EXECUTION_CHECKLIST.md"
    ]
    checklist_text = checklist.decode("utf-8")
    checklist_items = re.findall(r"^- \[([ xX])\] ", checklist_text, re.MULTILINE)
    normalized_checklist = _normalized_markdown(checklist)

    implementation_authorized = bool(checklist_items) and (
        "V4-2B.1 fixture/offline implementation enabled by the user's "
        "`approved, proceed` instruction on 2026-12-04." in normalized_checklist
    )
    assert implementation_authorized is True
    assert any(mark.lower() == "x" for mark in checklist_items)
    assert any(mark == " " for mark in checklist_items)
    assert (
        "The final Task 13 P1Y run still requires its explicit "
        "execution/download gate and fresh headroom proof." in normalized_checklist
    )
    assert (
        "User requested scoped commit plus normal GitHub feature-branch sync "
        "in the continuation prompt; PR/merge/release/deployment remain "
        "unauthorized." in normalized_checklist
    )

    startup_record = _normalized_markdown(
        documents["docs/superpowers/startup/v4-m2b/PROJECT_STARTUP_RECORD.md"]
    )
    assert (
        "B.2 remains prohibited until B.1's reviewed "
        "`m2b-p1y-qualification` is accepted and B.2 receives separate approval."
        in startup_record
    )

    amendment = _normalized_markdown(
        documents[
            "docs/superpowers/plans/2026-12-06-v4-m2b1-trusted-source-completion-and-github-sync-amendment.md"
        ]
    )
    assert "`development_complete`" in amendment
    assert "`external_qualification_complete`" in amendment
    assert "`release_eligible`" in amendment
    assert "does **not** authorize Task 13's external P1Y download" in amendment


def test_storage_authority_records_approved_candidate_without_scope_escalation() -> (
    None
):
    documents = _authority_documents()
    design = _normalized_markdown(
        documents[
            "docs/superpowers/specs/2026-12-07-v4-m2b1-evidence-based-storage-estimation-design.md"
        ]
    )
    plan = _normalized_markdown(
        documents[
            "docs/superpowers/plans/2026-12-07-v4-m2b1-task13-storage-estimation-correction.md"
        ]
    )
    expected_status = (
        "**Status:** Approved 2026-12-07 for credential-free/offline "
        "implementation only; implementation candidate exists at `c05ba85`"
    )
    expected_boundary = (
        "**Authority boundary:** Excludes Task 13 acquisition, the six-month "
        "pilot, external qualification, release, deployment, production action, "
        "and V4-2B.2."
    )

    assert expected_status in design
    assert expected_status in plan
    assert expected_boundary in design
    assert expected_boundary in plan
    assert (
        "`implementation_allowed`: **yes**, limited to credential-free/offline "
        "implementation under the recorded 2026-12-07 approval" in plan
    )
    assert "This amendment does **not** authorize Task 13 acquisition." in design
    assert "do not run Task 13 acquisition;" in plan
    assert "do not run the six-month external pilot;" in plan
    assert "`external_p1y_qualified=false`" in plan
    assert "`release_eligible=false`" in plan
    assert (
        "The original plan's Task 13 remains deferred and unchanged as the "
        "requirement for `external_qualification_complete`." in plan
    )
    assert (
        "Replacing P1Y with the six-month pilot would be a new policy amendment."
        in plan
    )
    assert (
        "Silence or pilot success does not make that policy decision automatically."
        in design
    )
    assert "development_complete=true" not in design
    assert "development_complete=true" not in plan


def test_authority_loader_rejects_symlink_before_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    symlink_relative_path = next(iter(AUTHORITY_SHA256))
    for relative_path in AUTHORITY_SHA256:
        authority_path = tmp_path / relative_path
        authority_path.parent.mkdir(parents=True, exist_ok=True)
        if relative_path != symlink_relative_path:
            authority_path.write_bytes(b"sealed authority fixture\n")

    symlink_target = tmp_path / "symlink-target.md"
    symlink_target.write_bytes(b"substituted authority\n")
    (tmp_path / symlink_relative_path).symlink_to(symlink_target)
    monkeypatch.setitem(globals(), "REPO_ROOT", tmp_path)

    with pytest.raises(AssertionError, match="non-regular V4 M2B authority"):
        _authority_documents()

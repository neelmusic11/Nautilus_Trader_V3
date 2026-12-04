from __future__ import annotations

import hashlib
import re
import stat
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]

AUTHORITY_SHA256 = {
    "docs/superpowers/specs/2026-12-04-v4-m2b-s11-reuse-first-validation-design.md": (
        "2bef6f0c89d6df2705e50fab44c33c401dc5e4fa2a6759bafda306d5b0c78f1d"
    ),
    "docs/superpowers/plans/2026-12-04-v4-m2b1-modular-validation-and-s11-simulation.md": (
        "84048098f4f9e02e7aa196291257371dee26d24bc2d14bc695a149a7c3288d46"
    ),
    "docs/superpowers/plans/2026-12-04-v4-m2b2-modular-restart-readiness.md": (
        "d309f102b7d39803cde4eea46a4764166d3c687bbe4d3a729d9219b9c4326ae1"
    ),
    "docs/superpowers/startup/v4-m2b/PROJECT_STARTUP_RECORD.md": (
        "f4c57286e42678c09bb82b845d777f4eaa3e3ab467cdd591cb387665173aeaa2"
    ),
    "docs/superpowers/startup/v4-m2b/RISK_SNAPSHOT.md": (
        "06480b9e6b604124f7dc12f554e4b35bdf1631d71d914619a44a4240fd9902df"
    ),
    "docs/superpowers/startup/v4-m2b/INITIAL_EXECUTION_CHECKLIST.md": (
        "d0a8c85af9b3f244d92a1ba5d672bc4742d3086f9c9c24a50e36d07f441a8955"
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
    documents = _authority_documents()

    actual_sha256 = {
        path: hashlib.sha256(document).hexdigest()
        for path, document in documents.items()
    }

    assert actual_sha256 == AUTHORITY_SHA256


def test_authority_semantically_enables_only_b1_implementation() -> None:
    documents = _authority_documents()
    checklist = documents[
        "docs/superpowers/startup/v4-m2b/INITIAL_EXECUTION_CHECKLIST.md"
    ]
    checklist_text = checklist.decode("utf-8")
    checklist_items = re.findall(r"^- \[([ xX])\] ", checklist_text, re.MULTILINE)
    normalized_checklist = _normalized_markdown(checklist)

    implementation_authorized = (
        bool(checklist_items)
        and all(mark.lower() == "x" for mark in checklist_items)
        and (
            "V4-2B.1 implementation and public Binance Spot download authority "
            "enabled by the user's `approved, proceed` instruction on 2026-12-04."
            in normalized_checklist
        )
    )
    assert implementation_authorized is True

    assert "V4-2B.2 remains separately gated." in normalized_checklist
    startup_record = _normalized_markdown(
        documents["docs/superpowers/startup/v4-m2b/PROJECT_STARTUP_RECORD.md"]
    )
    assert (
        "B.2 remains prohibited until B.1 and its reviewed "
        "`m2b-p1y-qualification` are accepted and B.2 receives separate "
        "execution approval."
        in startup_record
    )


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

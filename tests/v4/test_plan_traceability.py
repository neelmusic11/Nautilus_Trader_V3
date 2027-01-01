from __future__ import annotations

import ast
import hashlib
import html
import os
import re
import stat
from collections import Counter
from collections.abc import Callable
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
PLAN_PATH = REPO_ROOT / "docs" / "NT_V4_V3_MODERNISATION_PLAN.md"
README_PATH = REPO_ROOT / "README.md"

REQUIREMENT_IDS = (
    "ENG-01",
    "STR-01",
    "STR-02",
    "DATA-01",
    "EXCH-01",
    "EXEC-01",
    "POS-01",
    "RISK-01",
    "ACCT-01",
    "ACCT-02",
    "ATTR-01",
    "RECON-01",
    "REC-01",
    "DB-01",
    "API-01",
    "UI-01",
    "INF-01",
    "REL-01",
    "GIT-01",
    "OBS-01",
    "SEC-01",
    "DOC-01",
    "RUST-01",
)
FINDING_IDS = tuple(f"FND-{number:03d}" for number in range(1, 25))
FINDING_OWNER_IDS = (
    "FND-001",
    "FND-003",
    "FND-004",
    "FND-012",
    "FND-023",
    "FND-017",
    "FND-020",
    "FND-002",
    "FND-008",
    "FND-005",
    "FND-006",
    "FND-007",
    "FND-009",
    "FND-010",
    "FND-013",
    "FND-018",
    "FND-022",
    "FND-011",
    "FND-021",
    "FND-014",
    "FND-024",
    "FND-015",
    "FND-016",
    "FND-019",
)
LEGACY_TASK_IDS = (
    *(f"V4-0.{number}" for number in range(1, 5)),
    *(f"V4-1.{number}" for number in range(1, 4)),
    *(f"V4-2A.{number}" for number in range(1, 8)),
    *(f"V4-2B.{number}" for number in range(1, 3)),
    *(f"V4-2C.{number}" for number in range(1, 6)),
    *(f"V4-{phase}.{number}" for phase in range(3, 8) for number in range(1, 5)),
)
EXECUTION_TASK_IDS = (
    *(f"V4-PF0.{number}" for number in range(1, 5)),
    *(f"V4-PF1.{number}" for number in range(1, 4)),
    *(f"V4-PF2.{number}" for number in range(1, 3)),
    *(f"V4-PF3.{number}" for number in range(1, 4)),
    *(f"V4-PF4.{number}" for number in range(1, 3)),
    *(f"V4-PF5.{number}" for number in range(1, 4)),
    *(f"V4-PF6.{number}" for number in range(1, 5)),
    *(f"V4-PF7.{number}" for number in range(1, 4)),
    "V4-PF8.1",
    *(f"V4-PF9.{number}" for number in range(1, 3)),
    *(f"V4-PF10.{number}" for number in range(1, 4)),
    "V4-PF11.1",
    *(f"V4-SC1.{number}" for number in range(0, 6)),
    *(f"V4-CO1.{number}" for number in range(1, 5)),
)
FIRST_BATCH_IDS = (
    "V4-PF0.2",
    "V4-PF0.3",
    "V4-PF0.4",
    "V4-PF1.1",
    "V4-PF1.2",
    "V4-PF1.3",
)
COMPLETION_GATES = (
    "G-SOURCE",
    "G-CONTRACT",
    "G-CORE",
    "G-EXTERNAL",
    "G-STRATEGY",
    "G-RELEASE",
    "G-CUTOVER",
)
STORAGE_AUTHORITY_PATHS = (
    "docs/superpowers/specs/2026-12-07-v4-m2b1-evidence-based-storage-estimation-design.md",
    "docs/superpowers/plans/2026-12-07-v4-m2b1-task13-storage-estimation-correction.md",
)
REQUIREMENT_TRACEABILITY = (
    (
        "ENG-01",
        "V4-PF0.4, V4-PF2.1, V4-PF3.1, V4-PF6.1",
        "G-CORE, then exact-fleet G-STRATEGY",
    ),
    (
        "STR-01",
        "V4-PF0.4, V4-PF2.2, V4-PF8.1",
        "external evidence V4-SC1.0; S11 LiveNode compatibility V4-SC1.1; "
        "remaining fleet ports V4-SC1.2; exact-fleet demo/paper proof V4-SC1.5; "
        "full fleet not complete before all approved ports",
    ),
    (
        "STR-02",
        "V4-PF1.2, V4-PF3.2, V4-PF8.1, V4-PF9.1",
        "per-strategy lifecycle evidence at G-STRATEGY",
    ),
    (
        "DATA-01",
        "V4-PF2.2, V4-PF10.3, V4-PF11.1",
        "P1Y external qualification V4-SC1.0; onboarding automation V4-SC1.3",
    ),
    (
        "EXCH-01",
        "V4-PF2.1, V4-PF6.1, V4-PF11.1",
        "non-production venue proof V4-SC1.5; other venues conditional in V4-SC1.3",
    ),
    (
        "EXEC-01",
        "V4-PF1.2, V4-PF3.1, V4-PF4.1",
        "exclusive transfer at V4-CO1.3",
    ),
    (
        "POS-01",
        "V4-PF3.1, V4-PF4.2, V4-PF6.1",
        "restart/cutover proof at G-CORE/G-CUTOVER",
    ),
    (
        "RISK-01",
        "V4-PF4.1, V4-PF4.2, V4-PF6.2",
        "exact strategy risk parity at G-STRATEGY",
    ),
    (
        "ACCT-01",
        "V4-PF5.1, V4-PF6.1, V4-PF6.3",
        "financial tie-out at all three gates",
    ),
    (
        "ACCT-02",
        "V4-PF5.1, V4-PF5.2, V4-PF5.3",
        "API/UI and release proof at G-CORE",
    ),
    (
        "ATTR-01",
        "V4-PF3.1, V4-PF5.1, V4-PF5.2",
        "unqualified/manual activity remains unattributed",
    ),
    ("RECON-01", "V4-PF6.1, V4-PF6.2", "restart and cutover rehearsal"),
    (
        "REC-01",
        "V4-PF6.2, V4-PF6.3, V4-PF6.4",
        "G-CORE, G-CUTOVER",
    ),
    (
        "DB-01",
        "V4-PF1.1, V4-PF5.1, V4-PF6.4, V4-PF10.2",
        "clean-host/restore gate",
    ),
    (
        "API-01",
        "V4-PF7.1, V4-PF7.2, V4-PF9.1",
        "browser and release qualification",
    ),
    ("UI-01", "V4-PF9.1, V4-PF9.2", "Playwright evidence in G-CORE"),
    (
        "INF-01",
        "V4-PF10.1, V4-PF10.2, V4-PF10.3, V4-PF11.1",
        "release/cutover gates",
    ),
    (
        "REL-01",
        "V4-PF10.1, V4-PF10.2, V4-PF11.1",
        "V4-CO1.1",
    ),
    (
        "GIT-01",
        "V4-PF0.2, V4-PF0.3, V4-PF10.1",
        "every accepted task/RC",
    ),
    (
        "OBS-01",
        "V4-PF7.3, V4-PF10.3, V4-PF11.1",
        "alert-delivery drill in V4-SC1.5 and before release",
    ),
    (
        "SEC-01",
        "V4-PF1.2, V4-PF7.2, V4-PF10.1",
        "least-privilege demo credential proof V4-SC1.5; denial evidence at "
        "release/cutover gates",
    ),
    (
        "DOC-01",
        "V4-PF0.1, V4-PF0.3 and the documentation stage of every task",
        "no gate closes with stale docs/memory",
    ),
    (
        "RUST-01",
        "no new Rust in core plan",
        "V4-SC1.4 only after profile/alternatives/FFI/differential/benchmark evidence",
    ),
)
FINDING_CORRECTIVE_OWNER_ROWS = (
    (
        ("FND-001", "FND-003", "FND-004", "FND-012", "FND-023"),
        "V4-PF0.2–0.4, V4-PF10.1–10.3, V4-PF11.1",
    ),
    (
        ("FND-017",),
        "V4-PF0.4, native runtime owner V4-PF2.1, release graph V4-PF10.1, "
        "end-to-end V4-PF11.1",
    ),
    (
        ("FND-020",),
        "observability owner V4-PF7.3, release topology V4-PF10.1–10.3, "
        "end-to-end V4-PF11.1",
    ),
    (
        ("FND-002", "FND-008"),
        "V4-PF1.2, V4-PF4.1, V4-PF5.3, V4-CO1.3",
    ),
    (
        ("FND-005", "FND-006"),
        "platform lifecycle contract in V4-PF3.2/8.1; individual S1 work only "
        "in V4-SC1.2",
    ),
    (("FND-007",), "V4-PF1.1, V4-PF10.2"),
    (("FND-009",), "V4-PF6.1–6.4"),
    (
        ("FND-010", "FND-013", "FND-018", "FND-022"),
        "V4-PF3.2, V4-PF7.1, V4-PF8.1, V4-PF9.1–9.2",
    ),
    (("FND-011", "FND-021"), "V4-PF7.2, V4-PF8.1"),
    (
        ("FND-014",),
        "documentation stage of V4-PF0.3, V4-PF8.1, V4-PF10.2–10.3",
    ),
    (
        ("FND-024",),
        "documentation stage of V4-PF0.3 and each affected task; monitoring "
        "truth V4-PF7.3; operations/release docs V4-PF8.1, V4-PF10.2–10.3",
    ),
    (("FND-015",), "V4-PF2.2, V4-PF8.1, V4-SC1.3"),
    (("FND-016",), "V4-SC1.4 conditional only"),
    (
        ("FND-019",),
        "contract owner V4-PF1.3, implementation/qualification V4-PF6.4, "
        "V4-PF10.2, V4-CO1.2–1.3",
    ),
)
LEGACY_EXECUTION_MAPPINGS = (
    "V4-0.1–0.3 and 2A.* close through PF0, while V4-0.4 remains the "
    "current-runtime-attestation prerequisite for CO1.2/G-CUTOVER",
    "V4-1.1 is the satisfied design gate and V4-1.2/1.3 map through PF1",
    "V4-2B.* supplies offline evidence to PF0/PF2, with later S11 LiveNode "
    "compatibility in SC1.1, but is not a runtime",
    "V4-3.* maps to PF3–PF5 and lifecycle effects in PF8",
    "V4-4.* maps to PF6",
    "generic V4-5.3 maps to PF2/PF8, individual V4-5.1/5.2 move to SC1.2, "
    "and conditional V4-5.4 maps to SC1.3",
    "V4-6.* maps to PF7/PF9",
    "V4-2C.* and generic V4-7.1 map to PF10/PF11 plus non-production venue "
    "qualification SC1.5",
    "V4-7.2–7.4 map to CO1.2–CO1.4",
)
EXECUTION_DEPENDENCIES = (
    ("V4-PF0.1", "None"),
    ("V4-PF0.2", "PF0.1; current branch divergence and concurrent work"),
    ("V4-PF0.3", "PF0.2 candidate base"),
    ("V4-PF0.4", "Accepted PF0.3; locked native core"),
    ("V4-PF1.1", "PF0.2/.3"),
    ("V4-PF1.2", "PF1.1; approved one-account/LiveNode model"),
    ("V4-PF1.3", "PF1.1/.2"),
    ("V4-PF2.1", "PF0.4, PF1"),
    ("V4-PF2.2", "PF2.1; approved storage evidence, not Task 13/pilot"),
    ("V4-PF3.1", "PF1, PF2"),
    ("V4-PF3.2", "PF3.1, lifecycle contract PF1.3"),
    ("V4-PF3.3", "PF3.1/.2, PF2.1"),
    ("V4-PF4.1", "PF3.1, PF1.2"),
    ("V4-PF4.2", "PF3.3, PF4.1"),
    ("V4-PF5.1", "PF1.1, PF3.1"),
    ("V4-PF5.2", "PF5.1"),
    ("V4-PF5.3", "PF4, PF5.1/.2"),
    ("V4-PF6.1", "PF3–PF5"),
    ("V4-PF6.2", "PF6.1, PF4.2, PF5"),
    ("V4-PF6.3", "PF6.2"),
    ("V4-PF6.4", "PF5, PF6.1–.3; disposable backup/storage only"),
    ("V4-PF7.1", "PF3–PF6"),
    ("V4-PF7.2", "PF1.2/.3, PF7.1"),
    ("V4-PF7.3", "PF3–PF7.2"),
    ("V4-PF8.1", "PF2.2, PF3.2/.3, PF6, PF7.2"),
    ("V4-PF9.1", "PF7, PF8; backend RBAC precedes mutating UI"),
    (
        "V4-PF9.2",
        "PF9.1, isolated graph from PF10; no browser claim from source tests",
    ),
    (
        "V4-PF10.1",
        "PF0.2, PF1, stable PF2–PF9.1 interfaces; governance prerequisites",
    ),
    ("V4-PF10.2", "PF10.1, PF1.1, PF6.4"),
    ("V4-PF10.3", "PF7.3, PF10.1/.2"),
    (
        "V4-PF11.1",
        "All PF0–PF10; current production attestation is not required for "
        "isolated core proof but is required before rehearsal",
    ),
    ("V4-SC1.0", "PF0.3; separate network/acquisition authority and disk gate"),
    ("V4-SC1.1", "G-CORE"),
    ("V4-SC1.2", "SC1.1; one explicit approval per port"),
    ("V4-SC1.3", "PF8.1, at least one qualified Spot and Futures strategy"),
    ("V4-SC1.4", "Measured bottleneck after G-CORE"),
    (
        "V4-SC1.5",
        "G-CORE, G-EXTERNAL, G-STRATEGY, exact RC and explicit demo/paper approval",
    ),
    (
        "V4-CO1.1",
        "G-CORE, G-EXTERNAL, G-STRATEGY, SC1.5, governance/release trust",
    ),
    ("V4-CO1.2", "CO1.1, current V4-0.4 runtime attestation"),
    ("V4-CO1.3", "CO1.2, backup/restore/financial tie-out"),
    ("V4-CO1.4", "G-CUTOVER plus explicit live approval"),
)


def _section(document: str, start: str, end: str) -> str:
    start_index = document.index(start)
    end_index = document.index(end, start_index + len(start))
    return document[start_index:end_index]


def _first_column_ids(section: str, pattern: str) -> list[str]:
    return re.findall(rf"^\|\s*`?({pattern})`?\s*\|", section, re.MULTILINE)


def _normalize_mapping_cell(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("`", "").replace("**", "")).strip()


def _table_rows(section: str, header: str) -> list[list[str]]:
    rows = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in section.splitlines()
        if line.startswith("| ")
    ]
    assert rows and rows[0][0] == header, f"missing {header} mapping table"
    return rows[1:]


def _requirement_traceability(document: str) -> list[tuple[str, str, str]]:
    rows = _table_rows(
        _section(document, "| Requirement ID |", "| Finding IDs |"),
        "Requirement ID",
    )
    return [
        (
            row[0],
            _normalize_mapping_cell(row[2]),
            _normalize_mapping_cell(row[3]),
        )
        for row in rows
    ]


def _finding_corrective_owners(
    document: str,
) -> list[tuple[tuple[str, ...], str]]:
    rows = _table_rows(
        _section(document, "| Finding IDs |", "Legacy phase mapping"),
        "Finding IDs",
    )
    return [
        (
            tuple(re.findall(r"FND-[0-9]{3}", row[0])),
            _normalize_mapping_cell(row[1]),
        )
        for row in rows
    ]


def _legacy_execution_mappings(document: str) -> tuple[str, ...]:
    match = re.search(
        r"Legacy phase mapping is explicit: (.+?)\n\n### 20\.3",
        document,
        re.DOTALL,
    )
    assert match is not None, "missing legacy-to-execution mapping"
    return tuple(
        _normalize_mapping_cell(clause.strip().rstrip("."))
        for clause in match.group(1).split(";")
    )


def _execution_dependencies(document: str) -> list[tuple[str, str]]:
    section = _section(
        document,
        "### 20.3 Dependency-ordered task records",
        "### 20.4 Completion gates",
    )
    mappings: list[tuple[str, str]] = []
    for line in section.splitlines():
        if not line.startswith("| `V4-"):
            continue
        row = [cell.strip() for cell in line.strip().strip("|").split("|")]
        match = re.match(r"`(V4-(?:PF[0-9]+|SC1|CO1)\.[0-9]+)`", row[0])
        assert match is not None, f"malformed execution task row: {row[0]}"
        dependency = _normalize_mapping_cell(row[2])
        for marker in (". Components:", ". Documentation-only risk:"):
            dependency = dependency.split(marker, 1)[0]
        mappings.append((match.group(1), dependency))
    return mappings


def _assert_mapping_rows(
    actual: list[tuple[object, ...]],
    expected: tuple[tuple[object, ...], ...],
    label: str,
) -> None:
    assert len(actual) == len(expected), (
        f"{label} row count mismatch: expected {len(expected)}, got {len(actual)}"
    )
    for actual_row, expected_row in zip(actual, expected, strict=True):
        expected_key = expected_row[0]
        key_label = (
            "/".join(expected_key)
            if isinstance(expected_key, tuple)
            else str(expected_key)
        )
        assert actual_row[0] == expected_key, (
            f"{label} key mismatch at {key_label}: got {actual_row[0]}"
        )
        assert actual_row[1:] == expected_row[1:], (
            f"{label} mismatch for {key_label}: expected {expected_row[1:]}, "
            f"got {actual_row[1:]}"
        )


def _assert_traceability_edges(document: str) -> None:
    _assert_mapping_rows(
        _requirement_traceability(document),
        REQUIREMENT_TRACEABILITY,
        "requirement traceability",
    )
    _assert_mapping_rows(
        _finding_corrective_owners(document),
        FINDING_CORRECTIVE_OWNER_ROWS,
        "finding corrective owner",
    )
    actual_legacy = _legacy_execution_mappings(document)
    assert len(actual_legacy) == len(LEGACY_EXECUTION_MAPPINGS), (
        "legacy-to-execution mapping count mismatch"
    )
    for index, (actual, expected) in enumerate(
        zip(actual_legacy, LEGACY_EXECUTION_MAPPINGS, strict=True),
        start=1,
    ):
        assert actual == expected, (
            f"legacy-to-execution mapping mismatch for clause {index}: "
            f"expected {expected!r}, got {actual!r}"
        )
    _assert_mapping_rows(
        _execution_dependencies(document),
        EXECUTION_DEPENDENCIES,
        "execution dependency",
    )


def _replace_once_in_section(
    document: str,
    start: str,
    end: str,
    old: str,
    new: str,
) -> str:
    section = _section(document, start, end)
    assert section.count(old) == 1, f"expected one mutation target: {old}"
    return document.replace(section, section.replace(old, new, 1), 1)


def test_canonical_requirements_and_findings_have_exact_traceability() -> None:
    plan = PLAN_PATH.read_text(encoding="utf-8")
    requirement_ids = _first_column_ids(plan, r"[A-Z]+-[0-9]{2}")
    finding_register = re.findall(
        r"^\|\s*(FND-[0-9]{3})\s*/\s*P[0-9]", plan, re.MULTILINE
    )
    finding_owner_section = _section(plan, "| Finding IDs |", "Legacy phase mapping")
    finding_owners = re.findall(r"FND-[0-9]{3}", finding_owner_section)

    assert requirement_ids == list(REQUIREMENT_IDS)
    assert finding_register == list(FINDING_IDS)
    assert finding_owners == list(FINDING_OWNER_IDS)


def test_requirement_finding_legacy_and_dependency_edges_are_exact() -> None:
    _assert_traceability_edges(PLAN_PATH.read_text(encoding="utf-8"))


def test_traceability_rejects_wrong_existing_finding_owner() -> None:
    plan = PLAN_PATH.read_text(encoding="utf-8")
    mutated = _replace_once_in_section(
        plan,
        "| Finding IDs |",
        "Legacy phase mapping",
        "`V4-PF0.2`–`0.4`, `V4-PF10.1`–`10.3`, `V4-PF11.1`",
        "`V4-PF1.2`, `V4-PF10.1`–`10.3`, `V4-PF11.1`",
    )

    with pytest.raises(
        AssertionError,
        match=r"finding corrective owner mismatch for FND-001",
    ):
        _assert_traceability_edges(mutated)


def test_traceability_rejects_wrong_existing_task_dependency() -> None:
    plan = PLAN_PATH.read_text(encoding="utf-8")
    mutated = _replace_once_in_section(
        plan,
        "### 20.3 Dependency-ordered task records",
        "### 20.4 Completion gates",
        "`PF1.1`; approved one-account/LiveNode model. Components:",
        "`PF0.4`; approved one-account/LiveNode model. Components:",
    )

    with pytest.raises(
        AssertionError,
        match=r"execution dependency mismatch for V4-PF1.2",
    ):
        _assert_traceability_edges(mutated)


def test_legacy_and_execution_task_ledgers_are_exact_and_well_shaped() -> None:
    plan = PLAN_PATH.read_text(encoding="utf-8")
    legacy_section = _section(
        plan,
        "| ID | Objective and verified locations |",
        "Validation commands in implementation documents",
    )
    execution_section = _section(
        plan,
        "### 20.3 Dependency-ordered task records",
        "### 20.4 Completion gates",
    )
    legacy_rows = [
        line for line in legacy_section.splitlines() if line.startswith("| V4-")
    ]
    execution_rows = [
        line for line in execution_section.splitlines() if line.startswith("| `V4-")
    ]

    assert _first_column_ids(legacy_section, r"V4-[0-9]+(?:[A-Z])?\.[0-9]+") == list(
        LEGACY_TASK_IDS
    )
    assert all(row.count("|") == 7 for row in legacy_rows)
    assert re.findall(
        r"^\| `(V4-(?:PF[0-9]+|SC1|CO1)\.[0-9]+)`",
        execution_section,
        re.MULTILINE,
    ) == list(EXECUTION_TASK_IDS)
    assert all(row.count("|") == 6 for row in execution_rows)


def test_execution_references_batch_and_completion_gates_are_closed_sets() -> None:
    plan = PLAN_PATH.read_text(encoding="utf-8")
    referenced_tasks = set(re.findall(r"V4-(?:PF[0-9]+|SC1|CO1)\.[0-9]+", plan))
    first_batch_section = _section(
        plan, "### 20.6 First approval batch", "The following table"
    )
    first_batch = re.findall(r"V4-PF[0-9]+\.[0-9]+", first_batch_section)
    gate_section = _section(
        plan, "### 20.4 Completion gates", "### 20.5 Verification command registry"
    )
    gates = re.findall(
        r"^\| `(G-(?:SOURCE|CONTRACT|CORE|EXTERNAL|STRATEGY|RELEASE|CUTOVER))`",
        gate_section,
        re.MULTILINE,
    )

    assert referenced_tasks == set(EXECUTION_TASK_IDS)
    assert first_batch == list(FIRST_BATCH_IDS)
    assert gates == list(COMPLETION_GATES)


def test_first_batch_and_later_execution_authorities_remain_separate() -> None:
    plan = PLAN_PATH.read_text(encoding="utf-8")
    first_batch_section = plan[plan.index("### 20.6 First approval batch") :]
    sc10_row = next(
        line for line in plan.splitlines() if line.startswith("| `V4-SC1.0`")
    )
    sc15_row = next(
        line for line in plan.splitlines() if line.startswith("| `V4-SC1.5`")
    )
    co14_row = next(
        line for line in plan.splitlines() if line.startswith("| `V4-CO1.4`")
    )
    g_external_row = next(
        line for line in plan.splitlines() if line.startswith("| `G-EXTERNAL`")
    )

    for excluded in (
        "GitHub-setting mutations",
        "PR merge",
        "Compose `up`",
        "database migration/restore",
        "secrets/credentials",
        "exchange/demo/paper/live access",
        "production mutation",
        "Task 13",
        "the six-month pilot",
        "M2B.2",
        "every `PF2+`, `SC1.*` and `CO1.*` task",
    ):
        assert excluded in first_batch_section

    assert "**deferred and not authorized**" in sc10_row
    assert "cannot substitute for P1Y" in sc10_row
    assert "separate network/acquisition authority" in sc10_row
    assert "**proposed; requires separate non-production authorization**" in sc15_row
    assert "explicit demo/paper approval" in sc15_row
    assert "**not authorized**" in co14_row
    assert "only after a separate production authorization" in co14_row
    assert "Separately authorized `SC1.0` Task 13 P1Y" in g_external_row
    assert "six-month pilot is non-substituting" in g_external_row


def test_storage_authorities_are_reachable_from_readme() -> None:
    readme = README_PATH.read_text(encoding="utf-8")

    for authority_path in STORAGE_AUTHORITY_PATHS:
        assert f"]({authority_path})" in readme


def _assert_gap07_sources(document: str) -> None:
    # The four source declarations (not the private reports) at ca4e853:
    # 1537–1541, 1566–1569, 1651–1656, 1748–1752. Preserve associations
    # with their revisions, filenames and labels, not just a set of hashes.
    lines = document.splitlines()
    anchors = (
        ("**Baseline.** NT-V4 security, execution and cutover assurance,", 5),
        ("The 2026-12-31 re-audit compared", 4),
        ("Restricted sources, identified by SHA-256", 6),
        ("Restricted evidence for the GAP-07 index, identified by SHA-256", 5),
    )
    references = []
    last = 0
    for prefix, count in anchors:
        offsets = [i for i, line in enumerate(lines) if line.startswith(prefix)]
        assert len(offsets) == 1 and offsets[0] >= last, prefix
        last = offsets[0] + count
        references.extend(lines[offsets[0]:last])
    data = "\n".join(references) + "\n"
    assert hashlib.sha256(data.encode("utf-8")).hexdigest() == (
        "c79b86ae79175a8962a5bdaab3771105a986013e6ecfedc75aeff0402a45de4b"
    )
    assert document.count("Restricted report SHA-256") == 2
    for label in (
        "Original NT-V4 security and cutover audit at", "Coverage register at",
        "NT-V4-CI-review-1b00ada.md", "NT-V4-selection-1b00ada.csv", "NT-V4-skips-1b00ada.csv",
    ):
        assert document.count(label) == 1, label
    for digest in re.findall(r"[0-9a-f]{64}", data):
        assert document.count(digest) == 1, digest


# Historical authority: ca4e853f4c8b42032a92e735373992148f6d5b4e, same plan.
# SHA-256 of the ordered UTF-8 data lines, each LF-terminated. Database
# lines include the 16 file headings. These are not restricted report hashes.
def _assert_a1_registers(document: str) -> None:
    _assert_gap07_sources(document)

    def pin(lines: list[str], size: int, expected: str) -> None:
        assert len(lines) == size
        assert hashlib.sha256(("\n".join(lines) + "\n").encode()).hexdigest() == expected

    headings = ("### GAP-01 file register", "### GAP-01 failure register",
                "### GAP-01 database register", "### Database scope that must pass")
    for heading in headings:
        assert document.splitlines().count(heading) == 1
    files, failures, database, scope = map(document.index, headings)
    assert files < failures < database < scope
    assert document.count(
        "| Original | Required controls and proof | Assurance and re-audit links | Phase |\n"
    ) == 1
    # Check first cells even outside the pinned tables. Treat emphasis,
    # links, inline tags and character references as decoration, not new IDs.
    identity = re.compile(
        r"(F\d+|GAP-01/FAIL-\d+|DB\d+|[a-f0-9]+/GAP-01/F\d+|\d{3})"
        r"(?:\]\(.*\)|\]\[.*\]|\])?",
    )
    ids = []
    for line in document.splitlines():
        first, pipe, _ = line.lstrip().removeprefix("|").partition("|")
        if not pipe:
            continue
        visible = re.sub(r"<[^>]*>", "", html.unescape(first))
        visible = re.sub(r"[`*_~\\]", "", visible).strip().lstrip("[")
        if match := identity.fullmatch(visible):
            ids.append(match[1])
    assert ids == (
        [f"F{i:02}" for i in range(1, 12)]
        + [f"{i:03}" for i in range(1, 169)]
        + ["157"]  # Single-file explanation in the family table, not a second file.
        + [f"GAP-01/FAIL-{i:02}" for i in range(1, 32)]
        + [f"DB{i:03}" for i in range(1, 224)]
    )

    # The historical document used F01 twice. Only original audit rows
    # may use bare F identifiers now; do not treat a FAIL receipt as F01.
    originals = re.findall(r"^\| F\d+ \|.*$", document, re.MULTILINE)
    pin(originals, 11, "b3ba195ac3721a2c456f54d6393920ed5330276b03ff7d996274684e778a689e")
    rows = re.findall(r"^[ \t]*\|?[ \t]*\d+[ \t]*\|.*$", document[files:failures], re.MULTILINE)
    pin(rows, 168, "2e8d93ba19ef5a53f0a2805a201ab69ff5fa3d3b8198961d53f4b19a0b0054a1")

    aliases = []
    entries = document[failures:database]
    family = re.findall(r"^\| 157 \|.*$", entries, re.MULTILINE)
    pin(family, 1, "4263fbe3c337118d7c90ac076e1e7bcae4c4654a21f7667c9225949d36551b1b")
    header = "| Failure | Legacy alias | File ID | Line | Case |\n|---|---|---|---|---|\n"
    assert entries.count(header) == 1
    for index, line in enumerate(entries.split(header)[1].rstrip("\n").splitlines(), 1):
        prefix = f"| GAP-01/FAIL-{index:02} | ca4e853/GAP-01/F{index:02} | "
        assert line.startswith(prefix), line
        aliases.append(f"| F{index:02} | " + line[len(prefix):])
    pin(aliases, 31, "cdcc44221ad3408a952a611ba0658f014821d8e353bd4deab26daeb4f1632bd8")

    db = re.findall(r"^(?:\*\*`tests/|\| DB\d+ \|).*$", document[scope:], re.MULTILINE)
    pin(db, 16 + 223, "4d32ad2cf823e0b88f607c68c84135f91a83fb6819173aa3b47fd48937fcd073")
    assert sum(line.endswith("| 1 + 2 |") for line in db) == 33


def test_gap07_rejects_reassigned_source_references() -> None:
    document = PLAN_PATH.read_text(encoding="utf-8")
    digests = (
        "8c70baf4a2b6a638933969671c0d4e7af59d1ff8d0c6983dfe426c3f3e6b7f17",
        "dd1167a6037713802c033c154cb0f0995ad25215ab63fa8a0fde823a6fb4d3e6",
        "d68a1fc46ea1c5fc3771f93891bd8adf81c04cb3dd97d8003786427f9a2b4aa1",
        "b7d5f70950b6c747943a539ea1f84956d01caf05ead138a14882c6be2f33e4c1",
        "162da8e541d926fdc68e05f45f99902bd930d7fa26a3338b101e38b31fb27fa1",
        "28ed3847e5b280d8b807704d88281addb968e9d0f8f931b218e7ef5a930763a9",
        "5ec19ca8f6ef607f54a7348d7173340a0b800148ea6e151f5c69f9806001a395",
    )
    assert len(set(digests)) == 7
    for old, other in zip(digests, digests[1:] + digests[:1], strict=True):
        assert document.count(old) == 1
        swapped = document.replace(old, "@SWAP@").replace(other, old).replace("@SWAP@", other)
        for candidate in (document.replace(old, "0" * 64), document.replace(old, other), swapped):
            with pytest.raises(AssertionError):
                _assert_a1_registers(candidate)
    label = "NT-V4-selection-1b00ada.csv"
    for candidate in (
        document.replace("Coverage register at", "Original audit at"),
        document.replace("NT-V4-skips-1b00ada.csv", label),
        document.replace("f5e705c", "0000000"),
        document.replace("Restricted report SHA-256", "", 1),
        document + f"\n- `{label}` — `{'0' * 64}`\n",
    ):
        with pytest.raises(AssertionError):
            _assert_a1_registers(candidate)


def test_gap07_register_identity() -> None:
    document = PLAN_PATH.read_text(encoding="utf-8")
    _assert_a1_registers(document)


@pytest.mark.parametrize("shadow", [
    "| 018 | `tests/wrong.py` | A1 | 0/0/0 | 1 | conflicting | override |",
    "| 157 | `tests/wrong.py` | A1 | 0/0/0 | 1 | conflicting | override |",
    "| ca4e853/GAP-01/F01 | 157 | 1 | `test_other` |",
    "  |`ca4e853/GAP-01/F02`| 157 | 1 | `test_other` |",
    "| F01 | duplicate |",
])
def test_gap07_rejects_shadow_registers(shadow: str) -> None:
    document = PLAN_PATH.read_text(encoding="utf-8")
    marker = "| Failure | Legacy alias |"
    assert document.count(marker) == 1
    with pytest.raises(AssertionError):
        _assert_a1_registers(document.replace(marker, shadow + "\n\n" + marker))


def test_gap07_rejects_unreviewed_register_changes() -> None:
    document = PLAN_PATH.read_text(encoding="utf-8")
    first = next(line for line in document.splitlines() if line.startswith("| GAP-01/FAIL-01 |"))
    second = next(line for line in document.splitlines() if line.startswith("| GAP-01/FAIL-02 |"))
    repeated = next(line for line in document.splitlines() if line.startswith("| DB009 |"))
    for old, new in (
        ("| F01 | Signed per-account", "| F02 | Signed per-account"),
        ("| F01 | Signed per-account", "| F01 | Unsigned per-account"),
        ("| F11 | One current signed", "| F11 | Optional"),
        (first, ""),
        (first, first + "\n" + first),
        (first, second),
        (first, first.replace("GAP-01/FAIL-01", "F01")),
        (first, first.replace("ca4e853/GAP-01/F01", "F01")),
        (first, first.replace("ca4e853", "0000000")),
        (first, first.replace("/F01", "/F02")),
        (first, first.replace("006", "007")),
        (first, first.replace("166", "167")),
        (first, first.replace("manager_loc", "writer_exclusivity")),
        ("| 006 | `tests/", "| 006 | `tests/other/"),
        ("| DB001 | 466 |", "| DB001 | 467 |"),
        (repeated, repeated.replace("1 + 2", "1")),
        (repeated, repeated + "\n" + repeated),
        ("**`tests/accounting/test_012_accounting_journal.py`", "**`tests/other.py`"),
        ("### GAP-01 failure register", "### GAP-01 failure register\n### GAP-01 failure register"),
        (first, first + "\n\n|F01|duplicate|"),
        ("### GAP-01 file register", first + "\n\n### GAP-01 file register"),
        ("| 006 | `tests/", "|006| hidden |\n| 006 | `tests/"),
        ("| Original | Required controls", "| Other | Required controls"),
        ("| Failure | Legacy alias |", "| __F01__ | conflicting |\n| Failure | Legacy alias |"),
        ("| Failure | Legacy alias |", "| [**DB009**](#x) | forged |\n| Failure | Legacy alias |"),
        ("| Failure | Legacy alias |", "| ~~018~~ | override |\n| Failure | Legacy alias |"),
        ("| Failure | Legacy alias |", "| <b>F01</b> | duplicate |\n| Failure | Legacy alias |"),
        ("| Failure | Legacy alias |", "| F&#48;1 | duplicate |\n| Failure | Legacy alias |"),
        (repeated, repeated + "\n|DB009|duplicate|"),
        ("### GAP-01 file register", repeated + "\n\n### GAP-01 file register"),
        (first, first + "\n\n| F01 | forged |"),
    ):
        assert document.count(old) == 1 and old != new, old
        with pytest.raises(AssertionError):
            _assert_a1_registers(document.replace(old, new))


def _registered_cases(document: str) -> dict[str, list[str]]:
    # Pin file, case and phase data before interpreting any path.
    _assert_a1_registers(document)
    files = _section(document, "### GAP-01 file register", "### GAP-01 failure register")
    paths = dict(re.findall(r"^\| (\d{3}) \| `([^`]+\.py)`", files, re.MULTILINE))
    assert len(paths) == len(set(paths.values())) == 168
    cases: dict[str, list[str]] = {}
    for row in document.splitlines():
        if row.startswith("| GAP-01/FAIL-"):
            _, _, _, file_id, _, case, _ = row.split("|")
            cases.setdefault(paths[file_id.strip()], []).append(case.strip().strip("`"))
    assert len(cases) == 19 and sum(map(len, cases.values())) == 31
    for row in document.split("### Database scope that must pass")[1].splitlines():
        if row.startswith("**`tests/"):
            path = row.split("`")[1]
            assert path not in cases
            cases[path] = []
        elif row.startswith("| DB"):
            cases[path].append(row.split("`")[1])
    return cases


def _require_test_definitions(path: str, source: bytes, ids: list[str]) -> None:
    # A parameter can contain "::"; strip the bracketed suffix first.
    definitions = Counter(
        node.name for node in ast.parse(source, filename=path).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    assert len(ids) == len(set(ids)), path
    for case in ids:
        assert definitions[case.partition("[")[0]] == 1, (path, case)


def test_gap07_cases_bind_current_source_without_import() -> None:
    cases = _registered_cases(PLAN_PATH.read_text(encoding="utf-8"))
    assert len(cases) == 19 + 16
    assert sum(len(ids) for ids in cases.values()) == 31 + 223
    for path, ids in cases.items():
        source = REPO_ROOT / path
        assert source.resolve(strict=True) == source
        _require_test_definitions(path, source.read_bytes(), ids)


def test_gap07_case_binding_denies_missing_or_ambiguous_functions() -> None:
    name = "test_case"
    node = "test_case['infinity'::timestamptz]"
    function = b"def test_case(): pass\n"
    # A bare name is not a match for a class method or nested helper.
    for source in (
        b"", function + function, b"async def test_other(): pass",
        b"class TestOther:\n    " + function, b"def helper():\n    " + function,
    ):
        with pytest.raises(AssertionError, match=name):
            _require_test_definitions("synthetic", source, [node])
    _require_test_definitions("synthetic", b"raise RuntimeError()\n" + function, [node, "test_case[b]"])
    with pytest.raises(AssertionError):
        _require_test_definitions("synthetic", function, [node, node])


def _inert_database_suite(source: bytes, cases: list[str]) -> str:
    # Never copy imports, fixtures, function bodies or source expressions.
    from decimal import Decimal

    class LiteralRows(ast.NodeTransformer):
        def visit_Call(self, node):
            if ast.unparse(node) != "Decimal('45')":
                raise AssertionError("unexpected call in case parameters")
            return ast.Constant(Decimal("45"))

    wanted = {case.partition("[")[0] for case in cases}
    lines = ["import pytest", "from decimal import Decimal"]
    for fn in ast.parse(source).body:
        if not isinstance(fn, ast.FunctionDef) or fn.name not in wanted:
            continue
        names = []
        if fn.decorator_list:
            assert len(fn.decorator_list) == 1
            mark = fn.decorator_list[0]
            assert isinstance(mark, ast.Call) and ast.unparse(mark.func) == "pytest.mark.parametrize"
            assert len(mark.args) == 2 and [k.arg for k in mark.keywords] in ([], ["ids"])
            try:
                args = ast.literal_eval(mark.args[0])
                rows = ast.literal_eval(LiteralRows().visit(mark.args[1]))
                ids = ast.literal_eval(mark.keywords[0].value) if mark.keywords else None
            except ValueError:
                raise AssertionError("nonliteral case parameters") from None
            names = args.split(",") if isinstance(args, str) else list(args)
            # Only the reviewed ordinary positional signatures. A default on
            # a parametrized argument is a collection error even if IDs match.
            sig = fn.args
            positional = {a.arg for a in sig.args}
            if (sig.defaults or sig.posonlyargs or sig.kwonlyargs or sig.vararg or sig.kwarg
                    or len(positional) != len(sig.args) or not names or not set(names) <= positional):
                raise AssertionError("unsupported case signature")
            lines.append(f"@pytest.mark.parametrize({args!r}, {rows!r}, ids={ids!r})")
        lines.append(f"def {fn.name}({','.join(names)}): pass")
    return "\n".join(lines) + "\n"


def _check_database_ids(root: Path, database: dict[str, list[str]], read: Callable[[str], bytes]) -> None:
    import subprocess
    import sys

    root.mkdir(exist_ok=True)
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    expected = []
    for path, cases in database.items():
        if not re.fullmatch(r"tests/(?:accounting/)?test_\w+\.py", path):
            raise AssertionError("unregistered suite path")
        module = root / path
        module.parent.mkdir(exist_ok=True, parents=True)
        module.write_text(_inert_database_suite(read(path), cases), encoding="utf-8")
        expected.extend(f"{path}::{case}" for case in cases)
    result = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", "--collect-only", "--noconftest",
         "-p", "no:cacheprovider", "-c", "pytest.ini", "tests"],
        cwd=root, env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, "inert collection failed"
    collected = [line for line in result.stdout.splitlines() if "::" in line]
    assert sorted(collected) == sorted(expected), "database case IDs differ"


def test_gap07_database_parameter_identities(tmp_path: Path) -> None:
    cases = _registered_cases(PLAN_PATH.read_text(encoding="utf-8"))
    database = {p: ids for p, ids in cases.items()
                if p.startswith("tests/accounting/") or p == "tests/test_reconciliation_identity_repair_pg.py"}
    assert len(database) == 16
    assert sum(map(len, database.values())) == 223
    assert sum("[" in case for ids in database.values() for case in ids) == 48
    _check_database_ids(tmp_path, database, lambda p: (REPO_ROOT / p).read_bytes())


def test_gap07_database_identity_uses_real_pytest_ids(tmp_path: Path) -> None:
    path = "tests/test_inert.py"
    source = (
        b"raise RuntimeError()\n"
        b"@pytest.mark.parametrize('mode', ('UTC', 'Asia/Dubai'))\n"
        b"def test_zone(mode, database): raise RuntimeError()\n"
    )
    ids = ["test_zone[Asia/Dubai]", "test_zone[UTC]"]
    _check_database_ids(tmp_path / "valid", {path: ids}, lambda _: source)
    with pytest.raises(AssertionError, match="database case IDs"):
        _check_database_ids(tmp_path / "drift", {path: ids}, lambda _: source.replace(b"UTC", b"GMT"))


def test_gap07_database_identity_rejects_executable_input() -> None:
    mark = b"@pytest.mark.parametrize('mode', ['x'])\n"
    for arguments in (b"mode=None", b"base, /, mode=None", b"mode, /", b"mode, mode"):
        with pytest.raises(AssertionError):
            _inert_database_suite(mark + b"def test_id(" + arguments + b"): pass\n", ["test_id[x]"])
    for decorator in (
        "other.mark.parametrize('mode', ['x'])",
        "pytest.mark.parametrize('mode', make_rows())",
        "pytest.mark.parametrize('mode', ['x'], ids=compute)",
        "pytest.mark.parametrize('mode', ['x'], indirect=True)",
        "pytest.mark.parametrize('missing', ['x'])",
        "pytest.mark.parametrize('mode', [Decimal(run())])",
    ):
        with pytest.raises(AssertionError):
            _inert_database_suite(b"@" + decorator.encode() + b"\ndef test_id(mode): pass\n", ["test_id[x]"])


def _read_skip_source(path: str) -> bytes:
    # Pinned skip paths are direct children of tests/. Check the opened file,
    # not a pathname that could be swapped between resolve() and read_bytes().
    assert re.fullmatch(r"tests/test_\w+\.py", path), path
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    root = os.open(REPO_ROOT, directory)
    try:
        tests = os.open("tests", directory, dir_fd=root)
        try:
            fd = os.open(Path(path).name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=tests)
            with os.fdopen(fd, "rb") as source:
                assert stat.S_ISREG(os.fstat(fd).st_mode), path
                return source.read()
        finally:
            os.close(tests)
    finally:
        os.close(root)


def _binding_counts(tree: ast.Module | ast.ClassDef) -> Counter:
    # Conservative syntax check, not runtime name resolution. Count all store
    # targets (including chained and unpacked assignments), not just targets[0].
    bindings = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bindings.append(node.id)
        elif isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            bindings.append(node.name)
        elif isinstance(node, ast.MatchMapping):
            bindings.append(node.rest)
        elif isinstance(node, ast.alias):
            bindings.append(node.asname or node.name.partition(".")[0])
    return Counter(bindings)


def _skip_parameters(tree: ast.Module, test: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[int, list[str]]:
    marks = [
        d for d in test.decorator_list
        if isinstance(d, ast.Call) and ast.unparse(d.func) == "pytest.mark.parametrize"
    ]
    if not marks:
        return 1, []
    assert len(marks) == 1
    mark = marks[0]
    values = mark.args[1]
    # 137 has inline rows. 126 and 159 refer to literal module constants.
    if isinstance(values, ast.List):
        return len(values.elts), [ast.unparse(mark)]
    symbol = {"sorted(EXPECTED_INDEXES)": "EXPECTED_INDEXES", "LIVE_STRATEGY_IDS": "LIVE_STRATEGY_IDS"}
    key = ast.unparse(values)
    assert key in symbol
    assert _binding_counts(tree)[symbol[key]] == 1, symbol[key]
    literals = [
        node.value for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))
        if isinstance(node, ast.AnnAssign) or len(node.targets) == 1
        for target in ([node.target] if isinstance(node, ast.AnnAssign) else node.targets)
        if isinstance(target, ast.Name) and target.id == symbol[key]
    ]
    assert len(literals) == 1 and isinstance(literals[0], (ast.List, ast.Set))
    items = ast.literal_eval(literals[0])
    assert len(set(items)) == len(literals[0].elts)
    return len(items), [ast.unparse(mark), *(sorted(items) if key.startswith("sorted") else items)]


def _assert_local_skips(document: str, read_source: Callable[[str], bytes]) -> None:
    _assert_a1_registers(document)
    files = _section(document, "### GAP-01 file register", "### GAP-01 failure register")
    modules = {"082": 20, "151": 14}
    counts = Counter()
    identities = []
    rows = _table_rows(files, "ID")
    # Only numbered rows are covered by the historical file-register digest.
    assert [row[0] for row in rows] == [f"{i:03}" for i in range(1, 169)]
    for file_id, file, _, results, anchors, _, _ in rows:
        passed, failed, skipped = map(int, results.split("/"))
        if not skipped:
            continue
        assert not failed
        counts["partial" if passed else "skip-only"] += 1
        counts["skips"] += skipped
        path = file.strip("`")
        lines = list(map(int, anchors.split(", ")))
        tree = ast.parse(read_source(path), filename=path)
        tests = {
            node.lineno: (prefix + node.name, node)
            for scope, prefix in [(tree, "")] + [
                (cls, cls.name + "::") for cls in tree.body if isinstance(cls, ast.ClassDef)
            ]
            for node in scope.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
        }
        names = [name for name, _ in tests.values()]
        assert len(names) == len(set(names)), path
        counts_by_owner = {"": _binding_counts(tree)}
        for cls in tree.body:
            if isinstance(cls, ast.ClassDef):
                counts_by_owner[cls.name] = _binding_counts(cls)
        for name in names:
            owner, _, method = name.rpartition("::")
            if owner:
                assert counts_by_owner[""][owner] == 1, owner
            assert counts_by_owner[owner][method] == 1, name
        if file_id in modules:
            # Each collection skip is ONE historical record, not a result per method.
            calls = [
                stmt.value for top in tree.body
                for stmt in (top.body if isinstance(top, ast.If) else [top])
                if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)
                and ast.unparse(stmt.value.func) == "pytest.skip"
                and any(kw.arg == "allow_module_level" and ast.unparse(kw.value) == "True"
                        for kw in stmt.value.keywords)
            ]
            assert skipped == len(lines) == 1 and [call.lineno for call in calls] == lines, path
            assert len(names) == modules[file_id], path
            identities.extend((file_id, lines[0], name, []) for name in names)
            continue

        occurrences = 0
        for line in lines:
            assert line in tests, (path, line)
            name, test = tests[line]
            size, parameters = _skip_parameters(tree, test)
            occurrences += size
            identities.append((file_id, line, name, parameters))
        assert occurrences == skipped, path

    assert counts == {"partial": 13, "skip-only": 9, "skips": 119}
    # Pin qualified names and static parameter inputs, not collected node IDs or pass receipts.
    assert len(identities) == 81 + 20 + 14
    assert hashlib.sha256(repr(sorted(identities)).encode()).hexdigest() == (
        "f23d07cf5d994d7f4ba150e514c02cca92e209c2ed5972d2cf9266bd1314949b"
    )


def test_gap01_rejects_unpinned_rows_before_reading_sources() -> None:
    document = PLAN_PATH.read_text(encoding="utf-8")
    row = next(line for line in document.splitlines() if line.startswith("| 015 |"))
    shadow = row.replace("| 015 |", "| alias |")
    with pytest.raises(AssertionError):
        _assert_local_skips(document.replace(row, shadow + "\n" + row), pytest.fail)


def test_gap01_local_skips_bind_current_source_without_import() -> None:
    _assert_local_skips(PLAN_PATH.read_text(encoding="utf-8"), _read_skip_source)


def test_gap01_rejects_non_regular_open_source(monkeypatch: pytest.MonkeyPatch) -> None:
    fifo = os.stat_result((stat.S_IFIFO,) + (0,) * 9)
    monkeypatch.setattr(os, "fstat", lambda fd: fifo)
    with pytest.raises(AssertionError, match="test_pg_indexes_present"):
        _read_skip_source("tests/test_pg_indexes_present.py")


@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
@pytest.mark.parametrize(("file", "name", "replacement"), [
    ("test_pg_indexes_present.py", "EXPECTED_INDEXES", "other = EXPECTED_INDEXES = {'other'}"),
    ("test_telegram_strategy_config_nonsparse.py", "LIVE_STRATEGY_IDS", "other = LIVE_STRATEGY_IDS = []"),
    ("test_frontend_build.py", "class TestSourceFiles", "class TestSourceFiles: pass"),
    ("test_manager_boot.py", "class TestPublicEndpoints", "class TestPublicEndpoints: pass"),
    ("test_sdk_smoke.py", "class TestSDKBasic", "class TestSDKBasic: pass"),
])
def test_gap01_rejects_shadowed_skip_owners(
    file: str, name: str, replacement: str, before: bool,
) -> None:
    path = "tests/" + file
    source = _read_skip_source(path)
    lines = source.splitlines()
    declaration = next(n for n in ast.parse(source).body if lines[n.lineno - 1].startswith(name.encode()))
    if before and not isinstance(declaration, ast.ClassDef):
        lines[declaration.lineno - 1] = replacement.encode() + b"; " + lines[declaration.lineno - 1]
    else:
        index = declaration.lineno - 2 if before else declaration.end_lineno
        assert lines[index] == b""  # Keep the registered anchors unchanged.
        lines[index] = replacement.encode()
    changed = b"\n".join(lines)
    ast.parse(changed)
    document = PLAN_PATH.read_text(encoding="utf-8")
    with pytest.raises(AssertionError):
        _assert_local_skips(document, lambda p: changed if p == path else _read_skip_source(p))


@pytest.mark.parametrize(("file", "old", "new"), [
    ("test_a6_sidecar_mtls.py", b"def test_cert_chain_files_exist", b"def helper"),
    ("test_frontend_build.py", b"class TestSourceFiles:", b"class TestOther:"),
    ("test_pg_indexes_present.py", b"def test_expected_index_exists", b"def test_other"),
    ("test_restart_drawdown_baseline_integration.py", b'"FAILED", 50', b'"OTHER", 50'),
    ("test_telegram_strategy_config_nonsparse.py", b"ids=LIVE_STRATEGY_IDS", b"ids=None"),
    ("test_manager_boot.py", b"allow_module_level=True", b"allow_module_level=False"),
    ("test_manager_boot.py", b"def test_ping(", b"def test_other("),
    ("test_manager_boot.py", b"class TestAuthenticatedEndpoints:",
     b"    test_ping = None\nclass TestAuthenticatedEndpoints:"),
    ("test_sdk_smoke.py", b"class TestSDKStrategyOps:",
     b"    del test_ping\nclass TestSDKStrategyOps:"),
    ("test_sdk_smoke.py", b"def test_ping(", b"def helper("),
    ("test_sdk_smoke.py", b"def test_ping(", b"def test_other("),
])
def test_gap01_rejects_missing_or_replaced_skip_identities(file: str, old: bytes, new: bytes) -> None:
    path = "tests/" + file
    source = _read_skip_source(path)
    assert source.count(old) == 1
    changed = source.replace(old, new)
    ast.parse(changed)
    document = PLAN_PATH.read_text(encoding="utf-8")
    with pytest.raises(AssertionError):
        _assert_local_skips(document, lambda p: changed if p == path else _read_skip_source(p))


def _assert_audit_assignments(document: str) -> None:
    # Independent historical A0–A6 assignments, ca4e853. Keep secondary
    # placements as well as unique control IDs; status is a separate gate.
    expected = {
        "A0": "R10 R7 OPS-01",
        "A1": "GAP-07 GAP-01 R13 R12 R11 GOV-01 DEL-02",
        "A2": "R2 R3 R10 DB-01 DB-02 DEL-04 TR-02 DEL-03",
        "A3": "R9 R4 R5 DATA-01 ENV-01 NAT-03 NAT-01 NAT-02 TR-01 TR-03 TR-04",
        "A4": "GAP-02 GAP-03 GAP-04 R6 R7 R14 AC-01 AC-02 AC-03 AC-04 AC-05",
        "A5": "GAP-01 GAP-05 R8 R10 R11 DEP-01 DEL-01 POL-01 DEL-05",
        "A6": "GAP-06 R1 R12 TR-05",
    }
    sections = re.split(r"^##### (A\d+) — ", document.partition("\n#### PF10 — ")[0], flags=re.MULTILINE)
    assert sections[1::2] == list(expected)
    assigned = set()
    for phase, body in zip(sections[1::2], sections[2::2], strict=True):
        found = []
        for label in re.findall(r"^- \[[ x]\] \*\*(.+?)\*\*", body, re.MULTILINE):
            # Do not mistake GAP-01.1 through .12 for extra GAP-01 placements.
            if not re.match(r"GAP-01\.\d+", label):
                found.extend(re.findall(r"\b(?:R\d+|[A-Z]+-\d{2})\b", label.split(" ·")[0]))
        if phase == "A6":
            assert "Independent cutover lead and risk owner · TR-05 · G-CUTOVER" in body
            found.append("TR-05")
        assert Counter(found) == Counter(expected[phase].split()), phase
        assigned.update(found)
    links = {
        control
        for row in re.findall(r"^\| F\d{2} \|.*$", sections[0], re.MULTILINE)
        for control in row.split("|")[3].strip().split(", ")
    }
    assert len(links) == 26 + 14 + 7 and links == assigned


def test_gap07_original_links_have_assigned_phase_controls() -> None:
    _assert_audit_assignments(PLAN_PATH.read_text(encoding="utf-8"))


def test_gap07_rejects_reassigned_or_missing_controls() -> None:
    document = PLAN_PATH.read_text(encoding="utf-8")
    for old, new in (
        ("##### A2 —", "##### A1 —"),
        ("**OPS-01.**", "**OPS-02.**"),
        ("**R12 / R11 ·", "**R12 ·"),
        ("**GAP-01 scan evidence ·", "**Scan evidence ·"),
        ("**GAP-06 ·", "**GAP-05 ·"),
        ("TR-05 · G-CUTOVER", "TR-04 · G-CUTOVER"),
        ("**GOV-01.**", "**GOV-01.**\n- [ ] **GOV-01.**"),
        ("**R1 / R12 ·", "**R1 ·"),
        ("TR-05, R1, GAP-06 |", "TR-05, R1, GAP-99 |"),
    ):
        assert document.count(old) == 1, old
        with pytest.raises(AssertionError):
            _assert_audit_assignments(document.replace(old, new))
    moved = document.replace("**DB-01.**", "**OTHER.**")
    moved = moved.replace("**TR-03.**", "**TR-03 / DB-01.**")
    with pytest.raises(AssertionError):
        _assert_audit_assignments(moved)


# R12/R11: rehearse the reviewed gate handoffs, not an installer or authorizer.
# Keep this projection bound to the canonical execution table. On any change,
# review the corresponding edges before updating the digest.
def _reviewed_handoffs(document: str) -> dict[str, tuple[str, ...]]:
    table = _section(document, "| Step and owner |", "### Historical evidence and navigation")
    assert document.count("| Step and owner |") == 1
    assert hashlib.sha256((table.rstrip() + "\n").encode()).hexdigest() == (
        "880532b23d6e00131e10abac829675ffe874594868dad84d48692dd86d945adc"
    )
    assert document.count("`NT-V4-<version>.tar.gz`") == 2
    assert "Only A6 issues transfer receipts." in document
    assert "against an independently provisioned trust root before running its code." in document
    return {
        "G-SOURCE": (),
        "G-CONTRACT": ("G-SOURCE",),
        "PF9.1": ("G-CONTRACT",),
        "PF10.1": ("PF9.1",),
        "PF9.2": ("PF10.1",),
        "G-CORE": ("PF9.2", "PF11"),
        "PF11": ("PF9.2", "PF10.3"),
        "PF10.3": ("PF10.2",),
        "PF10.2": ("PF10.1",),
        "G-EXTERNAL": ("G-CORE", "acquisition-approval"),
        "acquisition-approval": (),
        "fleet": ("G-EXTERNAL", "G-CORE"),
        "A": ("G-SOURCE",),
        "B": ("A", "fleet"),
        "G-STRATEGY": ("fleet", "B"),
        "RC": ("G-STRATEGY",),
        "demo-approval": ("RC",),
        "SC1.5": ("RC", "demo-approval"),
        "CO1.1": ("SC1.5",),
        "bootstrap": (),
        "C-candidate": ("bootstrap", "CO1.1"),
        "A5": ("CO1.1", "C-candidate"),
        "G-RELEASE": ("A5", "C-candidate"),
        "promotion-approval": ("G-RELEASE",),
        "C-stable": ("promotion-approval", "bootstrap"),
        "attestation": (),
        "CO1.2": ("C-stable", "attestation"),
        "rehearsal-approval": ("CO1.2",),
        "CO1.3-forward": ("rehearsal-approval",),
        "CO1.3-fallback": ("rehearsal-approval",),
        "A6-index": ("C-stable", "CO1.3-forward", "CO1.3-fallback"),
        "G-CUTOVER": ("A6-index",),
        "live-approval": ("G-CUTOVER",),
        "CO1.4": ("G-CUTOVER", "live-approval"),
    }

# Ordered, synthetic inputs only. No key material, signatures or actual approvals.
def _synthetic_handoffs() -> dict[str, dict[str, str]]:
    before = """G-SOURCE G-CONTRACT PF9.1 PF10.1 PF9.2 PF10.2 PF10.3 PF11
                G-CORE acquisition-approval G-EXTERNAL fleet A B bootstrap"""
    after = """G-STRATEGY RC demo-approval SC1.5 CO1.1 C-candidate A5 G-RELEASE
               promotion-approval C-stable attestation CO1.2 rehearsal-approval
               CO1.3-forward CO1.3-fallback A6-index G-CUTOVER live-approval CO1.4"""
    records: dict[str, dict[str, str]] = {name: {} for name in before.split()}
    records["bootstrap"]["trust"] = "independent"
    for name in after.split():
        records[name] = {"digest": "a" * 64}
    for name, role in (("RC", "candidate"), ("C-stable", "stable"), ("A6-index", "transfer")):
        records[name]["signer"] = f"synthetic-{role}"
    return records


def _rehearse(edges: dict[str, tuple[str, ...]], records: dict[str, dict[str, str]]) -> None:
    # Reject cycles and dangling endpoints independently of the supplied chronology.
    assert set(TopologicalSorter(edges).static_order()) == set(edges) == set(records)
    frozen = records["G-STRATEGY"].get("digest", "")
    assert re.fullmatch("[a-f0-9]{64}", frozen) and frozen != "0" * 64
    seen: set[str] = set()
    for stage, record in records.items():
        assert seen.issuperset(edges[stage]), stage
        if stage == "G-STRATEGY" or "G-STRATEGY" in seen:
            assert record.get("digest") == frozen, stage
        seen.add(stage)
    assert records["bootstrap"]["trust"] == "independent"
    signers = {records[name]["signer"].strip() for name in ("RC", "C-stable", "A6-index")}
    assert len(signers) == 3 and all(signers)


def test_a1_order_rehearsal_binds_canonical_gate_edges() -> None:
    document = PLAN_PATH.read_text(encoding="utf-8")
    edges = _reviewed_handoffs(document)
    _rehearse(edges, _synthetic_handoffs())
    for old, new in (
        ("PF9.2 cannot block graph creation", "PF9.2 must precede graph creation"),
        ("G-RELEASE requires all candidate evidence", "G-RELEASE requires C stable"),
        ("Only A6 issues transfer receipts", "C issues transfer receipts"),
        ("NT-V4-<version>.tar.gz", "nt-v4-<version>.tar.gz"),
    ):
        assert old in document
        with pytest.raises(AssertionError):
            _reviewed_handoffs(document.replace(old, new))


def test_a1_order_rehearsal_rejects_circular_or_unsafe_proof() -> None:
    edges = _reviewed_handoffs(PLAN_PATH.read_text(encoding="utf-8"))
    good = _synthetic_handoffs()
    for step, back_edge in (
        ("PF10.1", "PF9.2"),
        ("G-RELEASE", "C-stable"),
        ("C-stable", "A6-index"),
    ):
        with pytest.raises(CycleError):
            _rehearse({**edges, step: (*edges[step], back_edge)}, good)
    # A consistent replacement from RC onward still violates the strategy freeze.
    stages = list(good)
    replaced = {
        name: {**good[name], "digest": "b" * 64}
        for name in stages[stages.index("RC"):]
    }
    with pytest.raises(AssertionError):
        _rehearse(edges, {**good, **replaced})
    for digest in ("", "0" * 64, "f" * 63):
        with pytest.raises(AssertionError):
            _rehearse(edges, {
                name: {**record, "digest": digest} if "digest" in record else record
                for name, record in good.items()
            })
    for stage in ("G-STRATEGY", "RC", "SC1.5", "C-candidate", "C-stable", "CO1.2", "A6-index"):
        with pytest.raises(AssertionError):
            _rehearse(edges, {**good, stage: {**good[stage], "digest": "b" * 64}})
    with pytest.raises(AssertionError):
        _rehearse(edges, {**good, "bootstrap": {"trust": "bundle-only"}})
    for missing in edges:
        with pytest.raises(AssertionError):
            _rehearse(edges, {k: v for k, v in good.items() if k != missing})
    for stage, other in (("RC", "C-stable"), ("C-stable", "A6-index"), ("A6-index", "RC")):
        with pytest.raises(AssertionError):
            _rehearse(edges, {**good, stage: good[other]})
    # Retain every other prerequisite; withhold just the one named receipt
    # until immediately after its consumer (including each direction at A6).
    for stage, late in (
        ("PF9.2", "PF10.1"),
        ("SC1.5", "demo-approval"),
        ("G-RELEASE", "A5"),
        ("C-stable", "promotion-approval"),
        ("CO1.2", "C-stable"),
        ("CO1.2", "attestation"),
        ("A6-index", "CO1.3-forward"),
        ("A6-index", "CO1.3-fallback"),
        ("G-CUTOVER", "A6-index"),
        ("CO1.4", "live-approval"),
    ):
        order = list(good)
        order.remove(late)
        order.insert(order.index(stage) + 1, late)
        with pytest.raises(AssertionError):
            _rehearse(edges, {name: good[name] for name in order})

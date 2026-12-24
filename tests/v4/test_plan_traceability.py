from __future__ import annotations

import re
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

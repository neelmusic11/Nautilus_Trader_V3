"""A4.T7 OPS_RUNBOOK_v2.md acceptance gates per canonical §4.5.7 / §9.6.4.

Gates:

1. File exists at canonical path `docs/OPS_RUNBOOK_v2.md`.
2. 5 minimum sections present (CLI auth lockout, sidecar SPOF, CI gate
   flake, KPI alert routing, supervisor-counter alerts).
3. Every alert in canonical §9.6.3 has a matching `## ALERT:` anchor.
4. Grep-discoverability: operator can find each alert in <30s via the
   `## ALERT:` prefix.
5. Cross-references to source-of-truth docs are present.

Negative-path verifiable by removing any required section heading or
alert anchor.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
RUNBOOK = REPO / "docs" / "OPS_RUNBOOK_v2.md"


@pytest.fixture(scope="module")
def runbook_src() -> str:
    assert RUNBOOK.is_file(), f"OPS_RUNBOOK_v2.md missing at {RUNBOOK}"
    return RUNBOOK.read_text(encoding="utf-8")


# -- Gate 1: file exists ----------------------------------------------------

def test_runbook_file_exists() -> None:
    assert RUNBOOK.is_file(), (
        f"A4.T7 requires {RUNBOOK} to exist (canonical §4.5.7 acceptance)"
    )


# -- Gate 2: 5 minimum sections per canonical §9.6.4 ------------------------

_REQUIRED_SECTIONS = [
    "CLI auth lockout recovery",
    "Sidecar SPOF fallback",
    "CI gate flake triage",
    "KPI alert routing",
    "Supervisor-counter alerts",
]


def test_five_minimum_sections_present(runbook_src: str) -> None:
    src_lower = runbook_src.lower()
    missing = []
    for section in _REQUIRED_SECTIONS:
        if section.lower() not in src_lower:
            missing.append(section)
    assert not missing, (
        f"Missing required §9.6.4 sections: {missing}. "
        f"Per canonical, the 5 minimum sections are: {_REQUIRED_SECTIONS}"
    )


# -- Gate 3: alert anchors for each §9.6.3 alert ----------------------------

_REQUIRED_ALERT_ANCHORS = [
    "KPI-A",
    "KPI-B",
    "KPI-C",
    "KPI-D",
    "RX-6",                # supervisor counter
    "sidecar SPOF",        # sidecar_active_clients == 0
    "ntv3 CLI auth",       # forward-looking CLI lockout
    "CI gate flake",       # CI gate alerts
]


def test_alert_anchors_present(runbook_src: str) -> None:
    """Every §9.6.3 alert must have a `## ALERT: <name>` anchor for
    grep-discoverability (acceptance: <30s grep)."""
    missing = []
    for alert in _REQUIRED_ALERT_ANCHORS:
        # Match any line that starts with `## ALERT:` and contains the alert key
        pattern = re.compile(
            rf"^###\s+ALERT:.*{re.escape(alert)}",
            re.MULTILINE | re.IGNORECASE,
        )
        if not pattern.search(runbook_src):
            missing.append(alert)
    assert not missing, (
        f"Missing `## ALERT:` anchors for: {missing}. "
        f"All §9.6.3 alerts must be grep-discoverable via `## ALERT:` prefix."
    )


# -- Gate 4: grep-discoverability for the canonical acceptance scenario -----

def test_kpi_a_grep_scenario(runbook_src: str) -> None:
    """Canonical §4.5.7 acceptance: operator can answer 'what do I do when
    KPI-A > 5 pages me at 3am?' in ≤30 seconds via grep.

    This test simulates the grep: `grep -A 20 "^## ALERT: KPI-A"`. The
    result must include actionable first-triage content."""
    pattern = re.compile(
        r"^###\s+ALERT:.*KPI-A.*$",
        re.MULTILINE | re.IGNORECASE,
    )
    match = pattern.search(runbook_src)
    assert match, "no `## ALERT: KPI-A` anchor found"
    # Take 30 lines after the match and verify it has actionable content
    start = match.start()
    next_30_lines = runbook_src[start:start + 3000]  # ~30 lines
    assert "First triage actions" in next_30_lines, (
        "KPI-A section must contain 'First triage actions' so the operator "
        "can find the response steps quickly"
    )
    assert "kpi_a_followup_commits" in next_30_lines, (
        "KPI-A section must reference the kpi_a_followup_commits.sh script"
    )


# -- Gate 5: cross-references to canonical sources --------------------------

def test_cross_references_present(runbook_src: str) -> None:
    """Runbook must reference its canonical sources so future readers can
    trace why each alert exists."""
    required_refs = [
        "9.6.3",   # alert thresholds
        "9.6.4",   # runbook spec
        "COMPLEXITY_REDESIGN_PLAN",  # the source plan
    ]
    missing = [r for r in required_refs if r not in runbook_src]
    assert not missing, (
        f"Missing canonical references: {missing}"
    )


# -- Gate 6: each alert has a "first triage actions" structure -------------

def test_every_alert_has_first_triage_actions(runbook_src: str) -> None:
    """Each `## ALERT:` section should contain a numbered 'first triage
    actions' list so the operator response is structured, not free-form."""
    # Split by `## ALERT:` anchors
    sections = re.split(r"^###\s+ALERT:", runbook_src, flags=re.MULTILINE)
    # Skip the preamble (before the first ALERT)
    alert_sections = sections[1:]
    # Allow forward-looking entries (TBD sections may legitimately omit
    # the structured response if explicitly marked TBD).
    missing = []
    for i, section in enumerate(alert_sections):
        # Take just the section body (until next `## ` or `---`)
        body = re.split(r"^---", section, maxsplit=1, flags=re.MULTILINE)[0]
        if "first triage" not in body.lower() and "tbd" not in body.lower():
            # Extract the alert name from first line
            first_line = section.splitlines()[0] if section else f"alert #{i}"
            missing.append(first_line.strip())
    assert not missing, (
        f"Alert sections missing 'First triage actions' structure: {missing}"
    )

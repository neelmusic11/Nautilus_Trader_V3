"""
K — Cutover gate + V2 decommission scripts + playbook.

The 72-hour soak itself is operator calendar time (out-of-band); we test
the tooling that gates and executes the cutover.
"""
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
DOCS = REPO_ROOT / "docs"


# ─────────── cutover-from-v2.sh ───────────

def test_cutover_script_exists_and_executable():
    s = SCRIPTS / "cutover-from-v2.sh"
    assert s.exists()
    assert s.stat().st_mode & 0o111


def test_cutover_script_passes_syntax():
    result = subprocess.run(
        ["bash", "-n", str(SCRIPTS / "cutover-from-v2.sh")],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_cutover_checks_all_5_gates():
    """Every required pre-cutover check must be present."""
    s = (SCRIPTS / "cutover-from-v2.sh").read_text()
    for gate in (
        "V3 platform health",
        "V3 strategies",
        "candle freshness",
        "V2 ↔ V3 data parity",
        "V3 platform soak",
    ):
        assert gate in s, f"cutover-from-v2.sh missing '{gate}' gate"


def test_cutover_uses_configurable_soak_hours():
    s = (SCRIPTS / "cutover-from-v2.sh").read_text()
    assert "SOAK_HOURS" in s
    assert ":-72}" in s, "default soak should be 72 hours"


def test_cutover_exits_nonzero_on_any_failure():
    s = (SCRIPTS / "cutover-from-v2.sh").read_text()
    # Last conditional must propagate FAIL count to exit code
    assert "exit 1" in s
    assert 'FAIL -eq 0' in s or "FAIL=0" in s


# ─────────── decommission-v2.sh ───────────

def test_decommission_script_exists_and_executable():
    s = SCRIPTS / "decommission-v2.sh"
    assert s.exists()
    assert s.stat().st_mode & 0o111


def test_decommission_script_passes_syntax():
    result = subprocess.run(
        ["bash", "-n", str(SCRIPTS / "decommission-v2.sh")],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_decommission_requires_explicit_confirm():
    """Type 'decommission' to proceed."""
    s = (SCRIPTS / "decommission-v2.sh").read_text()
    assert "Type 'decommission' to proceed" in s or 'Type "decommission"' in s


def test_decommission_takes_final_v2_dump_first():
    """Before any container is stopped, a final pg_dump must run."""
    s = (SCRIPTS / "decommission-v2.sh").read_text()
    # Final dump appears before docker stop calls
    dump_idx = s.find("pg_dump -U")
    stop_idx = s.find("docker stop -t 30")
    assert dump_idx > 0
    assert stop_idx > 0
    assert dump_idx < stop_idx, "final V2 dump must happen before container stop"


def test_decommission_never_touches_v3_containers():
    """Hard guardrail: nt-v3-* names are explicitly skipped."""
    s = (SCRIPTS / "decommission-v2.sh").read_text()
    assert '"$c" == nt-v3-*' in s or "nt-v3-" in s.split("V2_CONTAINERS=()", 1)[1]
    # The skip must be in the loop that builds V2_CONTAINERS
    loop_block = s.split("V2_CONTAINERS=()", 1)[1].split("if [[ ${#V2_CONTAINERS", 1)[0]
    assert "nt-v3-" in loop_block and "continue" in loop_block


def test_decommission_supports_remove_flags():
    s = (SCRIPTS / "decommission-v2.sh").read_text()
    assert "--remove" in s
    assert "--remove-images" in s


def test_decommission_records_audit_log():
    """The cutover event must land in V3's audit_log for forensics."""
    s = (SCRIPTS / "decommission-v2.sh").read_text()
    assert "INSERT INTO audit_log" in s
    assert "v2_decommissioned" in s


# ─────────── CUTOVER_PLAYBOOK.md ───────────

def test_playbook_exists():
    assert (DOCS / "_archive" / "CUTOVER_PLAYBOOK.md").exists()


def test_playbook_covers_all_required_steps():
    text = (DOCS / "_archive" / "CUTOVER_PLAYBOOK.md").read_text().lower()
    for topic in (
        "stand up v3",
        "migrate-v2-data",
        "soak",
        "cutover-from-v2",
        "decommission-v2",
        "rollback",
        "post-cutover",
    ):
        assert topic in text, f"playbook missing '{topic}' section"


def test_playbook_documents_volume_safety():
    text = (DOCS / "_archive" / "CUTOVER_PLAYBOOK.md").read_text().lower()
    assert "volume" in text
    assert "untouched" in text or "intentionally" in text


def test_playbook_referenced_from_user_guide_or_readme():
    """Operators should be able to find this playbook from somewhere visible.
    User guide is the natural home; README is acceptable too. Post-3.1.17
    the V2 migration content moved into CHANGELOG Appendix A — the README
    link to it counts as discoverable."""
    user_guide = (DOCS / "USER_GUIDE.md").read_text() if (DOCS / "USER_GUIDE.md").exists() else ""
    readme = (REPO_ROOT / "README.md").read_text()
    haystack_upper = (user_guide + readme).upper()
    haystack = user_guide + readme
    assert (
        "CUTOVER" in haystack_upper
        or "MIGRATING_FROM_V2" in haystack
        or "CHANGELOG.md#appendix-a" in haystack
    ), "Cutover playbook should be reachable from USER_GUIDE.md or README.md"

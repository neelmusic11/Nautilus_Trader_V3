"""
I — Installer + documentation completeness for real-world operators.
"""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"


# ─────────── Installer scripts ───────────

def test_installer_dispatch_script_exists():
    assert (REPO_ROOT / "installer" / "install.sh").exists()


def test_per_os_installer_scripts_present():
    for f in ("linux-debian.sh", "linux-fedora.sh", "macos.sh"):
        assert (REPO_ROOT / "installer" / f).exists(), f"installer/{f} missing"


def test_windows_release_wheel_helper_exists_and_verifies_checksums():
    helper = REPO_ROOT / "scripts" / "install-wheel-from-release.ps1"
    assert helper.exists(), "Windows no-compile wheel helper missing"
    text = helper.read_text()
    assert "win_amd64.whl" in text
    assert "SHA256SUMS.txt" in text
    assert "Get-FileHash" in text
    assert "pip install" in text


# ─────────── README ───────────

def test_readme_describes_strategy_plugin_pattern():
    text = (REPO_ROOT / "README.md").read_text()
    assert "strategies.d" in text or "strategy plugin" in text.lower()
    assert "BYOS" in text or "bring your own" in text.lower() or "plug-in" in text.lower()


def test_readme_lists_all_5_platform_services():
    text = (REPO_ROOT / "README.md").read_text()
    for svc in ("nt-v3-postgres", "nt-v3-manager", "nt-v3-binance-data-updater",
                "nt-v3-health-monitor", "nt-v3-docker-socket-proxy"):
        assert svc in text, f"README.md should mention {svc}"


def test_readme_links_all_critical_docs():
    text = (REPO_ROOT / "README.md").read_text()
    for doc in (
        "QUICKSTART.md", "ARCHITECTURE.md", "DEPLOYMENT.md",
        "USER_GUIDE.md", "RELEASE_PROCESS.md",
        "TROUBLESHOOTING.md",
    ):
        assert doc in text, f"README.md should link to {doc}"
    # MIGRATING_FROM_V2.md was consolidated into CHANGELOG Appendix A
    # (post-3.1.17 cleanup of redundant docs); README links the appendix
    # rather than the standalone doc.
    assert "CHANGELOG.md#appendix-a" in text, (
        "README.md should link to CHANGELOG Appendix A (V2 migration)"
    )


def test_readme_documents_two_install_paths():
    """Source-build + GHCR-pull are both first-class."""
    text = (REPO_ROOT / "README.md").read_text().lower()
    assert "build from source" in text or "build locally" in text or "local build" in text
    assert "ghcr" in text
    assert "vendor" in text
    assert "reduce" in text
    assert "reconciliation" in text


# ─────────── USER_GUIDE.md ───────────

def test_user_guide_exists():
    assert (DOCS_DIR / "USER_GUIDE.md").exists()


def test_user_guide_covers_lifecycle_workflows():
    text = (DOCS_DIR / "USER_GUIDE.md").read_text().lower()
    for topic in (
        "start", "stop", "backup", "restore", "upgrade", "rollback",
        "watchdog", "security",
    ):
        assert topic in text, f"USER_GUIDE.md missing '{topic}' coverage"


def test_user_guide_documents_byos_workflow():
    text = (DOCS_DIR / "USER_GUIDE.md").read_text()
    assert "strategies.d" in text
    assert "STRATEGIES_DIR" in text
    assert "BINANCE_MODE" in text


def test_user_guide_has_env_reference_table():
    """Operators need a one-stop reference for every .env variable."""
    text = (DOCS_DIR / "USER_GUIDE.md").read_text()
    assert "NT_V3_MANAGER_PORT" in text
    assert "NT_V3_POSTGRES_PORT" in text
    assert "BINANCE_MODE" in text
    assert "STRATEGIES_DIR" in text
    assert "GHCR_OWNER" in text
    assert "NT_V3_RUNNER_IMAGE" in text


def test_user_guide_has_troubleshooting_quick_table():
    text = (DOCS_DIR / "USER_GUIDE.md").read_text().lower()
    assert "troubleshooting" in text
    assert "symptom" in text


# ─────────── Cross-references ───────────

def test_every_committed_doc_referenced_in_readme():
    """Soft regression: if you commit a top-level doc, link it from README.
    Only inspects git-tracked files — local scratch/.gitignored docs don't trip
    this. Run from repo root with git available; otherwise the test skips."""
    import subprocess
    try:
        out = subprocess.run(
            ["git", "ls-files", "docs/"],
            cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=15, check=True,
        )
    except Exception:
        import pytest
        pytest.skip("git not available — cannot enumerate tracked docs")

    EXEMPT = {"OPERATIONS.md"}  # legacy doc, deferred merge into USER_GUIDE
    # Skip vendored NT-core docs and frozen-record trees (docs/_archive/ and the
    # forensic-capture tree docs/sys_docs/_forensics/) — historical artifacts,
    # explicitly not part of the live README link table. The _forensics/ captures
    # (MANIFEST/REHEARSAL_FINDING/SAMPLE/FINDING_*) are M0 evidence artifacts, the
    # same category as _archive/, not user-facing docs.
    tracked_md = {
        Path(line).name for line in out.stdout.splitlines()
        if line.endswith(".md")
        and not line.startswith("docs/nautilus_core_docs/")
        and not line.startswith("docs/_archive/")
        and not line.startswith("docs/sys_docs/_forensics/")
    }
    readme = (REPO_ROOT / "README.md").read_text()
    unreferenced = [d for d in sorted(tracked_md) if d not in readme and d not in EXEMPT]
    assert not unreferenced, f"committed docs/ files not linked in README: {unreferenced}"


def test_quickstart_warns_vendor_build_disables_reduce_and_reconciliation():
    text = (DOCS_DIR / "QUICKSTART.md").read_text().lower()
    assert "vendor" in text
    assert "reduce" in text
    assert "reconciliation" in text
    assert "local nt core build" in text or "local build" in text


def test_quickstart_uses_real_repo_url_and_windows_wheel_helper():
    text = (DOCS_DIR / "QUICKSTART.md").read_text()
    assert "github.com/neelmusic11/Nautilus_Trader_V3.git" in text
    assert "github.com/neelmusic11/NT-V3.git" not in text
    assert "install-wheel-from-release.ps1" in text

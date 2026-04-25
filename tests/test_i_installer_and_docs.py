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
        "USER_GUIDE.md", "MIGRATING_FROM_V2.md", "RELEASING.md",
        "TROUBLESHOOTING.md",
    ):
        assert doc in text, f"README.md should link to {doc}"


def test_readme_documents_two_install_paths():
    """Source-build + GHCR-pull are both first-class."""
    text = (REPO_ROOT / "README.md").read_text().lower()
    assert "build from source" in text or "build locally" in text or "local build" in text
    assert "ghcr" in text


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


def test_user_guide_has_troubleshooting_quick_table():
    text = (DOCS_DIR / "USER_GUIDE.md").read_text().lower()
    assert "troubleshooting" in text
    assert "symptom" in text


# ─────────── Cross-references ───────────

def test_every_committed_doc_referenced_in_readme():
    """Soft regression: if you add a top-level doc, link it from README."""
    readme = (REPO_ROOT / "README.md").read_text()
    EXEMPT = {"OPERATIONS.md"}  # legacy doc, deferred merge into USER_GUIDE
    docs = {p.name for p in DOCS_DIR.glob("*.md")}
    unreferenced = [d for d in sorted(docs) if d not in readme and d not in EXEMPT]
    assert not unreferenced, f"docs/ files not referenced in README: {unreferenced}"

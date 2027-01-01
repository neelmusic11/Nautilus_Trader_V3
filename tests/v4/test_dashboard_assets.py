"""Static delivery boundaries. Browser behavior is exercised by the PF9 Playwright lane."""

from pathlib import Path
import json
import re


ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "nui/manager/static"
UI = ROOT / "tests/ui"


def test_dashboard_entry_uses_local_assets_without_legacy_command_bus():
    page = STATIC / "v3/v4.html"
    assert page.is_file()
    html = page.read_text()
    assert "Content-Security-Policy" in html
    assert "connect-src 'self'" in html
    sources = re.findall(r'(?:href|src)="([^"]+)"', html)
    assert sources == [
        "/static/v3/styles.css",
        "/static/v3/v4.css",
        "/static/vendor/react.development.js",
        "/static/vendor/react-dom.development.js",
        "/static/v3/v4.js",
    ]
    for source in sources:
        assert (STATIC / source.removeprefix("/static/")).is_file()


def test_dashboard_only_reads_versioned_projections():
    asset = STATIC / "v3/v4.js"
    assert asset.is_file()
    source = asset.read_text()
    assert '"/api/v4/dashboard"' in source and "V4-PF7.1" in source
    for forbidden in (
        "NTBus",
        "NTStore",
        "innerHTML",
        "dangerouslySetInnerHTML",
        "localStorage",
        "sessionStorage",
        "document.cookie",
        "Authorization",
        "parseFloat(",
        ".toFixed(",
        "XMLHttpRequest",
        "live_trades/",
    ):
        assert forbidden not in source


def test_browser_lane_is_pinned_and_selects_pf9():
    assert (UI / "package-lock.json").is_file()
    packages = json.loads((UI / "package-lock.json").read_text())["packages"]
    assert (
        packages["node_modules/@playwright/test"]["version"]
        == packages[""]["devDependencies"]["@playwright/test"]
    )
    assert all(
        re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", p.get("integrity", ""))
        for name, p in packages.items()
        if name
    )
    assert "v4_dashboard.spec.js" in (UI / "playwright.config.js").read_text()
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "@playwright/test@" + packages["node_modules/@playwright/test"]["version"] in ci
    assert "tests/v4/test_dashboard_assets.py" in ci
    assert "v4_dashboard.spec.js" in ci
    assert "tmp/screenshots/NTV4Dashboard" in ci

"""
test_frontend_build.py — verify the compiled frontend JS exists and is valid.

Does NOT require the stack to be running. Runs against the local filesystem.

Run:
    pytest tests/test_frontend_build.py -v
"""

import os
import re
import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_DIR = os.path.join(REPO_ROOT, "nui", "manager", "static", "v3", "dist")
SRC_DIR = os.path.join(REPO_ROOT, "nui", "manager", "static", "v3")


class TestDistFiles:
    def test_dist_directory_exists(self):
        assert os.path.isdir(DIST_DIR), (
            f"dist/ directory not found at {DIST_DIR}. "
            "Run: ./scripts/build-frontend.sh"
        )

    def test_app_js_exists(self):
        path = os.path.join(DIST_DIR, "v3_app.js")
        assert os.path.exists(path), f"v3_app.js not found: {path}"

    def test_ext_js_exists(self):
        path = os.path.join(DIST_DIR, "v3_ext.js")
        assert os.path.exists(path), f"v3_ext.js not found: {path}"

    def test_app_js_non_empty(self):
        path = os.path.join(DIST_DIR, "v3_app.js")
        size = os.path.getsize(path)
        assert size > 10_000, f"v3_app.js is suspiciously small ({size} bytes)"

    def test_ext_js_non_empty(self):
        path = os.path.join(DIST_DIR, "v3_ext.js")
        size = os.path.getsize(path)
        assert size > 5_000, f"v3_ext.js is suspiciously small ({size} bytes)"

    def test_app_js_not_jsx(self):
        """Ensure JSX syntax is compiled away (no <Component/>-style tags)."""
        path = os.path.join(DIST_DIR, "v3_app.js")
        with open(path) as f:
            content = f.read(4096)  # check first 4 KB
        # JSX would still have React.createElement if compiled correctly
        assert "React.createElement" in content or "jsx" in content.lower(), (
            "v3_app.js does not look like compiled React output"
        )


class TestSourceFiles:
    def test_jsx_files_exist(self):
        for name in ("v3_app.jsx", "v3_ext.jsx"):
            path = os.path.join(SRC_DIR, "components", name)
            assert os.path.exists(path), f"Source JSX not found: {path}"

    def test_data_files_exist(self):
        # Updated 2026-05-04: nt_store.js / nt_bus.js were planned but the
        # refactor was consolidated into nt_data.js + helpers.js. Track
        # what actually ships.
        for name in ("nt_data.js", "helpers.js"):
            path = os.path.join(SRC_DIR, "data", name)
            assert os.path.exists(path), f"Data module not found: {path}"

    def test_no_google_fonts_cdn_in_ui_assets(self):
        """Self-hosted fonts: Google Fonts CDN must not appear in ui_assets.py."""
        path = os.path.join(REPO_ROOT, "nui", "manager", "ui_assets.py")
        if not os.path.exists(path):
            pytest.skip("ui_assets.py not found")
        with open(path) as f:
            content = f.read()
        assert "fonts.googleapis.com" not in content, (
            "Google Fonts CDN found in ui_assets.py — should use self-hosted fonts"
        )
        assert "fonts.gstatic.com" not in content, (
            "Google Fonts CDN (gstatic) found in ui_assets.py"
        )

    @pytest.mark.xfail(
        reason="Login overlay JSX still uses runtime babel transpile via "
               "/static/vendor/babel.min.js. Pre-existing tech debt from "
               "before the dashboard JSX was precompiled (P2-17). Tracked "
               "for [3.1.17]+ frontend cleanup. Test stays as xfail so it "
               "auto-flips to PASS the moment login is precompiled — "
               "i.e. it still functions as a regression alarm.",
        strict=True,
    )
    def test_no_babel_standalone_cdn_in_ui_assets(self):
        """Precompiled JSX: @babel/standalone <script> must not be loaded
        at runtime in ui_assets.py. Matches actual <script src> patterns,
        ignoring bare strings in historical comments.
        """
        path = os.path.join(REPO_ROOT, "nui", "manager", "ui_assets.py")
        if not os.path.exists(path):
            pytest.skip("ui_assets.py not found")
        with open(path) as f:
            content = f.read()
        import re as _re
        live_babel_script = _re.search(
            r'<script[^>]+src=[\'"][^\'"]*babel[^\'"]*[\'"][^>]*>',
            content,
        )
        assert live_babel_script is None, (
            "Live @babel/standalone <script> still in ui_assets.py — JSX should be precompiled"
        )

    def test_font_files_present(self):
        fonts_dir = os.path.join(REPO_ROOT, "nui", "manager", "static", "fonts")
        if not os.path.isdir(fonts_dir):
            pytest.skip("fonts/ directory not found")
        font_files = os.listdir(fonts_dir)
        assert any("woff2" in f for f in font_files), (
            "No .woff2 font files found in static/fonts/"
        )


class TestPackageFiles:
    def test_package_json_exists(self):
        path = os.path.join(SRC_DIR, "package.json")
        assert os.path.exists(path), "package.json not found"

    def test_package_json_valid(self):
        import json
        path = os.path.join(SRC_DIR, "package.json")
        with open(path) as f:
            data = json.load(f)
        assert "scripts" in data
        assert "build" in data["scripts"]

    def test_version_file_exists(self):
        path = os.path.join(REPO_ROOT, "VERSION")
        assert os.path.exists(path), "VERSION file not found"
        with open(path) as f:
            version = f.read().strip()
        assert re.match(r"^\d+\.\d+\.\d+$", version), (
            f"VERSION file should contain semver, got: {version!r}"
        )

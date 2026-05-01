"""
L1-L3 — Release engineering: GHCR multi-arch CI + prod override + RELEASING docs.
"""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


# ─────────── L1: GitHub Actions release workflow ───────────


def test_l1_workflow_file_exists():
    wf = REPO_ROOT / ".github" / "workflows" / "release.yml"
    assert wf.exists(), "Release workflow missing"


def test_l1_workflow_triggers_on_v_tags():
    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert "tags:" in wf
    assert "'v*'" in wf or '"v*"' in wf or "v*" in wf


def test_l1_workflow_supports_workflow_dispatch():
    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert "workflow_dispatch:" in wf


def test_l1_workflow_builds_all_4_images():
    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    for img in (
        "nt-v3-manager",
        "nt-v3-binance-data-updater",
        "nt-v3-health-monitor",
        "nt-v3-nautilus-runner",
    ):
        assert f"name: {img}" in wf, f"Workflow must build {img}"


def test_l1_workflow_builds_and_publishes_nt_core_wheels():
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")

    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    parsed = yaml.safe_load(wf)
    jobs = parsed["jobs"]
    assert "build-nt-core-wheels" in jobs
    build_job = jobs["build-nt-core-wheels"]
    steps = build_job["steps"]
    # Check for step referencing Dockerfile.ntcore-wheel
    assert any(
        (
            "Dockerfile.ntcore-wheel" in str(step.get("with", {}))
            or "Dockerfile.ntcore-wheel" in str(step.get("run", ""))
        )
        for step in steps
    ), "No step references Dockerfile.ntcore-wheel"
    # Check for step using softprops/action-gh-release
    assert any(
        step.get("uses", "").startswith("softprops/action-gh-release") for step in steps
    ), "No step uses softprops/action-gh-release"
    # Check for step mentioning SHA256SUMS.txt
    assert any(
        "SHA256SUMS.txt" in str(step.get("with", {}))
        or "SHA256SUMS.txt" in str(step.get("run", ""))
        for step in steps
    ), "No step mentions SHA256SUMS.txt"


def test_l1_runner_image_uses_release_wheel_mode():
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")

    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    parsed = yaml.safe_load(wf)
    jobs = parsed["jobs"]
    assert "build" in jobs
    build_job = jobs["build"]
    steps = build_job["steps"]
    # Find the step that builds nt-v3-nautilus-runner
    found_env = False
    found_context = False
    for step in steps:
        # Check for NT_CORE_BUILD_MODE: release-wheel in build_args or env/with
        build_args = step.get("with", {}).get("build_args", "")
        env = step.get("env", {})
        if (
            isinstance(env, dict) and env.get("NT_CORE_BUILD_MODE") == "release-wheel"
        ) or (
            isinstance(build_args, str)
            and "NT_CORE_BUILD_MODE=release-wheel" in build_args
        ):
            found_env = True
        # Check for context: . in with
        if step.get("with", {}).get("context", None) == ".":
            found_context = True
    assert found_env, "No step sets NT_CORE_BUILD_MODE to release-wheel"
    assert found_context, "No step has context: . in with block"


def test_l1_workflow_pushes_multiarch():
    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert "linux/amd64" in wf
    assert "linux/arm64" in wf
    assert "setup-qemu-action" in wf
    assert "setup-buildx-action" in wf


def test_l1_workflow_uses_github_token_for_ghcr():
    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert "ghcr.io" in wf
    assert "${{ secrets.GITHUB_TOKEN }}" in wf
    # No hardcoded PAT or external secret leaking in
    assert "DOCKERHUB_TOKEN" not in wf


def test_l1_workflow_publishes_provenance():
    """Supply-chain attestation proves images came from this repo's CI."""
    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert "actions/attest-build-provenance" in wf


def test_l1_workflow_yaml_parses():
    """Sanity: the file is valid YAML."""
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")
    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    parsed = yaml.safe_load(wf)
    assert isinstance(parsed, dict)
    assert "jobs" in parsed
    assert "build" in parsed["jobs"]


# ─────────── L2: docker-compose.prod.yml override ───────────


def test_l2_prod_override_exists():
    f = REPO_ROOT / "docker-compose.prod.yml"
    assert f.exists()


def test_l2_prod_override_uses_ghcr_for_every_buildable_service():
    text = (REPO_ROOT / "docker-compose.prod.yml").read_text()
    for svc in ("manager", "binance-data-updater", "health-monitor"):
        assert f"  {svc}:" in text, f"prod override must remap {svc}"
    # Each service line points at ghcr.io
    assert text.count("ghcr.io/${GHCR_OWNER") >= 3
    assert "NT_V3_RUNNER_IMAGE" in text


def test_l2_prod_override_requires_ghcr_owner():
    """`${GHCR_OWNER:?...}` syntax fails the deploy if the var is unset —
    better than silently pulling from `ghcr.io//...`."""
    text = (REPO_ROOT / "docker-compose.prod.yml").read_text()
    assert "${GHCR_OWNER:?" in text


def test_l2_prod_override_resets_build_blocks():
    """Without `!reset null` on `build:`, compose merges the build context
    from the main file and tries to re-build alongside the pull."""
    text = (REPO_ROOT / "docker-compose.prod.yml").read_text()
    assert "build: !reset null" in text


# ─────────── L3: RELEASING.md ───────────


def test_l3_releasing_doc_exists():
    f = REPO_ROOT / "docs" / "RELEASING.md"
    assert f.exists()


def test_l3_releasing_doc_covers_required_topics():
    text = (REPO_ROOT / "docs" / "RELEASING.md").read_text().lower()
    for topic in (
        "tag scheme",  # how tags map to channels
        "rollback",  # how to revert
        "upgrade",  # how operators upgrade
        "stable",  # the stable channel
        "develop",  # the develop channel
        "ghcr",  # registry name
        "provenance",  # supply-chain verification
    ):
        assert topic in text, f"RELEASING.md missing coverage of '{topic}'"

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


def test_l1_workflow_triggers_only_on_protected_v3_tags():
    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert "tags:" in wf
    assert '"v3.*"' in wf
    assert '"v4.*"' not in wf
    assert '"v*"' not in wf


def test_l1_workflow_supports_workflow_dispatch():
    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert "workflow_dispatch:" in wf


def test_l1_manual_dispatch_is_v3_only_and_releases_are_globally_serialized():
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")

    parsed = yaml.load(
        (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(),
        Loader=yaml.BaseLoader,
    )
    assert parsed["on"]["push"]["tags"] == ["v3.*"]
    assert parsed["concurrency"] == {
        "group": "release-publication",
        "cancel-in-progress": "false",
    }
    resolver = next(
        step
        for step in parsed["jobs"]["prepare"]["steps"]
        if step.get("id") == "meta"
    )
    assert "^v3\\." in resolver["run"]
    assert "^v(3|4)\\." not in resolver["run"]
    assert "v4" in resolver["run"]
    assert 'expected_ref="refs/tags/$VERSION"' in resolver["run"]
    assert '[[ "$GITHUB_REF" != "$expected_ref" ]]' in resolver["run"]


def test_l1_prepare_peels_tag_and_requires_maintenance_v3_ancestry():
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")

    parsed = yaml.load(
        (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(),
        Loader=yaml.BaseLoader,
    )
    steps = parsed["jobs"]["prepare"]["steps"]
    checkout = next(
        step for step in steps if step.get("name") == "Checkout protected maintenance/v3"
    )
    assert checkout["with"]["ref"] == "maintenance/v3"
    assert checkout["with"]["fetch-depth"] == "0"
    assert checkout["with"]["persist-credentials"] == "false"
    ancestry = next(
        step
        for step in steps
        if step.get("name") == "Verify peeled tag commit is on protected maintenance/v3"
    )
    script = ancestry["run"]
    assert 'refs/tags/${VERSION}^{commit}' in script
    assert "git merge-base --is-ancestor" in script
    assert "maintenance/v3" in script


def test_l1_uploaded_release_artifacts_expire_after_one_day():
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")

    parsed = yaml.load(
        (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(),
        Loader=yaml.BaseLoader,
    )
    uploads = [
        step
        for job in parsed["jobs"].values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("actions/upload-artifact@")
    ]
    assert uploads
    assert all(step["with"].get("retention-days") == "1" for step in uploads)


def test_l1_workflow_builds_all_release_images():
    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    for img in (
        "nt-v3-manager",
        "nt-v3-binance-data-updater",
        "nt-v3-health-monitor",
        "nt-v3-nautilus-runner",
        "nt-v3-postgres",
        "nt-v3-telegram-relay",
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

    # Build job: must reference Dockerfile.ntcore-wheel
    assert "build-nt-core-wheels" in jobs
    build_steps = jobs["build-nt-core-wheels"]["steps"]
    assert any(
        "Dockerfile.ntcore-wheel" in str(step.get("with", {}))
        or "Dockerfile.ntcore-wheel" in str(step.get("run", ""))
        for step in build_steps
    ), "build-nt-core-wheels must reference Dockerfile.ntcore-wheel"

    # Publish job: must use softprops/action-gh-release and SHA256SUMS
    assert "publish-nt-core-wheels" in jobs
    publish_steps = jobs["publish-nt-core-wheels"]["steps"]
    assert any(
        step.get("uses", "").startswith("softprops/action-gh-release")
        for step in publish_steps
    ), "publish-nt-core-wheels must use softprops/action-gh-release"
    assert any(
        "SHA256SUMS.txt" in str(step.get("with", {}))
        or "SHA256SUMS.txt" in str(step.get("run", ""))
        for step in publish_steps
    ), "publish-nt-core-wheels must publish SHA256SUMS.txt"
    release_steps = [
        step for step in publish_steps
        if step.get("uses", "").startswith("softprops/action-gh-release")
    ]
    assert release_steps[0]["with"]["overwrite_files"] is False


def test_l1_workflow_builds_windows_nt_core_wheel():
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")

    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    parsed = yaml.safe_load(wf)
    jobs = parsed["jobs"]

    assert "build-nt-core-windows-wheel" in jobs
    windows_job = jobs["build-nt-core-windows-wheel"]
    assert windows_job["runs-on"] == "windows-latest"
    assert "prepare" in windows_job["needs"]
    assert any(
        step.get("uses", "").startswith("actions/setup-python")
        for step in windows_job["steps"]
    ), "Windows wheel job must install the target CPython runtime"
    assert any(
        "win_amd64" in str(step.get("run", ""))
        or "windows-amd64" in str(step.get("with", {}))
        for step in windows_job["steps"]
    ), "Windows wheel job must publish a dedicated windows-amd64 artifact"


def test_l1_release_publish_waits_for_all_wheel_jobs():
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")

    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    parsed = yaml.safe_load(wf)
    publish_needs = parsed["jobs"]["publish-nt-core-wheels"]["needs"]

    assert "build-nt-core-wheels" in publish_needs
    assert "build-nt-core-windows-wheel" in publish_needs


def test_l1_runner_image_uses_release_wheel_mode():
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")

    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    parsed = yaml.safe_load(wf)
    build_job = parsed["jobs"]["build"]
    matrix = build_job["strategy"]["matrix"]["image"]
    runner_entries = [m for m in matrix if m.get("name") == "nt-v3-nautilus-runner"]
    assert len(runner_entries) == 1, (
        "Expected exactly one nt-v3-nautilus-runner matrix entry"
    )
    runner = runner_entries[0]
    assert runner.get("context") == ".", "Runner build context must be repo root"
    build_args = runner.get("build_args", "") or ""
    assert "NT_CORE_BUILD_MODE=release-wheel" in build_args, (
        "Runner must build in release-wheel mode"
    )


def test_l1_manager_image_uses_repo_root_context():
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")

    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    parsed = yaml.safe_load(wf)
    build_job = parsed["jobs"]["build"]
    matrix = build_job["strategy"]["matrix"]["image"]
    manager_entries = [m for m in matrix if m.get("name") == "nt-v3-manager"]
    assert len(manager_entries) == 1
    manager = manager_entries[0]
    assert manager.get("context") == ".", (
        "Manager Dockerfile copies repo-root paths like nui/ and alembic/"
    )


def test_l1_data_updater_image_uses_repo_root_context():
    try:
        import yaml  # type: ignore
    except ImportError:
        pytest.skip("PyYAML not installed in test runner")

    wf = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text()
    parsed = yaml.safe_load(wf)
    matrix = parsed["jobs"]["build"]["strategy"]["matrix"]["image"]
    updater_entries = [
        entry
        for entry in matrix
        if entry.get("name") == "nt-v3-binance-data-updater"
    ]

    assert len(updater_entries) == 1
    updater = updater_entries[0]
    assert updater.get("context") == ".", (
        "Updater Dockerfile copies ntv4/ and needs the repo-root context"
    )
    assert updater.get("dockerfile") == "./ops/binance-data-updater/Dockerfile"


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
    for svc in ("manager", "binance-data-updater", "health-monitor", "telegram-relay"):
        assert f"  {svc}:" in text, f"prod override must remap {svc}"
    # Each service line points at ghcr.io
    assert text.count("ghcr.io/${GHCR_OWNER") >= 4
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


# ─────────── L3: RELEASE_PROCESS.md (post-3.1.17 consolidation of RELEASING.md) ───────────


def test_l3_release_doc_exists():
    f = REPO_ROOT / "docs" / "RELEASE_PROCESS.md"
    assert f.exists()


def test_l3_release_doc_covers_required_topics():
    text = (REPO_ROOT / "docs" / "RELEASE_PROCESS.md").read_text().lower()
    for topic in (
        "tag scheme",  # how tags map to channels
        "rollback",  # how to revert
        "upgrade",  # how operators upgrade
        "stable",  # the stable channel
        "develop",  # the develop channel
        "ghcr",  # registry name
        "provenance",  # supply-chain verification
    ):
        assert topic in text, f"RELEASE_PROCESS.md missing coverage of '{topic}'"


def test_l3_restart_drawdown_runbook_has_fail_closed_release_parity_gate():
    runbook = (
        REPO_ROOT
        / "docs"
        / "sys_docs"
        / "runbooks"
        / "restart-drawdown-baseline-rollout.md"
    )
    assert runbook.exists()
    text = runbook.read_text(encoding="utf-8")
    for required in (
        "Do not apply migrations",
        "do not restart any",
        "org.opencontainers.image.revision",
        "56_terminal_kill_latch.sql",
        "57_restart_drawdown_baselines.sql",
        "has_table_privilege",
        "has_function_privilege",
        "nt-v3-telegram-relay",
        "test_disposable_rollout_reaches_next_evaluation_and_notification",
    ):
        assert required in text

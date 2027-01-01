from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
import yaml


REPO = Path(__file__).resolve().parents[3]
WORKFLOW_PATH = REPO / ".github/workflows/ci.yml"
CHECKOUT_SHA = "11d5960a326750d5838078e36cf38b85af677262"
SETUP_PYTHON_SHA = "a26af69be951a213d495a4c3e4e4022e16d87065"
UPLOAD_ARTIFACT_SHA = "ea165f8d65b6e75b540449e92b4886f43607fa02"
GOLDEN_COMMIT = "058c7b49087f0b298b75127c1fba7e462153206e"
GOLDEN_TREE = "16721f4d11ad7e1a335728f2d1a1e40920cf0778"
DEPLOYED_COMMIT = "de68aaa86f624798980e9e42e5e6a6764b582ca2"
DEPLOYED_TREE = "653b92f924fe4be83b07d51599348c62ed0f6500"
COMPANION_COMMIT = "6459d02e87c91940a77d3e11556e36595e1b28d8"
FLEET_STRATEGY_COMMIT = "bb498649f9ecee152c397d2d7f8a731496609905"
PRISTINE_COMMIT = "076fe374f769ab65654aa5d472f8970ae47607eb"
CI_REQUIREMENTS_COMMIT = "69db9b679cea0276ddbf13fb6698cf4cd9ca93fa"
CI_REQUIREMENTS_TREE = "0ebbf73b986cea75a1b0ce65f458b1af63641dc8"
GOVERNANCE_STEP = "Run V4 governance and fleet source-lock contracts"
GOVERNANCE_SHA256 = "876f21dcc68099076560f34b261a61deffc53a40432e674a2de7b39f6dcc896f"


def _workflow() -> dict[str, object]:
    loaded = yaml.load(
        WORKFLOW_PATH.read_text(encoding="utf-8"), Loader=yaml.BaseLoader
    )
    assert type(loaded) is dict
    return loaded


def _fixture_job() -> dict[str, object]:
    jobs = _workflow()["jobs"]
    assert type(jobs) is dict
    job = jobs["m2b-fixture-contract"]
    assert type(job) is dict
    return job


def _job_steps(job_name: str) -> list[dict[str, object]]:
    jobs = _workflow()["jobs"]
    assert type(jobs) is dict
    job = jobs[job_name]
    assert type(job) is dict
    steps = job["steps"]
    assert type(steps) is list
    assert all(type(step) is dict for step in steps)
    return steps  # type: ignore[return-value]


def _job_step(job_name: str, step_name: str) -> dict[str, object]:
    matches = [step for step in _job_steps(job_name) if step.get("name") == step_name]
    assert len(matches) == 1
    return matches[0]


def _steps() -> list[dict[str, object]]:
    steps = _fixture_job()["steps"]
    assert type(steps) is list
    assert all(type(step) is dict for step in steps)
    return steps  # type: ignore[return-value]


def _step(name: str) -> dict[str, object]:
    matches = [step for step in _steps() if step.get("name") == name]
    assert len(matches) == 1
    return matches[0]


def test_fixture_job_has_the_exact_name_and_false_eligibility_outputs() -> None:
    job = _fixture_job()

    assert job["name"] == "m2b-fixture-contract"
    assert job["runs-on"] == "ubuntu-latest"
    assert "if" not in job
    assert job["outputs"] == {
        "external_p1y_qualified": (
            "${{ steps.fixture-result.outputs.external_p1y_qualified }}"
        ),
        "release_eligible": "${{ steps.fixture-result.outputs.release_eligible }}",
    }
    result = _step("Record fixture-only non-eligibility")
    assert result["id"] == "fixture-result"
    run = result["run"]
    assert type(run) is str
    assert "external_p1y_qualified=false" in run
    assert "release_eligible=false" in run
    assert "external_p1y_qualified=true" not in run
    assert "release_eligible=true" not in run


def test_every_fixture_job_action_is_pinned_to_one_exact_commit() -> None:
    uses = [step["uses"] for step in _steps() if "uses" in step]

    assert uses
    assert all(
        type(value) is str
        and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}", value)
        for value in uses
    )
    assert f"actions/checkout@{CHECKOUT_SHA}" in uses
    assert f"actions/setup-python@{SETUP_PYTHON_SHA}" in uses


def test_every_workflow_action_matches_the_repository_allowlist() -> None:
    workflow = _workflow()
    jobs = workflow["jobs"]
    assert type(jobs) is dict
    uses = [
        step["uses"] for job in jobs.values() for step in job["steps"] if "uses" in step
    ]

    assert uses
    assert set(uses) == {
        f"actions/checkout@{CHECKOUT_SHA}",
        f"actions/setup-python@{SETUP_PYTHON_SHA}",
        f"actions/upload-artifact@{UPLOAD_ARTIFACT_SHA}",
    }
    assert all(
        type(value) is str
        and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}", value)
        for value in uses
    )


def test_public_strategy_overlays_are_checked_out_at_exact_commits_and_trees() -> None:
    strategy_steps = [
        step
        for step in _steps()
        if type(step.get("with")) is dict
        and step["with"].get("repository") == "neelmusic11/Nautilus_Strategies"
    ]

    assert len(strategy_steps) == 2
    checkouts = {
        step["with"]["path"]: step["with"]  # type: ignore[index]
        for step in strategy_steps
    }
    assert checkouts == {
        "_m2b_strategy/golden": {
            "repository": "neelmusic11/Nautilus_Strategies",
            "ref": GOLDEN_COMMIT,
            "path": "_m2b_strategy/golden",
            "fetch-depth": "0",
            "persist-credentials": "false",
        },
        "_m2b_strategy/deployed": {
            "repository": "neelmusic11/Nautilus_Strategies",
            "ref": DEPLOYED_COMMIT,
            "path": "_m2b_strategy/deployed",
            "fetch-depth": "0",
            "persist-credentials": "false",
        },
    }
    verify = _step("Verify exact public strategy overlay identities")["run"]
    assert type(verify) is str
    for identity in (GOLDEN_COMMIT, GOLDEN_TREE, DEPLOYED_COMMIT, DEPLOYED_TREE):
        assert identity in verify
    serialized = yaml.safe_dump(_fixture_job())
    assert "secrets." not in serialized
    assert "token:" not in serialized


def test_fixture_execution_is_small_local_and_network_disabled() -> None:
    run = _step("Run the complete fixture contract without network")["run"]
    assert type(run) is str

    assert "env -i" in run
    assert "unshare --net" in run
    assert "PYTHONDONTWRITEBYTECODE=1" in run
    assert "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1" in run
    assert "-p no:cacheprovider" in run
    assert "tests/v4/m2b" in run
    assert "tests/v4/test_source_lock.py" in run
    assert "ruff check --no-cache" in run
    forbidden = {
        "curl ",
        "wget ",
        "data.binance.vision",
        "api.binance.com",
        "v4-m2b-p1y-qualification.py",
        "m2b-p1y-qualification.candidate.json",
        "seal-reviewed",
    }
    assert all(token not in run for token in forbidden)


def test_fixture_runtime_environment_stays_outside_checked_source_root() -> None:
    install = _step("Install pinned fixture dependencies before network isolation")[
        "run"
    ]
    execute = _step("Run the complete fixture contract without network")["run"]
    assert type(install) is str
    assert type(execute) is str

    assert 'm2b_venv="$RUNNER_TEMP/m2b-ci-venv"' in install
    assert 'M2B_VENV="$RUNNER_TEMP/m2b-ci-venv"' in execute
    assert '"$M2B_VENV/bin/python" -m ruff check --no-cache' in execute
    assert '"$M2B_VENV/bin/python" -m pytest -q -p no:cacheprovider' in execute
    assert ".m2b-ci-venv" not in install
    assert ".m2b-ci-venv" not in execute


def test_fixture_job_cannot_publish_or_claim_external_gate_success() -> None:
    job_text = yaml.safe_dump(_fixture_job())

    assert "upload-artifact" not in job_text
    assert "attest" not in job_text
    assert "softprops/action-gh-release" not in job_text
    assert "docker/build-push-action" not in job_text
    assert "publish" not in job_text.lower()
    assert "m2b-p1y-qualification" not in job_text
    assert "candidate_unreviewed" not in job_text


def _assert_migration_governance(workflow: dict[str, object]) -> None:
    # Governance cannot catch its own --collect-only. Pin parsed YAML in
    # the independent M2B job. After reviewing an intentional change, rerun this
    # file and copy the reported SHA-256 into GOVERNANCE_SHA256.
    job = workflow["jobs"]["test"]  # type: ignore[index]
    steps = job["steps"]
    names = [step.get("name") for step in steps]
    prepare = "Prepare ordinary-route secure pytest root"
    gate = "Verify inherited ordinary pytest options"
    assert names.count(prepare) == names.count(gate) == names.count(GOVERNANCE_STEP) == 1
    governance = names.index(GOVERNANCE_STEP)
    assert names.index(prepare) + 1 == names.index(gate)
    assert names.index(gate) < names.index("Run static-only migration tests") < governance

    job_keys = (
        "if", "needs", "env", "environment", "defaults", "strategy", "continue-on-error"
    )
    contract = {
        "workflow": {k: workflow.get(k) for k in ("env", "defaults")},
        "job": {k: job.get(k) for k in job_keys},
        "startup": [
            step
            for step in steps[:governance]
            if step.get("name") in ("Validate baseline route dependency", gate)
            or "GITHUB_ENV" in step.get("run", "")
        ],
        "governance": steps[governance],
    }
    digest = hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()
    assert digest == GOVERNANCE_SHA256, f"ordinary governance changed: {digest}"


def test_existing_migration_accounting_and_security_lanes_remain_active() -> None:
    workflow = _workflow()
    jobs = workflow["jobs"]
    assert type(jobs) is dict
    assert set(jobs) == {
        "baseline-route",
        "lint",
        "test",
        "accounting-contract",
        "m2b-fixture-contract",
    }
    assert jobs["lint"]["name"] == "Lint scripts + compose"  # type: ignore[index]
    assert jobs["test"]["name"] == "Migration test suite"  # type: ignore[index]
    assert jobs["accounting-contract"]["name"] == "Accounting release contract"  # type: ignore[index]
    _assert_migration_governance(workflow)
    workflow_text = WORKFLOW_PATH.read_text(encoding="utf-8")
    for required in (
        "bash -n every shell script",
        "docker compose config validation",
        "Run static-only migration tests",
        "Run the accounting release lane",
        "Run the Phase 2 accounting release lane",
    ):
        assert required in workflow_text


@pytest.mark.parametrize("drift", ["collect-only", "job-if"])
def test_migration_cannot_skip_governance(drift: str) -> None:
    workflow = _workflow()
    job = workflow["jobs"]["test"]  # type: ignore[index]
    if drift == "collect-only":
        (step,) = (s for s in job["steps"] if s.get("name") == GOVERNANCE_STEP)
        command = "python -B scripts/v4/pf2_native_receipts.py lightweight -q"
        assert command in step["run"]
        step["run"] = step["run"].replace(command, command + " --collect-only")
    else:
        job["if"] = "${{ github.event_name == 'push' }}"

    with pytest.raises(AssertionError, match="ordinary governance"):
        _assert_migration_governance(workflow)


def test_ordinary_lanes_bind_the_exact_public_companion_checkout() -> None:
    ordinary_condition = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' && "
        "needs.baseline-route.outputs.m2a_route != 'true' }}"
    )
    migration_checkouts = {
        "Checkout pinned legacy baseline authority companion source": {
            "repository": "neelmusic11/Nautilus_Strategies",
            "ref": COMPANION_COMMIT,
            "path": "_legacy_baseline/Nautilus_Strategies",
            "persist-credentials": "false",
        },
        "Checkout fleet-locked strategy-main V4 provenance": {
            "repository": "neelmusic11/Nautilus_Strategies",
            "ref": FLEET_STRATEGY_COMMIT,
            "path": "_v4_provenance/Nautilus_Strategies",
            "persist-credentials": "false",
        },
        "Checkout fleet-locked validation strategy overlay": {
            "repository": "neelmusic11/Nautilus_Strategies",
            "ref": GOLDEN_COMMIT,
            "path": "_v4_provenance/validation-strategies",
            "fetch-depth": "0",
            "persist-credentials": "false",
        },
        "Checkout fleet-locked comparison strategy overlay": {
            "repository": "neelmusic11/Nautilus_Strategies",
            "ref": DEPLOYED_COMMIT,
            "path": "_v4_provenance/comparison-strategies",
            "fetch-depth": "0",
            "persist-credentials": "false",
        },
        "Checkout pinned pristine Nautilus V4 provenance": {
            "repository": "nautechsystems/nautilus_trader",
            "ref": PRISTINE_COMMIT,
            "path": "_v4_provenance/nautilus_trader",
            "fetch-depth": "0",
            "fetch-tags": "true",
            "persist-credentials": "false",
        },
    }
    migration_names = [step.get("name") for step in _job_steps("test")]
    for step_name, expected_checkout in migration_checkouts.items():
        checkout = _job_step("test", step_name)
        assert checkout["uses"] == f"actions/checkout@{CHECKOUT_SHA}"
        assert checkout["with"] == expected_checkout
        assert checkout["if"] == ordinary_condition

    relocation_name = "Relocate authority checkouts outside the platform source tree"
    relocation = _job_step("test", relocation_name)
    assert relocation["if"] == ordinary_condition
    assert all(
        migration_names.index(step_name) < migration_names.index(relocation_name)
        for step_name in migration_checkouts
    )
    relocation_run = relocation["run"]
    assert type(relocation_run) is str
    for binding in (
        'legacy_root="${provenance_root}/legacy-strategies"',
        'fleet_root="${provenance_root}/fleet-strategies"',
        'validation_root="${provenance_root}/validation-strategies"',
        'comparison_root="${provenance_root}/comparison-strategies"',
        'pristine_root="${provenance_root}/pristine-nautilus"',
        'mv "$LEGACY_BASELINE_STRATEGIES_REPO" "$legacy_root"',
        'mv "$NTV4_FLEET_STRATEGY_REPO" "$fleet_root"',
        "printf 'STRATEGIES_COMMIT=%s\\n' \"$LEGACY_BASELINE_STRATEGIES_COMMIT\"",
        "printf 'STRATEGIES_REPO=%s\\n' \"$legacy_root\"",
    ):
        assert binding in relocation_run
    assert (
        'rmdir "${GITHUB_WORKSPACE}/_legacy_baseline" '
        '"${GITHUB_WORKSPACE}/_v4_provenance"' in relocation_run
    )

    accounting_checkout = _job_step(
        "accounting-contract",
        "Checkout pinned legacy baseline authority companion source",
    )
    assert accounting_checkout["uses"] == f"actions/checkout@{CHECKOUT_SHA}"
    assert accounting_checkout["if"] == ordinary_condition
    assert (
        accounting_checkout["with"]
        == migration_checkouts[
            "Checkout pinned legacy baseline authority companion source"
        ]
    )

    migration = _job_step("test", "Run static-only migration tests")
    assert "env" not in migration
    for step_name, role in (
        ("Run the accounting release lane", "phase1"),
        ("Run the Phase 2 accounting release lane", "phase2"),
    ):
        assert _job_step("accounting-contract", step_name)["env"] == {
            "NT_V4_LANE_STEP": role,
            "STRATEGIES_COMMIT": "${{ env.LEGACY_BASELINE_STRATEGIES_COMMIT }}",
            "STRATEGIES_REPO": "${{ env.LEGACY_BASELINE_STRATEGIES_REPO }}",
        }


def test_accounting_release_lanes_use_a_private_temporary_root() -> None:
    for step_name in (
        "Run the accounting release lane",
        "Run the Phase 2 accounting release lane",
    ):
        run = _job_step("accounting-contract", step_name)["run"]
        assert type(run) is str
        assert 'secure_tmp="$HOME/.cache/ntv3-accounting-tmp"' in run
        assert 'install -d -m 0700 "$secure_tmp"' in run
        assert 'TMPDIR="$secure_tmp"' in run


def test_accounting_lane_installs_the_hash_locked_core_runtime() -> None:
    names = [step.get("name") for step in _job_steps("accounting-contract")]
    checkout = _job_step(
        "accounting-contract", "Checkout hash-locked strategy CI dependencies"
    )
    verify = _job_step(
        "accounting-contract", "Verify hash-locked strategy CI dependency identity"
    )
    ci_install = _job_step("accounting-contract", "Install Python test dependencies")[
        "run"
    ]
    runtime_install = _job_step(
        "accounting-contract", "Install M2B accounting runtime closure"
    )["run"]

    assert checkout["uses"] == f"actions/checkout@{CHECKOUT_SHA}"
    assert checkout["with"] == {
        "repository": "neelmusic11/Nautilus_Strategies",
        "ref": CI_REQUIREMENTS_COMMIT,
        "path": "_ci_dependencies/Nautilus_Strategies",
        "sparse-checkout": ".github/requirements-ci.txt",
        "sparse-checkout-cone-mode": "false",
        "persist-credentials": "false",
    }
    verify_run = verify["run"]
    assert type(verify_run) is str
    assert CI_REQUIREMENTS_COMMIT in verify_run
    assert CI_REQUIREMENTS_TREE in verify_run
    assert 'git -C "$dependency_root" diff --quiet' in verify_run
    assert 'git -C "$dependency_root" diff --cached --quiet' in verify_run
    assert (
        names.index("Checkout hash-locked strategy CI dependencies")
        < names.index("Verify hash-locked strategy CI dependency identity")
        < names.index("Install Python test dependencies")
        < names.index("Install M2B accounting runtime closure")
    )

    assert type(ci_install) is str
    assert type(runtime_install) is str
    assert (
        "python -m pip install --require-hashes -r "
        "_ci_dependencies/Nautilus_Strategies/.github/requirements-ci.txt" in ci_install
    )
    assert "runner/requirements-ntcore-build.lock" not in ci_install
    assert "runner/requirements-runtime.lock" not in ci_install
    assert (
        "python -m pip install --require-hashes \\\n"
        "  -r runner/requirements-ntcore-build.lock"
    ) in runtime_install
    assert (
        "python -m pip install --require-hashes \\\n"
        "  -r runner/requirements-runtime.lock"
    ) in runtime_install
    assert (
        "python -m pip install --no-build-isolation --no-deps ./nautilus_core"
        in runtime_install
    )
    assert "_ci_dependencies" not in runtime_install
    assert "python -m pip check" in ci_install
    assert "python -m pip check" in runtime_install


def test_accounting_lane_builds_the_local_manager_fixture_image() -> None:
    steps = _job_steps("accounting-contract")
    names = [step.get("name") for step in steps]
    build_name = "Build and verify local manager migration image"
    build = _job_step("accounting-contract", build_name)

    assert (
        names.index("Install M2B accounting runtime closure")
        < names.index(build_name)
        < names.index("Run the accounting release lane")
    )
    assert build["if"] == (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' && "
        "needs.baseline-route.outputs.m2a_route != 'true' }}"
    )
    run = build["run"]
    assert type(run) is str
    assert "set -euo pipefail" in run
    assert 'manager_image="nt-v3-manager:latest"' in run
    assert "docker build" in run
    assert '--tag "$manager_image"' in run
    assert "--file nui/manager/Dockerfile \\\n  ." in run
    assert 'NTV3_BUILD_COMMIT="$GITHUB_SHA"' in run
    assert "NTV3_BUILD_SOURCE=ci-accounting-contract" in run
    assert "manager_image_id=" in run
    assert "manager_revision=" in run
    assert "manager_source=" in run
    assert '[[ "$manager_image_id" =~ ^sha256:[a-f0-9]{64}$ ]]' in run
    assert '[[ "$manager_revision" == "$GITHUB_SHA" ]]' in run
    assert '[[ "$manager_source" == "ci-accounting-contract" ]]' in run
    assert (
        "printf 'NTV3_CI_MANAGER_IMAGE_ID=%s\\n' \"$manager_image_id\" "
        '>> "$GITHUB_ENV"' in run
    )
    for step_name in (
        "Run the accounting release lane",
        "Run the Phase 2 accounting release lane",
    ):
        lane = _job_step("accounting-contract", step_name)["run"]
        assert type(lane) is str
        assert (
            lane.count('[[ "$manager_image_id" == "$NTV3_CI_MANAGER_IMAGE_ID" ]]') == 2
        )
        assert lane.count('[[ "$manager_revision" == "$GITHUB_SHA" ]]') == 2


def test_broad_v4_branch_trigger_is_not_rerouted_to_only_the_fixture_job() -> None:
    workflow = _workflow()
    trigger = workflow["on"]
    assert type(trigger) is dict
    push = trigger["push"]
    assert type(push) is dict
    assert "codex/nt-v4-*" in push["branches"]
    assert "paths" not in push
    for name in ("lint", "test", "accounting-contract"):
        job = workflow["jobs"][name]  # type: ignore[index]
        serialized = yaml.safe_dump(job)
        assert "m2b-fixture-contract" not in serialized
        assert "codex/nt-v4-" not in serialized

from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
from pathlib import Path
import sys

import pytest

from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
from ntv4.validation.publication import create_pilot_only_receipt


REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts/v4-m2b-p1y-qualification.py"
SHA = "a" * 64


def _load_script():
    name = "ntv4_test_v4_m2b_p1y_qualification"
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    if spec is None or spec.loader is None:
        pytest.fail("unable to load the external qualification CLI")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _source(commit: str) -> dict[str, str]:
    return {"commit": commit, "tree": commit[::-1]}


def _run_input(tmp_path: Path) -> dict[str, object]:
    return {
        "schema_version": "nt-v4-m2b-p1y-run-input/v1",
        "gate_name": "m2b-p1y-qualification",
        "operator_identity": "manual-operator-01",
        "run_completed_at_utc": "2026-12-07T00:00:00Z",
        "data_classification": "external_public_p1y",
        "fixture_only": False,
        "generation_root": str((tmp_path / "external-generation").resolve()),
        "manifest": {
            "path": "config/v4/validation/s11.yaml",
            "sha256": SHA,
        },
        "sources": {
            "platform": _source("1" * 40),
            "golden_overlay": _source("2" * 40),
            "deployed_overlay": _source("3" * 40),
        },
        "upstream_convention_lock_sha256": "b" * 64,
        "identities": {
            "request_sha256": "c" * 64,
            "data_sha256": "d" * 64,
            "instrument_sha256": "e" * 64,
            "generation_sha256": "f" * 64,
            "catalog_sha256": "0" * 64,
            "trace_sha256": "1" * 64,
            "comparison_sha256": "2" * 64,
        },
        "resolved_window": {
            "schema_version": "nt-v4-validation-resolved-window/v1",
            "start_utc": "2025-12-07T00:00:00Z",
            "end_exclusive_utc": "2026-12-07T00:00:00Z",
            "sha256": "3" * 64,
        },
        "universe": {"sha256": "4" * 64, "count": 156},
        "disk": {
            "current_free_bytes": 80_000_000_000,
            "projected_free_after_bytes": 50_000_000_000,
            "minimum_free_after_bytes": 25_000_000_000,
        },
        "children": [
            {"name": name, "outcome_code": 0, "succeeded": True}
            for name in (
                "preflight",
                "acquire",
                "verify",
                "catalog",
                "simulate",
                "compare",
                "qualify",
            )
        ],
    }


def _six_month_run_input(tmp_path: Path) -> dict[str, object]:
    value = _run_input(tmp_path)
    value["resolved_window"] = {
        "schema_version": "nt-v4-validation-resolved-window/v1",
        "start_utc": "2025-01-01T00:00:00Z",
        "end_exclusive_utc": "2025-07-01T00:00:00Z",
        "sha256": "3" * 64,
    }
    return value


def _leap_day_p1y_run_input(tmp_path: Path) -> dict[str, object]:
    value = _run_input(tmp_path)
    value["resolved_window"] = {
        "schema_version": "nt-v4-validation-resolved-window/v1",
        "start_utc": "2023-02-28T00:00:00Z",
        "end_exclusive_utc": "2024-02-29T00:00:00Z",
        "sha256": "3" * 64,
    }
    return value


def _nanosecond_mismatch_p1y_run_input(tmp_path: Path) -> dict[str, object]:
    value = _run_input(tmp_path)
    value["resolved_window"] = {
        "schema_version": "nt-v4-validation-resolved-window/v1",
        "start_utc": "2025-12-07T00:00:00.123456789Z",
        "end_exclusive_utc": "2026-12-07T00:00:00.123456799Z",
        "sha256": "3" * 64,
    }
    return value


def _review(candidate_bytes: bytes) -> dict[str, object]:
    return {
        "schema_version": "nt-v4-m2b-p1y-independent-review/v1",
        "gate_name": "m2b-p1y-qualification",
        "candidate_sha256": hashlib.sha256(candidate_bytes).hexdigest(),
        "reviewer_identity": "independent-reviewer-02",
        "reviewer_source_identity": "local-read-only-audit/v1",
        "independence_basis": "separate-read-only-integrity-review",
        "verdict": "READY",
        "completed_at_utc": "2026-12-07T01:00:00Z",
        "review_record_sha256": "5" * 64,
    }


def _pilot_only_receipt() -> dict[str, object]:
    return create_pilot_only_receipt(
        window={
            "start_utc": "2025-01-01T00:00:00Z",
            "end_exclusive_utc": "2025-07-01T00:00:00Z",
        },
        requirements={
            "data_requirements_id": "1" * 64,
            "stream_count": 312,
            "complete": True,
        },
        universe={"sha256": "2" * 64, "count": 156, "complete": True},
        preflight={
            "result_sha256": "3" * 64,
            "formula_id": "nt-v4-evidence-storage-formula/v1",
            "profile_id": "ntv3-observed-v1",
            "profile_canonical_sha256": "4" * 64,
        },
        output_manifests={
            name: character * 64
            for name, character in zip(
                (
                    "acquisition",
                    "catalog",
                    "comparison",
                    "simulation",
                    "trace",
                    "verification",
                ),
                "56789a",
                strict=True,
            )
        },
        commands=(
            "preflight",
            "acquire",
            "verify",
            "catalog",
            "simulate",
            "comparison",
        ),
    )


def test_gate_name_and_two_step_schemas_are_exact() -> None:
    module = _load_script()

    assert module.GATE_NAME == "m2b-p1y-qualification"
    assert module.RUN_INPUT_SCHEMA == "nt-v4-m2b-p1y-run-input/v1"
    assert module.CANDIDATE_SCHEMA == "nt-v4-m2b-p1y-candidate/v1"
    assert module.REVIEW_SCHEMA == "nt-v4-m2b-p1y-independent-review/v1"
    assert module.FINAL_SCHEMA == "nt-v4-m2b-p1y-reviewed-result/v1"
    assert set(module.build_parser()._subparsers._group_actions[0].choices) == {
        "run",
        "seal-reviewed",
    }


def test_run_writes_only_a_canonical_unreviewed_candidate(tmp_path: Path) -> None:
    module = _load_script()
    run_input = tmp_path / "run-input.json"
    output = tmp_path / "m2b-p1y-qualification.candidate.json"
    run_input.write_bytes(canonical_json_bytes(_run_input(tmp_path)))

    stdout = io.StringIO()
    stderr = io.StringIO()
    code = module.main(
        ["run", "--input", str(run_input), "--output", str(output)],
        stdout=stdout,
        stderr=stderr,
    )

    assert code == 0, stderr.getvalue()
    body = output.read_bytes()
    candidate = load_json_strict(body)
    assert type(candidate) is dict
    assert body == canonical_json_bytes(candidate)
    assert candidate["schema_version"] == "nt-v4-m2b-p1y-candidate/v1"
    assert candidate["gate_name"] == "m2b-p1y-qualification"
    assert candidate["status"] == "candidate_unreviewed"
    assert candidate["outcome_code"] == 0
    assert "review" not in candidate
    assert "release_eligible" not in candidate
    assert module.external_evidence_satisfies_b1(candidate) is False


def test_run_and_seal_reject_pilot_receipt_before_checked_evidence_write(
    tmp_path: Path,
) -> None:
    module = _load_script()
    pilot_bytes = canonical_json_bytes(_pilot_only_receipt())
    pilot = tmp_path / "pilot-only.json"
    pilot.write_bytes(pilot_bytes)
    candidate_output = tmp_path / "m2b-p1y-qualification.candidate.json"

    run_error = io.StringIO()
    run_code = module.main(
        ["run", "--input", str(pilot), "--output", str(candidate_output)],
        stdout=io.StringIO(),
        stderr=run_error,
    )

    assert run_code == 8
    assert "rejected" in run_error.getvalue()
    assert not candidate_output.exists()

    review = tmp_path / "review.json"
    review.write_bytes(canonical_json_bytes(_review(pilot_bytes)))
    reviewed_output = tmp_path / "m2b-p1y-qualification.reviewed.json"
    seal_error = io.StringIO()
    seal_code = module.main(
        [
            "seal-reviewed",
            "--candidate",
            str(pilot),
            "--review",
            str(review),
            "--output",
            str(reviewed_output),
        ],
        stdout=io.StringIO(),
        stderr=seal_error,
    )

    assert seal_code == 8
    assert "rejected" in seal_error.getvalue()
    assert not reviewed_output.exists()
    assert module.external_evidence_satisfies_b1(_pilot_only_receipt()) is False


def test_run_rejects_six_month_p1y_relabel_before_candidate_write(
    tmp_path: Path,
) -> None:
    module = _load_script()
    run_input = tmp_path / "six-month-run-input.json"
    run_input.write_bytes(canonical_json_bytes(_six_month_run_input(tmp_path)))
    candidate_output = tmp_path / "m2b-p1y-qualification.candidate.json"

    error = io.StringIO()
    code = module.main(
        ["run", "--input", str(run_input), "--output", str(candidate_output)],
        stdout=io.StringIO(),
        stderr=error,
    )

    assert code == 8
    assert "one calendar year" in error.getvalue()
    assert not candidate_output.exists()


def test_run_and_seal_accept_canonical_leap_day_p1y_window(tmp_path: Path) -> None:
    module = _load_script()
    run_input = tmp_path / "leap-day-p1y-run-input.json"
    run_input.write_bytes(canonical_json_bytes(_leap_day_p1y_run_input(tmp_path)))
    candidate_path = tmp_path / "m2b-p1y-qualification.candidate.json"

    run_error = io.StringIO()
    run_code = module.main(
        ["run", "--input", str(run_input), "--output", str(candidate_path)],
        stdout=io.StringIO(),
        stderr=run_error,
    )

    assert run_code == 0, run_error.getvalue()
    candidate_bytes = candidate_path.read_bytes()
    review_path = tmp_path / "review.json"
    review_path.write_bytes(canonical_json_bytes(_review(candidate_bytes)))
    reviewed_path = tmp_path / "m2b-p1y-qualification.reviewed.json"
    seal_error = io.StringIO()

    seal_code = module.main(
        [
            "seal-reviewed",
            "--candidate",
            str(candidate_path),
            "--review",
            str(review_path),
            "--output",
            str(reviewed_path),
        ],
        stdout=io.StringIO(),
        stderr=seal_error,
    )

    assert seal_code == 0, seal_error.getvalue()
    evidence = load_json_strict(reviewed_path.read_bytes())
    assert module.external_evidence_satisfies_b1(
        evidence,
        candidate_bytes=candidate_bytes,
        review_bytes=review_path.read_bytes(),
    )


def test_run_rejects_p1y_window_with_mismatched_nanoseconds_before_write(
    tmp_path: Path,
) -> None:
    module = _load_script()
    run_input = tmp_path / "nanosecond-mismatch-run-input.json"
    run_input.write_bytes(
        canonical_json_bytes(_nanosecond_mismatch_p1y_run_input(tmp_path))
    )
    candidate_path = tmp_path / "m2b-p1y-qualification.candidate.json"
    error = io.StringIO()

    code = module.main(
        ["run", "--input", str(run_input), "--output", str(candidate_path)],
        stdout=io.StringIO(),
        stderr=error,
    )

    assert code == 8
    assert "one calendar year" in error.getvalue()
    assert not candidate_path.exists()


def test_seal_rejects_p1y_window_with_mismatched_nanoseconds_before_write(
    tmp_path: Path,
) -> None:
    module = _load_script()
    candidate = module.build_candidate(_run_input(tmp_path))
    candidate["resolved_window"] = _nanosecond_mismatch_p1y_run_input(tmp_path)[
        "resolved_window"
    ]
    candidate_bytes = canonical_json_bytes(candidate)
    candidate_path = tmp_path / "nanosecond-mismatch-candidate.json"
    review_path = tmp_path / "nanosecond-mismatch-review.json"
    output_path = tmp_path / "m2b-p1y-qualification.reviewed.json"
    candidate_path.write_bytes(candidate_bytes)
    review_path.write_bytes(canonical_json_bytes(_review(candidate_bytes)))
    error = io.StringIO()

    code = module.main(
        [
            "seal-reviewed",
            "--candidate",
            str(candidate_path),
            "--review",
            str(review_path),
            "--output",
            str(output_path),
        ],
        stdout=io.StringIO(),
        stderr=error,
    )

    assert code == 8
    assert "one calendar year" in error.getvalue()
    assert not output_path.exists()


def test_seal_rejects_six_month_p1y_relabel_and_b1_stays_false(
    tmp_path: Path,
) -> None:
    module = _load_script()
    candidate = module.build_candidate(_run_input(tmp_path))
    candidate["resolved_window"] = _six_month_run_input(tmp_path)["resolved_window"]
    candidate_bytes = canonical_json_bytes(candidate)
    review_bytes = canonical_json_bytes(_review(candidate_bytes))
    candidate_path = tmp_path / "six-month-candidate.json"
    review_path = tmp_path / "six-month-review.json"
    candidate_path.write_bytes(candidate_bytes)
    review_path.write_bytes(review_bytes)
    reviewed_output = tmp_path / "m2b-p1y-qualification.reviewed.json"

    error = io.StringIO()
    code = module.main(
        [
            "seal-reviewed",
            "--candidate",
            str(candidate_path),
            "--review",
            str(review_path),
            "--output",
            str(reviewed_output),
        ],
        stdout=io.StringIO(),
        stderr=error,
    )

    assert code == 8
    assert "one calendar year" in error.getvalue()
    assert not reviewed_output.exists()
    try:
        evidence = load_json_strict(module.seal_reviewed(candidate_bytes, review_bytes))
    except ValueError:
        evidence = {}
    assert (
        module.external_evidence_satisfies_b1(
            evidence,
            candidate_bytes=candidate_bytes,
            review_bytes=review_bytes,
        )
        is False
    )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("fixture_only", True, "fixture"),
        ("data_classification", "fixture", "external_public_p1y"),
        ("generation_root", "relative/path", "absolute"),
    ],
)
def test_run_refuses_fixture_or_nonexternal_inputs(
    tmp_path: Path, field: str, value: object, message: str
) -> None:
    module = _load_script()
    raw = _run_input(tmp_path)
    raw[field] = value

    with pytest.raises((TypeError, ValueError), match=message):
        module.build_candidate(raw)


def test_run_refuses_missing_failed_or_inconsistent_child_evidence(
    tmp_path: Path,
) -> None:
    module = _load_script()
    missing = _run_input(tmp_path)
    missing["children"] = missing["children"][:-1]  # type: ignore[index]
    with pytest.raises(ValueError, match="required child"):
        module.build_candidate(missing)

    failed = _run_input(tmp_path)
    failed["children"][2] = {  # type: ignore[index]
        "name": "verify",
        "outcome_code": 6,
        "succeeded": False,
    }
    with pytest.raises(ValueError, match="child.*failed|outcome"):
        module.build_candidate(failed)

    inconsistent = _run_input(tmp_path)
    inconsistent["children"][1] = {  # type: ignore[index]
        "name": "acquire",
        "outcome_code": 4,
        "succeeded": True,
    }
    with pytest.raises(ValueError, match="inconsistent"):
        module.build_candidate(inconsistent)


def test_seal_requires_a_completed_independent_ready_review(tmp_path: Path) -> None:
    module = _load_script()
    candidate = module.build_candidate(_run_input(tmp_path))
    candidate_bytes = canonical_json_bytes(candidate)
    review = _review(candidate_bytes)

    final_bytes = module.seal_reviewed(candidate_bytes, canonical_json_bytes(review))
    final = load_json_strict(final_bytes)

    assert type(final) is dict
    assert final_bytes == canonical_json_bytes(final)
    assert final["schema_version"] == "nt-v4-m2b-p1y-reviewed-result/v1"
    assert final["gate_name"] == "m2b-p1y-qualification"
    assert final["status"] == "reviewed_success"
    assert final["outcome_code"] == 0
    assert final["candidate_sha256"] == hashlib.sha256(candidate_bytes).hexdigest()
    assert (
        final["review_sha256"]
        == hashlib.sha256(canonical_json_bytes(review)).hexdigest()
    )
    assert final["sources"] == candidate["sources"]
    assert final["identities"] == candidate["identities"]
    assert final["resolved_window"] == candidate["resolved_window"]
    assert final["universe"] == candidate["universe"]
    assert final["disk"] == candidate["disk"]
    assert final["review"]["verdict"] == "READY"
    assert module.external_evidence_satisfies_b1(
        final,
        candidate_bytes=candidate_bytes,
        review_bytes=canonical_json_bytes(review),
    )


@pytest.mark.parametrize("verdict", ["NOT READY", "PENDING", "ready", ""])
def test_nonready_or_incomplete_review_cannot_be_sealed(
    tmp_path: Path, verdict: str
) -> None:
    module = _load_script()
    candidate_bytes = canonical_json_bytes(module.build_candidate(_run_input(tmp_path)))
    review = _review(candidate_bytes)
    review["verdict"] = verdict

    with pytest.raises(ValueError, match="READY"):
        module.seal_reviewed(candidate_bytes, canonical_json_bytes(review))


def test_self_review_and_candidate_embedded_review_are_never_acceptance(
    tmp_path: Path,
) -> None:
    module = _load_script()
    candidate = module.build_candidate(_run_input(tmp_path))
    candidate_bytes = canonical_json_bytes(candidate)
    review = _review(candidate_bytes)
    review["reviewer_identity"] = candidate["operator_identity"]

    with pytest.raises(ValueError, match="independent|self"):
        module.seal_reviewed(candidate_bytes, canonical_json_bytes(review))

    self_declared = copy.deepcopy(candidate)
    self_declared["status"] = "reviewed_success"
    self_declared["review"] = _review(candidate_bytes)
    assert module.external_evidence_satisfies_b1(self_declared) is False


@pytest.mark.parametrize(
    "evidence",
    [
        None,
        {},
        {"status": "candidate_unreviewed"},
        {"status": "failed", "outcome_code": 8},
        {"status": "fixture_success", "fixture_only": True},
        {"status": "reviewed_success", "outcome_code": 0},
    ],
)
def test_always_green_negative_contract_never_depends_on_future_evidence(
    evidence: object,
) -> None:
    module = _load_script()

    assert module.external_evidence_satisfies_b1(evidence) is False


def test_tampered_candidate_or_review_hash_is_rejected(tmp_path: Path) -> None:
    module = _load_script()
    candidate = module.build_candidate(_run_input(tmp_path))
    candidate_bytes = canonical_json_bytes(candidate)
    review = _review(candidate_bytes)
    review["candidate_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="candidate.*SHA-256|hash"):
        module.seal_reviewed(candidate_bytes, canonical_json_bytes(review))

    good_review = _review(candidate_bytes)
    final_bytes = module.seal_reviewed(
        candidate_bytes, canonical_json_bytes(good_review)
    )
    final = load_json_strict(final_bytes)
    assert type(final) is dict
    final["review_sha256"] = "f" * 64
    assert (
        module.external_evidence_satisfies_b1(
            final,
            candidate_bytes=candidate_bytes,
            review_bytes=canonical_json_bytes(good_review),
        )
        is False
    )

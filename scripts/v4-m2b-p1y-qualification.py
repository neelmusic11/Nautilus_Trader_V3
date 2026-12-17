#!/usr/bin/env python3
"""Create and independently seal the external M2B P1Y qualification result."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import hashlib
import os
from pathlib import Path
import re
import sys
from typing import TextIO


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ntv4.validation.canonical import (  # noqa: E402
    canonical_json_bytes,
    load_json_strict,
    require_canonical_utc_timestamp,
    require_sha256,
    validate_json_count,
)
from ntv4.validation.outcomes import OutcomeCode  # noqa: E402
from ntv4.validation.window import (  # noqa: E402
    shift_canonical_utc_calendar_months,
)


GATE_NAME = "m2b-p1y-qualification"
RUN_INPUT_SCHEMA = "nt-v4-m2b-p1y-run-input/v1"
CANDIDATE_SCHEMA = "nt-v4-m2b-p1y-candidate/v1"
REVIEW_SCHEMA = "nt-v4-m2b-p1y-independent-review/v1"
FINAL_SCHEMA = "nt-v4-m2b-p1y-reviewed-result/v1"
REQUIRED_CHILDREN = (
    "preflight",
    "acquire",
    "verify",
    "catalog",
    "simulate",
    "compare",
    "qualify",
)

_GIT_OBJECT_RE = re.compile(r"^[0-9a-f]{40}$")


def _exact_object(
    value: object,
    fields: set[str],
    label: str,
) -> dict[str, object]:
    if type(value) is not dict or any(type(key) is not str for key in value):
        raise TypeError(f"{label} must be an exact string-keyed object")
    unknown = sorted(set(value) - fields)
    missing = sorted(fields - set(value))
    if unknown:
        raise ValueError(f"{label} has unknown fields: {unknown}")
    if missing:
        raise ValueError(f"{label} is missing fields: {missing}")
    return value


def _text(value: object, label: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{label} must be a nonempty exact string")
    return value


def _sha(value: object, label: str) -> str:
    return require_sha256(_text(value, label), field_name=label)


def _git(value: object, label: str) -> str:
    text = _text(value, label)
    if _GIT_OBJECT_RE.fullmatch(text) is None:
        raise ValueError(f"{label} must be a lowercase 40-hex Git object")
    return text


def _count(value: object, label: str) -> int:
    if type(value) is not int:
        raise TypeError(f"{label} must be an exact integer")
    return validate_json_count(value)


def _snapshot(value: object) -> object:
    return load_json_strict(canonical_json_bytes(value))


def _validate_source(value: object, label: str) -> dict[str, object]:
    source = _exact_object(value, {"commit", "tree"}, label)
    _git(source["commit"], f"{label}.commit")
    _git(source["tree"], f"{label}.tree")
    return source


def _validate_bound_fields(raw: dict[str, object]) -> None:
    manifest = _exact_object(raw["manifest"], {"path", "sha256"}, "manifest")
    path = _text(manifest["path"], "manifest.path")
    if path.startswith("/") or ".." in Path(path).parts:
        raise ValueError("manifest.path must be a safe repository-relative path")
    _sha(manifest["sha256"], "manifest.sha256")

    sources = _exact_object(
        raw["sources"],
        {"platform", "golden_overlay", "deployed_overlay"},
        "sources",
    )
    for name in ("platform", "golden_overlay", "deployed_overlay"):
        _validate_source(sources[name], f"sources.{name}")
    _sha(raw["upstream_convention_lock_sha256"], "upstream convention lock")

    identities = _exact_object(
        raw["identities"],
        {
            "request_sha256",
            "data_sha256",
            "instrument_sha256",
            "generation_sha256",
            "catalog_sha256",
            "trace_sha256",
            "comparison_sha256",
        },
        "identities",
    )
    for name, value in identities.items():
        _sha(value, f"identities.{name}")

    window = _exact_object(
        raw["resolved_window"],
        {"schema_version", "start_utc", "end_exclusive_utc", "sha256"},
        "resolved_window",
    )
    if window["schema_version"] != "nt-v4-validation-resolved-window/v1":
        raise ValueError("invalid resolved-window schema_version")
    start_text = require_canonical_utc_timestamp(
        _text(window["start_utc"], "window start")
    )
    end_text = require_canonical_utc_timestamp(
        _text(window["end_exclusive_utc"], "window end")
    )
    if start_text != shift_canonical_utc_calendar_months(end_text, -12):
        raise ValueError(
            "qualification resolved window must be exactly one calendar year"
        )
    _sha(window["sha256"], "resolved_window.sha256")

    universe = _exact_object(raw["universe"], {"sha256", "count"}, "universe")
    _sha(universe["sha256"], "universe.sha256")
    if _count(universe["count"], "universe.count") <= 0:
        raise ValueError("universe.count must be positive")

    disk = _exact_object(
        raw["disk"],
        {
            "current_free_bytes",
            "projected_free_after_bytes",
            "minimum_free_after_bytes",
        },
        "disk",
    )
    current = _count(disk["current_free_bytes"], "disk.current_free_bytes")
    projected = _count(
        disk["projected_free_after_bytes"],
        "disk.projected_free_after_bytes",
    )
    minimum = _count(
        disk["minimum_free_after_bytes"],
        "disk.minimum_free_after_bytes",
    )
    if minimum < 25_000_000_000 or projected < minimum or current < projected:
        raise ValueError("disk measurements do not preserve the inherited floor")


def _validate_children(value: object) -> None:
    if type(value) is not list:
        raise TypeError("children must be an exact list")
    names: list[str] = []
    for index, item in enumerate(value):
        child = _exact_object(
            item,
            {"name", "outcome_code", "succeeded"},
            f"children[{index}]",
        )
        name = _text(child["name"], f"children[{index}].name")
        names.append(name)
        outcome = child["outcome_code"]
        succeeded = child["succeeded"]
        if type(outcome) is not int or type(succeeded) is not bool:
            raise TypeError("child outcome and succeeded fields must be exact")
        try:
            code = OutcomeCode(outcome)
        except ValueError as exc:
            raise ValueError("child outcome code is unknown") from exc
        if succeeded is not (code is OutcomeCode.SUCCESS):
            raise ValueError("child outcome and succeeded fields are inconsistent")
        if code is not OutcomeCode.SUCCESS:
            raise ValueError(f"required child failed: {name}")
    if tuple(names) != REQUIRED_CHILDREN:
        raise ValueError("required child evidence is missing, duplicated, or reordered")


_RUN_FIELDS = {
    "schema_version",
    "gate_name",
    "operator_identity",
    "run_completed_at_utc",
    "data_classification",
    "fixture_only",
    "generation_root",
    "manifest",
    "sources",
    "upstream_convention_lock_sha256",
    "identities",
    "resolved_window",
    "universe",
    "disk",
    "children",
}


def _validate_run_input(value: object) -> dict[str, object]:
    raw = _exact_object(value, _RUN_FIELDS, "qualification run input")
    if raw["schema_version"] != RUN_INPUT_SCHEMA:
        raise ValueError("invalid qualification run-input schema_version")
    if raw["gate_name"] != GATE_NAME:
        raise ValueError("qualification gate name mismatch")
    _text(raw["operator_identity"], "operator_identity")
    require_canonical_utc_timestamp(
        _text(raw["run_completed_at_utc"], "run_completed_at_utc")
    )
    if raw["data_classification"] != "external_public_p1y":
        raise ValueError("data_classification must be external_public_p1y")
    if type(raw["fixture_only"]) is not bool:
        raise TypeError("fixture_only must be an exact boolean")
    if raw["fixture_only"]:
        raise ValueError("fixture-only input cannot enter external qualification")
    root = Path(_text(raw["generation_root"], "generation_root"))
    if not root.is_absolute():
        raise ValueError("generation_root must be absolute")
    _validate_bound_fields(raw)
    _validate_children(raw["children"])
    snapshot = _snapshot(raw)
    assert type(snapshot) is dict
    return snapshot


def build_candidate(value: object) -> dict[str, object]:
    """Build a non-terminal candidate; this function never claims B.1 success."""

    raw = _validate_run_input(value)
    return {
        "schema_version": CANDIDATE_SCHEMA,
        "gate_name": GATE_NAME,
        "status": "candidate_unreviewed",
        "outcome_code": int(OutcomeCode.SUCCESS),
        "operator_identity": raw["operator_identity"],
        "run_completed_at_utc": raw["run_completed_at_utc"],
        "data_classification": raw["data_classification"],
        "fixture_only": raw["fixture_only"],
        "generation_root": raw["generation_root"],
        "manifest": raw["manifest"],
        "sources": raw["sources"],
        "upstream_convention_lock_sha256": raw["upstream_convention_lock_sha256"],
        "identities": raw["identities"],
        "resolved_window": raw["resolved_window"],
        "universe": raw["universe"],
        "disk": raw["disk"],
        "children": raw["children"],
    }


_CANDIDATE_FIELDS = (_RUN_FIELDS - {"schema_version"}) | {
    "schema_version",
    "status",
    "outcome_code",
}


def _validate_candidate(value: object) -> dict[str, object]:
    raw = _exact_object(value, _CANDIDATE_FIELDS, "qualification candidate")
    if raw["schema_version"] != CANDIDATE_SCHEMA:
        raise ValueError("invalid qualification candidate schema_version")
    if raw["gate_name"] != GATE_NAME or raw["status"] != "candidate_unreviewed":
        raise ValueError("candidate is not the unreviewed named gate")
    if raw["outcome_code"] != int(OutcomeCode.SUCCESS):
        raise ValueError("candidate child outcome is not successful")
    equivalent = dict(raw)
    equivalent["schema_version"] = RUN_INPUT_SCHEMA
    equivalent.pop("status")
    equivalent.pop("outcome_code")
    _validate_run_input(equivalent)
    snapshot = _snapshot(raw)
    assert type(snapshot) is dict
    return snapshot


_REVIEW_FIELDS = {
    "schema_version",
    "gate_name",
    "candidate_sha256",
    "reviewer_identity",
    "reviewer_source_identity",
    "independence_basis",
    "verdict",
    "completed_at_utc",
    "review_record_sha256",
}


def _validate_review(
    value: object,
    *,
    candidate_sha256: str,
    operator_identity: str,
) -> dict[str, object]:
    raw = _exact_object(value, _REVIEW_FIELDS, "independent review")
    if raw["schema_version"] != REVIEW_SCHEMA:
        raise ValueError("invalid independent-review schema_version")
    if raw["gate_name"] != GATE_NAME:
        raise ValueError("independent-review gate name mismatch")
    if _sha(raw["candidate_sha256"], "candidate SHA-256") != candidate_sha256:
        raise ValueError("candidate SHA-256 hash mismatch")
    reviewer = _text(raw["reviewer_identity"], "reviewer_identity")
    if reviewer == operator_identity:
        raise ValueError("self review is not independent")
    _text(raw["reviewer_source_identity"], "reviewer_source_identity")
    _text(raw["independence_basis"], "independence_basis")
    if raw["verdict"] != "READY":
        raise ValueError("independent review verdict must be exactly READY")
    require_canonical_utc_timestamp(
        _text(raw["completed_at_utc"], "review completed_at_utc")
    )
    _sha(raw["review_record_sha256"], "review_record_sha256")
    snapshot = _snapshot(raw)
    assert type(snapshot) is dict
    return snapshot


_FINAL_FIELDS = {
    "schema_version",
    "gate_name",
    "status",
    "outcome_code",
    "candidate_sha256",
    "review_sha256",
    "operator_identity",
    "run_completed_at_utc",
    "data_classification",
    "fixture_only",
    "generation_root",
    "manifest",
    "sources",
    "upstream_convention_lock_sha256",
    "identities",
    "resolved_window",
    "universe",
    "disk",
    "children",
    "review",
}


def seal_reviewed(candidate_bytes: bytes, review_bytes: bytes) -> bytes:
    """Seal a candidate only after a distinct completed independent review."""

    if type(candidate_bytes) is not bytes or type(review_bytes) is not bytes:
        raise TypeError("candidate and review documents must be exact bytes")
    candidate_value = load_json_strict(candidate_bytes)
    review_value = load_json_strict(review_bytes)
    if canonical_json_bytes(candidate_value) != candidate_bytes:
        raise ValueError("candidate document must be canonical JSON")
    if canonical_json_bytes(review_value) != review_bytes:
        raise ValueError("review document must be canonical JSON")
    candidate = _validate_candidate(candidate_value)
    candidate_sha256 = hashlib.sha256(candidate_bytes).hexdigest()
    operator_identity = _text(candidate["operator_identity"], "operator_identity")
    review = _validate_review(
        review_value,
        candidate_sha256=candidate_sha256,
        operator_identity=operator_identity,
    )
    final = {
        "schema_version": FINAL_SCHEMA,
        "gate_name": GATE_NAME,
        "status": "reviewed_success",
        "outcome_code": int(OutcomeCode.SUCCESS),
        "candidate_sha256": candidate_sha256,
        "review_sha256": hashlib.sha256(review_bytes).hexdigest(),
        "operator_identity": candidate["operator_identity"],
        "run_completed_at_utc": candidate["run_completed_at_utc"],
        "data_classification": candidate["data_classification"],
        "fixture_only": candidate["fixture_only"],
        "generation_root": candidate["generation_root"],
        "manifest": candidate["manifest"],
        "sources": candidate["sources"],
        "upstream_convention_lock_sha256": candidate["upstream_convention_lock_sha256"],
        "identities": candidate["identities"],
        "resolved_window": candidate["resolved_window"],
        "universe": candidate["universe"],
        "disk": candidate["disk"],
        "children": candidate["children"],
        "review": {
            "reviewer_identity": review["reviewer_identity"],
            "reviewer_source_identity": review["reviewer_source_identity"],
            "independence_basis": review["independence_basis"],
            "verdict": review["verdict"],
            "completed_at_utc": review["completed_at_utc"],
            "review_record_sha256": review["review_record_sha256"],
        },
    }
    return canonical_json_bytes(final)


def external_evidence_satisfies_b1(
    evidence: object,
    *,
    candidate_bytes: bytes | None = None,
    review_bytes: bytes | None = None,
) -> bool:
    """Return true only for a recomputable reviewed result and both inputs."""

    if candidate_bytes is None or review_bytes is None:
        return False
    try:
        final = _exact_object(evidence, _FINAL_FIELDS, "reviewed result")
        expected = load_json_strict(seal_reviewed(candidate_bytes, review_bytes))
        return final == expected
    except (KeyError, TypeError, ValueError):
        return False


def _write_new(path: Path, body: bytes) -> None:
    if not path.is_absolute():
        path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(body)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("short evidence write")
            view = view[written:]
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="operation", required=True)
    run = subparsers.add_parser("run")
    run.add_argument("--input", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    seal = subparsers.add_parser("seal-reviewed")
    seal.add_argument("--candidate", type=Path, required=True)
    seal.add_argument("--review", type=Path, required=True)
    seal.add_argument("--output", type=Path, required=True)
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    output = sys.stdout if stdout is None else stdout
    error = sys.stderr if stderr is None else stderr
    try:
        args = build_parser().parse_args(argv)
        if args.operation == "run":
            if args.output.name != f"{GATE_NAME}.candidate.json":
                raise ValueError("candidate output must use the exact gate filename")
            source = load_json_strict(args.input.read_bytes())
            body = canonical_json_bytes(build_candidate(source))
            _write_new(args.output, body)
            output.write(f"candidate_sha256={hashlib.sha256(body).hexdigest()}\n")
            return int(OutcomeCode.SUCCESS)
        if args.output.name != f"{GATE_NAME}.reviewed.json":
            raise ValueError("reviewed output must use the exact gate filename")
        body = seal_reviewed(args.candidate.read_bytes(), args.review.read_bytes())
        _write_new(args.output, body)
        output.write(f"reviewed_result_sha256={hashlib.sha256(body).hexdigest()}\n")
        return int(OutcomeCode.SUCCESS)
    except (FileExistsError, FileNotFoundError, KeyError, TypeError, ValueError) as exc:
        error.write(f"qualification evidence rejected: {exc}\n")
        return int(OutcomeCode.SIMULATION_COMPARISON_MISMATCH)
    except Exception as exc:  # pragma: no cover - final fail-closed boundary
        error.write(f"internal error: {type(exc).__name__}: {exc}\n")
        return int(OutcomeCode.INTERNAL_ERROR)


if __name__ == "__main__":
    raise SystemExit(main())

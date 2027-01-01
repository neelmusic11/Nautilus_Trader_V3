from __future__ import annotations

import copy
import hashlib
import importlib
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import re
from types import ModuleType

import pytest
import yaml

from ntv4.validation.canonical import MAX_JSON_COUNT, canonical_json_bytes


REPO = Path(__file__).resolve().parents[3]
CHECKED_PROFILE = REPO / "config/v4/validation/storage/ntv3-observed-v1.yaml"


def _profile_payload() -> dict[str, object]:
    payload: dict[str, object] = {
        "creation": {
            "command": "python3 -m pytest -q tests/fixture.py",
            "dependencies": [
                {"name": "cpython", "version": "3.12.3"},
                {"name": "pyyaml", "version": "6.0.1"},
            ],
            "platform_commit": "a" * 40,
        },
        "evidence": [
            {
                "path": ".git/evidence/c.txt",
                "provenance": {"kind": "git_common_dir"},
                "sha256": "3" * 64,
            },
            {
                "path": "docs/a.md",
                "provenance": {"kind": "working_tree"},
                "sha256": "1" * 64,
            },
            {
                "path": "docs/b.md",
                "provenance": {
                    "blob": "b" * 40,
                    "commit": "c" * 40,
                    "kind": "git_blob",
                },
                "sha256": "2" * 64,
            },
        ],
        "fixed_evidence": {
            "components": [
                {"bytes": 200, "component_id": "comparison"},
                {"bytes": 100, "component_id": "metadata"},
            ],
            "total_bytes": 300,
        },
        "planning_margin": {"denominator": 10, "numerator": 13},
        "profile_id": "fixture-observed-v1",
        "retained_market_data": {
            "materialization_count": 3,
            "row_observation": {
                "observed_bytes": 800,
                "observed_rows": 4,
                "retained_bytes_per_row": {"denominator": 1, "numerator": 200},
                "rounding": "ceiling",
            },
        },
        "schema_version": "nt-v4-storage-observation-profile/v1",
        "trace": {
            "canonical_bytes_per_evaluation": {
                "mean": {"denominator": 1, "numerator": 12},
                "observations_bytes": [10, 12, 14],
            },
            "comparison_observation": {
                "canonical_bytes": 1000,
                "compressed_bytes": 200,
            },
            "deterministic_compression": {
                "canonical_bytes": 100,
                "compressed_bytes": 25,
                "identity": "gzip-level-9-mtime-0",
                "ratio": {"denominator": 4, "numerator": 1},
            },
        },
    }
    return _resign(payload)


def _resign(payload: dict[str, object]) -> dict[str, object]:
    payload.pop("canonical_sha256", None)
    payload["canonical_sha256"] = hashlib.sha256(
        canonical_json_bytes(payload)
    ).hexdigest()
    return payload


def _write_profile(root: Path, payload: dict[str, object]) -> tuple[Path, str]:
    path = root / "profile.yaml"
    body = yaml.safe_dump(
        payload,
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=True,
        width=4096,
    ).encode("utf-8")
    path.write_bytes(body)
    return path, hashlib.sha256(body).hexdigest()


def _binding(
    storage: object,
    file_sha256: str,
    payload: dict[str, object] | None = None,
):
    payload = payload or _profile_payload()
    return storage.StorageProfileBinding(
        path="profile.yaml",
        sha256=file_sha256,
        profile_id=payload["profile_id"],
        canonical_sha256=payload["canonical_sha256"],
    )


def _load_payload(storage: object, tmp_path: Path, payload: dict[str, object]):
    path, file_sha256 = _write_profile(tmp_path, payload)
    return storage.load_storage_profile(
        path,
        root=tmp_path,
        binding=_binding(storage, file_sha256, payload),
    )


def _load_calibration_fixture_module(name: str, path: Path) -> ModuleType:
    spec = spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"unable to load calibration fixture module: {path}")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_exact_ratio_preserves_positive_integer_terms() -> None:
    storage = importlib.import_module("ntv4.validation.storage")

    ratio = storage.ExactRatio(numerator=13, denominator=10)

    assert ratio.numerator == 13
    assert ratio.denominator == 10


@pytest.mark.parametrize(
    ("numerator", "denominator", "error"),
    [
        (1.0, 1, TypeError),
        (1, 1.0, TypeError),
        (True, 1, TypeError),
        (1, False, TypeError),
        (0, 1, ValueError),
        (-1, 1, ValueError),
        (1, 0, ValueError),
        (1, -1, ValueError),
        ((1 << 64), 1, OverflowError),
        (1, (1 << 64), OverflowError),
        (2, 2, ValueError),
    ],
)
def test_exact_ratio_rejects_noncanonical_terms(
    numerator: object,
    denominator: object,
    error: type[Exception],
) -> None:
    storage = importlib.import_module("ntv4.validation.storage")

    with pytest.raises(error):
        storage.ExactRatio(numerator=numerator, denominator=denominator)


def test_checked_unsigned_arithmetic_fails_closed_on_overflow() -> None:
    storage = importlib.import_module("ntv4.validation.storage")

    assert storage.checked_add_u64(20, 22) == 42
    assert storage.checked_mul_u64(6, 7) == 42
    assert storage.checked_ceil_ratio_u64(5, storage.ExactRatio(3, 2)) == 8
    with pytest.raises(OverflowError):
        storage.checked_add_u64(storage.MAX_U64, 1)
    with pytest.raises(OverflowError):
        storage.checked_mul_u64(storage.MAX_U64, 2)
    with pytest.raises(OverflowError):
        storage.checked_ceil_ratio_u64(
            storage.MAX_U64,
            storage.ExactRatio(storage.MAX_U64, 1),
        )


def test_loads_exact_source_bound_storage_profile(tmp_path: Path) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    path, file_sha256 = _write_profile(tmp_path, _profile_payload())

    profile = storage.load_storage_profile(
        path,
        root=tmp_path,
        binding=_binding(storage, file_sha256, _profile_payload()),
    )

    assert profile.profile_id == "fixture-observed-v1"
    assert profile.retained_bytes_per_row == storage.ExactRatio(200, 1)
    assert profile.retained_materialization_count == 3
    assert profile.canonical_trace_bytes_per_evaluation == storage.ExactRatio(12, 1)
    assert profile.compression_ratio == storage.ExactRatio(1, 4)
    assert profile.planning_margin == storage.ExactRatio(13, 10)
    assert profile.fixed_evidence_bytes == 300
    assert tuple(item.path for item in profile.evidence) == (
        ".git/evidence/c.txt",
        "docs/a.md",
        "docs/b.md",
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value.__setitem__("unexpected", 1),
        lambda value: value["planning_margin"].__setitem__("unit", "percent"),
        lambda value: value["retained_market_data"].__setitem__("materializations", 3),
        lambda value: value["trace"]["deterministic_compression"].__setitem__(
            "compressed_size", 25
        ),
    ],
)
def test_profile_rejects_unknown_or_ambiguous_fields(
    tmp_path: Path,
    mutate,
) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    payload = _profile_payload()
    mutate(payload)
    _resign(payload)

    with pytest.raises(ValueError, match="unknown|missing|field|schema"):
        _load_payload(storage, tmp_path, payload)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value.__setitem__("evidence", []),
        lambda value: value["evidence"].append(copy.deepcopy(value["evidence"][0])),
        lambda value: value["evidence"].reverse(),
        lambda value: value["evidence"][0].__setitem__(
            "provenance", {"kind": "unknown"}
        ),
        lambda value: value["evidence"][1].__setitem__(
            "provenance", {"commit": "c" * 40, "kind": "git_blob"}
        ),
    ],
)
def test_profile_rejects_missing_duplicate_or_malformed_evidence(
    tmp_path: Path,
    mutate,
) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    payload = _profile_payload()
    mutate(payload)
    _resign(payload)

    with pytest.raises(ValueError, match="evidence|provenance|canonical"):
        _load_payload(storage, tmp_path, payload)


def test_profile_accepts_exact_tracked_copy_provenance(tmp_path: Path) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    payload = _profile_payload()
    payload["evidence"][0]["provenance"] = {
        "kind": "tracked_copy",
        "original_kind": "git_common_dir",
        "tracked_path": "config/evidence/storage.txt",
    }
    _resign(payload)

    profile = _load_payload(storage, tmp_path, payload)

    assert profile.evidence[0].path == ".git/evidence/c.txt"
    assert profile.evidence[0].provenance_kind == "tracked_copy"
    assert profile.evidence[0].original_kind == "git_common_dir"
    assert profile.evidence[0].tracked_path == "config/evidence/storage.txt"


@pytest.mark.parametrize(
    "provenance",
    [
        {
            "extra": True,
            "kind": "tracked_copy",
            "original_kind": "git_common_dir",
            "tracked_path": "config/evidence/storage.txt",
        },
        {
            "kind": "tracked_copy",
            "original_kind": "git_common_dir",
            "tracked_path": "/absolute/storage.txt",
        },
        {
            "kind": "tracked_copy",
            "original_kind": "working_tree",
            "tracked_path": "config/evidence/storage.txt",
        },
        {
            "kind": "tracked_copy",
            "original_kind": "git_common_dir",
        },
    ],
)
def test_profile_rejects_malformed_tracked_copy_provenance(
    tmp_path: Path,
    provenance: dict[str, object],
) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    payload = _profile_payload()
    payload["evidence"][0]["provenance"] = provenance
    _resign(payload)

    with pytest.raises((TypeError, ValueError), match="evidence|provenance|path"):
        _load_payload(storage, tmp_path, payload)


def test_profile_rejects_floats_and_boolean_integers(tmp_path: Path) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    for value in (3.0, True):
        payload = _profile_payload()
        payload["retained_market_data"]["materialization_count"] = value
        if type(value) is bool:
            _resign(payload)
        path, file_sha256 = _write_profile(tmp_path, payload)
        with pytest.raises((TypeError, ValueError)):
            storage.load_storage_profile(
                path,
                root=tmp_path,
                binding=_binding(storage, file_sha256, payload),
            )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value["retained_market_data"]["row_observation"].__setitem__(
            "retained_bytes_per_row", {"denominator": 1, "numerator": 201}
        ),
        lambda value: value["trace"]["canonical_bytes_per_evaluation"].__setitem__(
            "mean", {"denominator": 1, "numerator": 13}
        ),
        lambda value: value["trace"]["deterministic_compression"].__setitem__(
            "ratio", {"denominator": 3, "numerator": 1}
        ),
        lambda value: value["fixed_evidence"].__setitem__("total_bytes", 301),
    ],
)
def test_profile_rejects_inconsistent_observation_arithmetic(
    tmp_path: Path,
    mutate,
) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    payload = _profile_payload()
    mutate(payload)
    _resign(payload)

    with pytest.raises(ValueError, match="arithmetic|mean|ratio|total|row"):
        _load_payload(storage, tmp_path, payload)


def test_profile_rejects_arithmetic_overflow(tmp_path: Path) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    payload = _profile_payload()
    payload["trace"]["canonical_bytes_per_evaluation"] = {
        "mean": {"denominator": 1, "numerator": MAX_JSON_COUNT},
        "observations_bytes": [MAX_JSON_COUNT] * 2051,
    }
    _resign(payload)

    with pytest.raises(OverflowError):
        _load_payload(storage, tmp_path, payload)


def test_profile_rejects_duplicate_keys_and_yaml_aliases(tmp_path: Path) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    payload = _profile_payload()
    path, _ = _write_profile(tmp_path, payload)
    for suffix in (
        "profile_id: duplicate\n",
        "alias_probe: &probe [value]\nalias_copy: *probe\n",
    ):
        body = path.read_bytes() + suffix.encode("utf-8")
        path.write_bytes(body)
        binding = storage.StorageProfileBinding(
            path="profile.yaml",
            sha256=hashlib.sha256(body).hexdigest(),
            profile_id=payload["profile_id"],
            canonical_sha256=payload["canonical_sha256"],
        )
        with pytest.raises(ValueError, match="duplicate|alias|anchor|YAML"):
            storage.load_storage_profile(path, root=tmp_path, binding=binding)
        path, _ = _write_profile(tmp_path, payload)


def test_profile_requires_canonical_yaml_serialization(tmp_path: Path) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    payload = _profile_payload()
    path = tmp_path / "profile.yaml"
    body = yaml.safe_dump(payload, sort_keys=False).encode("utf-8")
    path.write_bytes(body)

    with pytest.raises(ValueError, match="canonical"):
        storage.load_storage_profile(
            path,
            root=tmp_path,
            binding=_binding(storage, hashlib.sha256(body).hexdigest(), payload),
        )


def test_profile_rejects_missing_or_changed_binding(tmp_path: Path) -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    payload = _profile_payload()
    path, file_sha256 = _write_profile(tmp_path, payload)
    (tmp_path / "other.yaml").write_bytes(path.read_bytes())

    with pytest.raises(TypeError, match="binding"):
        storage.load_storage_profile(path, root=tmp_path, binding=None)
    with pytest.raises(ValueError, match="path|binding"):
        storage.load_storage_profile(
            path,
            root=tmp_path,
            binding=storage.StorageProfileBinding(
                path="other.yaml",
                sha256=file_sha256,
                profile_id=payload["profile_id"],
                canonical_sha256=payload["canonical_sha256"],
            ),
        )
    with pytest.raises(ValueError, match="sha256"):
        storage.load_storage_profile(
            path,
            root=tmp_path,
            binding=storage.StorageProfileBinding(
                path="profile.yaml",
                sha256="0" * 64,
                profile_id=payload["profile_id"],
                canonical_sha256=payload["canonical_sha256"],
            ),
        )
    with pytest.raises(ValueError, match="ID|binding"):
        storage.load_storage_profile(
            path,
            root=tmp_path,
            binding=storage.StorageProfileBinding(
                path="profile.yaml",
                sha256=file_sha256,
                profile_id="changed-profile-v1",
                canonical_sha256=payload["canonical_sha256"],
            ),
        )
    with pytest.raises(ValueError, match="digest|bound"):
        storage.load_storage_profile(
            path,
            root=tmp_path,
            binding=storage.StorageProfileBinding(
                path="profile.yaml",
                sha256=file_sha256,
                profile_id=payload["profile_id"],
                canonical_sha256="0" * 64,
            ),
        )


def test_checked_profile_matches_approved_observations() -> None:
    storage = importlib.import_module("ntv4.validation.storage")
    body = CHECKED_PROFILE.read_bytes()
    payload = yaml.safe_load(body)
    profile = storage.load_storage_profile(
        CHECKED_PROFILE,
        root=REPO,
        binding=storage.StorageProfileBinding(
            path="config/v4/validation/storage/ntv3-observed-v1.yaml",
            sha256=hashlib.sha256(body).hexdigest(),
            profile_id="ntv3-observed-v1",
            canonical_sha256=payload["canonical_sha256"],
        ),
    )

    assert profile.retained_bytes_per_row == storage.ExactRatio(211, 1)
    assert profile.canonical_sha256 == (
        "01abc7c4c92135bb85635f6cfaffc4223511f1d97f04b391cab6e2cdfda9f892"
    )
    assert profile.retained_materialization_count == 3
    assert profile.canonical_trace_bytes_per_evaluation == storage.ExactRatio(76873, 2)
    assert profile.compression_ratio == storage.ExactRatio(4389, 41693)
    assert profile.planning_margin == storage.ExactRatio(13, 10)
    assert profile.fixed_evidence_bytes == 50_410
    assert [
        (item.path, item.sha256, item.provenance_kind) for item in profile.evidence
    ] == [
        (
            ".git/baseline-v2-evidence/20261123T053022Z-fbc45ab2e81c/storage.txt",
            "e20a5cbb6893962f0c654b25c1b009a1ff114d1390bb4a4cf0011bc68c42a8fb",
            "tracked_copy",
        ),
        (
            "config/v4/validation/s11.yaml",
            "3eb36eab38765cff02ccb7bea56374db7d00cb0fec3f90c85eaf6e6eb33ce143",
            "working_tree",
        ),
        (
            "docs/QUICKSTART.md",
            "c09c94a8ad298470609d9c40aea699c1e40eddd4d7a0116fcc6bf2dd0625e81c",
            "git_blob",
        ),
        (
            "docs/_artifacts/ws1-stage2-dryrun-2026-05-01.txt",
            "db787cbb52fc5d34c6657f8d77da450300adf6060d636297900c00b9a835ab49",
            "working_tree",
        ),
        (
            "docs/sys_docs/DATA_DOMAINS_P2.md",
            "fcacb1afec213212f2e4d4b9ec2f06692c37cc1e3b82e4de22e4232638165993",
            "working_tree",
        ),
        (
            "docs/sys_docs/STORAGE_TIERING.md",
            "d192ad9c7610558fc945c67f2843a75ec82c69b85bc07727056debf77132ed06",
            "working_tree",
        ),
        (
            "ntv4/validation/comparison.py",
            "a4173a98bf8837beddd3ae534684d946fefaea1e5eb8542158f057b20c5cd4a1",
            "working_tree",
        ),
        (
            "ntv4/validation/publication.py",
            "9f299f9ed54ccb956000a209f70e40c8fcd8c2786a167f4033de389d8b506d49",
            "working_tree",
        ),
        (
            "ntv4/validation/simulation.py",
            "eccd3b8c735adbe4a6566fcbf4a7380e91e9b507cfc1b52fdbc4a22f670cbcb3",
            "working_tree",
        ),
        (
            "ntv4/validation/trace.py",
            "6d3a59925b2021de16eb264ffcada70fe80a436b2921a1450616a266df9b29dd",
            "working_tree",
        ),
        (
            "tests/v4/m2b/fixtures/s11_positive_hashes.json",
            "b71cabefc35983d83f914dff882a928fd08fb3bcd86a31222ecd6d24f72e111f",
            "working_tree",
        ),
        (
            "tests/v4/m2b/test_deployed_delta_report.py",
            "d4d4618f4a7cab4b72f7384b6a9935a6bfbdd0054ddd8aa49193280e55009817",
            "working_tree",
        ),
        (
            "tests/v4/m2b/test_deployed_delta_streaming.py",
            "9c671abe086a92d765623c740a754876002c8de4f32ad8f82b8c9db4f27fbc62",
            "working_tree",
        ),
        (
            "tests/v4/m2b/test_publication.py",
            "ffa5dafdfae3db85a09b8686963297825edc448003995b932e50787dee2b13b2",
            "working_tree",
        ),
        (
            "tests/v4/m2b/test_simulation_s11.py",
            "8e07d7675319bd97b07b57b417de04f4a6e2d674f538174f2fa0c002425ca7a5",
            "working_tree",
        ),
    ]
    assert profile.evidence[0].original_kind == "git_common_dir"
    assert profile.evidence[0].tracked_path == (
        "config/v4/validation/storage/evidence/ntv3-baseline-v2-storage.txt"
    )


def test_checked_profile_fixture_calibration(tmp_path: Path) -> None:
    comparison_fixture = _load_calibration_fixture_module(
        "_task6_comparison_calibration_fixture",
        REPO / "tests/v4/m2b/test_deployed_delta_streaming.py",
    )
    comparison_totals: dict[int, int] = {}
    for segment_count in (1, 2, 8):
        baseline = comparison_fixture._projection(
            "1",
            slots=15,
            segment_count=segment_count,
        )
        deployed = comparison_fixture._projection(
            "2",
            slots=10,
            segment_count=segment_count,
        )
        report = comparison_fixture.comparison.build_bounded_deployed_comparison(
            expected_contract=comparison_fixture.PROJECTION_CONTRACT,
            baseline=baseline,
            deployed=deployed,
        )
        assert len(baseline.canonical_bytes) == 2_359
        assert len(deployed.canonical_bytes) == 2_345
        assert len(report.canonical_bytes) == 36_221
        assert report.to_dict()["field_count"] == 44
        comparison_totals[segment_count] = (
            len(baseline.canonical_bytes)
            + len(deployed.canonical_bytes)
            + len(report.canonical_bytes)
        )
    assert comparison_totals == {1: 40_925, 2: 40_925, 8: 40_925}

    publication_fixture = _load_calibration_fixture_module(
        "_task6_publication_calibration_fixture",
        REPO / "tests/v4/m2b/test_publication.py",
    )
    publication = publication_fixture._module()
    published = publication_fixture._fill_and_publish(
        publication.GenerationPublisher(tmp_path),
        run_id="task",
    )
    generation_root = tmp_path / "generations" / published.generation_id
    publication_generation_bytes = sum(
        path.stat().st_size
        for path in generation_root.rglob("*")
        if path.is_file() and path.name != "COMMITTED.json"
    )
    source_bytes = sum(
        (generation_root / capability / "sha256" / hashlib.sha256(body).hexdigest())
        .stat()
        .st_size
        for capability, body in (("raw", b"raw-archive"), ("rest", b"[]"))
    )
    retained_market_bytes = (
        (generation_root / "catalog/bars/rows.framed").stat().st_size
    )
    trace_bytes = (generation_root / "trace/events/part-000.jsonl").stat().st_size
    fixed_residual_bytes = publication_generation_bytes - (
        source_bytes + retained_market_bytes + trace_bytes
    )

    assert publication_generation_bytes == 9_994
    assert source_bytes == 13
    assert retained_market_bytes == 476
    assert trace_bytes == 20
    assert fixed_residual_bytes == 9_485

    payload = yaml.safe_load(CHECKED_PROFILE.read_bytes())
    assert payload["creation"] == {
        "command": (
            "PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest "
            "-p no:cacheprovider -q "
            "tests/v4/m2b/test_storage_profile.py::"
            "test_checked_profile_fixture_calibration"
        ),
        "dependencies": [
            {"name": "cpython", "version": "3.12.3"},
            {"name": "glibc", "version": "2.39"},
            {"name": "linux", "version": "7.0.0-44-generic x86_64"},
            {"name": "pytest", "version": "9.0.2"},
            {"name": "pyyaml", "version": "6.0.1"},
            {"name": "zlib", "version": "1.3"},
        ],
        "platform_commit": "de1c7b819c5d6c8f8991af82d744409dd7cef337",
    }
    assert payload["fixed_evidence"] == {
        "components": [
            {"bytes": 40_925, "component_id": "bounded_comparison_projection"},
            {"bytes": 9_485, "component_id": "metadata_and_receipts"},
        ],
        "total_bytes": 50_410,
    }


def test_checked_profile_binds_v4_measurement_inputs() -> None:
    payload = yaml.safe_load(CHECKED_PROFILE.read_bytes())
    observed = {item["path"]: item["sha256"] for item in payload["evidence"]}
    required = {
        "config/v4/validation/s11.yaml": (
            "3eb36eab38765cff02ccb7bea56374db7d00cb0fec3f90c85eaf6e6eb33ce143"
        ),
        "ntv4/validation/comparison.py": (
            "a4173a98bf8837beddd3ae534684d946fefaea1e5eb8542158f057b20c5cd4a1"
        ),
        "ntv4/validation/publication.py": (
            "9f299f9ed54ccb956000a209f70e40c8fcd8c2786a167f4033de389d8b506d49"
        ),
        "ntv4/validation/simulation.py": (
            "eccd3b8c735adbe4a6566fcbf4a7380e91e9b507cfc1b52fdbc4a22f670cbcb3"
        ),
        "ntv4/validation/trace.py": (
            "6d3a59925b2021de16eb264ffcada70fe80a436b2921a1450616a266df9b29dd"
        ),
        "tests/v4/m2b/fixtures/s11_positive_hashes.json": (
            "b71cabefc35983d83f914dff882a928fd08fb3bcd86a31222ecd6d24f72e111f"
        ),
        "tests/v4/m2b/test_deployed_delta_report.py": (
            "d4d4618f4a7cab4b72f7384b6a9935a6bfbdd0054ddd8aa49193280e55009817"
        ),
        "tests/v4/m2b/test_deployed_delta_streaming.py": (
            "9c671abe086a92d765623c740a754876002c8de4f32ad8f82b8c9db4f27fbc62"
        ),
        "tests/v4/m2b/test_publication.py": (
            "ffa5dafdfae3db85a09b8686963297825edc448003995b932e50787dee2b13b2"
        ),
        "tests/v4/m2b/test_simulation_s11.py": (
            "8e07d7675319bd97b07b57b417de04f4a6e2d674f538174f2fa0c002425ca7a5"
        ),
    }

    assert {
        path: sha256
        for path, sha256 in required.items()
        if observed.get(path) != sha256
    } == {}
    assert {
        path: hashlib.sha256((REPO / path).read_bytes()).hexdigest()
        for path in required
    } == required


def test_storage_module_contains_no_profile_specific_constants_or_names() -> None:
    source = (REPO / "ntv4/validation/storage.py").read_text(encoding="utf-8")
    lowered = source.lower()

    for forbidden in (
        "s11",
        "binance",
        "btc",
        "usdt",
        "nt-v3",
        "5m",
        "1h",
        "211",
        "4389",
        "41693",
        "35927",
        "38043",
        "38039",
        "41737",
        "4632914",
        "208228",
        "40925",
        "9485",
        "50410",
    ):
        assert forbidden not in lowered
    assert re.search(r"\b20[0-9]{2}-[0-9]{2}-[0-9]{2}\b", source) is None

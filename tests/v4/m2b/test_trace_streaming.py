from __future__ import annotations

import gzip
import hashlib
import inspect
import io
from dataclasses import replace
from pathlib import Path

import pytest

import ntv4.validation.trace as trace_module
from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
from ntv4.validation.trace import TraceBuilder, trace_schemas_for_binding
from tests.v4.m2b.test_trace import (
    _append_fixture_trace,
    _binding,
    _observation,
)


def _stream_fixture(
    output_directory: Path,
    *,
    free_space_callback=None,
    minimum_free_bytes=None,
):
    binding = _binding()
    schemas = trace_schemas_for_binding(binding)
    writer = trace_module.StreamingTraceWriter(
        binding,
        schemas,
        output_directory=output_directory,
        segment_record_limit=1,
        free_space_callback=free_space_callback,
        minimum_free_bytes=minimum_free_bytes,
    )
    _append_fixture_trace(writer)
    return binding, schemas, writer.finalize()


def _gzip(document: bytes) -> bytes:
    target = io.BytesIO()
    with gzip.GzipFile(
        filename="",
        mode="wb",
        compresslevel=9,
        fileobj=target,
        mtime=0,
    ) as stream:
        stream.write(document)
    return target.getvalue()


def _write_manifest(output_directory: Path, raw: dict[str, object]) -> None:
    (output_directory / "manifest.json").write_bytes(canonical_json_bytes(raw))


def _rebind_limits(raw: dict[str, object]) -> None:
    limits = raw["limits"]
    assert isinstance(limits, dict)
    payload = {key: value for key, value in limits.items() if key != "sha256"}
    limits["sha256"] = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _replace_segment_with_document(
    output_directory: Path,
    raw: dict[str, object],
    index: int,
    document: bytes,
) -> None:
    segment = raw["segments"][index]
    old_path = output_directory / segment["file_name"]
    compressed = _gzip(document)
    compressed_sha256 = hashlib.sha256(compressed).hexdigest()
    file_name = f"{index:08d}-{compressed_sha256}.jsonl.gz"
    old_path.unlink()
    (output_directory / file_name).write_bytes(compressed)
    segment.update(
        {
            "file_name": file_name,
            "uncompressed_size": len(document),
            "uncompressed_sha256": hashlib.sha256(document).hexdigest(),
            "compressed_size": len(compressed),
            "compressed_sha256": compressed_sha256,
        }
    )


def test_streaming_trace_reconstructs_existing_canonical_artifact(tmp_path) -> None:
    assert hasattr(trace_module, "StreamingTraceWriter")
    assert hasattr(trace_module, "reconstruct_streaming_trace_artifact")
    streaming_trace_writer = trace_module.StreamingTraceWriter
    reconstruct_streaming_trace_artifact = (
        trace_module.reconstruct_streaming_trace_artifact
    )
    binding = _binding()
    schemas = trace_schemas_for_binding(binding)
    expected_builder = TraceBuilder(binding, schemas)
    _append_fixture_trace(expected_builder)
    expected = expected_builder.finalize()

    output_directory = tmp_path / "trace-generation"
    writer = streaming_trace_writer(
        binding,
        schemas,
        output_directory=output_directory,
        segment_record_limit=1,
    )
    _append_fixture_trace(writer)
    streamed = writer.finalize()

    reconstructed = reconstruct_streaming_trace_artifact(
        output_directory,
        binding=binding,
        schemas=schemas,
    )
    assert reconstructed.canonical_bytes == expected.canonical_bytes
    assert reconstructed.sha256 == expected.sha256
    assert streamed.manifest.canonical_trace_sha256 == expected.sha256
    assert streamed.manifest.record_count == expected.record_count == 3
    assert streamed.manifest.evaluation_count == 1
    assert len(streamed.manifest.segments) == 3

    raw = load_json_strict(streamed.manifest_bytes)
    assert raw == streamed.manifest.to_dict()
    assert raw["schema_version"] == ("nt-v4-validation-trace-stream-manifest/v1")
    assert raw["trace_artifact_schema_version"] == (
        "nt-v4-validation-trace-artifact/v1"
    )
    assert raw["trace_sequence_range"] == {"start": 0, "end_exclusive": 3}
    assert raw["compression"] == {
        "algorithm": "gzip",
        "compresslevel": 9,
        "member_format": "canonical-json-lines/v1",
        "mtime": 0,
        "original_filename": "",
    }
    for ordinal, segment in enumerate(streamed.manifest.segments):
        assert segment.ordinal == ordinal
        assert segment.trace_sequence_start == ordinal
        assert segment.trace_sequence_end_exclusive == ordinal + 1
        assert segment.file_name == (
            f"{ordinal:08d}-{segment.compressed_sha256}.jsonl.gz"
        )


@pytest.mark.parametrize(
    "mutation,match",
    (
        ("missing", "segment inventory"),
        ("duplicate", "segment ordinal|duplicate"),
        ("reordered", "segment ordinal"),
        ("truncated", "compressed size"),
        ("bit_tampered", "compressed SHA-256"),
        ("malformed", "segment record is malformed"),
    ),
)
def test_streaming_trace_rejects_segment_integrity_failures(
    tmp_path,
    mutation: str,
    match: str,
) -> None:
    output_directory = tmp_path / mutation
    binding, schemas, _ = _stream_fixture(output_directory)
    raw = load_json_strict((output_directory / "manifest.json").read_bytes())
    assert isinstance(raw, dict)
    segments = raw["segments"]
    assert isinstance(segments, list)

    if mutation == "missing":
        (output_directory / segments[1]["file_name"]).unlink()
    elif mutation == "duplicate":
        segments.append(dict(segments[0]))
        _write_manifest(output_directory, raw)
    elif mutation == "reordered":
        segments[0], segments[1] = segments[1], segments[0]
        _write_manifest(output_directory, raw)
    elif mutation == "truncated":
        path = output_directory / segments[0]["file_name"]
        path.write_bytes(path.read_bytes()[:-1])
    elif mutation == "bit_tampered":
        path = output_directory / segments[0]["file_name"]
        document = bytearray(path.read_bytes())
        document[-4] ^= 1
        path.write_bytes(bytes(document))
    else:
        _replace_segment_with_document(output_directory, raw, 0, b"{bad json}\n")
        _write_manifest(output_directory, raw)

    with pytest.raises((TypeError, ValueError), match=match):
        trace_module.reconstruct_streaming_trace_artifact(
            output_directory,
            binding=binding,
            schemas=schemas,
        )


@pytest.mark.parametrize(
    "field,match",
    (
        ("binding", "observation binding"),
        ("schema", "schema inventory"),
        ("record_count", "complete record count"),
        ("evaluation_count", "evaluation_count"),
        ("compression", "compression identity"),
        ("canonical_size", "canonical size"),
        ("canonical_sha256", "canonical SHA-256"),
    ),
)
def test_streaming_trace_rejects_manifest_binding_tampering(
    tmp_path,
    field: str,
    match: str,
) -> None:
    output_directory = tmp_path / field
    binding, schemas, _ = _stream_fixture(output_directory)
    raw = load_json_strict((output_directory / "manifest.json").read_bytes())
    assert isinstance(raw, dict)
    if field == "binding":
        raw["observation_binding_sha256"] = "0" * 64
    elif field == "schema":
        raw["trace_schemas"][0]["payload_schema_version"] = "fixture-signal/v2"
    elif field == "record_count":
        raw["record_count"] += 1
        raw["trace_sequence_range"]["end_exclusive"] += 1
    elif field == "evaluation_count":
        raw["evaluation_count"] += 1
    elif field == "compression":
        raw["compression"]["mtime"] = 1
    elif field == "canonical_size":
        raw["canonical_trace_size"] += 1
    else:
        raw["canonical_trace_sha256"] = "0" * 64
    _write_manifest(output_directory, raw)

    with pytest.raises(ValueError, match=match):
        trace_module.validate_streaming_trace_artifact(
            output_directory,
            binding=binding,
            schemas=schemas,
        )


def test_actor_stage_and_causal_validation_cross_segment_boundaries(tmp_path) -> None:
    binding = _binding()
    schemas = trace_schemas_for_binding(binding)

    duplicate_output = tmp_path / "duplicate-stage"
    duplicate = trace_module.StreamingTraceWriter(
        binding,
        schemas,
        output_directory=duplicate_output,
        segment_record_limit=1,
    )
    duplicate.append_actor_stage(
        _observation(0), ts_event_ns="1", ts_init_ns="1", scope="fixture"
    )
    with pytest.raises(ValueError, match="duplicate or out-of-order stage"):
        duplicate.append_actor_stage(
            replace(_observation(0), trace_sequence=1),
            ts_event_ns="1",
            ts_init_ns="1",
            scope="fixture",
        )
    assert not duplicate_output.exists()

    missing_output = tmp_path / "missing-stage"
    missing = trace_module.StreamingTraceWriter(
        binding,
        schemas,
        output_directory=missing_output,
        segment_record_limit=1,
    )
    missing.append_actor_stage(
        _observation(0), ts_event_ns="1", ts_init_ns="1", scope="fixture"
    )
    with pytest.raises(ValueError, match="missing actor stages"):
        missing.finalize()
    assert not missing_output.exists()

    causal_output = tmp_path / "unknown-causal"
    causal = trace_module.StreamingTraceWriter(
        binding,
        schemas,
        output_directory=causal_output,
        segment_record_limit=1,
    )
    for ordinal in range(2):
        causal.append_actor_stage(
            _observation(ordinal),
            ts_event_ns="1",
            ts_init_ns="1",
            scope="fixture",
        )
    with pytest.raises(ValueError, match="unknown causal_evaluation_id"):
        causal.append_lifecycle_event(
            record_type="order",
            ts_event_ns="1",
            ts_init_ns="1",
            scope="fixture",
            input_total_order_key=None,
            causation_id=None,
            payload_schema_version="nt-v4-order-event/v1",
            payload={"status": "rejected"},
            event_id="order:0",
            event_ordinal=0,
            causal_evaluation_id="evaluation:unknown",
        )
    assert not causal_output.exists()


def test_segment_boundary_floor_check_prevents_partial_generation(tmp_path) -> None:
    free_values = iter((10_000_000, 100))
    output_directory = tmp_path / "trace-generation"
    binding = _binding()
    schemas = trace_schemas_for_binding(binding)
    writer = trace_module.StreamingTraceWriter(
        binding,
        schemas,
        output_directory=output_directory,
        segment_record_limit=1,
        free_space_callback=lambda: next(free_values),
        minimum_free_bytes=100,
    )
    writer.append_actor_stage(
        _observation(0), ts_event_ns="1", ts_init_ns="1", scope="fixture"
    )
    with pytest.raises(RuntimeError, match="free-space floor"):
        writer.append_actor_stage(
            _observation(1), ts_event_ns="1", ts_init_ns="1", scope="fixture"
        )
    assert not output_directory.exists()
    assert list(tmp_path.glob(".trace-generation.staging-*")) == []


def test_identity_bound_segment_gate_audits_exact_manifest_before_each_write(
    tmp_path, monkeypatch
) -> None:
    task_root = tmp_path / "task-root"
    task_root.mkdir()
    free_values = iter((1_000_000, 999_000, 998_000))
    monkeypatch.setattr(
        trace_module,
        "_task_root_free_bytes",
        lambda _root, _identity: next(free_values),
    )
    gate = trace_module.TraceSegmentFloorGate(
        task_root=task_root,
        minimum_free_bytes=100,
        preflight_result_sha256="a" * 64,
        source_identity_sha256="b" * 64,
        data_identity_sha256="c" * 64,
    )
    output_directory = task_root / "trace-generation"
    binding = _binding()
    schemas = trace_schemas_for_binding(binding)
    writer = trace_module.StreamingTraceWriter(
        binding,
        schemas,
        output_directory=output_directory,
        segment_record_limit=1,
        segment_floor_gate=gate,
    )

    _append_fixture_trace(writer)
    artifact = writer.finalize()

    receipt = gate.to_dict()
    assert receipt["schema_version"] == "nt-v4-trace-segment-floor-gate/v1"
    assert receipt["preflight_result_sha256"] == "a" * 64
    assert receipt["source_identity_sha256"] == "b" * 64
    assert receipt["data_identity_sha256"] == "c" * 64
    assert receipt["minimum_free_bytes"] == "100"
    assert receipt["sealed"] is True
    assert len(receipt["measurements"]) == len(artifact.manifest.segments) == 3
    for measurement, segment in zip(
        receipt["measurements"], artifact.manifest.segments, strict=True
    ):
        assert measurement["ordinal"] == segment.ordinal
        assert measurement["compressed_size"] == str(segment.compressed_size)
        assert measurement["compressed_sha256"] == segment.compressed_sha256
        assert measurement["projected_free_after_bytes"] == str(
            int(measurement["current_free_bytes"]) - segment.compressed_size
        )


def test_identity_bound_segment_gate_rejects_lexical_parent_escape(tmp_path) -> None:
    task_root = tmp_path / "task-root"
    task_root.mkdir()
    (task_root / "nested").mkdir()
    (tmp_path / "outside").mkdir()
    gate = trace_module.TraceSegmentFloorGate(
        task_root=task_root,
        minimum_free_bytes=100,
        preflight_result_sha256="a" * 64,
        source_identity_sha256="b" * 64,
        data_identity_sha256="c" * 64,
    )

    with pytest.raises(ValueError, match="escape|task root|unsafe"):
        trace_module.StreamingTraceWriter(
            _binding(),
            trace_schemas_for_binding(_binding()),
            output_directory=task_root / "nested/../../outside/trace",
            segment_floor_gate=gate,
        )


def test_digest_only_repeat_matches_without_retaining_second_trace(tmp_path) -> None:
    assert hasattr(trace_module, "require_streaming_trace_repeat")
    binding, schemas, primary = _stream_fixture(tmp_path / "primary")
    repeat_writer = trace_module.StreamingTraceWriter(
        binding,
        schemas,
        output_directory=None,
        digest_only=True,
        segment_record_limit=1,
    )
    _append_fixture_trace(repeat_writer)
    repeat = repeat_writer.finalize()

    trace_module.require_streaming_trace_repeat(
        primary,
        repeat,
        primary_summary_sha256="a" * 64,
        repeat_summary_sha256="a" * 64,
    )
    assert repeat.output_directory is None
    assert repeat.manifest_bytes == primary.manifest_bytes
    assert {item.name for item in tmp_path.iterdir()} == {"primary"}

    with pytest.raises(ValueError, match="summary"):
        trace_module.require_streaming_trace_repeat(
            primary,
            repeat,
            primary_summary_sha256="a" * 64,
            repeat_summary_sha256="b" * 64,
        )


def test_bounded_validator_returns_manifest_without_reconstructing_trace(
    tmp_path,
) -> None:
    assert hasattr(trace_module, "validate_streaming_trace_artifact")
    binding, schemas, emitted = _stream_fixture(tmp_path / "primary")
    verified = trace_module.validate_streaming_trace_artifact(
        tmp_path / "primary",
        binding=binding,
        schemas=schemas,
    )
    assert verified.manifest == emitted.manifest
    assert verified.manifest_sha256 == emitted.manifest_sha256
    assert verified.output_directory == tmp_path / "primary"


def test_writer_retains_only_bounded_segment_state(tmp_path) -> None:
    binding = _binding()
    schemas = trace_schemas_for_binding(binding)
    writer = trace_module.StreamingTraceWriter(
        binding,
        schemas,
        output_directory=tmp_path / "primary",
        segment_record_limit=1,
    )
    assert not hasattr(writer, "_records")
    writer.append_actor_stage(
        _observation(0), ts_event_ns="1", ts_init_ns="1", scope="fixture"
    )
    assert len(writer._segment_buffer) == 0
    assert not hasattr(writer._validator, "_records")
    writer.append_actor_stage(
        _observation(1), ts_event_ns="1", ts_init_ns="1", scope="fixture"
    )
    writer.finalize()


def test_writer_enforces_segment_count_limit_before_state_grows(tmp_path) -> None:
    assert (
        "segment_count_limit"
        in inspect.signature(trace_module.StreamingTraceWriter).parameters
    )
    binding = _binding()
    schemas = trace_schemas_for_binding(binding)
    output_directory = tmp_path / "primary"
    writer = trace_module.StreamingTraceWriter(
        binding,
        schemas,
        output_directory=output_directory,
        segment_record_limit=1,
        segment_count_limit=2,
    )

    with pytest.raises(RuntimeError, match="segment count limit"):
        _append_fixture_trace(writer)

    assert len(writer._segments) == 2
    assert not output_directory.exists()
    assert list(tmp_path.glob(".primary.staging-*")) == []


def test_manifest_binds_configured_limits_and_supported_ceilings(tmp_path) -> None:
    required_constants = (
        "STREAMING_TRACE_MAX_MANIFEST_BYTES",
        "STREAMING_TRACE_MAX_SEGMENT_COUNT",
        "STREAMING_TRACE_MAX_SEGMENT_RECORDS",
        "STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES",
        "STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES",
        "STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES",
    )
    assert all(hasattr(trace_module, name) for name in required_constants)
    binding, schemas, artifact = _stream_fixture(tmp_path / "primary")
    raw = load_json_strict(artifact.manifest_bytes)
    assert isinstance(raw, dict)
    assert raw["limits"] == {
        "segment_count_limit": trace_module.STREAMING_TRACE_MAX_SEGMENT_COUNT,
        "segment_record_limit": 1,
        "segment_uncompressed_limit": 8 * 1024 * 1024,
        "supported_manifest_bytes": trace_module.STREAMING_TRACE_MAX_MANIFEST_BYTES,
        "supported_maximum_segment_count": (
            trace_module.STREAMING_TRACE_MAX_SEGMENT_COUNT
        ),
        "supported_maximum_segment_records": (
            trace_module.STREAMING_TRACE_MAX_SEGMENT_RECORDS
        ),
        "supported_segment_compressed_bytes": (
            trace_module.STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES
        ),
        "supported_segment_uncompressed_bytes": (
            trace_module.STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES
        ),
        "supported_reconstructed_trace_bytes": (
            trace_module.STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES
        ),
        "sha256": hashlib.sha256(
            canonical_json_bytes(
                {
                    "segment_count_limit": (
                        trace_module.STREAMING_TRACE_MAX_SEGMENT_COUNT
                    ),
                    "segment_record_limit": 1,
                    "segment_uncompressed_limit": 8 * 1024 * 1024,
                    "supported_manifest_bytes": (
                        trace_module.STREAMING_TRACE_MAX_MANIFEST_BYTES
                    ),
                    "supported_maximum_segment_count": (
                        trace_module.STREAMING_TRACE_MAX_SEGMENT_COUNT
                    ),
                    "supported_maximum_segment_records": (
                        trace_module.STREAMING_TRACE_MAX_SEGMENT_RECORDS
                    ),
                    "supported_segment_compressed_bytes": (
                        trace_module.STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES
                    ),
                    "supported_segment_uncompressed_bytes": (
                        trace_module.STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES
                    ),
                    "supported_reconstructed_trace_bytes": (
                        trace_module.STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES
                    ),
                }
            )
        ).hexdigest(),
    }
    verified = trace_module.validate_streaming_trace_artifact(
        tmp_path / "primary",
        binding=binding,
        schemas=schemas,
    )
    assert verified.manifest == artifact.manifest


@pytest.mark.parametrize(
    "field",
    (
        "segment_count_limit",
        "segment_record_limit",
        "segment_uncompressed_limit",
        "supported_manifest_bytes",
        "supported_maximum_segment_count",
        "supported_maximum_segment_records",
        "supported_segment_compressed_bytes",
        "supported_segment_uncompressed_bytes",
        "supported_reconstructed_trace_bytes",
    ),
)
def test_streaming_trace_rejects_limit_tampering(tmp_path, field: str) -> None:
    output_directory = tmp_path / field
    binding, schemas, _ = _stream_fixture(output_directory)
    raw = load_json_strict((output_directory / "manifest.json").read_bytes())
    assert isinstance(raw, dict)
    limits = raw["limits"]
    assert isinstance(limits, dict)
    limits[field] += 1
    _write_manifest(output_directory, raw)

    with pytest.raises(ValueError, match="limits"):
        trace_module.validate_streaming_trace_artifact(
            output_directory,
            binding=binding,
            schemas=schemas,
        )


def test_streaming_trace_rejects_rebound_segment_count_overflow(tmp_path) -> None:
    output_directory = tmp_path / "count-overflow"
    binding, schemas, _ = _stream_fixture(output_directory)
    raw = load_json_strict((output_directory / "manifest.json").read_bytes())
    assert isinstance(raw, dict)
    limits = raw["limits"]
    assert isinstance(limits, dict)

    limits["segment_count_limit"] = 2
    _rebind_limits(raw)
    _write_manifest(output_directory, raw)
    with pytest.raises(ValueError, match="segment count limit"):
        trace_module.validate_streaming_trace_artifact(
            output_directory,
            binding=binding,
            schemas=schemas,
        )


@pytest.mark.parametrize(
    "size_field,ceiling_name,match",
    (
        (
            "compressed_size",
            "STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES",
            "compressed size ceiling",
        ),
        (
            "uncompressed_size",
            "STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES",
            "uncompressed size ceiling",
        ),
    ),
)
def test_streaming_trace_rejects_segment_size_overflow(
    tmp_path,
    size_field: str,
    ceiling_name: str,
    match: str,
) -> None:
    output_directory = tmp_path / size_field
    binding, schemas, _ = _stream_fixture(output_directory)
    raw = load_json_strict((output_directory / "manifest.json").read_bytes())
    assert isinstance(raw, dict)
    segments = raw["segments"]
    assert isinstance(segments, list)
    segments[0][size_field] = getattr(trace_module, ceiling_name) + 1
    _write_manifest(output_directory, raw)
    with pytest.raises(ValueError, match=match):
        trace_module.validate_streaming_trace_artifact(
            output_directory,
            binding=binding,
            schemas=schemas,
        )


def test_verifier_rejects_oversized_manifest_before_parsing(
    tmp_path, monkeypatch
) -> None:
    output_directory = tmp_path / "oversized-manifest"
    output_directory.mkdir()
    monkeypatch.setattr(trace_module, "STREAMING_TRACE_MAX_MANIFEST_BYTES", 64)
    (output_directory / "manifest.json").write_bytes(b"x" * 65)

    with pytest.raises(ValueError, match="manifest byte ceiling"):
        trace_module.validate_streaming_trace_artifact(
            output_directory,
            binding=_binding(),
            schemas=trace_schemas_for_binding(_binding()),
        )


def test_verifier_streams_compressed_and_uncompressed_members(
    tmp_path, monkeypatch
) -> None:
    output_directory = tmp_path / "primary"
    binding, schemas, _ = _stream_fixture(output_directory)
    original_read_bytes = Path.read_bytes

    def reject_segment_read_bytes(path: Path) -> bytes:
        if path.name.endswith(".jsonl.gz"):
            pytest.fail("verifier must not read a whole compressed segment")
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", reject_segment_read_bytes)
    monkeypatch.setattr(
        gzip,
        "decompress",
        lambda _document: pytest.fail(
            "verifier must not decompress a whole segment in memory"
        ),
    )

    trace_module.validate_streaming_trace_artifact(
        output_directory,
        binding=binding,
        schemas=schemas,
    )

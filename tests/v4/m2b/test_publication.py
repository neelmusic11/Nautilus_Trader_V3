from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
import gc
import hashlib
import importlib
import os
from pathlib import Path
import shutil
import struct
from types import ModuleType
import weakref

import pytest

from ntv4.validation.canonical import canonical_json_bytes, load_json_strict


def _module() -> ModuleType:
    try:
        return importlib.import_module("ntv4.validation.publication")
    except ModuleNotFoundError as exc:
        pytest.fail(f"publication module is not implemented: {exc}")


def _request_lock_document() -> dict[str, object]:
    return {
        "schema_version": "nt-v4-validation-request-lock/v1",
        "strategy_adapter_id": "portable_strategy/v1",
        "provider_adapter_id": "fixture_public/v2",
        "source_binding_id": "fixture-binding:v1",
        "data_requirements_id": "a" * 64,
        "resolved_window": {
            "schema_version": "nt-v4-validation-resolved-window/v1",
            "mode": "explicit",
            "start_utc": "2026-01-01T00:00:00Z",
            "end_exclusive_utc": "2026-01-01T00:15:00Z",
            "start_ns": "1767225600000000000",
            "end_exclusive_ns": "1767226500000000000",
            "resolution_time_utc": "2026-01-02T00:00:00Z",
            "resolution_time_ns": "1767312000000000000",
            "settle_buffer_seconds": 0,
            "settled_through_ns": "1767312000000000000",
            "cutoff_alignment_ns": "900000000000",
            "lookback": None,
        },
        "settle_policy": {
            "end_policy": "last_fully_closed_bar",
            "settle_buffer_seconds": 0,
        },
        "acquisition_policy_ref": "fixture_archive_rest/v1",
        "normalization_schema_version": "nt-v4-validation-normalized-bar/v1",
    }


def _dataset_identity(
    request_lock_id: str,
    *,
    strategy_adapter_id: str = "portable_strategy/v1",
    provider_adapter_id: str = "fixture_public/v2",
    data_requirements_id: str = "a" * 64,
    opened: int = 1_767_225_600_000_000_000,
) -> object:
    dataset = importlib.import_module("ntv4.validation.dataset")
    normalization = importlib.import_module("ntv4.validation.normalization")
    duration = 900_000_000_000
    record = normalization.NormalizedBarRecord(
        bar=normalization.NormalizedBar(
            schema_version="nt-v4-validation-normalized-bar/v1",
            data_requirements_id=data_requirements_id,
            provider_adapter_id=provider_adapter_id,
            instrument_id="SOL-EUR.XEUR",
            venue="XEUR",
            market_type="spot",
            bar_interval_ns=str(duration),
            source_open_ns=str(opened),
            ts_event_ns=str(opened + duration),
            ts_init_ns=str(opened + duration),
            open="100",
            high="102",
            low="99.5",
            close="101.25",
            volume="3.5",
        ),
        provenance=normalization.BarProvenance(
            source_close_inclusive_ns=str(opened + duration - 1_000_000),
            source_unit_ns="1000000",
            source_artifact_id="fixture:publication",
            source_row_number=1,
        ),
    )
    return dataset.build_dataset_content(
        (record,),
        strategy_adapter_id=strategy_adapter_id,
        provider_adapter_id=provider_adapter_id,
        data_requirements_id=data_requirements_id,
        request_lock_id=request_lock_id,
        instrument_set_id="c" * 64,
    )


def _framed_catalog_bytes(dataset_content: object) -> bytes:
    document = dataset_content.document
    series = document["series"][0]
    opened = int(series["first_source_open_ns"])
    duration = int(series["bar_interval_ns"])
    row = {
        "schema_version": "nt-v4-validation-normalized-bar/v1",
        "data_requirements_id": document["data_requirements_id"],
        "provider_adapter_id": document["provider_adapter_id"],
        "instrument_id": series["instrument_id"],
        "venue": "XEUR",
        "market_type": "spot",
        "bar_interval_ns": str(duration),
        "source_open_ns": str(opened),
        "ts_event_ns": str(opened + duration),
        "ts_init_ns": str(opened + duration),
        "open": "100",
        "high": "102",
        "low": "99.5",
        "close": "101.25",
        "volume": "3.5",
    }
    body = canonical_json_bytes(row)
    return struct.pack(">Q", len(body)) + body


def _catalog_verifier_registry(
    publication: ModuleType,
    *,
    source_sha256: str = "f" * 64,
    after_verify: Callable[[int], None] | None = None,
) -> object:
    registry = importlib.import_module("ntv4.validation.registry")
    verify_calls = 0

    class FramedCatalogVerifier:
        verifier_id = "fixture_framed_catalog/v1"

        def verify(self, reader: object, dataset_content: object) -> object:
            nonlocal verify_calls
            digest = hashlib.sha256(b"nt-v4-validation-row-stream/v1\0")
            buffered = bytearray()
            rows = 0
            first_open: str | None = None
            last_open: str | None = None
            for chunk in reader.iter_chunks("bars/rows.framed", chunk_size=17):
                assert type(chunk) is bytes
                assert 0 < len(chunk) <= 17
                buffered.extend(chunk)
                while len(buffered) >= 8:
                    length = int.from_bytes(buffered[:8], "big")
                    if len(buffered) < 8 + length:
                        break
                    row = bytes(buffered[8 : 8 + length])
                    del buffered[: 8 + length]
                    parsed = load_json_strict(row)
                    assert canonical_json_bytes(parsed) == row
                    digest.update(length.to_bytes(8, "big"))
                    digest.update(row)
                    rows += 1
                    opened = parsed["source_open_ns"]
                    first_open = opened if first_open is None else first_open
                    last_open = opened
            if buffered:
                raise ValueError("truncated framed catalog row")
            expected = dataset_content.document["series"][0]
            result = publication.CatalogVerification(
                verifier_id=self.verifier_id,
                dataset_content_id=dataset_content.dataset_content_id,
                series=(
                    publication.VerifiedCatalogSeries(
                        instrument_id=expected["instrument_id"],
                        bar_interval_ns=expected["bar_interval_ns"],
                        row_count=rows,
                        first_source_open_ns=first_open,
                        last_source_open_ns=last_open,
                        row_stream_sha256=digest.hexdigest(),
                    ),
                ),
            )
            verify_calls += 1
            if after_verify is not None:
                after_verify(verify_calls)
            return result

    verifier = FramedCatalogVerifier()
    return registry.ReviewedRegistry(
        (
            registry.FactoryRegistration(
                registry_id=verifier.verifier_id,
                source_lock=registry.SourceLock(
                    "fixture-verifier.py",
                    source_sha256,
                ),
                factory=lambda: verifier,
            ),
        )
    )


def _receipt_provenance(
    *,
    configuration_reference: dict[str, object],
    retrievals: list[dict[str, object]],
) -> dict[str, object]:
    universe = ["SOL-EUR.XEUR"]
    universe_bytes = canonical_json_bytes(universe)
    series = _dataset_identity("0" * 64).document["series"][0]
    return {
        "source_identities": {
            "platform": {
                "component_id": "nt-v4",
                "version": "v4",
                "source_sha256": "1" * 64,
            },
            "strategy": {
                "component_id": "portable_strategy",
                "version": "v1",
                "source_sha256": "2" * 64,
            },
            "nautilus": {
                "component_id": "nautilus_trader",
                "version": "pinned",
                "source_sha256": "3" * 64,
            },
        },
        "configuration": configuration_reference,
        "resolved_universe": {
            "instrument_ids": universe,
            "sha256": hashlib.sha256(universe_bytes).hexdigest(),
        },
        "retrievals": retrievals,
        "rest_repairs": [],
        "coverage": [
            {
                "schema_version": "nt-v4-validation-series-coverage/v1",
                "instrument_id": "SOL-EUR.XEUR",
                "bar_interval_ns": "900000000000",
                "window_start_ns": "1767225600000000000",
                "window_end_exclusive_ns": "1767226500000000000",
                "expected_open_ns_sha256": _slot_set_sha256(1_767_225_600_000_000_000),
                "expected_first_source_open_ns": "1767225600000000000",
                "expected_last_source_open_ns": "1767225600000000000",
                "observed_first_source_open_ns": "1767225600000000000",
                "observed_last_source_open_ns": "1767225600000000000",
                "expected_row_count": 1,
                "observed_row_count": 1,
                "identical_overlap_count": 0,
                "repaired_row_count": 0,
                "missing_row_count": 0,
                "conflicting_row_count": 0,
                "row_stream_sha256": series["row_stream_sha256"],
                "rest_repair_ids": [],
                "repaired_open_ns": [],
                "pre_listing": None,
                "status": "complete",
            }
        ],
        "tool_versions": [
            {
                "component_id": "python",
                "version": "3",
                "source_sha256": "4" * 64,
            }
        ],
    }


def _storage_preflight_document() -> tuple[dict[str, object], str]:
    coverage = importlib.import_module("ntv4.validation.coverage")
    storage = importlib.import_module("ntv4.validation.storage")
    profile = storage.StorageObservationProfile(
        schema_version="nt-v4-storage-observation-profile/v1",
        profile_id="fixture-observed-v1",
        canonical_sha256="a" * 64,
        evidence=(),
        retained_bytes_per_row=storage.ExactRatio(211, 1),
        retained_materialization_count=3,
        canonical_trace_bytes_per_evaluation=storage.ExactRatio(12, 1),
        compression_ratio=storage.ExactRatio(1, 2),
        planning_margin=storage.ExactRatio(13, 10),
        fixed_evidence_bytes=100,
    )
    result = coverage.run_evidence_based_disk_preflight(
        selected_sources=(
            coverage.ExactSourceArtifact(
                artifact_id="fixture:zip",
                canonical_url="https://fixture.invalid/a.zip",
                content_length=300,
            ),
            coverage.ExactSourceArtifact(
                artifact_id="fixture:checksum",
                canonical_url="https://fixture.invalid/a.zip.CHECKSUM",
                content_length=100,
            ),
        ),
        expected_normalized_rows=10,
        expected_actor_evaluations=20,
        data_requirements_id="d" * 64,
        simulation_requirements_id="e" * 64,
        profile=profile,
        current_free_bytes=25_000_100_000,
        minimum_free_after_bytes=25_000_000_000,
    )
    document = result.to_dict()
    return document, hashlib.sha256(canonical_json_bytes(document)).hexdigest()


def _staged_storage_ledger(
    publication: ModuleType,
    *,
    data_identity_sha256: str = "a" * 64,
) -> object:
    preflight, result_sha256 = _storage_preflight_document()
    ledger = publication.StoragePhaseLedger.from_preflight(
        preflight,
        result_sha256=result_sha256,
        source_identity_sha256="1" * 64,
        data_identity_sha256=data_identity_sha256,
    )
    for phase, component in (
        ("after_acquisition", {"source": 0}),
        ("after_catalog", {"retained_market": 0}),
        ("during_trace", {"trace": 0}),
    ):
        ledger = ledger.advance(
            phase=phase,
            actual_component_bytes=component,
            source_identity_sha256=ledger.source_identity_sha256,
            data_identity_sha256=ledger.data_identity_sha256,
            current_free_bytes=25_000_090_000,
        )
    return ledger


def test_actual_byte_phase_ledger_orders_gates_and_never_hides_larger_actuals() -> None:
    publication = _module()
    preflight, result_sha256 = _storage_preflight_document()
    source_identity = "1" * 64
    data_identity = "2" * 64
    ledger = publication.StoragePhaseLedger.from_preflight(
        preflight,
        result_sha256=result_sha256,
        source_identity_sha256=source_identity,
        data_identity_sha256=data_identity,
    )
    initial_headroom = ledger.projected_headroom_bytes

    acquired = ledger.advance(
        phase="after_acquisition",
        actual_component_bytes={"source": 450},
        source_identity_sha256=source_identity,
        data_identity_sha256=data_identity,
        current_free_bytes=25_000_090_000,
    )
    assert acquired.projected_working_bytes == ledger.projected_working_bytes + 50
    assert acquired.projected_headroom_bytes == initial_headroom - 50

    with pytest.raises(ValueError, match="source|data identity"):
        acquired.advance(
            phase="after_catalog",
            actual_component_bytes={"retained_market": 6_000},
            source_identity_sha256="3" * 64,
            data_identity_sha256=data_identity,
            current_free_bytes=25_000_089_000,
        )

    cataloged = acquired.advance(
        phase="after_catalog",
        actual_component_bytes={"retained_market": 6_000},
        source_identity_sha256=source_identity,
        data_identity_sha256=data_identity,
        current_free_bytes=25_000_089_000,
    )
    assert cataloged.projected_working_bytes == acquired.projected_working_bytes - 330
    with pytest.raises(RuntimeError, match="floor"):
        cataloged.check_trace_boundary(current_free_bytes=24_999_999_999)

    traced = cataloged.advance(
        phase="during_trace",
        actual_component_bytes={"trace": 130},
        source_identity_sha256=source_identity,
        data_identity_sha256=data_identity,
        current_free_bytes=25_000_080_000,
    )
    before = traced.advance(
        phase="before_publication",
        actual_component_bytes={"fixed": 90},
        source_identity_sha256=source_identity,
        data_identity_sha256=data_identity,
        current_free_bytes=25_000_079_000,
        generation_bytes=6_670,
    )
    after = before.advance(
        phase="after_publication",
        actual_component_bytes={},
        source_identity_sha256=source_identity,
        data_identity_sha256=data_identity,
        current_free_bytes=25_000_079_000,
        generation_bytes=6_670,
    )

    assert after.complete is True
    assert after.rename_occupancy_bytes == 6_670
    assert after.to_dict()["rename_occupancy_bytes"] == "6670"
    assert after.to_dict()["rename_occupancy_model"] == "same_device_atomic_rename_once"
    assert publication.StoragePhaseLedger.from_dict(after.to_dict()) == after

    tampered = deepcopy(after.to_dict())
    tampered["measurements"][0]["projected_working_bytes"] = "1"
    with pytest.raises(ValueError, match="arithmetic|terminal"):
        publication.StoragePhaseLedger.from_dict(tampered)


def test_phase_ledger_fresh_free_reserves_remaining_projected_work() -> None:
    publication = _module()
    preflight, result_sha256 = _storage_preflight_document()
    ledger = publication.StoragePhaseLedger.from_preflight(
        preflight,
        result_sha256=result_sha256,
        source_identity_sha256="1" * 64,
        data_identity_sha256="2" * 64,
    )

    assert ledger.initial_working_bytes == 9_005
    with pytest.raises(RuntimeError, match="remaining|floor"):
        ledger.advance(
            phase="after_acquisition",
            actual_component_bytes={"source": 450},
            source_identity_sha256=ledger.source_identity_sha256,
            data_identity_sha256=ledger.data_identity_sha256,
            current_free_bytes=ledger.minimum_free_after_bytes + 1,
        )


def test_actual_byte_phase_ledger_rejects_skip_replacement_and_duplicate_charge() -> (
    None
):
    publication = _module()
    preflight, result_sha256 = _storage_preflight_document()
    ledger = publication.StoragePhaseLedger.from_preflight(
        preflight,
        result_sha256=result_sha256,
        source_identity_sha256="1" * 64,
        data_identity_sha256="2" * 64,
    )

    with pytest.raises(ValueError, match="phase order"):
        ledger.advance(
            phase="after_catalog",
            actual_component_bytes={"retained_market": 6_330},
            source_identity_sha256="1" * 64,
            data_identity_sha256="2" * 64,
            current_free_bytes=25_000_090_000,
        )


def _pilot_receipt_arguments() -> dict[str, object]:
    return {
        "window": {
            "start_utc": "2025-01-01T00:00:00Z",
            "end_exclusive_utc": "2025-07-01T00:00:00Z",
        },
        "requirements": {
            "data_requirements_id": "1" * 64,
            "stream_count": 312,
            "complete": True,
        },
        "universe": {
            "sha256": "2" * 64,
            "count": 156,
            "complete": True,
        },
        "preflight": {
            "result_sha256": "3" * 64,
            "formula_id": "nt-v4-evidence-storage-formula/v1",
            "profile_id": "ntv3-observed-v1",
            "profile_canonical_sha256": "4" * 64,
        },
        "output_manifests": {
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
        "commands": (
            "preflight",
            "acquire",
            "verify",
            "catalog",
            "simulate",
            "comparison",
        ),
    }


def test_pilot_only_receipt_binds_complete_six_month_run_and_false_flags() -> None:
    publication = _module()

    receipt = publication.create_pilot_only_receipt(**_pilot_receipt_arguments())

    assert receipt["schema_version"] == "nt-v4-m2b-pilot-only-receipt/v1"
    assert receipt["status"] == "pilot_only"
    assert receipt["window"] == {
        "start_utc": "2025-01-01T00:00:00Z",
        "end_exclusive_utc": "2025-07-01T00:00:00Z",
        "sha256": hashlib.sha256(
            canonical_json_bytes(
                {
                    "start_utc": "2025-01-01T00:00:00Z",
                    "end_exclusive_utc": "2025-07-01T00:00:00Z",
                }
            )
        ).hexdigest(),
    }
    assert receipt["requirements"]["complete"] is True
    assert receipt["universe"]["complete"] is True
    assert receipt["commands"] == [
        "preflight",
        "acquire",
        "verify",
        "catalog",
        "simulate",
        "comparison",
    ]
    assert receipt["external_p1y_qualified"] is False
    assert receipt["external_qualification_complete"] is False
    assert receipt["release_eligible"] is False
    assert "gate_name" not in receipt
    assert "candidate_unreviewed" not in canonical_json_bytes(receipt).decode("utf-8")
    assert publication.validate_pilot_only_receipt(receipt) == receipt


def test_pilot_only_receipt_rejects_mismatched_submicrosecond_endpoints() -> None:
    publication = _module()
    arguments = _pilot_receipt_arguments()
    arguments["window"] = {
        "start_utc": "2025-01-01T00:00:00.123456789Z",
        "end_exclusive_utc": "2025-07-01T00:00:00.123456799Z",
    }

    with pytest.raises(ValueError, match="six calendar months"):
        publication.create_pilot_only_receipt(**arguments)


def test_pilot_only_receipt_accepts_exact_eom_clamped_six_month_window() -> None:
    publication = _module()
    arguments = _pilot_receipt_arguments()
    arguments["window"] = {
        "start_utc": "2024-02-29T00:00:00.123456789Z",
        "end_exclusive_utc": "2024-08-31T00:00:00.123456789Z",
    }

    receipt = publication.create_pilot_only_receipt(**arguments)

    assert receipt["window"]["start_utc"] == ("2024-02-29T00:00:00.123456789Z")
    assert receipt["window"]["end_exclusive_utc"] == ("2024-08-31T00:00:00.123456789Z")


@pytest.mark.parametrize(
    "mutate",
    (
        lambda value: value.__setitem__("release_eligible", True),
        lambda value: value["commands"].append("qualify"),
        lambda value: value["requirements"].__setitem__("complete", False),
        lambda value: value["window"].__setitem__(
            "end_exclusive_utc", "2025-08-01T00:00:00Z"
        ),
    ),
)
def test_pilot_only_receipt_rejects_qualification_commands_partiality_and_true_flags(
    mutate: Callable[[dict[str, object]], object],
) -> None:
    publication = _module()
    receipt = publication.create_pilot_only_receipt(**_pilot_receipt_arguments())
    mutate(receipt)

    with pytest.raises(ValueError, match="pilot|command|complete|window|false|hash"):
        publication.validate_pilot_only_receipt(receipt)


def _reference(path: str, body: bytes) -> dict[str, object]:
    return {
        "path": path,
        "sha256": hashlib.sha256(body).hexdigest(),
        "size_bytes": len(body),
    }


def _content_reference(capability: str, body: bytes) -> dict[str, object]:
    digest = hashlib.sha256(body).hexdigest()
    return _reference(f"{capability}/sha256/{digest}", body)


def _slot_set_sha256(*open_ns: int) -> str:
    digest = hashlib.sha256(b"nt-v4-validation-slot-set/v1\0")
    for value in open_ns:
        digest.update(str(value).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _bind_exact_coverage_slots(
    record: dict[str, object],
    *,
    window_start_ns: int,
    window_end_exclusive_ns: int,
    expected_open_ns: tuple[int, ...],
    repaired_open_ns: tuple[int, ...] = (),
) -> None:
    record.update(
        {
            "window_start_ns": str(window_start_ns),
            "window_end_exclusive_ns": str(window_end_exclusive_ns),
            "expected_open_ns_sha256": _slot_set_sha256(*expected_open_ns),
            "repaired_open_ns": [str(value) for value in repaired_open_ns],
        }
    )


def _write_content(session: object, capability: str, body: bytes) -> dict[str, object]:
    reference = _content_reference(capability, body)
    relative = str(reference["path"]).removeprefix(f"{capability}/")
    getattr(session, f"write_{capability}")(relative, body)
    return reference


def _transport_retrieval(
    retrieval_id: str,
    response_reference: dict[str, object],
    *,
    provider_payload: dict[str, object] | None = None,
) -> tuple[dict[str, object], dict[str, object], bytes]:
    attempt = {
        "schema_version": "nt-v4-validation-http-attempt/v1",
        "request_url": f"https://fixture.invalid/{retrieval_id}",
        "query_parameters": [],
        "request_sequence": 1,
        "retrieved_at_utc": "2026-01-02T00:00:00Z",
        "final_url": f"https://fixture.invalid/{retrieval_id}",
        "http_status": 200,
        "headers": {
            "content_type": "application/octet-stream",
            "date": None,
            "etag": None,
        },
        "response_artifact": response_reference,
    }
    attempt_body = canonical_json_bytes(attempt)
    attempt_reference = _content_reference("rest", attempt_body)
    payload = provider_payload or {"fixture_artifact_id": retrieval_id}
    retrieval = {
        "schema_version": "nt-v4-validation-retrieval/v1",
        "retrieval_id": retrieval_id,
        "transport_evidence_artifact": attempt_reference,
        "provider_provenance": {
            "schema_version": "fixture-retrieval-provenance/v1",
            "payload_sha256": hashlib.sha256(canonical_json_bytes(payload)).hexdigest(),
            "payload": payload,
        },
    }
    return retrieval, attempt_reference, attempt_body


def _retrieval(
    retrieval_id: str,
    relative_path: str,
    body: bytes,
) -> dict[str, object]:
    retrieval, _, _ = _transport_retrieval(
        retrieval_id,
        _reference(relative_path, body),
    )
    return retrieval


def _finalize_success_receipt(
    publication: ModuleType,
    session: object,
    *,
    dataset_content: object,
    retrievals: list[dict[str, object]],
    configuration_body: bytes,
) -> None:
    session.finalize_success_receipt(
        _receipt_provenance(
            configuration_reference=_reference(
                str(_content_reference("raw", configuration_body)["path"]),
                configuration_body,
            ),
            retrievals=retrievals,
        ),
        dataset_content=dataset_content,
        catalog_verifier_id="fixture_framed_catalog/v1",
        catalog_verifier_registry=_catalog_verifier_registry(publication),
    )


_AUTO_STORAGE_LEDGER = object()


def _fill_and_publish(
    publisher: object,
    *,
    run_id: str,
    storage_phase_ledger: object | None = _AUTO_STORAGE_LEDGER,
) -> object:
    publication = _module()
    if storage_phase_ledger is _AUTO_STORAGE_LEDGER:
        storage_phase_ledger = _staged_storage_ledger(publication)
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    with publisher.begin(request_lock, run_id=run_id) as session:
        configuration = b'{"fixture":true}'
        archive = b"raw-archive"
        rest_page = b"[]"
        _write_content(session, "raw", configuration)
        archive_reference = _write_content(session, "raw", archive)
        rest_reference = _write_content(session, "rest", rest_page)
        archive_retrieval, archive_attempt_reference, archive_attempt = (
            _transport_retrieval("archive", archive_reference)
        )
        rest_retrieval, rest_attempt_reference, rest_attempt = _transport_retrieval(
            "rest-page-0001", rest_reference
        )
        session.write_rest(
            str(archive_attempt_reference["path"]).removeprefix("rest/"),
            archive_attempt,
        )
        session.write_rest(
            str(rest_attempt_reference["path"]).removeprefix("rest/"),
            rest_attempt,
        )
        session.finalize_artifact_inventory()
        catalog = _framed_catalog_bytes(dataset_content)
        session.write_catalog("bars/rows.framed", catalog)
        session.finalize_catalog_inventory()
        _finalize_success_receipt(
            _module(),
            session,
            dataset_content=dataset_content,
            configuration_body=configuration,
            retrievals=[archive_retrieval, rest_retrieval],
        )
        with session.open_catalog_reader() as reader:
            assert reader.read_bytes("bars/rows.framed") == catalog
            session.write_trace("events/part-000.jsonl", b'{"trace_sequence":0}')
            with pytest.raises(RuntimeError, match="reader|catalog.*active"):
                session.finalize_trace_manifest()
        session.finalize_trace_manifest()
        return session.publish(
            dataset_content=dataset_content,
            storage_phase_ledger=storage_phase_ledger,
        )


def test_publisher_runs_exact_inventory_gates_around_one_atomic_rename(
    tmp_path: Path,
) -> None:
    publication = _module()
    preflight, result_sha256 = _storage_preflight_document()
    source_identity = "1" * 64
    data_identity = "a" * 64
    ledger = publication.StoragePhaseLedger.from_preflight(
        preflight,
        result_sha256=result_sha256,
        source_identity_sha256=source_identity,
        data_identity_sha256=data_identity,
    )
    for phase, component in (
        ("after_acquisition", {"source": 1}),
        ("after_catalog", {"retained_market": 1}),
        ("during_trace", {"trace": 1}),
    ):
        ledger = ledger.advance(
            phase=phase,
            actual_component_bytes=component,
            source_identity_sha256=source_identity,
            data_identity_sha256=data_identity,
            current_free_bytes=25_000_090_000,
        )

    renames: list[tuple[str, str]] = []
    base = publication.DurabilityOps()

    class RecordingDurability:
        def __getattr__(self, name: str) -> object:
            return getattr(base, name)

        def atomic_rename_at(
            self,
            source_parent_fd: int,
            source_name: str,
            destination_parent_fd: int,
            destination_name: str,
        ) -> None:
            renames.append((source_name, destination_name))
            base.atomic_rename_at(
                source_parent_fd,
                source_name,
                destination_parent_fd,
                destination_name,
            )

    published = _fill_and_publish(
        publication.GenerationPublisher(
            tmp_path,
            durability=RecordingDurability(),
        ),
        run_id="storage-gated-publication",
        storage_phase_ledger=ledger,
    )

    completed = published.storage_phase_ledger
    assert completed is not None
    assert completed.complete is True
    assert [item.phase for item in completed.measurements] == [
        "after_acquisition",
        "after_catalog",
        "during_trace",
        "before_publication",
        "after_publication",
    ]
    final_root = tmp_path / "generations" / published.generation_id
    final_bytes = sum(
        path.stat().st_size for path in final_root.rglob("*") if path.is_file()
    )
    assert completed.rename_occupancy_bytes == final_bytes
    assert len(renames) == 1
    assert renames[0] == ("storage-gated-publication", published.generation_id)


def test_publisher_cannot_commit_without_a_staged_storage_ledger(
    tmp_path: Path,
) -> None:
    publication = _module()
    run_id = "missing-storage-ledger"

    with pytest.raises(ValueError, match="storage phase ledger.*required"):
        _fill_and_publish(
            publication.GenerationPublisher(tmp_path),
            run_id=run_id,
            storage_phase_ledger=None,
        )

    assert list((tmp_path / "generations").iterdir()) == []
    assert (tmp_path / "staging" / run_id).is_dir()


@pytest.mark.parametrize(
    "mutation",
    ("zero-floor", "arithmetic", "nonboolean-complete"),
)
def test_publisher_replays_exact_storage_ledger_before_marker_or_rename(
    tmp_path: Path,
    mutation: str,
) -> None:
    publication = _module()
    ledger = _staged_storage_ledger(publication)
    if mutation == "zero-floor":
        forged = replace(ledger, minimum_free_after_bytes=0)
    elif mutation == "arithmetic":
        forged = replace(
            ledger,
            projected_working_bytes=ledger.projected_working_bytes + 1,
        )
    else:
        forged = replace(ledger, complete=0)
    run_id = f"forged-storage-ledger-{mutation}"

    with pytest.raises(
        (ValueError, publication.PublicationIntegrityError),
        match="storage|ledger|floor|arithmetic|terminal|inventory|accounted",
    ):
        _fill_and_publish(
            publication.GenerationPublisher(tmp_path),
            run_id=run_id,
            storage_phase_ledger=forged,
        )

    assert list((tmp_path / "generations").iterdir()) == []
    assert not (tmp_path / "staging" / run_id / "COMMITTED.json").exists()


def test_publisher_rejects_storage_ledger_data_identity_mismatch_before_marker(
    tmp_path: Path,
) -> None:
    publication = _module()
    run_id = "mismatched-storage-data-identity"

    with pytest.raises(
        publication.PublicationIntegrityError,
        match="storage.*data|data.*identity|requirements",
    ):
        _fill_and_publish(
            publication.GenerationPublisher(tmp_path),
            run_id=run_id,
            storage_phase_ledger=_staged_storage_ledger(
                publication,
                data_identity_sha256="2" * 64,
            ),
        )

    assert list((tmp_path / "generations").iterdir()) == []
    assert not (tmp_path / "staging" / run_id / "COMMITTED.json").exists()


def test_after_publication_floor_failure_is_rolled_back_to_quarantined_staging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publication = _module()
    preflight, result_sha256 = _storage_preflight_document()
    ledger = publication.StoragePhaseLedger.from_preflight(
        preflight,
        result_sha256=result_sha256,
        source_identity_sha256="1" * 64,
        data_identity_sha256="a" * 64,
    )
    for phase, component in (
        ("after_acquisition", {"source": 1}),
        ("after_catalog", {"retained_market": 1}),
        ("during_trace", {"trace": 1}),
    ):
        ledger = ledger.advance(
            phase=phase,
            actual_component_bytes=component,
            source_identity_sha256=ledger.source_identity_sha256,
            data_identity_sha256=ledger.data_identity_sha256,
            current_free_bytes=25_000_090_000,
        )
    free_measurements = iter((25_000_090_000, 24_999_999_999))
    monkeypatch.setattr(
        publication,
        "_current_free_bytes",
        lambda _descriptor: next(free_measurements),
    )

    with pytest.raises(
        publication.PublicationIntegrityError,
        match="post-rename.*quarantined",
    ):
        _fill_and_publish(
            publication.GenerationPublisher(tmp_path),
            run_id="after-gate-floor-failure",
            storage_phase_ledger=ledger,
        )

    assert list((tmp_path / "generations").iterdir()) == []
    staging = tmp_path / "staging" / "after-gate-floor-failure"
    assert staging.is_dir()
    assert (staging / "COMMITTED.json").is_file()


def _fill_bound_and_publish(
    publisher: object, *, run_id: str
) -> tuple[object, object, object]:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    with publisher.begin(request_lock, run_id=run_id) as session:
        configuration = b'{"fixture":true}'
        _write_content(session, "raw", configuration)
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed", _framed_catalog_bytes(dataset_content)
        )
        session.finalize_catalog_inventory()
        _finalize_success_receipt(
            publication,
            session,
            dataset_content=dataset_content,
            configuration_body=configuration,
            retrievals=[],
        )
        session.write_trace("events/trace.jsonl", b"{}")
        session.finalize_trace_manifest()
        published = session.publish(
            dataset_content=dataset_content,
            storage_phase_ledger=_staged_storage_ledger(publication),
        )
    return published, request_lock, dataset_content


def test_request_lock_document_and_id_use_the_exact_literal_preimage() -> None:
    publication = _module()
    document = _request_lock_document()
    expected = hashlib.sha256(
        b"nt-v4-validation-request-lock/v1\0" + canonical_json_bytes(document)
    ).hexdigest()

    lock = publication.create_request_lock(document)

    assert lock.document == document
    assert lock.request_lock_id == expected
    changed = deepcopy(document)
    changed["provider_symbol"] = "SOLEUR"
    with pytest.raises(ValueError, match="unknown fields"):
        publication.create_request_lock(changed)


@pytest.mark.parametrize(
    "mutation",
    (
        "empty-window",
        "unknown-window-field",
        "empty-settle-policy",
        "unknown-settle-field",
        "wrong-end-policy",
        "settle-buffer-mismatch",
        "wrong-normalization-schema",
    ),
)
def test_request_lock_reconstructs_exact_window_settle_and_schema(
    mutation: str,
) -> None:
    publication = _module()
    document = deepcopy(_request_lock_document())
    if mutation == "empty-window":
        document["resolved_window"] = {}
    elif mutation == "unknown-window-field":
        document["resolved_window"]["provider_token"] = "5m"
    elif mutation == "empty-settle-policy":
        document["settle_policy"] = {}
    elif mutation == "unknown-settle-field":
        document["settle_policy"]["grace"] = 1
    elif mutation == "wrong-end-policy":
        document["settle_policy"]["end_policy"] = "forming_bar"
    elif mutation == "settle-buffer-mismatch":
        document["settle_policy"]["settle_buffer_seconds"] = 1
    else:
        document["normalization_schema_version"] = "other-normalization/v1"

    with pytest.raises(
        (TypeError, ValueError),
        match="window|settle|policy|normalization|schema|field|exact",
    ):
        publication.create_request_lock(document)


def test_same_request_lock_is_nonblocking_and_contended(tmp_path: Path) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    request_lock = publication.create_request_lock(_request_lock_document())
    first = publisher.begin(request_lock, run_id="run-one")
    try:
        with pytest.raises(publication.RequestLockContendedError):
            publisher.begin(request_lock, run_id="run-two")
    finally:
        first.close()


def test_interrupted_staging_is_quarantined_and_invisible_to_general_readers(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    request_lock = publication.create_request_lock(_request_lock_document())

    with pytest.raises(RuntimeError, match="interrupted"):
        with publisher.begin(request_lock, run_id="run-interrupted") as session:
            session.write_raw("partial.zip", b"partial")
            raise RuntimeError("interrupted")

    assert (
        tmp_path / "staging/run-interrupted/raw/partial.zip"
    ).read_bytes() == b"partial"
    assert tuple((tmp_path / "generations").glob("*")) == ()
    with pytest.raises((ValueError, FileNotFoundError)):
        publication.open_committed_generation(tmp_path, "run-interrupted")
    assert not hasattr(publication, "open_staging_generation")


def test_staging_and_generation_destination_must_share_one_device(
    tmp_path: Path,
) -> None:
    publication = _module()
    calls: list[Path] = []

    def different_devices(path: Path) -> int:
        calls.append(path)
        return 2 if path.name == "generations" else 1

    publisher = publication.GenerationPublisher(
        tmp_path,
        device_id=different_devices,
    )
    request_lock = publication.create_request_lock(_request_lock_document())
    with pytest.raises(RuntimeError, match="device"):
        publisher.begin(request_lock, run_id="run-device")
    assert {path.name for path in calls} >= {"run-device", "generations"}


def test_catalog_handle_is_capability_scoped_read_only_and_detects_mutation(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    request_lock = publication.create_request_lock(_request_lock_document())
    with publisher.begin(request_lock, run_id="run-reader") as session:
        session.write_catalog("bars/part.parquet", b"immutable")
        session.finalize_catalog_inventory()
        with session.open_catalog_reader() as reader:
            assert not hasattr(reader, "path")
            assert not hasattr(reader, "write_bytes")
            assert reader.paths() == ("bars/part.parquet",)
            assert reader.read_bytes("bars/part.parquet") == b"immutable"
            with pytest.raises(RuntimeError, match="finalized|immutable"):
                session.write_catalog("bars/other.parquet", b"forbidden")
            (tmp_path / "staging/run-reader/catalog/bars/part.parquet").write_bytes(
                b"tampered"
            )
            with pytest.raises(publication.PublicationIntegrityError, match="catalog"):
                reader.read_bytes("bars/part.parquet")


def test_publication_is_canonical_commit_marker_last_atomic_and_parent_fsynced(
    tmp_path: Path,
) -> None:
    publication = _module()
    events: list[tuple[str, str]] = []
    base = publication.DurabilityOps()

    class RecordingDurability:
        def write_bytes(self, path: Path, body: bytes, *, exclusive: bool) -> None:
            events.append(("write", path.name))
            base.write_bytes(path, body, exclusive=exclusive)

        def fsync_file(self, path: Path) -> None:
            events.append(("fsync_file", path.name))
            base.fsync_file(path)

        def fsync_directory(self, path: Path) -> None:
            events.append(("fsync_directory", path.name))
            base.fsync_directory(path)

        def fsync_directory_fd(self, descriptor: int) -> None:
            name = Path(os.readlink(f"/proc/self/fd/{descriptor}")).name
            events.append(("fsync_directory_fd", name))
            base.fsync_directory_fd(descriptor)

        def atomic_rename_at(
            self,
            source_parent_fd: int,
            source_name: str,
            destination_parent_fd: int,
            destination_name: str,
        ) -> None:
            events.append(("rename", destination_name))
            base.atomic_rename_at(
                source_parent_fd,
                source_name,
                destination_parent_fd,
                destination_name,
            )

        def atomic_rename(self, _source: Path, _destination: Path) -> None:
            pytest.fail("publisher used path-based rename instead of held dirfds")

    publisher = publication.GenerationPublisher(
        tmp_path,
        durability=RecordingDurability(),
    )
    published = _fill_and_publish(publisher, run_id="run-atomic")

    marker_bytes = published.read_bytes("COMMITTED.json")
    marker = load_json_strict(marker_bytes)
    assert marker_bytes == canonical_json_bytes(marker)
    assert set(marker) == {"generation_id", "commit_body"}
    commit_body = marker["commit_body"]
    assert set(commit_body) == {
        "schema_version",
        "request_lock_id",
        "dataset_content_id",
        "run_id",
        "receipt",
        "catalog_inventory",
        "trace_manifest",
        "artifact_inventory",
    }
    expected_generation = hashlib.sha256(
        b"nt-v4-validation-generation/v1\0" + canonical_json_bytes(commit_body)
    ).hexdigest()
    assert marker["generation_id"] == expected_generation == published.generation_id

    marker_write_index = max(
        index
        for index, event in enumerate(events)
        if event == ("write", "COMMITTED.json")
    )
    rename_index = next(
        index
        for index, event in enumerate(events)
        if index > marker_write_index and event == ("rename", expected_generation)
    )
    assert any(
        index > marker_write_index and event == ("fsync_file", "COMMITTED.json")
        for index, event in enumerate(events)
    )
    assert events[rename_index + 1] == ("fsync_directory_fd", "generations")

    receipt_bytes = published.read_bytes("receipt/receipt.json")
    receipt = load_json_strict(receipt_bytes)
    assert receipt_bytes == canonical_json_bytes(receipt)
    assert receipt["run_id"] == "run-atomic"
    assert receipt["request_lock_id"] == commit_body["request_lock_id"]
    assert receipt["dataset_content_id"] == commit_body["dataset_content_id"]
    assert receipt["terminal_status"] == "success"
    assert not receipt_bytes.endswith(b"\n")


def test_exact_retry_is_idempotent_but_tampered_commit_marker_is_fatal(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    first = _fill_and_publish(publisher, run_id="run-idempotent")
    second = _fill_and_publish(publisher, run_id="run-idempotent")
    assert second.generation_id == first.generation_id
    opened = publication.open_committed_generation(
        tmp_path,
        first.generation_id,
        catalog_verifier_registry=_catalog_verifier_registry(publication),
    )
    assert opened.generation_id == first.generation_id

    marker_path = tmp_path / "generations" / first.generation_id / "COMMITTED.json"
    marker = load_json_strict(marker_path.read_bytes())
    marker["generation_id"] = "0" * 64
    marker_path.write_bytes(canonical_json_bytes(marker))
    with pytest.raises(
        publication.PublicationIntegrityError, match="generation|marker"
    ):
        publication.open_committed_generation(
            tmp_path,
            first.generation_id,
            catalog_verifier_registry=_catalog_verifier_registry(publication),
        )


def test_published_generation_reader_stays_pinned_after_root_replacement(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    first, _, dataset_content = _fill_bound_and_publish(
        publisher,
        run_id="pinned-published-result",
    )
    second, _, _ = _fill_bound_and_publish(
        publisher,
        run_id="pinned-published-result",
    )
    opened = publication.open_committed_generation(
        tmp_path,
        first.generation_id,
        catalog_verifier_registry=_catalog_verifier_registry(publication),
    )
    handles = (first, second, opened)
    try:
        for handle in handles:
            assert not hasattr(handle, "path")
        marker = first.read_bytes("COMMITTED.json")
        expected_catalog = _framed_catalog_bytes(dataset_content)
        with opened.open_catalog_reader() as reader:
            assert reader.read_bytes("bars/rows.framed") == expected_catalog

        pinned_root = tmp_path.with_name(f"{tmp_path.name}-pinned")
        tmp_path.rename(pinned_root)
        replacement = tmp_path / "generations" / first.generation_id
        replacement.mkdir(parents=True)
        (replacement / "COMMITTED.json").write_bytes(b"replacement-tree")

        for handle in handles:
            assert handle.read_bytes("COMMITTED.json") == marker
            with handle.open_catalog_reader() as reader:
                assert reader.read_bytes("bars/rows.framed") == expected_catalog
    finally:
        for handle in handles:
            close = getattr(handle, "close", None)
            if close is not None:
                close()


def test_reader_cross_verifies_every_bound_file_and_inventory(tmp_path: Path) -> None:
    publication = _module()
    published = _fill_and_publish(
        publication.GenerationPublisher(tmp_path),
        run_id="run-tamper",
    )
    (
        tmp_path
        / "generations"
        / published.generation_id
        / "catalog/bars/part-000.parquet"
    ).write_bytes(b"tampered")
    with pytest.raises(
        publication.PublicationIntegrityError, match="catalog|inventory|hash"
    ):
        publication.open_committed_generation(
            tmp_path,
            published.generation_id,
            catalog_verifier_registry=_catalog_verifier_registry(publication),
        )


def test_begin_reconstructs_request_lock_and_rejects_path_injection(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    valid = publication.create_request_lock(_request_lock_document())
    forged = publication.RequestLock(valid._document_bytes, "../forged")

    with pytest.raises(
        (ValueError, publication.PublicationIntegrityError),
        match="lock|identity|canonical",
    ):
        publisher.begin(forged, run_id="forged-lock")
    assert not (tmp_path / "forged.lock").exists()


def test_begin_rejects_absolute_request_lock_identity(tmp_path: Path) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    valid = publication.create_request_lock(_request_lock_document())
    absolute = tmp_path / "absolute-forged"
    forged = publication.RequestLock(valid._document_bytes, str(absolute))

    with pytest.raises(
        (ValueError, publication.PublicationIntegrityError),
        match="lock|identity|canonical",
    ):
        publisher.begin(forged, run_id="absolute-lock")
    assert not Path(f"{absolute}.lock").exists()


def test_begin_rejects_mutated_request_lock_identity_before_opening_lock_file(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    request_lock = publication.create_request_lock(_request_lock_document())
    object.__setattr__(request_lock, "request_lock_id", "f" * 64)

    with pytest.raises(
        (ValueError, publication.PublicationIntegrityError), match="lock|identity"
    ):
        publisher.begin(request_lock, run_id="mutated-lock")
    assert not (tmp_path / "locks" / f"{'f' * 64}.lock").exists()


def test_begin_rejects_mutated_request_lock_document_bytes(tmp_path: Path) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    request_lock = publication.create_request_lock(_request_lock_document())
    document = request_lock.document
    document["source_binding_id"] = "forged-binding/v1"
    object.__setattr__(request_lock, "_document_bytes", canonical_json_bytes(document))

    with pytest.raises(
        (ValueError, publication.PublicationIntegrityError),
        match="lock|identity|document",
    ):
        publisher.begin(request_lock, run_id="mutated-document")


def test_intermediate_symlink_cannot_escape_capability_root(tmp_path: Path) -> None:
    publication = _module()
    outside = tmp_path / "outside"
    outside.mkdir()
    publisher = publication.GenerationPublisher(tmp_path / "publication")
    request_lock = publication.create_request_lock(_request_lock_document())
    with publisher.begin(request_lock, run_id="symlink-escape") as session:
        raw = tmp_path / "publication/staging/symlink-escape/raw"
        (raw / "link").symlink_to(outside, target_is_directory=True)
        with pytest.raises(
            (ValueError, publication.PublicationIntegrityError),
            match="symlink|unsafe|escape|directory",
        ):
            session.write_raw("link/nested.bin", b"escaped")
    assert not (outside / "nested.bin").exists()


def test_catalog_reader_rejects_intermediate_symlink_even_when_bytes_match(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path / "publication")
    request_lock = publication.create_request_lock(_request_lock_document())
    with publisher.begin(request_lock, run_id="reader-symlink") as session:
        session.write_catalog("bars/part.parquet", b"catalog")
        session.finalize_catalog_inventory()
        with session.open_catalog_reader() as reader:
            bars = tmp_path / "publication/staging/reader-symlink/catalog/bars"
            outside = tmp_path / "outside-bars"
            bars.rename(outside)
            bars.symlink_to(outside, target_is_directory=True)
            with pytest.raises(
                publication.PublicationIntegrityError,
                match="catalog|symlink|unsafe|directory",
            ):
                reader.read_bytes("bars/part.parquet")


def test_publication_root_and_fixed_children_reject_symlinks(tmp_path: Path) -> None:
    publication = _module()
    real = tmp_path / "real"
    real.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)
    with pytest.raises(publication.PublicationIntegrityError, match="unsafe|symlink"):
        publication.GenerationPublisher(alias)

    root = tmp_path / "fixed-child"
    root.mkdir()
    target = tmp_path / "generation-target"
    target.mkdir()
    (root / "generations").symlink_to(target, target_is_directory=True)
    with pytest.raises(publication.PublicationIntegrityError, match="unsafe|symlink"):
        publication.GenerationPublisher(root)


def test_catalog_reader_is_opaque_and_capability_closes_after_trace(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    request_lock = publication.create_request_lock(_request_lock_document())
    with publisher.begin(request_lock, run_id="opaque-reader") as session:
        session.write_catalog("bars/part.parquet", b"catalog")
        session.finalize_catalog_inventory()
        with session.open_catalog_reader() as reader:
            assert not hasattr(reader, "_session")
            assert not hasattr(reader, "_run_root")
            assert not hasattr(reader, "path")
            assert reader.read_bytes("bars/part.parquet") == b"catalog"
        session.write_trace("events/trace.jsonl", b"{}")
        session.finalize_trace_manifest()
        with pytest.raises(RuntimeError, match="trace|closed|final"):
            session.open_catalog_reader()


def test_abandoned_catalog_reader_releases_fd_and_active_state_deterministically(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    request_lock = publication.create_request_lock(_request_lock_document())
    with publisher.begin(request_lock, run_id="abandoned-reader") as session:
        session.write_catalog("bars/part.parquet", b"catalog")
        session.finalize_catalog_inventory()
        gc.collect()
        before = len(os.listdir("/proc/self/fd"))
        reader = session.open_catalog_reader()
        assert reader.read_bytes("bars/part.parquet") == b"catalog"
        assert not hasattr(reader, "_catalog_fd")
        assert not hasattr(reader, "_reader_state")
        assert not hasattr(reader, "_session")
        assert not hasattr(reader, "_run_root")
        assert len(os.listdir("/proc/self/fd")) == before + 1

        del reader
        gc.collect()

        assert len(os.listdir("/proc/self/fd")) == before
        session.write_trace("events/trace.jsonl", b"{}")
        session.finalize_trace_manifest()


def test_closing_reader_immediately_invalidates_started_chunk_iterators(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    request_lock = publication.create_request_lock(_request_lock_document())
    with publisher.begin(request_lock, run_id="reader-iterator-close") as session:
        session.write_catalog("bars/part.parquet", b"catalog-bytes")
        session.finalize_catalog_inventory()
        before = len(os.listdir("/proc/self/fd"))
        reader = session.open_catalog_reader()
        iterator = reader.iter_chunks("bars/part.parquet", chunk_size=1)
        try:
            assert next(iterator) == b"c"
            assert len(os.listdir("/proc/self/fd")) > before + 1

            reader.close()

            assert len(os.listdir("/proc/self/fd")) == before
            with pytest.raises(RuntimeError, match="reader|closed|iterator"):
                next(iterator)
        finally:
            iterator.close()
            reader.close()


def test_publish_persists_and_cross_binds_request_and_dataset_documents(
    tmp_path: Path,
) -> None:
    publication = _module()
    published, request_lock, dataset_content = _fill_bound_and_publish(
        publication.GenerationPublisher(tmp_path),
        run_id="bound-documents",
    )

    assert published.read_bytes("receipt/request-lock.json") == canonical_json_bytes(
        request_lock.document
    )
    assert (
        published.read_bytes("receipt/dataset-content.json")
        == dataset_content.canonical_bytes
    )
    generation_root = tmp_path / "generations" / published.generation_id
    assert not (generation_root / "receipt/dataset-row-proof.json").exists()
    receipt = load_json_strict(published.read_bytes("receipt/receipt.json"))
    assert receipt["catalog_verification"]["dataset_content_id"] == (
        dataset_content.dataset_content_id
    )
    opened = publication.open_committed_generation(
        tmp_path,
        published.generation_id,
        catalog_verifier_registry=_catalog_verifier_registry(publication),
    )
    assert opened.commit_body["request_lock_id"] == request_lock.request_lock_id
    assert (
        opened.commit_body["dataset_content_id"] == dataset_content.dataset_content_id
    )


@pytest.mark.parametrize(
    "relative_path",
    (
        "receipt/request-lock.json",
        "receipt/dataset-content.json",
    ),
)
def test_open_recomputes_persisted_identity_documents(
    tmp_path: Path,
    relative_path: str,
) -> None:
    publication = _module()
    published, _, _ = _fill_bound_and_publish(
        publication.GenerationPublisher(tmp_path),
        run_id="tampered-bound-document",
    )
    path = tmp_path / "generations" / published.generation_id / relative_path
    document = load_json_strict(path.read_bytes())
    document["schema_version"] = "forged/v1"
    path.write_bytes(canonical_json_bytes(document))
    with pytest.raises(
        publication.PublicationIntegrityError,
        match="request|dataset|identity|document|hash",
    ):
        publication.open_committed_generation(
            tmp_path,
            published.generation_id,
            catalog_verifier_registry=_catalog_verifier_registry(publication),
        )


def test_publish_requires_transitive_registered_catalog_verification(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id="missing-catalog-verification",
    ) as session:
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed",
            _framed_catalog_bytes(dataset_content),
        )
        session.finalize_catalog_inventory()
        session.write_trace("events/trace.jsonl", b"{}")
        session.finalize_trace_manifest()
        with pytest.raises(RuntimeError, match="receipt|inventor|final"):
            session.publish(
                dataset_content=dataset_content,
                storage_phase_ledger=_staged_storage_ledger(publication),
            )
        assert not (
            tmp_path / "staging/missing-catalog-verification/COMMITTED.json"
        ).exists()


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("strategy_adapter_id", "other_strategy/v1"),
        ("provider_adapter_id", "other_provider/v1"),
        ("data_requirements_id", "f" * 64),
    ),
)
def test_publish_rejects_all_dataset_request_identity_mismatches_before_marker(
    tmp_path: Path,
    field: str,
    value: str,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    kwargs = {field: value}
    dataset_content = _dataset_identity(request_lock.request_lock_id, **kwargs)
    run_id = f"mismatch-{field}"
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id=run_id,
    ) as session:
        configuration = b"{}"
        _write_content(session, "raw", configuration)
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed",
            _framed_catalog_bytes(dataset_content),
        )
        session.finalize_catalog_inventory()
        with pytest.raises(
            publication.PublicationIntegrityError,
            match="dataset|request|strategy|provider|requirements|identity",
        ):
            _finalize_success_receipt(
                publication,
                session,
                dataset_content=dataset_content,
                configuration_body=configuration,
                retrievals=[],
            )
        assert not (tmp_path / "staging" / run_id / "COMMITTED.json").exists()


def test_publish_rejects_receipt_identity_mismatch(tmp_path: Path) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    publisher = publication.GenerationPublisher(tmp_path)
    with publisher.begin(request_lock, run_id="mismatched-receipt") as session:
        configuration = b"{}"
        _write_content(session, "raw", configuration)
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed",
            _framed_catalog_bytes(dataset_content),
        )
        session.finalize_catalog_inventory()
        _finalize_success_receipt(
            publication,
            session,
            dataset_content=dataset_content,
            configuration_body=configuration,
            retrievals=[],
        )
        receipt_path = tmp_path / "staging/mismatched-receipt/receipt/receipt.json"
        receipt = load_json_strict(receipt_path.read_bytes())
        receipt["request_lock_id"] = "0" * 64
        receipt["dataset_content_id"] = "1" * 64
        receipt_path.write_bytes(canonical_json_bytes(receipt))
        session.write_trace("events/trace.jsonl", b"{}")
        session.finalize_trace_manifest()
        with pytest.raises(
            publication.PublicationIntegrityError,
            match="receipt|request|dataset|identity",
        ):
            session.publish(
                dataset_content=dataset_content,
                storage_phase_ledger=_staged_storage_ledger(publication),
            )


def test_finalize_receipt_rejects_minimal_unbound_shape(tmp_path: Path) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id="minimal-receipt",
    ) as session:
        with pytest.raises(ValueError, match="receipt|field|status|retrieval"):
            session.finalize_receipt(
                {
                    "schema_version": "nt-v4-validation-receipt/v1",
                    "run_id": "minimal-receipt",
                }
            )


@pytest.mark.parametrize(
    "extra_path",
    ("UNBOUND.bin", "receipt/unbound.json", "catalog/unbound.bin"),
)
def test_committed_reader_rejects_every_unbound_member(
    tmp_path: Path,
    extra_path: str,
) -> None:
    publication = _module()
    published = _fill_and_publish(
        publication.GenerationPublisher(tmp_path),
        run_id="unbound-member",
    )
    destination = tmp_path / "generations" / published.generation_id / extra_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(b"unbound")
    with pytest.raises(
        publication.PublicationIntegrityError, match="unbound|inventory|member"
    ):
        publication.open_committed_generation(
            tmp_path,
            published.generation_id,
            catalog_verifier_registry=_catalog_verifier_registry(publication),
        )


def test_every_created_directory_is_fsynced(tmp_path: Path) -> None:
    publication = _module()
    base = publication.DurabilityOps()
    fsynced: set[Path] = set()

    class RecordingDurability:
        def write_bytes(self, path: Path, body: bytes, *, exclusive: bool) -> None:
            base.write_bytes(path, body, exclusive=exclusive)

        def fsync_file(self, path: Path) -> None:
            base.fsync_file(path)

        def fsync_directory(self, path: Path) -> None:
            fsynced.add(path)
            base.fsync_directory(path)

        def fsync_directory_fd(self, descriptor: int) -> None:
            base.fsync_directory_fd(descriptor)

        def atomic_rename_at(
            self,
            source_parent_fd: int,
            source_name: str,
            destination_parent_fd: int,
            destination_name: str,
        ) -> None:
            base.atomic_rename_at(
                source_parent_fd,
                source_name,
                destination_parent_fd,
                destination_name,
            )

        def atomic_rename(self, _source: Path, _destination: Path) -> None:
            pytest.fail("publisher used path-based rename instead of held dirfds")

    root = tmp_path / "durable"
    publisher = publication.GenerationPublisher(root, durability=RecordingDurability())
    request_lock = publication.create_request_lock(_request_lock_document())
    with publisher.begin(request_lock, run_id="fsync-dirs") as session:
        session.write_raw("nested/deep/archive.zip", b"raw")

    expected = {
        root,
        root / "staging",
        root / "generations",
        root / "locks",
        root / "staging/fsync-dirs",
        root / "staging/fsync-dirs/raw",
        root / "staging/fsync-dirs/raw/nested",
        root / "staging/fsync-dirs/raw/nested/deep",
    }
    assert expected <= fsynced


def test_atomic_publish_never_replaces_racing_destination(tmp_path: Path) -> None:
    publication = _module()
    base = publication.DurabilityOps()
    raced: list[Path] = []

    class RacingDurability:
        def write_bytes(self, path: Path, body: bytes, *, exclusive: bool) -> None:
            base.write_bytes(path, body, exclusive=exclusive)

        def fsync_file(self, path: Path) -> None:
            base.fsync_file(path)

        def fsync_directory(self, path: Path) -> None:
            base.fsync_directory(path)

        def fsync_directory_fd(self, descriptor: int) -> None:
            base.fsync_directory_fd(descriptor)

        def atomic_rename_at(
            self,
            source_parent_fd: int,
            source_name: str,
            destination_parent_fd: int,
            destination_name: str,
        ) -> None:
            os.mkdir(destination_name, dir_fd=destination_parent_fd)
            raced.append(tmp_path / "generations" / destination_name)
            base.atomic_rename_at(
                source_parent_fd,
                source_name,
                destination_parent_fd,
                destination_name,
            )

        def atomic_rename(self, _source: Path, _destination: Path) -> None:
            pytest.fail("publisher used path-based rename instead of held dirfds")

    with pytest.raises(
        publication.PublicationIntegrityError,
        match="destination|race|generation|exists",
    ):
        _fill_and_publish(
            publication.GenerationPublisher(
                tmp_path,
                durability=RacingDurability(),
            ),
            run_id="destination-race",
        )
    assert raced and raced[0].is_dir()


def test_idempotent_retry_remains_repeatable_without_staging_collision(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    first = _fill_and_publish(publisher, run_id="repeatable-idempotent")
    second = _fill_and_publish(publisher, run_id="repeatable-idempotent")
    third = _fill_and_publish(publisher, run_id="repeatable-idempotent")
    assert first.generation_id == second.generation_id == third.generation_id
    assert first.read_bytes("COMMITTED.json") == second.read_bytes("COMMITTED.json")
    assert second.read_bytes("COMMITTED.json") == third.read_bytes("COMMITTED.json")


def test_idempotent_retry_rejects_lexical_generations_swap_during_rename_race(
    tmp_path: Path,
) -> None:
    publication = _module()
    base = publication.DurabilityOps()
    root = tmp_path / "publication"
    first = _fill_and_publish(
        publication.GenerationPublisher(root),
        run_id="idempotent-swap",
    )
    exact_source = root / "exact-source"
    (root / "generations" / first.generation_id).rename(exact_source)
    detached = root / "detached-generations"

    class SwappingRetryDurability:
        def write_bytes(self, path: Path, body: bytes, *, exclusive: bool) -> None:
            base.write_bytes(path, body, exclusive=exclusive)

        def fsync_file(self, path: Path) -> None:
            base.fsync_file(path)

        def fsync_directory(self, path: Path) -> None:
            base.fsync_directory(path)

        def fsync_directory_fd(self, descriptor: int) -> None:
            base.fsync_directory_fd(descriptor)

        def atomic_rename_at(
            self,
            source_parent_fd: int,
            source_name: str,
            destination_parent_fd: int,
            destination_name: str,
        ) -> None:
            (root / "generations").rename(detached)
            (root / "generations").mkdir()
            os.mkdir(destination_name, dir_fd=destination_parent_fd)
            shutil.copytree(
                exact_source,
                root / "generations" / destination_name,
            )
            base.atomic_rename_at(
                source_parent_fd,
                source_name,
                destination_parent_fd,
                destination_name,
            )

        def atomic_rename(self, _source: Path, _destination: Path) -> None:
            pytest.fail("publisher used path-based rename instead of held dirfds")

    with pytest.raises(
        publication.PublicationIntegrityError,
        match="generation|parent|path|inode|race|swap|unsafe",
    ):
        _fill_and_publish(
            publication.GenerationPublisher(
                root,
                durability=SwappingRetryDurability(),
            ),
            run_id="idempotent-swap",
        )


def test_final_rename_uses_held_dirfds_and_rejects_generations_path_swap(
    tmp_path: Path,
) -> None:
    publication = _module()
    base = publication.DurabilityOps()
    root = tmp_path / "publication"
    outside = tmp_path / "outside"
    detached = root / "detached-generations"

    class SwappingDurability:
        def write_bytes(self, path: Path, body: bytes, *, exclusive: bool) -> None:
            base.write_bytes(path, body, exclusive=exclusive)

        def fsync_file(self, path: Path) -> None:
            base.fsync_file(path)

        def fsync_directory(self, path: Path) -> None:
            base.fsync_directory(path)

        def fsync_directory_fd(self, descriptor: int) -> None:
            base.fsync_directory_fd(descriptor)

        def atomic_rename_at(
            self,
            source_parent_fd: int,
            source_name: str,
            destination_parent_fd: int,
            destination_name: str,
        ) -> None:
            (root / "generations").rename(detached)
            outside.mkdir()
            (root / "generations").symlink_to(outside, target_is_directory=True)
            base.atomic_rename_at(
                source_parent_fd,
                source_name,
                destination_parent_fd,
                destination_name,
            )

        def atomic_rename(self, _source: Path, _destination: Path) -> None:
            pytest.fail("publisher used path-based rename instead of held dirfds")

    with pytest.raises(
        publication.PublicationIntegrityError,
        match="generation|parent|path|inode|race|swap|unsafe",
    ):
        _fill_and_publish(
            publication.GenerationPublisher(root, durability=SwappingDurability()),
            run_id="path-swap",
        )

    assert tuple(outside.iterdir()) == ()
    assert detached.is_dir()


def test_publisher_pins_root_inode_from_construction_through_begin(
    tmp_path: Path,
) -> None:
    publication = _module()
    root = tmp_path / "publication"
    publisher = publication.GenerationPublisher(root)
    pinned = tmp_path / "pinned-root"
    root.rename(pinned)
    root.mkdir()

    with pytest.raises(
        publication.PublicationIntegrityError,
        match="root|inode|device|changed|capability",
    ):
        publisher.begin(
            publication.create_request_lock(_request_lock_document()),
            run_id="replacement-root",
        )

    assert not (root / "staging/replacement-root").exists()
    assert not (pinned / "staging/replacement-root").exists()


def test_abandoned_publication_session_releases_lock_and_all_held_fds(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    request_lock = publication.create_request_lock(_request_lock_document())
    before = len(os.listdir("/proc/self/fd"))
    session = publisher.begin(request_lock, run_id="abandoned-session")
    reference = weakref.ref(session)
    assert len(os.listdir("/proc/self/fd")) > before

    del session
    gc.collect()

    assert reference() is None
    assert len(os.listdir("/proc/self/fd")) == before
    with publisher.begin(request_lock, run_id="after-abandoned"):
        pass
    assert (tmp_path / "staging/abandoned-session").is_dir()


def test_post_rename_validation_failure_moves_generation_back_to_quarantine(
    tmp_path: Path,
) -> None:
    publication = _module()
    base = publication.DurabilityOps()
    renamed_generation: str | None = None
    rename_calls = 0

    class TamperingDurability:
        def write_bytes(self, path: Path, body: bytes, *, exclusive: bool) -> None:
            base.write_bytes(path, body, exclusive=exclusive)

        def fsync_file(self, path: Path) -> None:
            base.fsync_file(path)

        def fsync_directory(self, path: Path) -> None:
            base.fsync_directory(path)

        def fsync_directory_fd(self, descriptor: int) -> None:
            base.fsync_directory_fd(descriptor)

        def atomic_rename_at(
            self,
            source_parent_fd: int,
            source_name: str,
            destination_parent_fd: int,
            destination_name: str,
        ) -> None:
            nonlocal renamed_generation, rename_calls
            rename_calls += 1
            base.atomic_rename_at(
                source_parent_fd,
                source_name,
                destination_parent_fd,
                destination_name,
            )
            if rename_calls == 1:
                renamed_generation = destination_name
                committed_fd = os.open(
                    destination_name,
                    os.O_RDONLY | os.O_DIRECTORY,
                    dir_fd=destination_parent_fd,
                )
                try:
                    receipt_fd = os.open(
                        "receipt/receipt.json",
                        os.O_WRONLY | os.O_TRUNC,
                        dir_fd=committed_fd,
                    )
                    try:
                        os.write(receipt_fd, b"{}")
                        os.fsync(receipt_fd)
                    finally:
                        os.close(receipt_fd)
                finally:
                    os.close(committed_fd)

        def atomic_rename(self, _source: Path, _destination: Path) -> None:
            pytest.fail("publisher used path-based rename")

    with pytest.raises(
        publication.PublicationIntegrityError,
        match="post-rename|generation|receipt|validation|quarantine|hash",
    ):
        _fill_and_publish(
            publication.GenerationPublisher(
                tmp_path,
                durability=TamperingDurability(),
            ),
            run_id="post-rename-tamper",
        )

    assert renamed_generation is not None
    assert not (tmp_path / "generations" / renamed_generation).exists()
    assert (tmp_path / "staging/post-rename-tamper").is_dir()
    assert rename_calls >= 2


def test_catalog_inventory_hashes_files_without_whole_tree_byte_buffering(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    request_lock = publication.create_request_lock(_request_lock_document())
    original = publication._read_regular_at

    def reject_catalog_buffer(
        root_fd: int,
        relative: str,
        *,
        label: str,
    ) -> bytes:
        if relative == "catalog/bars/large.parquet":
            raise AssertionError("catalog inventory buffered the whole catalog file")
        return original(root_fd, relative, label=label)

    monkeypatch.setattr(publication, "_read_regular_at", reject_catalog_buffer)
    with publisher.begin(request_lock, run_id="streaming-inventory") as session:
        session.write_catalog("bars/large.parquet", b"x" * (2 * 1024 * 1024))
        session.finalize_catalog_inventory()


def test_success_receipt_binds_every_artifact_and_registered_catalog_verification(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    registry = _catalog_verifier_registry(publication)
    config = b'{"fixture":true}'
    config_reference = _content_reference("raw", config)
    response = b"archive-response"
    response_reference = {
        "path": "raw/sha256/" + hashlib.sha256(response).hexdigest(),
        "sha256": hashlib.sha256(response).hexdigest(),
        "size_bytes": len(response),
    }
    member = b"verified-uncompressed-member"
    member_reference = {
        "path": "raw/sha256/" + hashlib.sha256(member).hexdigest(),
        "sha256": hashlib.sha256(member).hexdigest(),
        "size_bytes": len(member),
    }
    provider_payload = {
        "checksum_artifact": config_reference,
        "zip_sha256": hashlib.sha256(response).hexdigest(),
        "member_artifact": member_reference,
        "member_sha256": hashlib.sha256(member).hexdigest(),
        "uncompressed_size_bytes": len(member),
        "row_count": 1,
    }
    retrieval, attempt_reference, attempt_body = _transport_retrieval(
        "archive-1",
        response_reference,
        provider_payload=provider_payload,
    )
    retrievals = [retrieval]
    publisher = publication.GenerationPublisher(tmp_path)
    with publisher.begin(request_lock, run_id="exact-success-receipt") as session:
        session.write_raw(str(config_reference["path"]).removeprefix("raw/"), config)
        session.write_raw(
            "sha256/" + hashlib.sha256(response).hexdigest(),
            response,
        )
        session.write_raw(
            "sha256/" + hashlib.sha256(member).hexdigest(),
            member,
        )
        session.write_rest(
            str(attempt_reference["path"]).removeprefix("rest/"),
            attempt_body,
        )
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed", _framed_catalog_bytes(dataset_content)
        )
        session.finalize_catalog_inventory()
        session.finalize_success_receipt(
            _receipt_provenance(
                configuration_reference=config_reference,
                retrievals=retrievals,
            ),
            dataset_content=dataset_content,
            catalog_verifier_id="fixture_framed_catalog/v1",
            catalog_verifier_registry=registry,
        )
        session.finalize_trace_manifest()
        published = session.publish(
            dataset_content=dataset_content,
            storage_phase_ledger=_staged_storage_ledger(publication),
        )

    receipt = load_json_strict(published.read_bytes("receipt/receipt.json"))
    assert set(receipt) == {
        "schema_version",
        "run_id",
        "request_lock_id",
        "dataset_content_id",
        "source_identities",
        "configuration",
        "resolved_universe",
        "resolved_window",
        "retrievals",
        "rest_repairs",
        "coverage",
        "catalog_inventory",
        "artifact_inventory",
        "catalog_verification",
        "provider_proof_verification",
        "tool_versions",
        "terminal_status",
    }
    assert receipt["terminal_status"] == "success"
    assert not (
        tmp_path
        / "generations"
        / published.generation_id
        / "receipt/dataset-row-proof.json"
    ).exists()

    opened = publication.open_committed_generation(
        tmp_path,
        published.generation_id,
        catalog_verifier_registry=registry,
    )
    assert opened.generation_id == published.generation_id


@pytest.mark.parametrize(
    "mutation",
    (
        "universe-extra-series",
        "coverage-digest-mismatch",
        "coverage-duplicate-series",
        "coverage-unknown-field",
        "repair-without-retrieval",
        "prelisting-without-retrieval",
    ),
)
def test_success_receipt_requires_exact_series_bound_coverage_and_repair_evidence(
    tmp_path: Path,
    mutation: str,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    registry = _catalog_verifier_registry(publication)
    config = b"{}"
    run_id = f"coverage-{mutation}"
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id=run_id,
    ) as session:
        config_reference = _write_content(session, "raw", config)
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed", _framed_catalog_bytes(dataset_content)
        )
        session.finalize_catalog_inventory()
        provenance = _receipt_provenance(
            configuration_reference=config_reference,
            retrievals=[],
        )
        coverage = provenance["coverage"]
        assert type(coverage) is list and type(coverage[0]) is dict
        record = coverage[0]
        if mutation == "universe-extra-series":
            instruments = ["OTHER.XEUR", "SOL-EUR.XEUR"]
            provenance["resolved_universe"] = {
                "instrument_ids": instruments,
                "sha256": hashlib.sha256(canonical_json_bytes(instruments)).hexdigest(),
            }
        elif mutation == "coverage-digest-mismatch":
            record["row_stream_sha256"] = "f" * 64
        elif mutation == "coverage-duplicate-series":
            coverage.append(deepcopy(record))
        elif mutation == "coverage-unknown-field":
            record["provider_symbol"] = "SOLEUR"
        elif mutation == "repair-without-retrieval":
            record["repaired_row_count"] = 1
            record["rest_repair_ids"] = ["repair-1"]
            record["repaired_open_ns"] = ["1767225600000000000"]
            provenance["rest_repairs"] = [
                {
                    "schema_version": "nt-v4-validation-rest-repair/v1",
                    "repair_id": "repair-1",
                    "instrument_id": "SOL-EUR.XEUR",
                    "bar_interval_ns": "900000000000",
                    "start_ns": "1767225600000000000",
                    "end_exclusive_ns": "1767226500000000000",
                    "first_source_open_ns": "1767225600000000000",
                    "last_source_open_ns": "1767225600000000000",
                    "row_count": 1,
                    "repaired_open_ns": ["1767225600000000000"],
                    "retrieval_ids": ["missing-retrieval"],
                    "response_artifacts": [],
                    "status": "complete",
                }
            ]
        else:
            record["pre_listing"] = {
                "schema_version": "nt-v4-validation-pre-listing/v1",
                "first_public_open_ns": "1767225600000000000",
                "retrieval_id": "missing-first-public-retrieval",
            }

        with pytest.raises(
            (TypeError, ValueError, publication.PublicationIntegrityError),
            match="coverage|series|universe|repair|retrieval|pre.?listing|field|digest",
        ):
            session.finalize_success_receipt(
                provenance,
                dataset_content=dataset_content,
                catalog_verifier_id="fixture_framed_catalog/v1",
                catalog_verifier_registry=registry,
            )


def test_coverage_evidence_is_constructed_from_acquisition_and_dataset_facts(
    tmp_path: Path,
) -> None:
    publication = _module()
    coverage = importlib.import_module("ntv4.validation.coverage")
    window_module = importlib.import_module("ntv4.validation.window")
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    window_document = _request_lock_document()["resolved_window"]
    assert type(window_document) is dict
    resolved_window = window_module.ResolvedWindow(
        schema_version=window_document["schema_version"],
        mode=window_module.WindowMode(window_document["mode"]),
        start_utc=window_document["start_utc"],
        end_exclusive_utc=window_document["end_exclusive_utc"],
        start_ns=window_document["start_ns"],
        end_exclusive_ns=window_document["end_exclusive_ns"],
        resolution_time_utc=window_document["resolution_time_utc"],
        resolution_time_ns=window_document["resolution_time_ns"],
        settle_buffer_seconds=window_document["settle_buffer_seconds"],
        settled_through_ns=window_document["settled_through_ns"],
        cutoff_alignment_ns=window_document["cutoff_alignment_ns"],
        lookback=window_document["lookback"],
    )
    series = dataset_content.document["series"][0]
    coverage_result = coverage.assess_exact_coverage(
        stream_id="sol_eur_15m",
        instrument_id=series["instrument_id"],
        window=resolved_window,
        duration_ns=series["bar_interval_ns"],
        observations=(
            coverage.BarObservation(
                source_open_ns=series["first_source_open_ns"],
                logical_payload_sha256="5" * 64,
                source_artifact_id="fixture:publication",
                repaired=False,
            ),
        ),
        resource_budget=coverage.CoverageResourceBudget(10, 10, 20),
    ).require_qualified()
    coverage_evidence = publication.build_series_coverage_evidence(
        coverage_result,
        request_lock=request_lock,
        dataset_content=dataset_content,
        rest_repair_ids=(),
        pre_listing_retrieval_id=None,
    )

    assert coverage_evidence["row_stream_sha256"] == series["row_stream_sha256"]
    assert "receipt" not in coverage_evidence
    publisher = publication.GenerationPublisher(tmp_path)
    with publisher.begin(request_lock, run_id="coverage-from-facts") as session:
        configuration_reference = _write_content(session, "raw", b"{}")
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed",
            _framed_catalog_bytes(dataset_content),
        )
        session.finalize_catalog_inventory()
        provenance = _receipt_provenance(
            configuration_reference=configuration_reference,
            retrievals=[],
        )
        provenance["coverage"] = [coverage_evidence]
        session.finalize_success_receipt(
            provenance,
            dataset_content=dataset_content,
            catalog_verifier_id="fixture_framed_catalog/v1",
            catalog_verifier_registry=_catalog_verifier_registry(publication),
        )
        receipt = load_json_strict(
            (tmp_path / "staging/coverage-from-facts/receipt/receipt.json").read_bytes()
        )
        assert receipt["coverage"] == [coverage_evidence]


def test_coverage_builder_rejects_window_different_from_request_lock() -> None:
    publication = _module()
    coverage = importlib.import_module("ntv4.validation.coverage")
    window_module = importlib.import_module("ntv4.validation.window")
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    mismatched_window = window_module.ResolvedWindow(
        schema_version="nt-v4-validation-resolved-window/v1",
        mode=window_module.WindowMode.EXPLICIT,
        start_utc="2025-12-31T23:59:00Z",
        end_exclusive_utc="2026-01-01T00:15:00Z",
        start_ns="1767225540000000000",
        end_exclusive_ns="1767226500000000000",
        resolution_time_utc="2026-01-02T00:00:00Z",
        resolution_time_ns="1767312000000000000",
        settle_buffer_seconds=0,
        settled_through_ns="1767312000000000000",
        cutoff_alignment_ns="60000000000",
        lookback=None,
    )
    series = dataset_content.document["series"][0]
    result = coverage.assess_exact_coverage(
        stream_id="sol_eur_15m",
        instrument_id=series["instrument_id"],
        window=mismatched_window,
        duration_ns=series["bar_interval_ns"],
        observations=(
            coverage.BarObservation(
                source_open_ns=series["first_source_open_ns"],
                logical_payload_sha256="5" * 64,
                source_artifact_id="fixture:window-mismatch",
                repaired=False,
            ),
        ),
        resource_budget=coverage.CoverageResourceBudget(10, 10, 20),
    ).require_qualified()

    with pytest.raises(
        publication.PublicationIntegrityError,
        match="coverage.*window.*request|request.*window.*coverage|window.*lock",
    ):
        publication.build_series_coverage_evidence(
            result,
            request_lock=request_lock,
            dataset_content=dataset_content,
            rest_repair_ids=(),
            pre_listing_retrieval_id=None,
        )


def test_success_receipt_rejects_coverage_window_not_bound_to_request_lock(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id="receipt-window-mismatch",
    ) as session:
        configuration_reference = _write_content(session, "raw", b"{}")
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed",
            _framed_catalog_bytes(dataset_content),
        )
        session.finalize_catalog_inventory()
        provenance = _receipt_provenance(
            configuration_reference=configuration_reference,
            retrievals=[],
        )
        record = provenance["coverage"][0]
        assert type(record) is dict
        _bind_exact_coverage_slots(
            record,
            window_start_ns=1_767_225_540_000_000_000,
            window_end_exclusive_ns=1_767_226_500_000_000_000,
            expected_open_ns=(1_767_225_600_000_000_000,),
        )

        with pytest.raises(
            (ValueError, publication.PublicationIntegrityError),
            match="coverage.*window.*request|request.*window.*coverage|window.*lock",
        ):
            session.finalize_success_receipt(
                provenance,
                dataset_content=dataset_content,
                catalog_verifier_id="fixture_framed_catalog/v1",
                catalog_verifier_registry=_catalog_verifier_registry(publication),
            )


def test_pre_listing_evidence_rejects_unrelated_retrieval_body_substitution(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_document = deepcopy(_request_lock_document())
    resolved_window = request_document["resolved_window"]
    assert type(resolved_window) is dict
    resolved_window["end_exclusive_utc"] = "2026-01-01T00:30:00Z"
    resolved_window["end_exclusive_ns"] = "1767227400000000000"
    request_lock = publication.create_request_lock(request_document)
    first_public = 1_767_226_500_000_000_000
    dataset_content = _dataset_identity(
        request_lock.request_lock_id,
        opened=first_public,
    )
    correct_body = b'{"firstOpenTime":1767226500000}'
    unrelated_body = b'{"firstOpenTime":1767226500001}'
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id="pre-listing-substitution",
    ) as session:
        configuration_reference = _write_content(session, "raw", b"{}")
        correct_response = _write_content(session, "rest", correct_body)
        unrelated_response = _write_content(session, "rest", unrelated_body)
        correct_retrieval, correct_attempt_reference, correct_attempt = (
            _transport_retrieval("first-public-canonical", correct_response)
        )
        unrelated_retrieval, unrelated_attempt_reference, unrelated_attempt = (
            _transport_retrieval("first-public-unrelated", unrelated_response)
        )
        session.write_rest(
            str(correct_attempt_reference["path"]).removeprefix("rest/"),
            correct_attempt,
        )
        session.write_rest(
            str(unrelated_attempt_reference["path"]).removeprefix("rest/"),
            unrelated_attempt,
        )
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed",
            _framed_catalog_bytes(dataset_content),
        )
        session.finalize_catalog_inventory()
        provenance = _receipt_provenance(
            configuration_reference=configuration_reference,
            retrievals=[correct_retrieval, unrelated_retrieval],
        )
        record = provenance["coverage"][0]
        assert type(record) is dict
        series = dataset_content.document["series"][0]
        record.update(
            {
                "expected_last_source_open_ns": str(first_public),
                "observed_first_source_open_ns": str(first_public),
                "observed_last_source_open_ns": str(first_public),
                "expected_row_count": 2,
                "row_stream_sha256": series["row_stream_sha256"],
                "pre_listing": {
                    "schema_version": "nt-v4-validation-pre-listing/v1",
                    "first_public_open_ns": str(first_public),
                    "retrieval_id": "first-public-unrelated",
                    "evidence_id": "first-public-canonical",
                    "response_sha256": correct_response["sha256"],
                },
            }
        )
        _bind_exact_coverage_slots(
            record,
            window_start_ns=1_767_225_600_000_000_000,
            window_end_exclusive_ns=1_767_227_400_000_000_000,
            expected_open_ns=(1_767_225_600_000_000_000, first_public),
        )

        with pytest.raises(
            (ValueError, publication.PublicationIntegrityError),
            match="pre.?listing.*(evidence|response|retrieval)|response.*mismatch",
        ):
            session.finalize_success_receipt(
                provenance,
                dataset_content=dataset_content,
                catalog_verifier_id="fixture_framed_catalog/v1",
                catalog_verifier_registry=_catalog_verifier_registry(publication),
            )


def test_rest_repair_rejects_same_count_wrong_range_slot_substitution(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    repaired_open = 1_767_225_600_000_000_000
    unrelated_open = 1_767_226_500_000_000_000
    response_body = b"[]"
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id="rest-repair-slot-substitution",
    ) as session:
        configuration_reference = _write_content(session, "raw", b"{}")
        response_reference = _write_content(session, "rest", response_body)
        retrieval, attempt_reference, attempt_body = _transport_retrieval(
            "repair-wrong-range",
            response_reference,
        )
        session.write_rest(
            str(attempt_reference["path"]).removeprefix("rest/"),
            attempt_body,
        )
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed",
            _framed_catalog_bytes(dataset_content),
        )
        session.finalize_catalog_inventory()
        provenance = _receipt_provenance(
            configuration_reference=configuration_reference,
            retrievals=[retrieval],
        )
        record = provenance["coverage"][0]
        assert type(record) is dict
        record["repaired_row_count"] = 1
        record["rest_repair_ids"] = ["repair-1"]
        _bind_exact_coverage_slots(
            record,
            window_start_ns=repaired_open,
            window_end_exclusive_ns=unrelated_open,
            expected_open_ns=(repaired_open,),
            repaired_open_ns=(repaired_open,),
        )
        provenance["rest_repairs"] = [
            {
                "schema_version": "nt-v4-validation-rest-repair/v1",
                "repair_id": "repair-1",
                "instrument_id": "SOL-EUR.XEUR",
                "bar_interval_ns": "900000000000",
                "start_ns": str(unrelated_open),
                "end_exclusive_ns": str(unrelated_open + 900_000_000_000),
                "first_source_open_ns": str(unrelated_open),
                "last_source_open_ns": str(unrelated_open),
                "row_count": 1,
                "repaired_open_ns": [str(unrelated_open)],
                "retrieval_ids": ["repair-wrong-range"],
                "response_artifacts": [response_reference],
                "status": "complete",
            }
        ]

        with pytest.raises(
            (ValueError, publication.PublicationIntegrityError),
            match="repair.*(slot|range)|repaired.*mismatch",
        ):
            session.finalize_success_receipt(
                provenance,
                dataset_content=dataset_content,
                catalog_verifier_id="fixture_framed_catalog/v1",
                catalog_verifier_registry=_catalog_verifier_registry(publication),
            )


def test_generic_publication_cross_binds_proofs_through_provider_registry(
    tmp_path: Path,
) -> None:
    publication = _module()
    registry_module = importlib.import_module("ntv4.validation.registry")
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    opened = 1_767_225_600_000_000_000
    response_body = b"provider-specific-response"
    calls: list[tuple[object, ...]] = []

    class RejectingProviderProofValidator:
        provider_adapter_id = "fixture_public/v2"

        def validate_publication_proofs(
            self,
            *,
            rest_repairs: object,
            coverage: object,
            retrievals: object,
            read_artifact: Callable[[str], bytes],
        ) -> None:
            calls.append((rest_repairs, coverage, retrievals))
            assert read_artifact(response_reference["path"]) == response_body
            raise ValueError("typed provider proof mismatch")

    proof_registry = registry_module.ReviewedRegistry(
        (
            registry_module.FactoryRegistration(
                registry_id="fixture_public/v2",
                source_lock=registry_module.SourceLock(
                    "fixture-provider-proof.py",
                    "9" * 64,
                ),
                factory=RejectingProviderProofValidator,
            ),
        )
    )
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id="provider-proof-cross-bind",
    ) as session:
        configuration_reference = _write_content(session, "raw", b"{}")
        response_reference = _write_content(session, "rest", response_body)
        retrieval, attempt_reference, attempt_body = _transport_retrieval(
            "repair-typed-proof",
            response_reference,
        )
        session.write_rest(
            str(attempt_reference["path"]).removeprefix("rest/"),
            attempt_body,
        )
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed",
            _framed_catalog_bytes(dataset_content),
        )
        session.finalize_catalog_inventory()
        provenance = _receipt_provenance(
            configuration_reference=configuration_reference,
            retrievals=[retrieval],
        )
        record = provenance["coverage"][0]
        assert type(record) is dict
        record["repaired_row_count"] = 1
        record["rest_repair_ids"] = ["repair-1"]
        _bind_exact_coverage_slots(
            record,
            window_start_ns=opened,
            window_end_exclusive_ns=opened + 900_000_000_000,
            expected_open_ns=(opened,),
            repaired_open_ns=(opened,),
        )
        provenance["rest_repairs"] = [
            {
                "schema_version": "nt-v4-validation-rest-repair/v1",
                "repair_id": "repair-1",
                "instrument_id": "SOL-EUR.XEUR",
                "bar_interval_ns": "900000000000",
                "start_ns": str(opened),
                "end_exclusive_ns": str(opened + 900_000_000_000),
                "first_source_open_ns": str(opened),
                "last_source_open_ns": str(opened),
                "row_count": 1,
                "repaired_open_ns": [str(opened)],
                "retrieval_ids": ["repair-typed-proof"],
                "response_artifacts": [response_reference],
                "status": "complete",
            }
        ]

        with pytest.raises(
            (ValueError, publication.PublicationIntegrityError),
            match="typed provider proof mismatch",
        ):
            session.finalize_success_receipt(
                provenance,
                dataset_content=dataset_content,
                catalog_verifier_id="fixture_framed_catalog/v1",
                catalog_verifier_registry=_catalog_verifier_registry(publication),
                provider_proof_registry=proof_registry,
            )
    assert len(calls) == 1


def test_success_receipt_rejects_non_content_addressed_retrieval_path(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    registry = _catalog_verifier_registry(publication)
    config = b"{}"
    response = b"response"
    config_digest = hashlib.sha256(config).hexdigest()
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id="arbitrary-retrieval-path",
    ) as session:
        session.write_raw(f"sha256/{config_digest}", config)
        session.write_rest("page.json", response)
        retrieval, attempt_reference, attempt_body = _transport_retrieval(
            "page",
            _reference("rest/page.json", response),
        )
        session.write_rest(
            str(attempt_reference["path"]).removeprefix("rest/"),
            attempt_body,
        )
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed", _framed_catalog_bytes(dataset_content)
        )
        session.finalize_catalog_inventory()
        with pytest.raises(
            publication.PublicationIntegrityError,
            match="content|address|artifact|path|staging|capability",
        ):
            session.finalize_success_receipt(
                _receipt_provenance(
                    configuration_reference=_reference(
                        f"raw/sha256/{config_digest}", config
                    ),
                    retrievals=[retrieval],
                ),
                dataset_content=dataset_content,
                catalog_verifier_id="fixture_framed_catalog/v1",
                catalog_verifier_registry=registry,
            )


def test_receipt_derives_retrieval_time_from_content_addressed_attempt_evidence(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    registry = _catalog_verifier_registry(publication)
    config = b"{}"
    response = b"response-body"
    config_reference = _reference(
        f"raw/sha256/{hashlib.sha256(config).hexdigest()}", config
    )
    response_reference = _reference(
        f"rest/sha256/{hashlib.sha256(response).hexdigest()}", response
    )
    attempt = {
        "schema_version": "nt-v4-validation-http-attempt/v1",
        "request_url": "https://fixture.invalid/page",
        "query_parameters": [["cursor", "0"]],
        "request_sequence": 1,
        "retrieved_at_utc": "2026-01-02T00:00:00.000000001Z",
        "final_url": "https://fixture.invalid/page",
        "http_status": 200,
        "headers": {"content_type": "application/json", "date": None, "etag": None},
        "response_artifact": response_reference,
    }
    attempt_body = canonical_json_bytes(attempt)
    attempt_reference = _reference(
        f"rest/sha256/{hashlib.sha256(attempt_body).hexdigest()}",
        attempt_body,
    )
    provider_payload = {"fixture_artifact_id": "page"}
    retrieval = {
        "schema_version": "nt-v4-validation-retrieval/v1",
        "retrieval_id": "page",
        "transport_evidence_artifact": attempt_reference,
        "provider_provenance": {
            "schema_version": "fixture-retrieval-provenance/v1",
            "payload_sha256": hashlib.sha256(
                canonical_json_bytes(provider_payload)
            ).hexdigest(),
            "payload": provider_payload,
        },
    }

    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id="transport-time-authority",
    ) as session:
        session.write_raw(
            config_reference["path"].removeprefix("raw/"),
            config,
        )
        session.write_rest(
            response_reference["path"].removeprefix("rest/"),
            response,
        )
        session.write_rest(
            attempt_reference["path"].removeprefix("rest/"),
            attempt_body,
        )
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed", _framed_catalog_bytes(dataset_content)
        )
        session.finalize_catalog_inventory()
        session.finalize_success_receipt(
            _receipt_provenance(
                configuration_reference=config_reference,
                retrievals=[retrieval],
            ),
            dataset_content=dataset_content,
            catalog_verifier_id="fixture_framed_catalog/v1",
            catalog_verifier_registry=registry,
        )

        receipt = load_json_strict(
            (
                tmp_path / "staging/transport-time-authority/receipt/receipt.json"
            ).read_bytes()
        )
        assert (
            receipt["retrievals"][0]["retrieved_at_utc"] == attempt["retrieved_at_utc"]
        )
        assert "retrieved_at_utc" not in retrieval


def test_publication_issues_and_enforces_one_artifact_staging_capability(
    tmp_path: Path,
) -> None:
    publication = _module()
    acquisition = importlib.import_module("ntv4.validation.acquisition")
    request_lock = publication.create_request_lock(_request_lock_document())
    publisher = publication.GenerationPublisher(tmp_path / "publication")
    with publisher.begin(request_lock, run_id="bound-artifact-store") as session:
        with session.open_artifact_store() as bound_store:
            bound = bound_store.put_stream(capability="raw", chunks=(b"bound",))
            assert session.bind_artifact_reference(bound) == {
                "path": bound.relative_path,
                "sha256": bound.sha256,
                "size_bytes": bound.size_bytes,
            }

        foreign_store = acquisition.StagingArtifactStore(tmp_path / "foreign")
        foreign = foreign_store.put_stream(capability="raw", chunks=(b"bound",))
        with pytest.raises(
            publication.PublicationIntegrityError,
            match="staging|capability|foreign|artifact",
        ):
            session.bind_artifact_reference(foreign)


def test_artifact_store_issuance_uses_held_run_capability_after_root_swap(
    tmp_path: Path,
) -> None:
    publication = _module()
    root = tmp_path / "publication"
    publisher = publication.GenerationPublisher(root)
    request_lock = publication.create_request_lock(_request_lock_document())
    pinned_root = tmp_path / "pinned-publication"
    replacement_root = root

    with publisher.begin(request_lock, run_id="store-after-root-swap") as session:
        root.rename(pinned_root)
        replacement_root.mkdir()
        store = session.open_artifact_store()
        try:
            reference = store.put_stream(capability="raw", chunks=(b"confined",))
            assert (
                pinned_root / "staging/store-after-root-swap" / reference.relative_path
            ).read_bytes() == b"confined"
            assert not (
                replacement_root
                / "staging/store-after-root-swap"
                / reference.relative_path
            ).exists()
        finally:
            store.close()


def test_publish_revokes_retained_store_and_spool_before_commit_marker(
    tmp_path: Path,
) -> None:
    publication = _module()
    acquisition = importlib.import_module("ntv4.validation.acquisition")
    normalization = importlib.import_module("ntv4.validation.normalization")
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    retained: dict[str, object] = {}
    marker_checks: list[str] = []

    class RevocationCheckingDurability(publication.DurabilityOps):
        def write_bytes(self, path: Path, body: bytes, *, exclusive: bool) -> None:
            if path.name == "COMMITTED.json":
                store = retained["store"]
                stream = retained["stream"]
                with pytest.raises(RuntimeError, match="closed|revok"):
                    store.put_stream(capability="raw", chunks=(b"late",))
                with pytest.raises(RuntimeError, match="closed|revok|clean"):
                    tuple(stream)
                marker_checks.append("revoked")
            super().write_bytes(path, body, exclusive=exclusive)

    publisher = publication.GenerationPublisher(
        tmp_path,
        durability=RevocationCheckingDurability(),
    )
    with publisher.begin(request_lock, run_id="revoke-before-marker") as session:
        store = session.open_artifact_store()
        retained["store"] = store
        configuration = store.put_stream(capability="raw", chunks=(b"{}",))
        configuration_reference = session.bind_artifact_reference(configuration)
        opened = int(_request_lock_document()["resolved_window"]["start_ns"])
        duration = 900_000_000_000
        candidate = normalization.ProviderBarCandidate(
            data_requirements_id="a" * 64,
            provider_adapter_id="fixture_public/v2",
            instrument_id="SOL-EUR.XEUR",
            venue="XEUR",
            market_type="spot",
            bar_interval_ns=str(duration),
            source_open_ns=str(opened),
            source_close_inclusive_ns=str(opened + duration - 1_000_000),
            source_unit_ns="1000000",
            open="100",
            high="102",
            low="99.5",
            close="101.25",
            volume="3.5",
            source_artifact_id="fixture:retained-spool",
            source_row_number=1,
        )
        stream = acquisition.ProviderCandidateStream.create(
            store,
            (candidate,),
            maximum_count=1,
        )
        retained["stream"] = stream
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed",
            _framed_catalog_bytes(dataset_content),
        )
        session.finalize_catalog_inventory()
        session.finalize_success_receipt(
            _receipt_provenance(
                configuration_reference=configuration_reference,
                retrievals=[],
            ),
            dataset_content=dataset_content,
            catalog_verifier_id="fixture_framed_catalog/v1",
            catalog_verifier_registry=_catalog_verifier_registry(publication),
        )
        session.finalize_trace_manifest()
        published = session.publish(
            dataset_content=dataset_content,
            storage_phase_ledger=_staged_storage_ledger(publication),
        )

        assert marker_checks == ["revoked"]
        with pytest.raises(RuntimeError, match="closed|revok"):
            store.put_stream(capability="rest", chunks=(b"post-publish",))
        with pytest.raises(RuntimeError, match="closed|revok|clean"):
            tuple(stream)
        assert (
            load_json_strict(published.read_bytes("receipt/receipt.json"))[
                "terminal_status"
            ]
            == "success"
        )


@pytest.mark.parametrize(
    "mutation",
    ("commit-marker", "catalog-inventory", "catalog-and-inventory"),
)
def test_published_generation_rechecks_verified_snapshot_on_every_read(
    tmp_path: Path,
    mutation: str,
) -> None:
    publication = _module()
    published, _, dataset_content = _fill_bound_and_publish(
        publication.GenerationPublisher(tmp_path),
        run_id=f"snapshot-{mutation}",
    )
    root = tmp_path / "generations" / published.generation_id
    try:
        if mutation == "commit-marker":
            (root / "COMMITTED.json").write_bytes(b"substituted-marker")
            with pytest.raises(
                publication.PublicationIntegrityError,
                match="commit|marker|snapshot|hash|verified",
            ):
                published.read_bytes("COMMITTED.json")
        elif mutation == "catalog-inventory":
            (root / "catalog/inventory.json").write_bytes(b"{}")
            with pytest.raises(
                publication.PublicationIntegrityError,
                match="catalog|inventory|snapshot|hash|verified",
            ):
                published.read_bytes("catalog/inventory.json")
        else:
            catalog_path = root / "catalog/bars/rows.framed"
            substitute = _framed_catalog_bytes(dataset_content) + b"substitute"
            catalog_path.write_bytes(substitute)
            inventory_path = root / "catalog/inventory.json"
            inventory = load_json_strict(inventory_path.read_bytes())
            entry = next(
                item
                for item in inventory["files"]
                if item["path"] == "catalog/bars/rows.framed"
            )
            entry["size_bytes"] = len(substitute)
            entry["sha256"] = hashlib.sha256(substitute).hexdigest()
            inventory_path.write_bytes(canonical_json_bytes(inventory))
            with pytest.raises(
                publication.PublicationIntegrityError,
                match="catalog|inventory|snapshot|hash|verified",
            ):
                with published.open_catalog_reader() as reader:
                    reader.read_bytes("bars/rows.framed")
    finally:
        published.close()


def test_post_rename_verifier_mutation_is_revalidated_and_quarantined(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    config = b"{}"

    def mutate_after_post_rename(call: int) -> None:
        if call != 3:
            return
        generations = list((tmp_path / "generations").iterdir())
        assert len(generations) == 1
        (generations[0] / "catalog/bars/rows.framed").write_bytes(b"mutated")

    registry = _catalog_verifier_registry(
        publication,
        after_verify=mutate_after_post_rename,
    )
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id="post-rename-verifier-mutation",
    ) as session:
        config_reference = _write_content(session, "raw", config)
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed", _framed_catalog_bytes(dataset_content)
        )
        session.finalize_catalog_inventory()
        session.finalize_success_receipt(
            _receipt_provenance(
                configuration_reference=config_reference,
                retrievals=[],
            ),
            dataset_content=dataset_content,
            catalog_verifier_id="fixture_framed_catalog/v1",
            catalog_verifier_registry=registry,
        )
        session.finalize_trace_manifest()

        with pytest.raises(
            publication.PublicationIntegrityError,
            match="post.rename|catalog|hash|quarantin|verifier|validation",
        ):
            session.publish(
                dataset_content=dataset_content,
                storage_phase_ledger=_staged_storage_ledger(publication),
            )

        assert list((tmp_path / "generations").iterdir()) == []
        assert (tmp_path / "staging/post-rename-verifier-mutation").is_dir()


def test_success_receipt_rejects_unbound_or_missing_retrieval_artifact(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    registry = _catalog_verifier_registry(publication)
    config = b"{}"
    config_reference = _content_reference("raw", config)
    with publication.GenerationPublisher(tmp_path).begin(
        request_lock,
        run_id="missing-retrieval-binding",
    ) as session:
        session.write_raw(str(config_reference["path"]).removeprefix("raw/"), config)
        _write_content(session, "rest", b"[]")
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed", _framed_catalog_bytes(dataset_content)
        )
        session.finalize_catalog_inventory()
        with pytest.raises(
            publication.PublicationIntegrityError,
            match="artifact|retrieval|unbound|missing",
        ):
            session.finalize_success_receipt(
                _receipt_provenance(
                    configuration_reference=config_reference,
                    retrievals=[],
                ),
                dataset_content=dataset_content,
                catalog_verifier_id="fixture_framed_catalog/v1",
                catalog_verifier_registry=registry,
            )


def test_catalog_verifier_recomputes_dataset_at_publish_and_open(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    registry = _catalog_verifier_registry(publication)
    publisher = publication.GenerationPublisher(tmp_path)
    config = b"{}"
    config_reference = _content_reference("raw", config)
    with publisher.begin(request_lock, run_id="semantic-catalog") as session:
        session.write_raw(str(config_reference["path"]).removeprefix("raw/"), config)
        session.finalize_artifact_inventory()
        framed = bytearray(_framed_catalog_bytes(dataset_content))
        framed[-5:] = b"9.99}"
        session.write_catalog("bars/rows.framed", bytes(framed))
        session.finalize_catalog_inventory()
        with pytest.raises(
            (ValueError, publication.PublicationIntegrityError),
            match="catalog|dataset|row|digest|canonical|JSON",
        ):
            session.finalize_success_receipt(
                _receipt_provenance(
                    configuration_reference=config_reference,
                    retrievals=[],
                ),
                dataset_content=dataset_content,
                catalog_verifier_id="fixture_framed_catalog/v1",
                catalog_verifier_registry=registry,
            )


def test_publish_rejects_semantically_equivalent_verifier_with_different_source_lock(
    tmp_path: Path,
) -> None:
    publication = _module()
    request_lock = publication.create_request_lock(_request_lock_document())
    dataset_content = _dataset_identity(request_lock.request_lock_id)
    original_registry = _catalog_verifier_registry(
        publication,
        source_sha256="f" * 64,
    )
    replacement_registry = _catalog_verifier_registry(
        publication,
        source_sha256="e" * 64,
    )
    config = b"{}"
    publisher = publication.GenerationPublisher(tmp_path)
    with publisher.begin(request_lock, run_id="verifier-source-swap") as session:
        config_reference = _write_content(session, "raw", config)
        session.finalize_artifact_inventory()
        session.write_catalog(
            "bars/rows.framed",
            _framed_catalog_bytes(dataset_content),
        )
        session.finalize_catalog_inventory()
        session.finalize_success_receipt(
            _receipt_provenance(
                configuration_reference=config_reference,
                retrievals=[],
            ),
            dataset_content=dataset_content,
            catalog_verifier_id="fixture_framed_catalog/v1",
            catalog_verifier_registry=original_registry,
        )
        receipt = load_json_strict(
            (
                tmp_path / "staging/verifier-source-swap/receipt/receipt.json"
            ).read_bytes()
        )
        assert receipt["catalog_verification"]["verifier_source_lock"] == {
            "source_id": "fixture-verifier.py",
            "source_sha256": "f" * 64,
        }
        session._catalog_verifier_registry = replacement_registry
        session.finalize_trace_manifest()
        with pytest.raises(
            publication.PublicationIntegrityError,
            match="verifier|source|lock|catalog",
        ):
            session.publish(
                dataset_content=dataset_content,
                storage_phase_ledger=_staged_storage_ledger(publication),
            )


def test_open_rejects_same_verifier_id_and_behavior_under_different_source_lock(
    tmp_path: Path,
) -> None:
    publication = _module()
    publisher = publication.GenerationPublisher(tmp_path)
    published, _, _ = _fill_bound_and_publish(
        publisher,
        run_id="verifier-source-open",
    )

    with pytest.raises(
        (ValueError, publication.PublicationIntegrityError),
        match="verifier|source|lock|catalog",
    ):
        publication.open_committed_generation(
            tmp_path,
            published.generation_id,
            catalog_verifier_registry=_catalog_verifier_registry(
                publication,
                source_sha256="e" * 64,
            ),
        )

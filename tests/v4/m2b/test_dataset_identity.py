from __future__ import annotations

from dataclasses import replace
import hashlib
import importlib
import inspect
from types import ModuleType

import pytest

from ntv4.validation.canonical import canonical_json_bytes


DURATION_15M = 900_000_000_000
DURATION_1H = 3_600_000_000_000
OPEN_NS = 1_767_225_600_000_000_000


def _module(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        pytest.fail(f"Task 5 module is not implemented: {exc}")


def _normalized(
    *,
    instrument_id: str = "SOL-EUR.XEUR",
    duration_ns: int = DURATION_15M,
    source_open_ns: int = OPEN_NS,
    close: str = "101.25",
    artifact: str = "fixture:a",
) -> object:
    normalization = _module("ntv4.validation.normalization")
    bar = normalization.NormalizedBar(
        schema_version="nt-v4-validation-normalized-bar/v1",
        data_requirements_id="a" * 64,
        provider_adapter_id="fixture_public/v2",
        instrument_id=instrument_id,
        venue="XEUR",
        market_type="spot",
        bar_interval_ns=str(duration_ns),
        source_open_ns=str(source_open_ns),
        ts_event_ns=str(source_open_ns + duration_ns),
        ts_init_ns=str(source_open_ns + duration_ns),
        open="100",
        high="102",
        low="99.5",
        close=close,
        volume="3.5",
    )
    provenance = normalization.BarProvenance(
        source_close_inclusive_ns=str(source_open_ns + duration_ns - 1_000_000),
        source_unit_ns="1000000",
        source_artifact_id=artifact,
        source_row_number=1,
    )
    return normalization.NormalizedBarRecord(bar=bar, provenance=provenance)


def test_logical_dedupe_records_identical_overlap_and_rejects_conflict() -> None:
    dataset = _module("ntv4.validation.dataset")
    first = _normalized(artifact="monthly:a")
    identical = _normalized(artifact="daily:b")

    reconciled = dataset.deduplicate_normalized_records((first, identical))
    assert reconciled.records == (first,)
    assert reconciled.identical_overlaps[0].source_artifact_ids == (
        "monthly:a",
        "daily:b",
    )

    with pytest.raises(ValueError, match="conflict|duplicate"):
        dataset.deduplicate_normalized_records(
            (first, _normalized(close="101.5", artifact="rest:c"))
        )


def test_normalized_bar_bytes_and_row_stream_use_exact_literal_preimage() -> None:
    dataset = _module("ntv4.validation.dataset")
    record = _normalized()
    row_bytes = canonical_json_bytes(record.bar.to_dict())
    digest = hashlib.sha256(b"nt-v4-validation-row-stream/v1\0")
    digest.update(len(row_bytes).to_bytes(8, "big"))
    digest.update(row_bytes)

    assert dataset.normalized_bar_bytes(record.bar) == row_bytes
    assert dataset.hash_normalized_series((record.bar,)) == digest.hexdigest()


def test_series_use_utf8_instrument_then_numeric_duration_then_numeric_open_order() -> (
    None
):
    dataset = _module("ntv4.validation.dataset")
    records = (
        _normalized(
            instrument_id="ZED.XEUR",
            duration_ns=DURATION_15M,
            source_open_ns=OPEN_NS,
        ),
        _normalized(
            instrument_id="ALPHA.XEUR",
            duration_ns=DURATION_1H,
            source_open_ns=OPEN_NS,
        ),
        _normalized(
            instrument_id="ALPHA.XEUR",
            duration_ns=DURATION_15M,
            source_open_ns=OPEN_NS + DURATION_15M,
        ),
        _normalized(
            instrument_id="ALPHA.XEUR",
            duration_ns=DURATION_15M,
            source_open_ns=OPEN_NS,
        ),
    )
    identity = dataset.build_dataset_content(
        records,
        strategy_adapter_id="portable_strategy/v1",
        provider_adapter_id="fixture_public/v2",
        data_requirements_id="a" * 64,
        request_lock_id="b" * 64,
        instrument_set_id="c" * 64,
    )

    assert [
        (series["instrument_id"], series["bar_interval_ns"])
        for series in identity.document["series"]
    ] == [
        ("ALPHA.XEUR", str(DURATION_15M)),
        ("ALPHA.XEUR", str(DURATION_1H)),
        ("ZED.XEUR", str(DURATION_15M)),
    ]
    assert identity.document["series"][0]["first_source_open_ns"] == str(OPEN_NS)
    assert identity.document["series"][0]["last_source_open_ns"] == str(
        OPEN_NS + DURATION_15M
    )


def test_dataset_content_document_and_domain_separated_id_are_exact() -> None:
    dataset = _module("ntv4.validation.dataset")
    record = _normalized()
    row_hash = dataset.hash_normalized_series((record.bar,))
    identity = dataset.build_dataset_content(
        (record,),
        strategy_adapter_id="portable_strategy/v1",
        provider_adapter_id="fixture_public/v2",
        data_requirements_id="a" * 64,
        request_lock_id="b" * 64,
        instrument_set_id="c" * 64,
    )
    expected = {
        "schema_version": "nt-v4-validation-dataset-content/v1",
        "strategy_adapter_id": "portable_strategy/v1",
        "provider_adapter_id": "fixture_public/v2",
        "data_requirements_id": "a" * 64,
        "request_lock_id": "b" * 64,
        "normalized_row_schema_version": "nt-v4-validation-normalized-bar/v1",
        "instrument_set_id": "c" * 64,
        "series": [
            {
                "instrument_id": "SOL-EUR.XEUR",
                "bar_interval_ns": str(DURATION_15M),
                "row_count": 1,
                "first_source_open_ns": str(OPEN_NS),
                "last_source_open_ns": str(OPEN_NS),
                "row_stream_sha256": row_hash,
            }
        ],
    }
    expected_id = hashlib.sha256(
        b"nt-v4-validation-dataset-content/v1\0" + canonical_json_bytes(expected)
    ).hexdigest()

    assert identity.document == expected
    assert identity.dataset_content_id == expected_id


def test_empty_and_duplicate_key_series_are_denied_before_hashing() -> None:
    dataset = _module("ntv4.validation.dataset")
    with pytest.raises(ValueError, match="empty|at least one"):
        dataset.hash_normalized_series(())
    with pytest.raises(ValueError, match="empty|at least one"):
        dataset.build_dataset_content(
            (),
            strategy_adapter_id="portable_strategy/v1",
            provider_adapter_id="fixture_public/v2",
            data_requirements_id="a" * 64,
            request_lock_id="b" * 64,
            instrument_set_id="c" * 64,
        )
    first = _normalized()
    with pytest.raises(ValueError, match="duplicate.*key"):
        dataset.build_dataset_content(
            (
                first,
                replace(
                    first, provenance=replace(first.provenance, source_artifact_id="b")
                ),
            ),
            strategy_adapter_id="portable_strategy/v1",
            provider_adapter_id="fixture_public/v2",
            data_requirements_id="a" * 64,
            request_lock_id="b" * 64,
            instrument_set_id="c" * 64,
        )


def test_dataset_operations_reconstruct_mutated_bars_and_provenance() -> None:
    dataset = _module("ntv4.validation.dataset")
    mutated_bar_record = _normalized()
    object.__setattr__(mutated_bar_record.bar, "open", "-1")
    with pytest.raises(ValueError, match="open|positive|canonical"):
        dataset.normalized_bar_bytes(mutated_bar_record.bar)
    with pytest.raises(ValueError, match="open|positive|canonical"):
        dataset.build_dataset_content(
            (mutated_bar_record,),
            strategy_adapter_id="portable_strategy/v1",
            provider_adapter_id="fixture_public/v2",
            data_requirements_id="a" * 64,
            request_lock_id="b" * 64,
            instrument_set_id="c" * 64,
        )

    mutated_provenance_record = _normalized()
    object.__setattr__(
        mutated_provenance_record.provenance,
        "source_row_number",
        0,
    )
    with pytest.raises(ValueError, match="row|positive|provenance"):
        dataset.deduplicate_normalized_records((mutated_provenance_record,))


def _dataset_identity_from_document(document: dict[str, object]) -> object:
    dataset = _module("ntv4.validation.dataset")
    body = canonical_json_bytes(document)
    identity = hashlib.sha256(
        b"nt-v4-validation-dataset-content/v1\0" + body
    ).hexdigest()
    return dataset.DatasetContentIdentity(body, identity)


def test_dataset_identity_rejects_noncanonical_or_unknown_document_bytes() -> None:
    dataset = _module("ntv4.validation.dataset")
    valid = dataset.build_dataset_content(
        (_normalized(),),
        strategy_adapter_id="portable_strategy/v1",
        provider_adapter_id="fixture_public/v2",
        data_requirements_id="a" * 64,
        request_lock_id="b" * 64,
        instrument_set_id="c" * 64,
    )
    padded = b" " + valid.canonical_bytes
    with pytest.raises(ValueError, match="canonical"):
        dataset.DatasetContentIdentity(padded, valid.dataset_content_id)

    unknown = valid.document
    unknown["unbound"] = True
    with pytest.raises(ValueError, match="field|shape|unknown"):
        _dataset_identity_from_document(unknown)


@pytest.mark.parametrize(
    "mutation",
    ("empty-count", "bad-order", "bad-bounds", "bad-alignment"),
)
def test_dataset_identity_revalidates_series_shape_order_and_count(
    mutation: str,
) -> None:
    dataset = _module("ntv4.validation.dataset")
    identity = dataset.build_dataset_content(
        (
            _normalized(instrument_id="ALPHA.XEUR"),
            _normalized(instrument_id="ZED.XEUR"),
        ),
        strategy_adapter_id="portable_strategy/v1",
        provider_adapter_id="fixture_public/v2",
        data_requirements_id="a" * 64,
        request_lock_id="b" * 64,
        instrument_set_id="c" * 64,
    )
    document = identity.document
    if mutation == "empty-count":
        document["series"][0]["row_count"] = 0
    elif mutation == "bad-order":
        document["series"] = list(reversed(document["series"]))
    elif mutation == "bad-bounds":
        document["series"][0]["first_source_open_ns"] = str(OPEN_NS + 1)
    else:
        document["series"][0]["first_source_open_ns"] = str(OPEN_NS + 1)
        document["series"][0]["last_source_open_ns"] = str(OPEN_NS + 1)
    with pytest.raises(ValueError, match="series|row|order|count|bound"):
        _dataset_identity_from_document(document)


def test_dataset_identity_stays_compact_without_duplicate_all_row_proof() -> None:
    dataset = _module("ntv4.validation.dataset")
    records = (
        _normalized(source_open_ns=OPEN_NS),
        _normalized(source_open_ns=OPEN_NS + DURATION_15M),
    )
    identity = dataset.build_dataset_content(
        records,
        strategy_adapter_id="portable_strategy/v1",
        provider_adapter_id="fixture_public/v2",
        data_requirements_id="a" * 64,
        request_lock_id="b" * 64,
        instrument_set_id="c" * 64,
    )

    assert not hasattr(identity, "row_proof_bytes")
    assert not hasattr(dataset, "DATASET_ROW_PROOF_SCHEMA_VERSION")
    assert len(identity.canonical_bytes) < 2_000
    reconstructed = dataset.DatasetContentIdentity(
        identity.canonical_bytes,
        identity.dataset_content_id,
    )
    assert reconstructed.canonical_bytes == identity.canonical_bytes


def test_dataset_builder_streams_one_shot_ordered_records_without_materializing_proof() -> (
    None
):
    dataset = _module("ntv4.validation.dataset")
    yielded = 0

    def records() -> object:
        nonlocal yielded
        for index in range(2_048):
            yielded += 1
            yield _normalized(source_open_ns=OPEN_NS + index * DURATION_15M)

    identity = dataset.build_dataset_content(
        records(),
        strategy_adapter_id="portable_strategy/v1",
        provider_adapter_id="fixture_public/v2",
        data_requirements_id="a" * 64,
        request_lock_id="b" * 64,
        instrument_set_id="c" * 64,
    )
    assert yielded == 2_048
    assert identity.document["series"][0]["row_count"] == 2_048
    assert len(identity.canonical_bytes) < 2_000

    source = inspect.getsource(dataset.build_dataset_content)
    assert "proof_series" not in source
    assert "row_proof" not in source


def test_dataset_series_hash_accepts_a_one_shot_stream_and_rejects_out_of_order() -> (
    None
):
    dataset = _module("ntv4.validation.dataset")
    bars = (
        _normalized(source_open_ns=OPEN_NS + index * DURATION_15M).bar
        for index in range(3)
    )
    assert dataset.hash_normalized_series(bars) == dataset.hash_normalized_series(
        tuple(
            _normalized(source_open_ns=OPEN_NS + index * DURATION_15M).bar
            for index in range(3)
        )
    )

    with pytest.raises(ValueError, match="order|source-open|monotonic"):
        dataset.hash_normalized_series(
            iter(
                (
                    _normalized(source_open_ns=OPEN_NS + DURATION_15M).bar,
                    _normalized(source_open_ns=OPEN_NS).bar,
                )
            )
        )

from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
from types import MappingProxyType

import pytest
import yaml

from ntv4.validation import comparison, trace as trace_module
from ntv4.validation.canonical import canonical_json_bytes
from ntv4.validation.contracts import TraceRecordSchema
from ntv4.validation.trace import (
    StreamingTraceArtifact,
    StreamingTraceManifest,
    TraceSegmentManifest,
)


REPO = Path(__file__).resolve().parents[3]


def _object_schema(
    schema_id: str,
    fields: dict[str, str],
) -> dict[str, object]:
    return {
        "schema_id": schema_id,
        "schema_version": "v1",
        "root": {
            "fields": {
                name: {"type": field_type} for name, field_type in fields.items()
            },
            "type": "object",
        },
    }


CONFIGURATION_SCHEMA = _object_schema(
    "task4-test-configuration",
    {"initial_equity": "string", "slots": "integer"},
)
STRATEGY_ACCOUNTING_SCHEMA = _object_schema(
    "task4-test-strategy-accounting",
    {"realized_pnl": "string"},
)
ACTOR_STATE_SCHEMA = _object_schema(
    "task4-test-actor-state",
    {"open_trades": "integer", "state_version": "string"},
)
PORTFOLIO_STATE_SCHEMA = _object_schema(
    "task4-test-portfolio-state",
    {"equity": "string"},
)
PROJECTION_CONTRACT = comparison.build_bounded_projection_contract(
    simulation_contract_sha256="d" * 64,
    configuration_identity_schema=CONFIGURATION_SCHEMA,
    strategy_local_accounting_schema=STRATEGY_ACCOUNTING_SCHEMA,
    actor_state_schema=ACTOR_STATE_SCHEMA,
    portfolio_state_schema=PORTFOLIO_STATE_SCHEMA,
)


def _source(seed: str) -> comparison.ComparisonSourceIdentity:
    return comparison.ComparisonSourceIdentity(
        repository="strategy",
        commit=seed * 40,
        tree=seed * 40,
        source_binding_id=f"source/{seed}",
    )


def _segment_digest(seed: str, ordinal: int) -> str:
    if ordinal == 0:
        return seed * 64
    return hashlib.sha256(f"{seed}:{ordinal}".encode()).hexdigest()


def _trace_artifact(
    seed: str,
    *,
    record_count: int = 1,
    segment_count: int = 1,
    compressed_seed: str | None = None,
    retained: bool | None = None,
    trace_schemas: tuple[TraceRecordSchema, ...] = (),
) -> StreamingTraceArtifact:
    segments = tuple(
        TraceSegmentManifest(
            ordinal=ordinal,
            file_name=f"{ordinal:08d}-{compressed_digest}.jsonl.gz",
            record_count=record_count,
            trace_sequence_start=ordinal * record_count,
            trace_sequence_end_exclusive=(ordinal + 1) * record_count,
            uncompressed_size=record_count,
            uncompressed_sha256=uncompressed_digest,
            compressed_size=1,
            compressed_sha256=compressed_digest,
        )
        for ordinal in range(segment_count)
        for uncompressed_digest in (_segment_digest(seed, ordinal),)
        for compressed_digest in (_segment_digest(compressed_seed or seed, ordinal),)
    )
    total_record_count = record_count * segment_count
    manifest = StreamingTraceManifest(
        observation_binding_sha256=seed * 64,
        trace_schemas=trace_schemas,
        segment_count_limit=segment_count,
        segment_record_limit=record_count,
        segment_uncompressed_limit=record_count,
        record_count=total_record_count,
        evaluation_count=total_record_count,
        canonical_trace_size=total_record_count,
        canonical_trace_sha256=seed * 64,
        segments=segments,
    )
    manifest_bytes = canonical_json_bytes(manifest.to_dict())
    retain_segments = seed == "1" if retained is None else retained
    return StreamingTraceArtifact(
        manifest=manifest,
        manifest_bytes=manifest_bytes,
        manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
        output_directory=(
            Path("/content-addressed-primary") if retain_segments else None
        ),
    )


def _projection(
    seed: str,
    *,
    slots: int,
    record_count: int = 1,
    segment_count: int = 1,
    compressed_seed: str | None = None,
    orders=(),
    retained: bool | None = None,
    trace_schemas: tuple[TraceRecordSchema, ...] = (),
    projection_contract: comparison.BoundedProjectionContract = PROJECTION_CONTRACT,
):
    return comparison.build_bounded_comparison_projection(
        projection_contract=projection_contract,
        source_identity=_source(seed),
        configuration_identity={"initial_equity": "400", "slots": slots},
        dataset_identity_sha256="a" * 64,
        instrument_set_identity_sha256="b" * 64,
        engine_identity_sha256="c" * 64,
        trace_artifact=_trace_artifact(
            seed,
            record_count=record_count,
            segment_count=segment_count,
            compressed_seed=compressed_seed,
            retained=retained,
            trace_schemas=trace_schemas,
        ),
        strategy_local_accounting={"realized_pnl": "0"},
        native_accounting=[
            {
                "account_id": "SIM-001",
                "account_type": "CASH",
                "balances": [
                    {
                        "currency": "USDT",
                        "free": "399.9 USDT",
                        "locked": "0 USDT",
                        "total": "399.9 USDT",
                    }
                ],
                "commissions": [{"currency": "USDT", "money": "0.1 USDT"}],
                "event_count": 1,
            }
        ],
        orders=orders,
        fills=(),
        positions=(),
        actor_state={"open_trades": 0, "state_version": "v1"},
        portfolio_state={"equity": "400"},
    )


def _parse_projection(
    raw: dict[str, object],
    *,
    seed: str,
    expected_contract: comparison.BoundedProjectionContract = PROJECTION_CONTRACT,
    expected_manifest_bytes: bytes | None = None,
) -> comparison.BoundedComparisonProjection:
    manifest_bytes = (
        _trace_artifact(seed).manifest_bytes
        if expected_manifest_bytes is None
        else expected_manifest_bytes
    )
    return comparison.parse_bounded_comparison_projection(
        canonical_json_bytes(raw),
        expected_contract=expected_contract,
        expected_manifest_bytes=manifest_bytes,
    )


def _rebind(bound: dict[str, object]) -> None:
    bound["sha256"] = hashlib.sha256(canonical_json_bytes(bound["value"])).hexdigest()


@pytest.mark.parametrize(
    "identity_name",
    [
        "dataset_sha256",
        "instrument_set_sha256",
        "engine_sha256",
        "trace_schema_sha256",
    ],
)
def test_comparison_rejects_immutable_shared_identity_mismatch(
    identity_name: str,
) -> None:
    baseline = _projection("1", slots=15)
    if identity_name == "trace_schema_sha256":
        deployed = _projection(
            "2",
            slots=10,
            trace_schemas=(
                TraceRecordSchema(
                    record_type="configuration",
                    record_variant="lifecycle_event",
                    payload_schema_version="nt-v4-configuration-event/v1",
                ),
            ),
        )
    else:
        deployed_raw = _projection("2", slots=10).to_dict()
        deployed_raw["identities"][identity_name] = "e" * 64
        deployed = _parse_projection(
            deployed_raw,
            seed="2",
            expected_contract=PROJECTION_CONTRACT,
        )

    with pytest.raises(ValueError, match=rf"shared {identity_name} mismatch"):
        comparison.build_bounded_deployed_comparison(
            expected_contract=PROJECTION_CONTRACT,
            baseline=baseline,
            deployed=deployed,
        )


def test_projection_rejects_simulation_contract_identity_mismatch() -> None:
    raw = _projection("2", slots=10).to_dict()
    raw["identities"]["simulation_contract_sha256"] = "e" * 64

    with pytest.raises(
        ValueError,
        match="simulation contract identity does not match projection contract",
    ):
        _parse_projection(
            raw,
            seed="2",
            expected_contract=PROJECTION_CONTRACT,
        )


@pytest.mark.parametrize(
    ("row_name", "field_name", "unknown"),
    [
        ("account", "commissions", False),
        ("account", "unexpected", True),
        ("balance", "total", False),
        ("balance", "unexpected", True),
        ("commission", "money", False),
        ("commission", "unexpected", True),
    ],
)
def test_projection_rejects_incomplete_or_unknown_native_accounting_fields(
    row_name: str,
    field_name: str,
    unknown: bool,
) -> None:
    raw = _projection("1", slots=15).to_dict()
    bound = raw["accounting"]["native_account_and_commission_summary"]
    account = bound["value"][0]
    row = {
        "account": account,
        "balance": account["balances"][0],
        "commission": account["commissions"][0],
    }[row_name]
    if unknown:
        row[field_name] = "forbidden"
    else:
        del row[field_name]
    _rebind(bound)

    with pytest.raises(ValueError, match="fields mismatch"):
        _parse_projection(
            raw,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
        )


def test_projection_rejects_empty_native_accounting_summary() -> None:
    raw = _projection("1", slots=15).to_dict()
    bound = raw["accounting"]["native_account_and_commission_summary"]
    bound["value"] = []
    _rebind(bound)

    with pytest.raises(ValueError, match="native accounting must contain an account"):
        _parse_projection(
            raw,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
        )


@pytest.mark.parametrize(
    ("projection_name", "field_name"),
    [
        ("configuration", "slots"),
        ("strategy_local", "realized_pnl"),
        ("actor", "open_trades"),
        ("portfolio", "equity"),
    ],
)
@pytest.mark.parametrize("unknown", [False, True])
def test_projection_rejects_missing_or_unknown_schema_bound_fields(
    projection_name: str,
    field_name: str,
    unknown: bool,
) -> None:
    raw = _projection("1", slots=15).to_dict()
    bound = {
        "configuration": raw["configuration_identity"],
        "strategy_local": raw["accounting"]["strategy_local"],
        "actor": raw["final_state"]["actor"],
        "portfolio": raw["final_state"]["portfolio"],
    }[projection_name]
    if unknown:
        bound["value"]["unexpected"] = "forbidden"
    else:
        del bound["value"][field_name]
    _rebind(bound)

    with pytest.raises(ValueError, match="fields mismatch"):
        _parse_projection(
            raw,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
        )


@pytest.mark.parametrize(
    ("projection_name", "field_name", "new_type", "new_value"),
    [
        ("configuration_identity", "slots", "string", "10"),
        ("strategy_local_accounting", "realized_pnl", "integer", 0),
        ("actor_state", "open_trades", "string", "0"),
        ("portfolio_state", "equity", "integer", 400),
    ],
)
def test_report_requires_independently_expected_projection_contract(
    projection_name: str,
    field_name: str,
    new_type: str,
    new_value: object,
) -> None:
    schemas = {
        "configuration_identity": deepcopy(CONFIGURATION_SCHEMA),
        "strategy_local_accounting": deepcopy(STRATEGY_ACCOUNTING_SCHEMA),
        "actor_state": deepcopy(ACTOR_STATE_SCHEMA),
        "portfolio_state": deepcopy(PORTFOLIO_STATE_SCHEMA),
    }
    schemas[projection_name]["root"]["fields"][field_name]["type"] = new_type
    collusive_contract = comparison.build_bounded_projection_contract(
        simulation_contract_sha256="d" * 64,
        configuration_identity_schema=schemas["configuration_identity"],
        strategy_local_accounting_schema=schemas["strategy_local_accounting"],
        actor_state_schema=schemas["actor_state"],
        portfolio_state_schema=schemas["portfolio_state"],
    )
    projections = []
    for seed, slots in (("1", 15), ("2", 10)):
        raw = _projection(seed, slots=slots).to_dict()
        raw["projection_contract_sha256"] = collusive_contract.sha256
        bound = {
            "configuration_identity": raw["configuration_identity"],
            "strategy_local_accounting": raw["accounting"]["strategy_local"],
            "actor_state": raw["final_state"]["actor"],
            "portfolio_state": raw["final_state"]["portfolio"],
        }[projection_name]
        bound["value"][field_name] = new_value
        _rebind(bound)
        projections.append(
            _parse_projection(
                raw,
                seed=seed,
                expected_contract=collusive_contract,
            )
        )

    with pytest.raises(ValueError, match="projection contract SHA-256 mismatch"):
        comparison.build_bounded_deployed_comparison(
            expected_contract=PROJECTION_CONTRACT,
            baseline=projections[0],
            deployed=projections[1],
        )


@pytest.mark.parametrize(
    ("projection_name", "field_name"),
    [
        ("configuration_identity", "initial_equity"),
        ("actor_state", "state_version"),
    ],
)
def test_expected_projection_contract_prevents_collusive_schema_shrink(
    projection_name: str,
    field_name: str,
) -> None:
    schemas = {
        "configuration_identity": deepcopy(CONFIGURATION_SCHEMA),
        "strategy_local_accounting": deepcopy(STRATEGY_ACCOUNTING_SCHEMA),
        "actor_state": deepcopy(ACTOR_STATE_SCHEMA),
        "portfolio_state": deepcopy(PORTFOLIO_STATE_SCHEMA),
    }
    del schemas[projection_name]["root"]["fields"][field_name]
    collusive_contract = comparison.build_bounded_projection_contract(
        simulation_contract_sha256="d" * 64,
        configuration_identity_schema=schemas["configuration_identity"],
        strategy_local_accounting_schema=schemas["strategy_local_accounting"],
        actor_state_schema=schemas["actor_state"],
        portfolio_state_schema=schemas["portfolio_state"],
    )
    projections = []
    for seed, slots in (("1", 15), ("2", 10)):
        raw = _projection(seed, slots=slots).to_dict()
        raw["projection_contract_sha256"] = collusive_contract.sha256
        bound = {
            "configuration_identity": raw["configuration_identity"],
            "strategy_local_accounting": raw["accounting"]["strategy_local"],
            "actor_state": raw["final_state"]["actor"],
            "portfolio_state": raw["final_state"]["portfolio"],
        }[projection_name]
        del bound["value"][field_name]
        _rebind(bound)
        with pytest.raises(
            ValueError,
            match="projection contract SHA-256 mismatch",
        ):
            _parse_projection(
                raw,
                seed=seed,
                expected_contract=PROJECTION_CONTRACT,
            )
        projections.append(
            _parse_projection(
                raw,
                seed=seed,
                expected_contract=collusive_contract,
            )
        )

    with pytest.raises(ValueError, match="projection contract SHA-256 mismatch"):
        comparison.build_bounded_deployed_comparison(
            expected_contract=PROJECTION_CONTRACT,
            baseline=projections[0],
            deployed=projections[1],
        )


def test_projection_schema_rejects_value_type_drift_after_rehash() -> None:
    raw = _projection("1", slots=15).to_dict()
    actor = raw["final_state"]["actor"]
    actor["value"]["open_trades"] = "0"
    _rebind(actor)

    with pytest.raises(TypeError, match="open_trades must be an exact integer"):
        _parse_projection(
            raw,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
        )


@pytest.mark.parametrize("unknown", [False, True])
def test_projection_schema_rejects_missing_or_unknown_schema_node_fields(
    unknown: bool,
) -> None:
    actor_schema = deepcopy(ACTOR_STATE_SCHEMA)
    open_trades_schema = actor_schema["root"]["fields"]["open_trades"]
    if unknown:
        open_trades_schema["unexpected"] = True
    else:
        del open_trades_schema["type"]

    with pytest.raises(ValueError, match="schema node|fields mismatch"):
        comparison.build_bounded_projection_contract(
            simulation_contract_sha256="d" * 64,
            configuration_identity_schema=CONFIGURATION_SCHEMA,
            strategy_local_accounting_schema=STRATEGY_ACCOUNTING_SCHEMA,
            actor_state_schema=actor_schema,
            portfolio_state_schema=PORTFOLIO_STATE_SCHEMA,
        )


@pytest.mark.parametrize("unknown", [False, True])
def test_projection_contract_rejects_missing_or_unknown_fields(unknown: bool) -> None:
    raw = PROJECTION_CONTRACT.to_dict()
    if unknown:
        raw["unexpected"] = True
    else:
        del raw["schemas"]["portfolio_state"]
    document = canonical_json_bytes(raw)

    with pytest.raises(ValueError, match="fields mismatch"):
        comparison.parse_bounded_projection_contract(
            document,
            expected_sha256=hashlib.sha256(document).hexdigest(),
        )


def test_projection_contract_rejects_tamper_against_reviewed_digest() -> None:
    raw = PROJECTION_CONTRACT.to_dict()
    raw["schemas"]["actor_state"]["schema_version"] = "v2"

    with pytest.raises(
        ValueError,
        match="bounded projection contract SHA-256 mismatch",
    ):
        comparison.parse_bounded_projection_contract(
            canonical_json_bytes(raw),
            expected_sha256=PROJECTION_CONTRACT.sha256,
        )


def test_external_projection_classifies_bounded_complete_identities() -> None:
    baseline = _projection("1", slots=15)
    deployed = _projection("2", slots=10)

    report = comparison.build_bounded_deployed_comparison(
        expected_contract=PROJECTION_CONTRACT,
        baseline=baseline,
        deployed=deployed,
    )

    fields = {item["path"]: item for item in report.to_dict()["fields"]}
    assert fields["/configuration_identity/value/slots"]["classification"] == (
        "changed"
    )
    assert fields["/identities/dataset_sha256"]["classification"] == "equal"
    assert fields["/trace/manifest_sha256"]["classification"] == "changed"
    assert {item["classification"] for item in fields.values()} <= {
        "equal",
        "changed",
        "not_comparable",
    }


def test_every_bounded_leaf_retains_values_hashes_reasons_and_sources() -> None:
    baseline = _projection("1", slots=15)
    deployed = _projection("2", slots=10)
    reason = "actor implementations expose intentionally different counters"

    report = comparison.build_bounded_deployed_comparison(
        expected_contract=PROJECTION_CONTRACT,
        baseline=baseline,
        deployed=deployed,
        not_comparable={"/final_state/actor/value/open_trades": reason},
    )

    document = report.to_dict()
    fields = {item["path"]: item for item in document["fields"]}
    changed = fields["/configuration_identity/value/slots"]
    assert changed["classification"] == "changed"
    assert changed["baseline_value"] == 15
    assert changed["deployed_value"] == 10
    assert changed["baseline_value_sha256"] == hashlib.sha256(b"15").hexdigest()
    assert changed["deployed_value_sha256"] == hashlib.sha256(b"10").hexdigest()
    assert changed["reason"] == "exact_canonical_difference"
    declared = fields["/final_state/actor/value/open_trades"]
    assert declared["classification"] == "not_comparable"
    assert declared["reason"] == reason
    for field in fields.values():
        assert field["baseline_source"] == baseline.source_identity.to_dict()
        assert field["deployed_source"] == deployed.source_identity.to_dict()
        assert field["classification"] in {"equal", "changed", "not_comparable"}
        assert field["reason"]


def test_projection_keeps_only_streamed_aggregate_and_manifest_identities() -> None:
    yielded: list[int] = []

    def orders():
        for ordinal in range(3):
            yielded.append(ordinal)
            yield MappingProxyType({"order_id": f"order-{ordinal}"})

    projection = _projection("1", slots=15, orders=orders())
    document = projection.to_dict()

    assert yielded == [0, 1, 2]
    assert document["aggregates"]["orders"]["count"] == 3
    assert set(document["aggregates"]["orders"]) == {
        "count",
        "ordered_sha256",
    }
    assert "records" not in document["trace"]
    assert set(document["trace"]) == {
        "evaluation_count",
        "manifest_sha256",
        "ordered_segment_count",
        "ordered_segment_inventory_sha256",
        "record_count",
        "segment_inventory_json_pointer",
        "storage_mode",
    }
    assert "manifest" not in document["trace"]
    assert document["trace"]["storage_mode"] == "content_addressed_primary"


@pytest.mark.parametrize("forbidden", ["score", "tolerance", "parity", "threshold"])
def test_projection_rejects_forbidden_or_unknown_semantic_fields(
    forbidden: str,
) -> None:
    raw = _projection("1", slots=15).to_dict()
    raw[forbidden] = True

    with pytest.raises(ValueError, match="fields mismatch"):
        _parse_projection(
            raw,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
        )


def test_projection_rejects_missing_unknown_nested_and_unbound_fields() -> None:
    valid = _projection("1", slots=15).to_dict()

    missing = deepcopy(valid)
    del missing["identities"]["dataset_sha256"]
    with pytest.raises(ValueError, match="fields mismatch"):
        _parse_projection(
            missing,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
        )

    unknown_nested = deepcopy(valid)
    unknown_nested["trace"]["unknown"] = 1
    with pytest.raises(ValueError, match="fields mismatch"):
        _parse_projection(
            unknown_nested,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
        )

    unbound_manifest = deepcopy(valid)
    unbound_manifest["trace"]["manifest_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="not bound"):
        _parse_projection(
            unbound_manifest,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
        )

    unbound_inventory = deepcopy(valid)
    unbound_inventory["trace"]["ordered_segment_inventory_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="not bound"):
        _parse_projection(
            unbound_inventory,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
        )

    unbound_configuration = deepcopy(valid)
    unbound_configuration["configuration_identity"]["value"]["slots"] = 9
    with pytest.raises(ValueError, match="not bound"):
        _parse_projection(
            unbound_configuration,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
        )


@pytest.mark.parametrize(
    ("mutation", "match"),
    [
        ("missing_commitment", "fields mismatch"),
        ("reordered_manifest_inventory", "ordinal is not contiguous"),
        ("changed_manifest_inventory", "not bound"),
        ("broken_manifest_link", "not bound"),
    ],
)
def test_projection_inventory_commitment_fails_closed(
    mutation: str,
    match: str,
) -> None:
    artifact = _trace_artifact("1", segment_count=2)
    raw = _projection("1", slots=15, segment_count=2).to_dict()
    expected_manifest_bytes = artifact.manifest_bytes

    if mutation == "missing_commitment":
        del raw["trace"]["ordered_segment_inventory_sha256"]
    elif mutation == "reordered_manifest_inventory":
        manifest = artifact.manifest.to_dict()
        manifest["segments"].reverse()
        expected_manifest_bytes = canonical_json_bytes(manifest)
    elif mutation == "changed_manifest_inventory":
        manifest = artifact.manifest.to_dict()
        manifest["segments"][0]["compressed_sha256"] = "f" * 64
        manifest["segments"][0]["file_name"] = f"00000000-{'f' * 64}.jsonl.gz"
        expected_manifest_bytes = canonical_json_bytes(manifest)
    else:
        raw["trace"]["manifest_sha256"] = "f" * 64

    with pytest.raises(ValueError, match=match):
        _parse_projection(
            raw,
            seed="1",
            expected_contract=PROJECTION_CONTRACT,
            expected_manifest_bytes=expected_manifest_bytes,
        )


def test_projection_parser_rejects_over_ceiling_expected_manifest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scaled_ceiling = 256
    projection = _projection("1", slots=15).to_dict()
    monkeypatch.setattr(
        comparison,
        "STREAMING_TRACE_MAX_MANIFEST_BYTES",
        scaled_ceiling,
    )
    monkeypatch.setattr(
        trace_module,
        "STREAMING_TRACE_MAX_MANIFEST_BYTES",
        scaled_ceiling,
    )
    artifact = _trace_artifact("1")
    expected_manifest_bytes = artifact.manifest_bytes
    projection_trace = projection["trace"]
    assert type(projection_trace) is dict
    projection_trace["manifest_sha256"] = artifact.manifest_sha256
    projection_trace["ordered_segment_inventory_sha256"] = (
        comparison._ordered_segment_inventory_sha256(
            artifact.manifest.to_dict(),
            artifact.manifest_sha256,
        )
    )

    assert len(expected_manifest_bytes) == 1_421
    with pytest.raises(
        ValueError,
        match="expected trace manifest exceeds supported byte ceiling",
    ):
        comparison.parse_bounded_comparison_projection(
            canonical_json_bytes(projection),
            expected_contract=PROJECTION_CONTRACT,
            expected_manifest_bytes=expected_manifest_bytes,
        )


def test_changed_segment_digest_links_to_primary_content_addressed_inventory() -> None:
    baseline = _projection("1", slots=15)
    deployed = _projection("2", slots=15)

    document = comparison.build_bounded_deployed_comparison(
        expected_contract=PROJECTION_CONTRACT,
        baseline=baseline,
        deployed=deployed,
    ).to_dict()

    baseline_trace = baseline.to_dict()["trace"]
    deployed_trace = deployed.to_dict()["trace"]
    linkage = document["segment_inventory_linkage"]
    assert linkage["primary"] == {
        "manifest_sha256": baseline_trace["manifest_sha256"],
        "ordered_segment_count": 1,
        "ordered_segment_inventory_sha256": baseline_trace[
            "ordered_segment_inventory_sha256"
        ],
        "segment_inventory_json_pointer": "/segments",
    }
    assert linkage["deployed"] == {
        "manifest_sha256": deployed_trace["manifest_sha256"],
        "ordered_segment_count": 1,
        "ordered_segment_inventory_sha256": deployed_trace[
            "ordered_segment_inventory_sha256"
        ],
        "segment_inventory_json_pointer": "/segments",
    }
    primary_segment = _trace_artifact("1").manifest.segments[0]
    deployed_segment = _trace_artifact("2").manifest.segments[0]
    assert getattr(primary_segment, linkage["ordinal_field"]) == 0
    assert getattr(deployed_segment, linkage["ordinal_field"]) == 0
    assert all(
        getattr(primary_segment, field) != getattr(deployed_segment, field)
        for field in linkage["digest_fields"]
    )


def test_uncompressed_digest_change_still_links_to_primary_inventory() -> None:
    baseline = _projection("1", slots=15)
    deployed = _projection("2", slots=15, compressed_seed="1")

    linkage = comparison.build_bounded_deployed_comparison(
        expected_contract=PROJECTION_CONTRACT,
        baseline=baseline,
        deployed=deployed,
    ).to_dict()["segment_inventory_linkage"]

    primary = _trace_artifact("1").manifest.segments[0]
    candidate = _trace_artifact("2", compressed_seed="1").manifest.segments[0]
    assert primary.compressed_sha256 == candidate.compressed_sha256
    assert primary.uncompressed_sha256 != candidate.uncompressed_sha256
    assert (
        linkage["primary"]["ordered_segment_inventory_sha256"]
        != linkage["deployed"]["ordered_segment_inventory_sha256"]
    )


def test_legacy_size_regression_and_projection_does_not_duplicate_trace_leaves() -> (
    None
):
    profile = yaml.safe_load(
        (REPO / "config/v4/validation/storage/ntv3-observed-v1.yaml").read_text(
            encoding="utf-8"
        )
    )
    trace = profile["trace"]
    assert trace["deterministic_compression"]["canonical_bytes"] == 41_693
    assert trace["comparison_observation"]["canonical_bytes"] == 4_632_914
    assert trace["comparison_observation"]["compressed_bytes"] == 208_228

    small = comparison.build_bounded_deployed_comparison(
        expected_contract=PROJECTION_CONTRACT,
        baseline=_projection("1", slots=15, record_count=1),
        deployed=_projection("2", slots=10, record_count=1),
    )
    full_segment = comparison.build_bounded_deployed_comparison(
        expected_contract=PROJECTION_CONTRACT,
        baseline=_projection("1", slots=15, record_count=65_536),
        deployed=_projection("2", slots=10, record_count=65_536),
    )

    assert small.to_dict()["field_count"] == full_segment.to_dict()["field_count"]
    assert len(full_segment.canonical_bytes) - len(small.canonical_bytes) < 128
    assert len(full_segment.canonical_bytes) < 208_228
    assert all(
        "/records/" not in item["path"] for item in full_segment.to_dict()["fields"]
    )


def test_task6_fixed_allowance_is_segment_count_invariant_with_bound_inventory_links() -> (
    None
):
    fixed_allowance = 66_098
    totals: dict[int, int] = {}
    reports: dict[int, dict[str, object]] = {}
    projections: dict[
        int,
        tuple[
            comparison.BoundedComparisonProjection,
            comparison.BoundedComparisonProjection,
        ],
    ] = {}

    for segment_count in (1, 2, 8):
        baseline = _projection(
            "1",
            slots=15,
            segment_count=segment_count,
        )
        deployed = _projection(
            "2",
            slots=10,
            segment_count=segment_count,
        )
        report = comparison.build_bounded_deployed_comparison(
            expected_contract=PROJECTION_CONTRACT,
            baseline=baseline,
            deployed=deployed,
        )
        totals[segment_count] = (
            len(baseline.canonical_bytes)
            + len(deployed.canonical_bytes)
            + len(report.canonical_bytes)
        )
        reports[segment_count] = report.to_dict()
        projections[segment_count] = (baseline, deployed)

    assert len(set(totals.values())) == 1 and max(totals.values()) <= fixed_allowance, (
        f"bounded comparison totals {totals} must be segment-count invariant and "
        f"must not exceed the {fixed_allowance}-byte fixed allowance"
    )

    baseline, deployed = projections[8]
    baseline_trace = baseline.to_dict()["trace"]
    deployed_trace = deployed.to_dict()["trace"]
    linkage = reports[8]["segment_inventory_linkage"]
    assert linkage == {
        "deployed": {
            "manifest_sha256": deployed_trace["manifest_sha256"],
            "ordered_segment_count": 8,
            "ordered_segment_inventory_sha256": deployed_trace[
                "ordered_segment_inventory_sha256"
            ],
            "segment_inventory_json_pointer": "/segments",
        },
        "digest_fields": ["compressed_sha256", "uncompressed_sha256"],
        "ordinal_field": "ordinal",
        "primary": {
            "manifest_sha256": baseline_trace["manifest_sha256"],
            "ordered_segment_count": 8,
            "ordered_segment_inventory_sha256": baseline_trace[
                "ordered_segment_inventory_sha256"
            ],
            "segment_inventory_json_pointer": "/segments",
        },
        "record_count_field": "record_count",
    }

    primary_segments = _trace_artifact("1", segment_count=8).manifest.segments
    deployed_segments = _trace_artifact("2", segment_count=8).manifest.segments
    for ordinal, (primary, candidate) in enumerate(
        zip(primary_segments, deployed_segments, strict=True)
    ):
        assert getattr(primary, linkage["ordinal_field"]) == ordinal
        assert getattr(candidate, linkage["ordinal_field"]) == ordinal
        assert all(
            getattr(primary, field) != getattr(candidate, field)
            for field in linkage["digest_fields"]
        )


def test_bounded_report_rejects_unknown_score_even_if_canonical() -> None:
    baseline = _projection("1", slots=15)
    deployed = _projection("2", slots=10)
    raw = comparison.build_bounded_deployed_comparison(
        expected_contract=PROJECTION_CONTRACT,
        baseline=baseline,
        deployed=deployed,
    ).to_dict()
    raw["score"] = 1

    with pytest.raises(ValueError, match="fields mismatch"):
        comparison.parse_bounded_deployed_comparison_report(
            canonical_json_bytes(raw),
            expected_contract=PROJECTION_CONTRACT,
            expected_baseline=baseline,
            expected_deployed=deployed,
        )


def test_comparison_rejects_redundant_deployed_trace_retention() -> None:
    with pytest.raises(ValueError, match="deployed.*digest-only"):
        comparison.build_bounded_deployed_comparison(
            expected_contract=PROJECTION_CONTRACT,
            baseline=_projection("1", slots=15, retained=True),
            deployed=_projection("2", slots=10, retained=True),
        )


def test_bounded_report_rejects_non_exact_classification() -> None:
    baseline = _projection("1", slots=15)
    deployed = _projection("2", slots=10)
    raw = comparison.build_bounded_deployed_comparison(
        expected_contract=PROJECTION_CONTRACT,
        baseline=baseline,
        deployed=deployed,
    ).to_dict()
    raw["fields"][0]["classification"] = "parity"

    with pytest.raises(ValueError, match="classification"):
        comparison.parse_bounded_deployed_comparison_report(
            canonical_json_bytes(raw),
            expected_contract=PROJECTION_CONTRACT,
            expected_baseline=baseline,
            expected_deployed=deployed,
        )


@pytest.mark.parametrize(
    "mutation",
    ["field_removed", "baseline_projection_rebound", "inventory_linkage_rebound"],
)
def test_persisted_bounded_report_rejects_canonical_integrity_mutation(
    mutation: str,
) -> None:
    baseline = _projection("1", slots=15)
    deployed = _projection("2", slots=10)
    raw = comparison.build_bounded_deployed_comparison(
        expected_contract=PROJECTION_CONTRACT,
        baseline=baseline,
        deployed=deployed,
    ).to_dict()
    if mutation == "field_removed":
        del raw["fields"][0]
        raw["field_count"] -= 1
    elif mutation == "baseline_projection_rebound":
        raw["baseline_projection_sha256"] = "f" * 64
    else:
        raw["segment_inventory_linkage"]["primary"][
            "ordered_segment_inventory_sha256"
        ] = "f" * 64

    with pytest.raises(
        ValueError,
        match="bounded report does not match independently expected inputs",
    ):
        comparison.parse_bounded_deployed_comparison_report(
            canonical_json_bytes(raw),
            expected_contract=PROJECTION_CONTRACT,
            expected_baseline=baseline,
            expected_deployed=deployed,
        )


def test_persisted_report_requires_exact_not_comparable_declarations() -> None:
    baseline = _projection("1", slots=15)
    deployed = _projection("2", slots=10)
    declarations = {
        "/final_state/actor/value/open_trades": (
            "independently reviewed actor-state difference"
        )
    }
    report = comparison.build_bounded_deployed_comparison(
        expected_contract=PROJECTION_CONTRACT,
        baseline=baseline,
        deployed=deployed,
        not_comparable=declarations,
    )

    parsed = comparison.parse_bounded_deployed_comparison_report(
        report.canonical_bytes,
        expected_contract=PROJECTION_CONTRACT,
        expected_baseline=baseline,
        expected_deployed=deployed,
        not_comparable=declarations,
    )
    assert parsed.canonical_bytes == report.canonical_bytes

    with pytest.raises(
        ValueError,
        match="bounded report does not match independently expected inputs",
    ):
        comparison.parse_bounded_deployed_comparison_report(
            report.canonical_bytes,
            expected_contract=PROJECTION_CONTRACT,
            expected_baseline=baseline,
            expected_deployed=deployed,
        )

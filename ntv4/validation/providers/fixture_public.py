"""Network-free portability provider used by deterministic validation tests."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from ..acquisition import (
    AcquisitionStoragePolicy,
    ProviderFetchResult,
    ProviderPlanningRequest,
    StagingArtifactStore,
)
from ..canonical import require_sha256, require_u64_string, validate_json_count
from ..contracts import (
    PROVIDER_CAPABILITY_SCHEMA_VERSION,
    MarketType,
    ProviderCapability,
    ProviderStreamCapability,
    StreamKind,
)
from ..normalization import ProviderBarCandidate
from ..outcomes import ChildOutcome, OutcomeCode


FIXTURE_ADAPTER_ID = "fixture_public/v2"
FIXTURE_CAPABILITY_ID = "fixture-candles/v2"
FIXTURE_SELECTOR_SCHEMA = "fixture-selector/v2"
FIXTURE_DURATION_NS = "900000000000"
FIXTURE_ACQUISITION_POLICY_REF = "fixture_archive_rest/v1"


@dataclass(frozen=True)
class FixturePlanItem:
    stream_id: str
    provider_instrument_code: str
    instrument_id: str
    duration_ns: str
    venue: str
    market_type: str

    def __post_init__(self) -> None:
        for value, field_name in (
            (self.stream_id, "stream_id"),
            (self.provider_instrument_code, "provider_instrument_code"),
            (self.instrument_id, "instrument_id"),
            (self.venue, "venue"),
            (self.market_type, "market_type"),
        ):
            if type(value) is not str or not value:
                raise ValueError(f"fixture plan {field_name} must be nonempty")
        require_u64_string(self.duration_ns)
        if int(self.duration_ns) <= 0:
            raise ValueError("fixture plan duration must be positive")
        if self.instrument_id != f"{self.provider_instrument_code}.{self.venue}":
            raise ValueError("fixture plan instrument identity mismatch")


@dataclass(frozen=True)
class FixturePlan:
    data_requirements_id: str
    items: tuple[FixturePlanItem, ...]
    acquisition_policy_ref: str

    def __post_init__(self) -> None:
        require_sha256(
            self.data_requirements_id,
            field_name="data_requirements_id",
        )
        if type(self.items) is not tuple or not self.items:
            raise ValueError("fixture plan requires at least one exact item")
        if any(type(item) is not FixturePlanItem for item in self.items):
            raise TypeError("fixture plan items must be exact FixturePlanItem values")
        stream_ids = tuple(item.stream_id for item in self.items)
        if len(stream_ids) != len(set(stream_ids)):
            raise ValueError("fixture plan contains duplicate stream items")
        if self.acquisition_policy_ref != FIXTURE_ACQUISITION_POLICY_REF:
            raise ValueError("unsupported fixture acquisition policy")


@dataclass(frozen=True)
class FixtureArtifact:
    artifact_id: str
    row_count: int

    def __post_init__(self) -> None:
        if type(self.artifact_id) is not str or not self.artifact_id:
            raise ValueError("fixture artifact_id must be nonempty")
        validate_json_count(self.row_count)


class FixturePublicAdapter:
    """Resolve checked fixture codes without network or quote conventions."""

    adapter_id = FIXTURE_ADAPTER_ID
    capability = ProviderCapability(
        schema_version=PROVIDER_CAPABILITY_SCHEMA_VERSION,
        capability_id=FIXTURE_CAPABILITY_ID,
        provider_adapter_id=FIXTURE_ADAPTER_ID,
        venues=("XEUR",),
        market_types=(MarketType.SPOT,),
        stream_capabilities=(
            ProviderStreamCapability(
                capability_id=FIXTURE_CAPABILITY_ID,
                data_kind=StreamKind.BAR,
                duration_ns=FIXTURE_DURATION_NS,
                price_type="last",
                aggregation_type="external",
            ),
        ),
        selector_schema_versions=(FIXTURE_SELECTOR_SCHEMA,),
    )

    def __init__(self, *, rows: tuple[Mapping[str, object], ...] = ()) -> None:
        if type(rows) is not tuple:
            raise TypeError("fixture rows must be an exact tuple")
        snapshots: list[Mapping[str, object]] = []
        for row in rows:
            if type(row) is not dict:
                raise TypeError("each fixture row must be an exact dictionary")
            if any(type(key) is not str for key in row):
                raise TypeError("fixture row keys must be exact strings")
            snapshots.append(MappingProxyType(dict(row)))
        self._rows = tuple(snapshots)

    def plan(self, request: ProviderPlanningRequest) -> FixturePlan:
        if type(request) is not ProviderPlanningRequest:
            raise TypeError("request must be an exact ProviderPlanningRequest")
        if request.provider_adapter_id != self.adapter_id:
            raise ValueError("fixture planning adapter identity mismatch")
        if request.acquisition_policy_ref != FIXTURE_ACQUISITION_POLICY_REF:
            raise ValueError("unsupported fixture acquisition policy")
        codes: dict[str, str] = {}
        for selector in request.instrument_selectors:
            if selector.selector_schema_version != FIXTURE_SELECTOR_SCHEMA:
                raise ValueError("unsupported fixture selector schema")
            if set(selector.selector_payload) != {"instrument_code"}:
                raise ValueError("fixture selector has an invalid shape")
            code = selector.selector_payload["instrument_code"]
            if type(code) is not str or not code:
                raise ValueError("fixture instrument_code must be a nonempty string")
            codes[selector.instrument_key] = code
        items: list[FixturePlanItem] = []
        for stream in request.streams:
            try:
                code = codes[stream.instrument_key]
            except KeyError as exc:
                raise ValueError("fixture stream has no resolved selector") from exc
            items.append(
                FixturePlanItem(
                    stream_id=stream.stream_id,
                    provider_instrument_code=code,
                    instrument_id=f"{code}.{request.venue}",
                    duration_ns=stream.duration_ns,
                    venue=request.venue,
                    market_type=request.market_type,
                )
            )
        return FixturePlan(
            data_requirements_id=request.data_requirements_id,
            items=tuple(items),
            acquisition_policy_ref=request.acquisition_policy_ref,
        )

    def fetch(
        self,
        plan: FixturePlan,
        storage_policy: AcquisitionStoragePolicy,
        artifact_store: StagingArtifactStore,
    ) -> ProviderFetchResult:
        if type(plan) is not FixturePlan:
            raise TypeError("plan must be an exact FixturePlan")
        if type(storage_policy) is not AcquisitionStoragePolicy:
            raise TypeError("storage_policy must be exact")
        if type(artifact_store) is not StagingArtifactStore:
            raise TypeError("artifact_store must be exact")
        if artifact_store.root != storage_policy.generation_root:
            raise ValueError("artifact store and storage generation root disagree")
        plan = FixturePlan(
            data_requirements_id=plan.data_requirements_id,
            items=tuple(
                FixturePlanItem(
                    stream_id=item.stream_id,
                    provider_instrument_code=item.provider_instrument_code,
                    instrument_id=item.instrument_id,
                    duration_ns=item.duration_ns,
                    venue=item.venue,
                    market_type=item.market_type,
                )
                for item in plan.items
            ),
            acquisition_policy_ref=plan.acquisition_policy_ref,
        )
        if (
            plan.acquisition_policy_ref != FIXTURE_ACQUISITION_POLICY_REF
            or storage_policy.acquisition_policy_ref != FIXTURE_ACQUISITION_POLICY_REF
        ):
            raise ValueError("unsupported fixture acquisition policy")
        candidates: list[ProviderBarCandidate] = []
        artifacts: list[FixtureArtifact] = []
        outcomes: list[ChildOutcome] = []
        for item in plan.items:
            selected = tuple(
                row
                for row in self._rows
                if row.get("instrument_code") == item.provider_instrument_code
            )
            artifact_id = f"fixture:{item.stream_id}"
            for row_number, row in enumerate(selected, start=1):
                expected_fields = {
                    "instrument_code",
                    "source_open_ns",
                    "source_close_inclusive_ns",
                    "source_unit_ns",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                }
                if set(row) != expected_fields:
                    raise ValueError("fixture row has an invalid shape")
                values: dict[str, str] = {}
                for field_name in expected_fields - {"instrument_code"}:
                    value = row[field_name]
                    if type(value) is not str:
                        raise TypeError(f"fixture {field_name} must be a string")
                    values[field_name] = value
                candidates.append(
                    ProviderBarCandidate(
                        data_requirements_id=plan.data_requirements_id,
                        provider_adapter_id=self.adapter_id,
                        instrument_id=item.instrument_id,
                        venue=item.venue,
                        market_type=item.market_type,
                        bar_interval_ns=item.duration_ns,
                        source_open_ns=values["source_open_ns"],
                        source_close_inclusive_ns=values["source_close_inclusive_ns"],
                        source_unit_ns=values["source_unit_ns"],
                        open=values["open"],
                        high=values["high"],
                        low=values["low"],
                        close=values["close"],
                        volume=values["volume"],
                        source_artifact_id=artifact_id,
                        source_row_number=row_number,
                    )
                )
            artifacts.append(FixtureArtifact(artifact_id, len(selected)))
            outcome = (
                OutcomeCode.SUCCESS if selected else OutcomeCode.DATA_VALIDATION_FAILURE
            )
            outcomes.append(ChildOutcome(item.stream_id, outcome))
        return ProviderFetchResult(
            candidates=tuple(candidates),
            artifacts=tuple(artifacts),
            child_outcomes=tuple(outcomes),
        )


__all__ = [
    "FIXTURE_ADAPTER_ID",
    "FIXTURE_ACQUISITION_POLICY_REF",
    "FIXTURE_CAPABILITY_ID",
    "FIXTURE_DURATION_NS",
    "FIXTURE_SELECTOR_SCHEMA",
    "FixtureArtifact",
    "FixturePlan",
    "FixturePlanItem",
    "FixturePublicAdapter",
]

"""Verified public Spot archives and credential-free repair for one provider."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
import csv
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
import hashlib
from io import BytesIO, StringIO
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from types import MappingProxyType
from urllib.parse import urlsplit
import zipfile

from ntv4.marketdata import binance_public as _binance_public

from ..acquisition import (
    AcquisitionStoragePolicy,
    CANDIDATE_SPOOL_OVERHEAD_BYTES,
    MAX_CANDIDATE_RECORD_BYTES,
    ProviderCandidateStream,
    ProviderFetchResult,
    ProviderPlanningRequest,
    StagingArtifactStore,
    StoredArtifactReference,
    provider_candidate_bytes,
    provider_candidate_from_bytes,
)
from ..canonical import (
    canonical_json_bytes,
    load_json_strict,
    normalize_decimal_string,
    require_canonical_utc_timestamp,
    require_sha256,
    require_u64_string,
    validate_json_count,
)
from ..contracts import (
    PROVIDER_CAPABILITY_SCHEMA_VERSION,
    MarketType,
    ProviderCapability,
    ProviderStreamCapability,
    StreamKind,
)
from ..coverage import (
    DiskPreflightResult,
    DiskPreflightStatus,
    EvidenceBasedDiskPreflightResult,
    ExactSourceArtifact,
    InsufficientDiskSpaceError,
    RemoteArtifactEstimateTarget,
    UnknownContentLengthError,
    expected_slot_bounds,
    run_evidence_based_disk_preflight,
)
from ..normalization import ProviderBarCandidate
from ..outcomes import ChildOutcome, OutcomeCode
from ..registry import validate_registry_id
from ..storage import ExactRatio, StorageObservationProfile, checked_add_u64
from ..window import ResolvedWindow


BINANCE_ADAPTER_ID = "binance_spot_public/v1"
BINANCE_CAPABILITY_ID = "binance-spot-public/v1"
BINANCE_SELECTOR_SCHEMA = "binance-spot-selector/v1"
BINANCE_ACQUISITION_POLICY_REF = "binance-archive-rest/v1"
BINANCE_FIVE_MINUTE_CAPABILITY_ID = "binance-spot-bars-5m/v1"
BINANCE_ONE_HOUR_CAPABILITY_ID = "binance-spot-bars-1h/v1"
BINANCE_SPOT_INFO = _binance_public.BINANCE_SPOT_INFO
BINANCE_SPOT_KLINES = _binance_public.BINANCE_SPOT_KLINES
MAX_REST_RESPONSE_BYTES = 1024 * 1024
MAX_EXCHANGE_INFO_RESPONSE_BYTES = 1024 * 1024
MAX_CHECKSUM_RESPONSE_BYTES = 256
SQLITE_INDEX_AND_METADATA_BYTES_PER_CANDIDATE = 3 * MAX_CANDIDATE_RECORD_BYTES
SQLITE_STATE_FIXED_OVERHEAD_BYTES = 4 * 1024 * 1024

ARCHIVE_ORIGIN = "https://data.binance.vision"
ARCHIVE_TIMESTAMP_TRANSITION_NS = 1_735_689_600_000_000_000
EXPECTED_UPSTREAM_BINDING_SHA256 = (
    "a04c1eb65cf5f77870e8e2a38869cad3af30d5bb4adff574ab654e36fe514763"
)

_SYMBOL_RE = re.compile(r"^[A-Z0-9]+$")
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_CHECKSUM_RE = re.compile(r"^([0-9a-f]{64})(?:  | \*)([^/\\\s]+)$")
_ARCHIVE_PATH_RE = re.compile(
    r"^/data/spot/(?P<cadence>monthly|daily)/klines/"
    r"(?P<directory_symbol>[A-Z0-9]+)/(?P<directory_interval>5m|1h)/"
    r"(?P<filename_symbol>[A-Z0-9]+)-(?P<filename_interval>5m|1h)-"
    r"(?P<period>[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?)\.zip$"
)


class ArchiveCadence(str, Enum):
    MONTHLY = "monthly"
    DAILY = "daily"


class SourceStatus(str, Enum):
    VERIFIED = "verified"
    NOT_FOUND = "not_found"
    FAILED = "failed"


class RestPageStatus(str, Enum):
    SUCCESS = "success"
    NO_DATA_WITH_EVIDENCE = "no_data_with_evidence"
    FAILURE = "failure"


@dataclass(frozen=True)
class UpstreamBinding:
    document_sha256: str
    public_data_commit: str
    spot_api_commit: str

    def __post_init__(self) -> None:
        require_sha256(self.document_sha256, field_name="document_sha256")


def _require_exact_mapping(value: object, field_name: str) -> dict[str, object]:
    if type(value) is not dict:
        raise TypeError(f"{field_name} must be an exact object")
    if any(type(key) is not str for key in value):
        raise TypeError(f"{field_name} keys must be exact strings")
    return value


def validate_upstream_binding(document: object) -> UpstreamBinding:
    """Accept only the reviewed immutable repository/document evidence set."""

    raw = _require_exact_mapping(document, "upstream binding")
    if set(raw) != {
        "schema_version",
        "qualified_at_utc",
        "public_data",
        "spot_api",
        "conventions",
    }:
        raise ValueError("upstream binding fields mismatch")
    if raw["schema_version"] != "nt-v4-binance-public-upstream-lock/v1":
        raise ValueError("upstream binding schema mismatch")
    require_canonical_utc_timestamp(raw["qualified_at_utc"])
    encoded = canonical_json_bytes(raw)
    digest = hashlib.sha256(encoded).hexdigest()
    if digest != EXPECTED_UPSTREAM_BINDING_SHA256:
        raise ValueError("upstream binding mismatch")
    public_data = _require_exact_mapping(raw["public_data"], "public_data")
    spot_api = _require_exact_mapping(raw["spot_api"], "spot_api")
    return UpstreamBinding(
        document_sha256=digest,
        public_data_commit=str(public_data["commit"]),
        spot_api_commit=str(spot_api["commit"]),
    )


def load_upstream_binding(path: Path | None = None) -> UpstreamBinding:
    if path is None:
        path = (
            Path(__file__).resolve().parents[3]
            / "config/v4/validation/upstream/binance-public.lock.json"
        )
    if not isinstance(path, Path):
        raise TypeError("upstream binding path must be a pathlib Path")
    body = path.read_bytes()
    parsed = load_json_strict(body)
    if canonical_json_bytes(parsed) != body:
        raise ValueError("upstream binding bytes are not canonical JSON")
    return validate_upstream_binding(parsed)


def _validate_period(cadence: ArchiveCadence, period: str) -> None:
    if type(period) is not str:
        raise TypeError("archive period must be an exact string")
    try:
        if cadence is ArchiveCadence.MONTHLY:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", period):
                raise ValueError
            datetime.strptime(period, "%Y-%m")
        else:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", period):
                raise ValueError
            datetime.strptime(period, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("invalid archive period or date") from exc


def build_archive_url(
    provider_symbol: str,
    provider_interval: str,
    cadence: ArchiveCadence,
    period: str,
) -> str:
    if type(provider_symbol) is not str or not _SYMBOL_RE.fullmatch(provider_symbol):
        raise ValueError("invalid provider symbol")
    if type(provider_interval) is not str or provider_interval not in {"5m", "1h"}:
        raise ValueError("invalid provider interval")
    if type(cadence) is not ArchiveCadence:
        raise TypeError("cadence must be an exact ArchiveCadence")
    _validate_period(cadence, period)
    filename = f"{provider_symbol}-{provider_interval}-{period}.zip"
    return (
        f"{ARCHIVE_ORIGIN}/data/spot/{cadence.value}/klines/"
        f"{provider_symbol}/{provider_interval}/{filename}"
    )


def validate_archive_url(url: str) -> str:
    if type(url) is not str or not url:
        raise ValueError("archive URL must be a nonempty exact string")
    if not url.startswith(f"{ARCHIVE_ORIGIN}/"):
        raise ValueError("archive URL is outside the exact allowlist")
    if "%" in url:
        raise ValueError("archive URL contains forbidden percent encoding")
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("archive URL has an invalid authority") from exc
    if (
        parsed.scheme != "https"
        or parsed.netloc != "data.binance.vision"
        or parsed.hostname != "data.binance.vision"
        or port is not None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("archive URL is outside the exact allowlist")
    match = _ARCHIVE_PATH_RE.fullmatch(parsed.path)
    if match is None:
        raise ValueError("archive URL path does not match the exact grammar")
    groups = match.groupdict()
    if groups["directory_symbol"] != groups["filename_symbol"]:
        raise ValueError("archive URL path repeats a different symbol")
    if groups["directory_interval"] != groups["filename_interval"]:
        raise ValueError("archive URL path repeats a different interval")
    cadence = ArchiveCadence(groups["cadence"])
    _validate_period(cadence, groups["period"])
    return url


def checksum_url(zip_url: str) -> str:
    return f"{validate_archive_url(zip_url)}.CHECKSUM"


def _validate_checksum_url(url: str) -> str:
    if type(url) is not str or not url.endswith(".CHECKSUM"):
        raise ValueError("checksum URL must use the exact suffix")
    validate_archive_url(url.removesuffix(".CHECKSUM"))
    return url


def validate_response_route(planned_url: str, final_url: str, status: int) -> None:
    if type(status) is not int:
        raise TypeError("HTTP status must be an exact integer")
    if 300 <= status < 400:
        raise ValueError("HTTP redirect is forbidden")
    if final_url != planned_url:
        raise ValueError("HTTP final URL differs from the planned URL")
    if planned_url.endswith(".CHECKSUM"):
        _validate_checksum_url(planned_url)
    else:
        validate_archive_url(planned_url)


def parse_checksum(body: bytes, zip_basename: str) -> str:
    if type(body) is not bytes:
        raise TypeError("checksum body must be exact bytes")
    if type(zip_basename) is not str or not zip_basename:
        raise ValueError("ZIP basename must be a nonempty exact string")
    if (
        Path(zip_basename).name != zip_basename
        or "/" in zip_basename
        or "\\" in zip_basename
    ):
        raise ValueError("checksum ZIP basename must not contain a path")
    if body.startswith(b"\xef\xbb\xbf"):
        raise ValueError("checksum body must not contain a BOM")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("checksum body is not valid UTF-8") from exc
    lines = text.splitlines()
    if len(lines) != 1 or not lines[0]:
        raise ValueError("checksum body must contain exactly one record")
    match = _CHECKSUM_RE.fullmatch(lines[0])
    if match is None or match.group(2) != zip_basename:
        raise ValueError("checksum record does not bind the planned ZIP basename")
    return match.group(1)


@dataclass(frozen=True)
class VerifiedArchive:
    zip_bytes: bytes
    checksum_bytes: bytes
    member_bytes: bytes
    zip_sha256: str
    member_sha256: str
    row_count: int


@dataclass(frozen=True)
class ArchiveResourceLimits:
    maximum_compressed_bytes: int
    maximum_uncompressed_bytes: int
    maximum_compression_ratio: int
    maximum_rows: int

    def __post_init__(self) -> None:
        for value, field_name in (
            (self.maximum_compressed_bytes, "maximum_compressed_bytes"),
            (self.maximum_uncompressed_bytes, "maximum_uncompressed_bytes"),
            (self.maximum_compression_ratio, "maximum_compression_ratio"),
            (self.maximum_rows, "maximum_rows"),
        ):
            if type(value) is not int or value <= 0:
                raise ValueError(f"{field_name} resource limit must be positive")
            validate_json_count(value)


DEFAULT_ARCHIVE_RESOURCE_LIMITS = ArchiveResourceLimits(
    maximum_compressed_bytes=64 * 1024 * 1024,
    maximum_uncompressed_bytes=512 * 1024 * 1024,
    maximum_compression_ratio=200,
    maximum_rows=2_000_000,
)


@dataclass(frozen=True)
class ArchivePreflightProbe:
    """Reviewed HEAD result for one archive ZIP or checksum object."""

    status: int
    content_length: int | None

    def __post_init__(self) -> None:
        if type(self.status) is not int or self.status not in {200, 404}:
            raise ValueError("archive preflight status must be exactly 200 or 404")
        if self.status == 200:
            if type(self.content_length) is not int or self.content_length <= 0:
                raise UnknownContentLengthError(
                    "content length is unknown for a present archive"
                )
            validate_json_count(self.content_length)
        elif self.content_length is not None:
            raise ValueError("absent archive preflight cannot claim content length")


class ArchiveProbeDisposition(str, Enum):
    SELECTED = "selected"
    EXCLUDED = "excluded"


class ArchiveProbeReason(str, Enum):
    MONTHLY_PAIR_SELECTED = "monthly_pair_selected"
    MONTHLY_PAIR_NOT_FOUND = "monthly_pair_not_found"
    DAILY_FALLBACK_SELECTED = "daily_fallback_selected"
    DAILY_PERIOD_SELECTED = "daily_period_selected"
    DAILY_PAIR_NOT_FOUND = "daily_pair_not_found"
    PAIR_DISAGREEMENT = "pair_disagreement"


@dataclass(frozen=True)
class ArchiveSelectionTraceEntry:
    """One selected, absent, or deliberately unprobed provider alternative."""

    logical_period_id: str
    artifact_id: str
    cadence: ArchiveCadence
    period: str
    resource_kind: str
    canonical_url: str
    status: int | None
    content_length: int | None
    disposition: ArchiveProbeDisposition
    reason: ArchiveProbeReason

    def __post_init__(self) -> None:
        if type(self.logical_period_id) is not str or not self.logical_period_id:
            raise ValueError("logical_period_id must be a nonempty exact string")
        if type(self.artifact_id) is not str or not self.artifact_id:
            raise ValueError("artifact_id must be a nonempty exact string")
        if type(self.cadence) is not ArchiveCadence:
            raise TypeError("cadence must be an exact ArchiveCadence")
        _validate_period(self.cadence, self.period)
        if self.resource_kind not in {"zip", "checksum"}:
            raise ValueError("unknown archive preflight resource kind")
        if self.resource_kind == "zip":
            validate_archive_url(self.canonical_url)
        else:
            _validate_checksum_url(self.canonical_url)
        if type(self.disposition) is not ArchiveProbeDisposition:
            raise TypeError("disposition must be an exact ArchiveProbeDisposition")
        if type(self.reason) is not ArchiveProbeReason:
            raise TypeError("reason must be an exact ArchiveProbeReason")
        if self.status is None:
            if (
                self.content_length is not None
                or self.disposition is not ArchiveProbeDisposition.EXCLUDED
                or self.reason is not ArchiveProbeReason.MONTHLY_PAIR_SELECTED
            ):
                raise ValueError("unprobed alternatives must be monthly exclusions")
            return
        measured = ArchivePreflightProbe(self.status, self.content_length)
        if self.disposition is ArchiveProbeDisposition.SELECTED:
            if measured.status != 200 or measured.content_length is None:
                raise ValueError("selected archive evidence must be a complete 200")

    def to_dict(self) -> dict[str, object]:
        return {
            "logical_period_id": self.logical_period_id,
            "artifact_id": self.artifact_id,
            "cadence": self.cadence.value,
            "period": self.period,
            "resource_kind": self.resource_kind,
            "canonical_url": self.canonical_url,
            "status": self.status,
            "content_length": (
                None if self.content_length is None else str(self.content_length)
            ),
            "disposition": self.disposition.value,
            "reason": self.reason.value,
        }


class ArchiveSelectionError(ValueError):
    """Provider alternatives could not be resolved from complete HEAD evidence."""

    def __init__(
        self,
        message: str,
        *,
        trace: tuple[ArchiveSelectionTraceEntry, ...] = (),
    ) -> None:
        self.trace = trace
        super().__init__(message)


@dataclass(frozen=True)
class BinanceEvidenceBasedDiskPreflightResult(EvidenceBasedDiskPreflightResult):
    """Generic v2 estimate with every provider selection decision retained."""

    archive_selection_trace: tuple[ArchiveSelectionTraceEntry, ...]

    def __post_init__(self) -> None:
        super().__post_init__()
        if (
            type(self.archive_selection_trace) is not tuple
            or not self.archive_selection_trace
        ):
            raise ValueError("archive_selection_trace must be a nonempty exact tuple")
        if any(
            type(item) is not ArchiveSelectionTraceEntry
            for item in self.archive_selection_trace
        ):
            raise TypeError("archive selection trace entries must be exact")
        trace_ids = tuple(item.artifact_id for item in self.archive_selection_trace)
        if len(set(trace_ids)) != len(trace_ids):
            raise ValueError("archive selection trace contains duplicate artifacts")
        selected_trace = tuple(
            item
            for item in self.archive_selection_trace
            if item.disposition is ArchiveProbeDisposition.SELECTED
        )
        selected_from_trace = tuple(
            (item.artifact_id, item.canonical_url, item.content_length)
            for item in selected_trace
        )
        selected_sources = tuple(
            (item.artifact_id, item.canonical_url, item.content_length)
            for item in self.selected_sources
        )
        if selected_from_trace != selected_sources:
            raise ValueError("selected source artifacts disagree with provider trace")

    def to_dict(self) -> dict[str, object]:
        result = super().to_dict()
        result["archive_selection_trace"] = [
            item.to_dict() for item in self.archive_selection_trace
        ]
        return result


def _bind_archive_selection_trace(
    result: EvidenceBasedDiskPreflightResult,
    trace: tuple[ArchiveSelectionTraceEntry, ...],
) -> BinanceEvidenceBasedDiskPreflightResult:
    return BinanceEvidenceBasedDiskPreflightResult(
        schema_version=result.schema_version,
        formula_id=result.formula_id,
        data_requirements_id=result.data_requirements_id,
        simulation_requirements_id=result.simulation_requirements_id,
        profile_id=result.profile_id,
        profile_canonical_sha256=result.profile_canonical_sha256,
        selected_sources=result.selected_sources,
        exact_source_bytes=result.exact_source_bytes,
        expected_normalized_rows=result.expected_normalized_rows,
        retained_bytes_per_row=result.retained_bytes_per_row,
        retained_materialization_count=result.retained_materialization_count,
        retained_market_state_bytes=result.retained_market_state_bytes,
        market_bytes=result.market_bytes,
        expected_actor_evaluations=result.expected_actor_evaluations,
        canonical_trace_bytes_per_evaluation=(
            result.canonical_trace_bytes_per_evaluation
        ),
        trace_compression_ratio=result.trace_compression_ratio,
        trace_bytes=result.trace_bytes,
        fixed_metadata_and_comparison_bytes=(
            result.fixed_metadata_and_comparison_bytes
        ),
        planning_margin=result.planning_margin,
        variable_bytes=result.variable_bytes,
        margin_adjusted_variable_bytes=result.margin_adjusted_variable_bytes,
        working_bytes=result.working_bytes,
        current_free_bytes=result.current_free_bytes,
        minimum_free_after_bytes=result.minimum_free_after_bytes,
        required_free_bytes=result.required_free_bytes,
        projected_free_after_bytes=result.projected_free_after_bytes,
        status=result.status,
        archive_selection_trace=trace,
    )


def _snapshot_storage_observation_profile(
    profile: StorageObservationProfile,
) -> StorageObservationProfile:
    if type(profile) is not StorageObservationProfile:
        raise TypeError("profile must be an exact StorageObservationProfile")
    for ratio, field_name in (
        (profile.retained_bytes_per_row, "retained_bytes_per_row"),
        (
            profile.canonical_trace_bytes_per_evaluation,
            "canonical_trace_bytes_per_evaluation",
        ),
        (profile.compression_ratio, "compression_ratio"),
        (profile.planning_margin, "planning_margin"),
    ):
        if type(ratio) is not ExactRatio:
            raise TypeError(f"{field_name} must be an exact ExactRatio")
    return StorageObservationProfile(
        schema_version=profile.schema_version,
        profile_id=profile.profile_id,
        canonical_sha256=profile.canonical_sha256,
        evidence=tuple(profile.evidence),
        retained_bytes_per_row=ExactRatio(
            profile.retained_bytes_per_row.numerator,
            profile.retained_bytes_per_row.denominator,
        ),
        retained_materialization_count=profile.retained_materialization_count,
        canonical_trace_bytes_per_evaluation=ExactRatio(
            profile.canonical_trace_bytes_per_evaluation.numerator,
            profile.canonical_trace_bytes_per_evaluation.denominator,
        ),
        compression_ratio=ExactRatio(
            profile.compression_ratio.numerator,
            profile.compression_ratio.denominator,
        ),
        planning_margin=ExactRatio(
            profile.planning_margin.numerator,
            profile.planning_margin.denominator,
        ),
        fixed_evidence_bytes=profile.fixed_evidence_bytes,
    )


@dataclass(frozen=True)
class BinanceDiskPreflightResult(DiskPreflightResult):
    """Generic disk result plus an exact provider working-set breakdown."""

    component_bytes: Mapping[str, int]

    def __post_init__(self) -> None:
        super().__post_init__()
        expected = {
            "archive_zip",
            "archive_checksum",
            "archive_member",
            "rest_responses",
            "candidate_spool",
            "sqlite_state",
            "catalog",
            "receipt_inventory",
        }
        if (
            type(self.component_bytes) is not dict
            or set(self.component_bytes) != expected
        ):
            raise ValueError("preflight component byte shape mismatch")
        snapshot: dict[str, int] = {}
        for name, value in self.component_bytes.items():
            if type(value) is not int or value <= 0:
                raise ValueError("preflight component bytes must be positive integers")
            validate_json_count(value)
            snapshot[name] = value
        if self.simultaneous_peak_bytes < sum(snapshot.values()):
            raise ValueError("preflight peak omits a named working component")
        object.__setattr__(self, "component_bytes", MappingProxyType(snapshot))


def verify_and_extract_archive(
    zip_bytes: bytes,
    checksum_bytes: bytes,
    *,
    zip_basename: str,
    expected_csv_member: str,
    resource_limits: ArchiveResourceLimits = DEFAULT_ARCHIVE_RESOURCE_LIMITS,
) -> VerifiedArchive:
    if type(zip_bytes) is not bytes:
        raise TypeError("ZIP response must be exact bytes")
    if type(checksum_bytes) is not bytes:
        raise TypeError("checksum response must be exact bytes")
    if type(resource_limits) is not ArchiveResourceLimits:
        raise TypeError("resource_limits must be exact ArchiveResourceLimits")
    limits = ArchiveResourceLimits(
        maximum_compressed_bytes=resource_limits.maximum_compressed_bytes,
        maximum_uncompressed_bytes=resource_limits.maximum_uncompressed_bytes,
        maximum_compression_ratio=resource_limits.maximum_compression_ratio,
        maximum_rows=resource_limits.maximum_rows,
    )
    if len(zip_bytes) > limits.maximum_compressed_bytes:
        raise ValueError("ZIP compressed resource size exceeds the limit")
    expected_digest = parse_checksum(checksum_bytes, zip_basename)
    actual_digest = hashlib.sha256(zip_bytes).hexdigest()
    if actual_digest != expected_digest:
        raise ValueError("ZIP digest does not match checksum")
    if (
        type(expected_csv_member) is not str
        or not expected_csv_member
        or Path(expected_csv_member).name != expected_csv_member
        or "/" in expected_csv_member
        or "\\" in expected_csv_member
    ):
        raise ValueError("planned CSV member is unsafe")
    try:
        with zipfile.ZipFile(BytesIO(zip_bytes), "r") as archive:
            members = archive.infolist()
            if len(members) != 1 or members[0].filename != expected_csv_member:
                raise ValueError("ZIP must contain exactly the planned CSV member")
            info = members[0]
            mode = info.external_attr >> 16
            file_type = stat.S_IFMT(mode)
            if (
                info.is_dir()
                or info.flag_bits & 0x1
                or stat.S_ISLNK(mode)
                or (file_type and not stat.S_ISREG(mode))
            ):
                raise ValueError("ZIP member is unsafe")
            if info.file_size > limits.maximum_uncompressed_bytes:
                raise ValueError("ZIP uncompressed resource limit exceeded")
            if info.compress_size > limits.maximum_compressed_bytes:
                raise ValueError("ZIP compressed resource limit exceeded")
            if info.file_size > (
                max(info.compress_size, 1) * limits.maximum_compression_ratio
            ):
                raise ValueError("ZIP compression ratio exceeds the resource limit")
            chunks: list[bytes] = []
            actual_size = 0
            logical_terminators = 0
            previous_was_cr = False
            has_bytes = False
            last_was_terminator = False
            with archive.open(info, "r") as member:
                while True:
                    chunk = member.read(64 * 1024)
                    if not chunk:
                        break
                    actual_size += len(chunk)
                    if actual_size > limits.maximum_uncompressed_bytes:
                        raise ValueError(
                            "ZIP actual uncompressed bytes exceed the resource limit"
                        )
                    for byte in chunk:
                        if byte == 13:
                            logical_terminators += 1
                            previous_was_cr = True
                            last_was_terminator = True
                        elif byte == 10:
                            if not previous_was_cr:
                                logical_terminators += 1
                            previous_was_cr = False
                            last_was_terminator = True
                        else:
                            previous_was_cr = False
                            last_was_terminator = False
                        has_bytes = True
                    row_count = logical_terminators + (
                        1 if has_bytes and not last_was_terminator else 0
                    )
                    if row_count > limits.maximum_rows:
                        raise ValueError("ZIP CSV row count exceeds the resource limit")
                    chunks.append(chunk)
            member_bytes = b"".join(chunks)
            row_count = logical_terminators + (
                1 if has_bytes and not last_was_terminator else 0
            )
            if actual_size != info.file_size:
                raise ValueError("ZIP central-directory uncompressed size mismatch")
    except (zipfile.BadZipFile, RuntimeError) as exc:
        raise ValueError("ZIP content is malformed or unsafe") from exc
    return VerifiedArchive(
        zip_bytes=zip_bytes,
        checksum_bytes=checksum_bytes,
        member_bytes=member_bytes,
        zip_sha256=actual_digest,
        member_sha256=hashlib.sha256(member_bytes).hexdigest(),
        row_count=row_count,
    )


@dataclass(frozen=True)
class DetectedArchiveTimestamps:
    source_open_ns: str
    source_close_inclusive_ns: str
    source_unit_ns: str


def detect_archive_timestamps(
    source_open: str,
    source_close_inclusive: str,
) -> DetectedArchiveTimestamps:
    """Select the documented archive epoch unit by exact decimal magnitude."""

    if type(source_open) is not str or type(source_close_inclusive) is not str:
        raise TypeError("archive timestamps must be exact strings")
    if not source_open.isascii() or not source_open.isdigit():
        raise ValueError("archive open timestamp has an invalid epoch form")
    if not source_close_inclusive.isascii() or not source_close_inclusive.isdigit():
        raise ValueError("archive close timestamp has an invalid epoch form")
    if len(source_open) != len(source_close_inclusive):
        raise ValueError("archive open and close timestamp units must agree")
    if len(source_open) == 13:
        unit_ns = 1_000_000
    elif len(source_open) == 16:
        unit_ns = 1_000
    else:
        raise ValueError("unrecognized archive timestamp unit")
    open_raw = int(source_open)
    close_raw = int(source_close_inclusive)
    open_ns = open_raw * unit_ns
    close_ns = close_raw * unit_ns
    lower_bound = 946_684_800_000_000_000
    upper_bound = 10_413_792_000_000_000_000
    if not lower_bound <= open_ns < upper_bound or close_ns < open_ns:
        raise ValueError("archive timestamp is outside the plausible epoch range")
    if (open_ns < ARCHIVE_TIMESTAMP_TRANSITION_NS) != (unit_ns == 1_000_000):
        raise ValueError("archive timestamp unit contradicts the bound convention")
    return DetectedArchiveTimestamps(str(open_ns), str(close_ns), str(unit_ns))


@dataclass(frozen=True)
class SourceAttempt:
    kind: str
    status: SourceStatus

    def __post_init__(self) -> None:
        if self.kind not in {"monthly", "daily", "rest"}:
            raise ValueError("unknown source kind")
        if type(self.status) is not SourceStatus:
            raise TypeError("source status must be an exact SourceStatus")


def select_source(
    monthly: SourceAttempt | None,
    daily: tuple[SourceAttempt, ...],
    rest: SourceAttempt | None,
) -> SourceAttempt:
    if monthly is not None:
        if type(monthly) is not SourceAttempt or monthly.kind != "monthly":
            raise TypeError("monthly attempt is invalid")
        if monthly.status is SourceStatus.VERIFIED:
            return monthly
        if monthly.status is SourceStatus.FAILED:
            raise ValueError("monthly source failed after retry; fallback is forbidden")
    if type(daily) is not tuple:
        raise TypeError("daily attempts must be an exact tuple")
    for attempt in daily:
        if type(attempt) is not SourceAttempt or attempt.kind != "daily":
            raise TypeError("daily attempt is invalid")
        if attempt.status is SourceStatus.FAILED:
            raise ValueError("daily source failed after retry; fallback is forbidden")
    verified_days = tuple(
        attempt for attempt in daily if attempt.status is SourceStatus.VERIFIED
    )
    if verified_days:
        return verified_days[0]
    if rest is None or type(rest) is not SourceAttempt or rest.kind != "rest":
        raise ValueError("no verified source is available")
    if rest.status is not SourceStatus.VERIFIED:
        raise ValueError("REST repair failed after retry")
    return rest


@dataclass(frozen=True)
class RawHttpResponse:
    final_url: str
    status: int
    headers: Mapping[str, str]
    body: bytes

    def __post_init__(self) -> None:
        if type(self.final_url) is not str or not self.final_url:
            raise ValueError("final_url must be a nonempty exact string")
        if type(self.status) is not int:
            raise TypeError("status must be an exact integer")
        if type(self.headers) is not dict:
            raise TypeError("headers must be an exact dictionary")
        snapshot: dict[str, str] = {}
        for key, value in self.headers.items():
            if type(key) is not str or type(value) is not str:
                raise TypeError("HTTP headers must be exact strings")
            snapshot[key] = value
        object.__setattr__(self, "headers", MappingProxyType(snapshot))
        if type(self.body) is not bytes:
            raise TypeError("response body must be exact bytes")


def _snapshot_raw_response(response: RawHttpResponse) -> RawHttpResponse:
    """Reconstruct one immutable transport result at the adapter boundary."""

    if type(response) is not RawHttpResponse:
        raise TypeError("transport must return an exact RawHttpResponse")
    return RawHttpResponse(
        final_url=response.final_url,
        status=response.status,
        headers=dict(response.headers),
        body=response.body,
    )


def _canonical_retrieval_now() -> str:
    now = datetime.now(timezone.utc)
    fraction = f"{now.microsecond:06d}".rstrip("0")
    suffix = f".{fraction}" if fraction else ""
    return now.strftime("%Y-%m-%dT%H:%M:%S") + suffix + "Z"


def _capture_retrieval_time(clock: Callable[[], str]) -> str:
    if not callable(clock):
        raise TypeError("retrieval_clock must be callable")
    value = clock()
    require_canonical_utc_timestamp(value)
    return value


def _header(headers: Mapping[str, str], name: str) -> str | None:
    lower = name.lower()
    for key, value in headers.items():
        if key.lower() == lower:
            return value
    return None


@dataclass(frozen=True)
class RetainedHttpResponse:
    request_url: str
    query_parameters: tuple[tuple[str, str], ...]
    request_sequence: int
    final_url: str
    status: int
    content_type: str | None
    date: str | None
    etag: str | None
    body: bytes
    body_sha256: str
    retrieved_at_utc: str = field(default_factory=_canonical_retrieval_now)

    def __post_init__(self) -> None:
        if type(self.body) is not bytes:
            raise TypeError("retained response body must be exact bytes")
        require_sha256(self.body_sha256, field_name="body_sha256")
        if self.body_sha256 != hashlib.sha256(self.body).hexdigest():
            raise ValueError("retained response body hash mismatch")
        require_canonical_utc_timestamp(self.retrieved_at_utc)
        validate_json_count(self.request_sequence)
        if self.request_sequence <= 0:
            raise ValueError("request_sequence must be positive")


@dataclass(frozen=True)
class StoredHttpResponse:
    """HTTP evidence whose exact body is retained by content address."""

    request_url: str
    query_parameters: tuple[tuple[str, str], ...]
    request_sequence: int
    final_url: str
    status: int
    content_type: str | None
    date: str | None
    etag: str | None
    body_reference: StoredArtifactReference
    body_sha256: str
    retrieved_at_utc: str = field(default_factory=_canonical_retrieval_now)

    def __post_init__(self) -> None:
        if type(self.body_reference) is not StoredArtifactReference:
            raise TypeError("stored response requires an exact artifact reference")
        if self.body_reference.capability not in {"raw", "rest"}:
            raise ValueError("stored response uses an invalid artifact capability")
        require_sha256(self.body_sha256, field_name="body_sha256")
        if self.body_sha256 != self.body_reference.sha256:
            raise ValueError("stored response body hash and reference disagree")
        require_canonical_utc_timestamp(self.retrieved_at_utc)
        validate_json_count(self.request_sequence)
        if self.request_sequence <= 0:
            raise ValueError("request_sequence must be positive")


@dataclass(frozen=True)
class RetryPolicy:
    maximum_attempts: int
    initial_backoff_seconds: int
    multiplier: int

    def __post_init__(self) -> None:
        for value, field_name in (
            (self.maximum_attempts, "maximum_attempts"),
            (self.initial_backoff_seconds, "initial_backoff_seconds"),
            (self.multiplier, "multiplier"),
        ):
            if type(value) is not int:
                raise TypeError(f"{field_name} must be an exact integer")
            validate_json_count(value)
        if self.maximum_attempts <= 0:
            raise ValueError("maximum_attempts must be positive")
        if self.multiplier <= 0:
            raise ValueError("multiplier must be positive")


@dataclass(frozen=True)
class RestPageResult:
    status: RestPageStatus
    outcome: OutcomeCode
    rows: tuple[tuple[object, ...], ...]
    responses: tuple[RetainedHttpResponse, ...]
    errors: tuple[str, ...]

    def __post_init__(self) -> None:
        if type(self.status) is not RestPageStatus:
            raise TypeError("REST result status must be exact")
        if type(self.outcome) is not OutcomeCode:
            raise TypeError("REST result outcome must be exact")
        if type(self.rows) is not tuple or any(
            type(row) is not tuple for row in self.rows
        ):
            raise TypeError("REST result rows must be exact tuples")
        if type(self.responses) is not tuple or any(
            type(response) is not RetainedHttpResponse for response in self.responses
        ):
            raise TypeError("REST result responses must be exact")
        if type(self.errors) is not tuple or any(
            type(error) is not str for error in self.errors
        ):
            raise TypeError("REST result errors must be exact strings")
        if self.status is RestPageStatus.FAILURE:
            if self.outcome is OutcomeCode.SUCCESS or self.rows:
                raise ValueError("failed REST result has inconsistent outcome or rows")
        elif self.outcome is not OutcomeCode.SUCCESS:
            raise ValueError("successful REST status has a failing outcome")
        elif self.status is RestPageStatus.SUCCESS and not self.rows:
            raise ValueError("successful REST result requires rows")
        elif self.status is RestPageStatus.NO_DATA_WITH_EVIDENCE and self.rows:
            raise ValueError("no-data REST result cannot contain rows")


@dataclass(frozen=True)
class RestPageEvidence:
    request_sequence: int
    row_count: int
    first_open_ms: str | None
    last_open_ms: str | None
    response: RetainedHttpResponse

    def __post_init__(self) -> None:
        validate_json_count(self.request_sequence)
        validate_json_count(self.row_count)
        if self.request_sequence <= 0:
            raise ValueError("REST page request_sequence must be positive")
        if type(self.response) is not RetainedHttpResponse:
            raise TypeError("REST page response must be exact")
        if self.row_count == 0:
            if self.first_open_ms is not None or self.last_open_ms is not None:
                raise ValueError("empty REST page cannot have row bounds")
        else:
            if self.first_open_ms is None or self.last_open_ms is None:
                raise ValueError("nonempty REST page requires row bounds")
            require_u64_string(self.first_open_ms)
            require_u64_string(self.last_open_ms)
            if int(self.first_open_ms) > int(self.last_open_ms):
                raise ValueError("REST page row bounds are reversed")


@dataclass(frozen=True)
class RestRangeResult:
    status: RestPageStatus
    outcome: OutcomeCode
    rows: tuple[tuple[object, ...], ...]
    responses: tuple[RetainedHttpResponse, ...]
    errors: tuple[str, ...]
    pages: tuple[RestPageEvidence, ...]

    def __post_init__(self) -> None:
        RestPageResult(
            status=self.status,
            outcome=self.outcome,
            rows=self.rows,
            responses=self.responses,
            errors=self.errors,
        )
        if type(self.pages) is not tuple or any(
            type(page) is not RestPageEvidence for page in self.pages
        ):
            raise TypeError("REST range pages must be exact")


@dataclass(frozen=True)
class FirstPublicBarEvidence:
    first_public_open_ns: str
    response_sha256: str

    def __post_init__(self) -> None:
        require_u64_string(self.first_public_open_ns)
        require_sha256(self.response_sha256, field_name="response_sha256")


@dataclass(frozen=True)
class FirstPublicBarResult:
    outcome: OutcomeCode
    evidence: FirstPublicBarEvidence | None
    responses: tuple[RetainedHttpResponse, ...]
    errors: tuple[str, ...]

    def __post_init__(self) -> None:
        if type(self.outcome) is not OutcomeCode:
            raise TypeError("first-public outcome must be exact")
        if (
            self.evidence is not None
            and type(self.evidence) is not FirstPublicBarEvidence
        ):
            raise TypeError("first-public evidence must be exact")
        if type(self.responses) is not tuple or any(
            type(response) is not RetainedHttpResponse for response in self.responses
        ):
            raise TypeError("first-public responses must be exact")
        if type(self.errors) is not tuple or any(
            type(error) is not str for error in self.errors
        ):
            raise TypeError("first-public errors must be exact strings")
        if self.outcome is OutcomeCode.SUCCESS and not self.responses:
            raise ValueError(
                "successful first-public result requires response evidence"
            )
        if self.outcome is not OutcomeCode.SUCCESS and self.evidence is not None:
            raise ValueError("failed first-public result cannot contain evidence")
        if self.evidence is not None:
            final = self.responses[-1]
            if (
                final.status != 200
                or final.body_sha256 != self.evidence.response_sha256
            ):
                raise ValueError("first-public evidence is not bound to its response")

    @property
    def response(self) -> RetainedHttpResponse | None:
        return self.responses[-1] if self.responses else None


@dataclass(frozen=True)
class ArchiveRequest:
    cadence: ArchiveCadence
    period: str
    zip_url: str
    checksum_url: str

    def __post_init__(self) -> None:
        if type(self.cadence) is not ArchiveCadence:
            raise TypeError("archive request cadence must be exact")
        _validate_period(self.cadence, self.period)
        path_match = _ARCHIVE_PATH_RE.fullmatch(
            urlsplit(validate_archive_url(self.zip_url)).path
        )
        if path_match is None:
            raise ValueError("archive request path mismatch")
        expected = build_archive_url(
            path_match.group("directory_symbol"),
            path_match.group("directory_interval"),
            self.cadence,
            self.period,
        )
        if self.zip_url != expected or self.checksum_url != checksum_url(expected):
            raise ValueError("archive request URL identity mismatch")


@dataclass(frozen=True)
class BinancePlanItem:
    stream_id: str
    provider_symbol: str | None
    provider_interval: str | None
    instrument_id: str | None
    duration_ns: str
    venue: str
    market_type: str
    resolution_error: str | None
    archive_requests: tuple[ArchiveRequest, ...] = ()

    def __post_init__(self) -> None:
        if type(self.stream_id) is not str or not self.stream_id:
            raise ValueError("plan stream_id must be a nonempty exact string")
        require_u64_string(self.duration_ns)
        if int(self.duration_ns) <= 0:
            raise ValueError("plan duration must be positive")
        if type(self.venue) is not str or not self.venue:
            raise ValueError("plan venue must be a nonempty exact string")
        if type(self.market_type) is not str or not self.market_type:
            raise ValueError("plan market_type must be a nonempty exact string")
        if type(self.archive_requests) is not tuple or any(
            type(item) is not ArchiveRequest for item in self.archive_requests
        ):
            raise TypeError("archive_requests must contain exact ArchiveRequest values")
        resolved = self.resolution_error is None
        if resolved:
            if (
                type(self.provider_symbol) is not str
                or _SYMBOL_RE.fullmatch(self.provider_symbol) is None
                or self.provider_interval not in {"5m", "1h"}
                or self.instrument_id != f"{self.provider_symbol}.{self.venue}"
                or not self.archive_requests
            ):
                raise ValueError(
                    "resolved plan item has inconsistent provider identity"
                )
        else:
            if type(self.resolution_error) is not str or not self.resolution_error:
                raise ValueError("unresolved plan item requires a resolution error")
            if self.archive_requests:
                raise ValueError("unresolved plan item cannot bind archive requests")


@dataclass(frozen=True)
class BinancePlan:
    data_requirements_id: str
    window: object
    exchange_info_body: bytes
    exchange_info_sha256: str
    upstream_binding_sha256: str
    items: tuple[BinancePlanItem, ...]
    acquisition_policy_ref: str = ""

    def __post_init__(self) -> None:
        try:
            require_sha256(
                self.data_requirements_id,
                field_name="data_requirements_id",
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("plan data requirements hash is invalid") from exc
        if type(self.window) is not ResolvedWindow:
            raise TypeError("plan window must be exact ResolvedWindow")
        if type(self.exchange_info_body) is not bytes:
            raise TypeError("exchange_info_body must be exact bytes")
        require_sha256(self.exchange_info_sha256, field_name="exchange_info_sha256")
        if (
            self.exchange_info_sha256
            != hashlib.sha256(self.exchange_info_body).hexdigest()
        ):
            raise ValueError("plan exchange metadata hash mismatch")
        require_sha256(
            self.upstream_binding_sha256,
            field_name="upstream_binding_sha256",
        )
        validate_registry_id(self.acquisition_policy_ref)
        if self.acquisition_policy_ref != BINANCE_ACQUISITION_POLICY_REF:
            raise ValueError("unsupported Binance acquisition policy")
        if type(self.items) is not tuple or not self.items:
            raise ValueError("plan requires at least one exact item")
        if any(type(item) is not BinancePlanItem for item in self.items):
            raise TypeError("plan items must be exact BinancePlanItem values")
        names = [item.stream_id for item in self.items]
        if len(names) != len(set(names)):
            raise ValueError("plan contains duplicate stream items")


@dataclass(frozen=True)
class ExchangeInfoArtifact:
    request_url: str
    response: RetainedHttpResponse | StoredHttpResponse
    upstream_binding_sha256: str


@dataclass(frozen=True)
class StoredVerifiedArchive:
    zip_reference: StoredArtifactReference
    checksum_reference: StoredArtifactReference
    member_reference: StoredArtifactReference
    zip_sha256: str
    member_sha256: str
    row_count: int

    def __post_init__(self) -> None:
        for reference in (
            self.zip_reference,
            self.checksum_reference,
            self.member_reference,
        ):
            if type(reference) is not StoredArtifactReference:
                raise TypeError("stored archive references must be exact")
        if self.zip_reference.sha256 != self.zip_sha256:
            raise ValueError("stored ZIP reference hash mismatch")
        if self.member_reference.sha256 != self.member_sha256:
            raise ValueError("stored CSV reference hash mismatch")
        validate_json_count(self.row_count)


@dataclass(frozen=True)
class ArchiveArtifact:
    cadence: ArchiveCadence
    period: str
    zip_url: str
    responses: tuple[StoredHttpResponse, ...]
    verified: StoredVerifiedArchive | None
    status: SourceStatus

    def __post_init__(self) -> None:
        if type(self.cadence) is not ArchiveCadence:
            raise TypeError("archive artifact cadence must be exact")
        ArchiveRequest(
            cadence=self.cadence,
            period=self.period,
            zip_url=self.zip_url,
            checksum_url=checksum_url(self.zip_url),
        )
        if type(self.responses) is not tuple or any(
            type(response) is not StoredHttpResponse for response in self.responses
        ):
            raise TypeError("archive artifact responses must be exact")
        if type(self.status) is not SourceStatus:
            raise TypeError("archive artifact status must be exact")
        if self.status is SourceStatus.VERIFIED:
            if type(self.verified) is not StoredVerifiedArchive:
                raise ValueError("verified archive status requires verified bytes")
        elif self.verified is not None:
            raise ValueError("unverified archive status cannot contain verified bytes")


@dataclass(frozen=True)
class RestRepairArtifact:
    provider_symbol: str
    provider_interval: str
    start_time_ms: str
    end_time_ms: str
    result: RestRangeResult


@dataclass(frozen=True)
class RestRepairProof:
    provider_symbol: str
    provider_interval: str
    start_time_ms: str
    end_time_ms: str
    page_sequences: tuple[int, ...]
    response_sha256s: tuple[str, ...]
    repaired_open_ns: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": "nt-v4-binance-rest-repair-proof/v1",
            "provider_symbol": self.provider_symbol,
            "provider_interval": self.provider_interval,
            "start_time_ms": self.start_time_ms,
            "end_time_ms": self.end_time_ms,
            "page_sequences": list(self.page_sequences),
            "response_sha256s": list(self.response_sha256s),
            "repaired_open_ns": list(self.repaired_open_ns),
        }


@dataclass(frozen=True)
class FirstPublicBarProof:
    provider_symbol: str
    provider_interval: str
    first_public_open_ns: str
    response_sha256: str

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": "nt-v4-binance-first-public-proof/v1",
            "provider_symbol": self.provider_symbol,
            "provider_interval": self.provider_interval,
            "first_public_open_ns": self.first_public_open_ns,
            "response_sha256": self.response_sha256,
        }


def _strict_reviewed_kline_opens(
    body: bytes,
    *,
    provider_interval: str,
) -> tuple[int, ...]:
    if type(body) is not bytes or not body:
        raise ValueError("reviewed proof response body is empty")
    if len(body) > MAX_REST_RESPONSE_BYTES:
        raise ValueError("reviewed proof response exceeds the resource limit")
    parsed = load_json_strict(body)
    if type(parsed) is not list:
        raise ValueError("reviewed proof response must be an array")
    duration_ms = {"5m": 300_000, "1h": 3_600_000}.get(provider_interval)
    if duration_ms is None:
        raise ValueError("reviewed proof interval is invalid")
    opens: list[int] = []
    for row in parsed:
        if type(row) is not list or len(row) != 12:
            raise ValueError("reviewed proof kline row has an invalid shape")
        if type(row[0]) not in (int, str) or type(row[6]) not in (int, str):
            raise ValueError("reviewed proof kline timestamps have invalid types")
        open_text = str(row[0])
        close_text = str(row[6])
        if (
            not open_text.isascii()
            or not open_text.isdigit()
            or not close_text.isascii()
            or not close_text.isdigit()
            or len(open_text) != 13
            or len(close_text) != 13
        ):
            raise ValueError("reviewed proof kline timestamps are invalid")
        opened = int(open_text)
        if opened % duration_ms or int(close_text) != opened + duration_ms - 1:
            raise ValueError("reviewed proof kline range is invalid")
        if any(type(value) is not str for value in row[1:6]):
            raise ValueError("reviewed proof kline fields must be exact strings")
        values = {
            name: Decimal(normalize_decimal_string(value))
            for name, value in zip(
                ("open", "high", "low", "close", "volume"),
                row[1:6],
                strict=True,
            )
        }
        if any(values[name] <= 0 for name in ("open", "high", "low", "close")):
            raise ValueError("reviewed proof OHLC values must be positive")
        if (
            values["volume"] < 0
            or values["low"] > min(values["open"], values["close"])
            or values["high"] < max(values["open"], values["close"])
            or values["low"] > values["high"]
        ):
            raise ValueError("reviewed proof OHLCV row is inconsistent")
        if opens and opened <= opens[-1]:
            raise ValueError("reviewed proof kline opens are not strictly ordered")
        opens.append(opened)
    return tuple(opens)


def build_rest_repair_proof(artifact: RestRepairArtifact) -> RestRepairProof:
    if type(artifact) is not RestRepairArtifact:
        raise TypeError("REST repair proof requires an exact artifact")
    if _SYMBOL_RE.fullmatch(
        artifact.provider_symbol
    ) is None or artifact.provider_interval not in {"5m", "1h"}:
        raise ValueError("REST repair proof provider identity is invalid")
    require_u64_string(artifact.start_time_ms)
    require_u64_string(artifact.end_time_ms)
    start = int(artifact.start_time_ms)
    end = int(artifact.end_time_ms)
    if start >= end:
        raise ValueError("REST repair proof range is invalid")
    result = artifact.result
    if (
        type(result) is not RestRangeResult
        or result.outcome is not OutcomeCode.SUCCESS
        or result.status is not RestPageStatus.SUCCESS
        or not result.pages
    ):
        raise ValueError("REST repair proof requires a successful nonempty result")
    duration_ms = {"5m": 300_000, "1h": 3_600_000}[artifact.provider_interval]
    cursor = start
    repaired_opens: list[int] = []
    sequences: list[int] = []
    response_hashes: list[str] = []
    for page_number, page in enumerate(result.pages, start=1):
        if type(page) is not RestPageEvidence:
            raise TypeError("REST repair proof page evidence is invalid")
        response = page.response
        expected_query = tuple(
            sorted(
                {
                    "symbol": artifact.provider_symbol,
                    "interval": artifact.provider_interval,
                    "startTime": str(cursor),
                    "endTime": str(end - 1),
                    "limit": "1000",
                }.items()
            )
        )
        if (
            response.request_url != BINANCE_SPOT_KLINES
            or response.final_url != BINANCE_SPOT_KLINES
            or response.status != 200
            or response.query_parameters != expected_query
            or page.request_sequence != page_number
        ):
            raise ValueError("REST repair proof query or page sequence mismatch")
        parsed_opens = tuple(
            opened
            for opened in _strict_reviewed_kline_opens(
                response.body,
                provider_interval=artifact.provider_interval,
            )
            if cursor <= opened < end
        )
        if (
            page.row_count != len(parsed_opens)
            or page.first_open_ms != (str(parsed_opens[0]) if parsed_opens else None)
            or page.last_open_ms != (str(parsed_opens[-1]) if parsed_opens else None)
        ):
            raise ValueError("REST repair proof page row evidence mismatch")
        repaired_opens.extend(parsed_opens)
        sequences.append(response.request_sequence)
        response_hashes.append(response.body_sha256)
        if parsed_opens:
            cursor = parsed_opens[-1] + duration_ms
    result_opens = tuple(int(str(row[0])) for row in result.rows)
    if tuple(repaired_opens) != result_opens:
        raise ValueError("REST repair proof returned slot union mismatch")
    return RestRepairProof(
        provider_symbol=artifact.provider_symbol,
        provider_interval=artifact.provider_interval,
        start_time_ms=artifact.start_time_ms,
        end_time_ms=artifact.end_time_ms,
        page_sequences=tuple(sequences),
        response_sha256s=tuple(response_hashes),
        repaired_open_ns=tuple(str(opened * 1_000_000) for opened in repaired_opens),
    )


def validate_rest_repair_proof(
    proof: RestRepairProof,
    artifact: RestRepairArtifact,
) -> None:
    if type(proof) is not RestRepairProof:
        raise TypeError("REST repair proof must be exact")
    if build_rest_repair_proof(artifact) != proof:
        raise ValueError("REST repair proof does not match retained evidence")


def build_first_public_bar_proof(
    *,
    provider_symbol: str,
    provider_interval: str,
    result: FirstPublicBarResult,
) -> FirstPublicBarProof:
    if (
        type(provider_symbol) is not str
        or _SYMBOL_RE.fullmatch(provider_symbol) is None
        or provider_interval not in {"5m", "1h"}
    ):
        raise ValueError("first-public proof provider identity is invalid")
    if (
        type(result) is not FirstPublicBarResult
        or result.outcome is not OutcomeCode.SUCCESS
        or result.evidence is None
        or not result.responses
    ):
        raise ValueError("first-public proof requires successful retained evidence")
    response = result.responses[-1]
    expected_query = tuple(
        sorted(
            {
                "symbol": provider_symbol,
                "interval": provider_interval,
                "startTime": "0",
                "limit": "1",
            }.items()
        )
    )
    if (
        response.request_url != BINANCE_SPOT_KLINES
        or response.final_url != BINANCE_SPOT_KLINES
        or response.status != 200
        or response.query_parameters != expected_query
    ):
        raise ValueError("first-public proof query mismatch")
    opens = _strict_reviewed_kline_opens(
        response.body,
        provider_interval=provider_interval,
    )
    if len(opens) != 1:
        raise ValueError("first-public proof response must contain exactly one row")
    first_open_ns = str(opens[0] * 1_000_000)
    if (
        result.evidence.first_public_open_ns != first_open_ns
        or result.evidence.response_sha256 != response.body_sha256
    ):
        raise ValueError("first-public proof response evidence mismatch")
    return FirstPublicBarProof(
        provider_symbol=provider_symbol,
        provider_interval=provider_interval,
        first_public_open_ns=first_open_ns,
        response_sha256=response.body_sha256,
    )


def validate_first_public_bar_proof(
    proof: FirstPublicBarProof,
    *,
    provider_symbol: str,
    provider_interval: str,
    result: FirstPublicBarResult,
) -> None:
    if type(proof) is not FirstPublicBarProof:
        raise TypeError("first-public proof must be exact")
    if (
        build_first_public_bar_proof(
            provider_symbol=provider_symbol,
            provider_interval=provider_interval,
            result=result,
        )
        != proof
    ):
        raise ValueError("first-public proof does not match retained evidence")


class BinancePublicationProofValidator:
    """Reviewed semantic validator for materialized publication evidence."""

    provider_adapter_id = BINANCE_ADAPTER_ID

    @staticmethod
    def _query(retrieval: dict[str, object]) -> dict[str, str]:
        raw = retrieval["query_parameters"]
        if type(raw) is not list:
            raise ValueError("Binance proof query parameters are malformed")
        query = {str(item[0]): str(item[1]) for item in raw}
        if len(query) != len(raw):
            raise ValueError("Binance proof query parameters are duplicated")
        return query

    @staticmethod
    def _response_body(
        retrieval: dict[str, object],
        read_artifact: Callable[[str], bytes],
    ) -> bytes:
        reference = retrieval["response_artifact"]
        if type(reference) is not dict or type(reference.get("path")) is not str:
            raise ValueError("Binance proof response artifact is malformed")
        return read_artifact(reference["path"])

    def validate_publication_proofs(
        self,
        *,
        rest_repairs: object,
        coverage: object,
        retrievals: object,
        read_artifact: Callable[[str], bytes],
    ) -> None:
        if type(rest_repairs) is not list or type(coverage) is not list:
            raise TypeError("Binance publication proofs require exact lists")
        if type(retrievals) is not list or not callable(read_artifact):
            raise TypeError("Binance publication retrieval evidence is invalid")
        by_id = {
            retrieval["retrieval_id"]: retrieval
            for retrieval in retrievals
            if type(retrieval) is dict and type(retrieval.get("retrieval_id")) is str
        }
        if len(by_id) != len(retrievals):
            raise ValueError("Binance publication retrieval identities are invalid")
        for repair in rest_repairs:
            if type(repair) is not dict:
                raise TypeError("Binance REST repair proof is malformed")
            duration_ns = int(repair["bar_interval_ns"])
            interval = {300_000_000_000: "5m", 3_600_000_000_000: "1h"}.get(duration_ns)
            if interval is None:
                raise ValueError("Binance REST repair interval is unsupported")
            start_ns = int(repair["start_ns"])
            end_ns = int(repair["end_exclusive_ns"])
            if start_ns % 1_000_000 or end_ns % 1_000_000:
                raise ValueError("Binance REST repair range is not millisecond exact")
            start_ms = start_ns // 1_000_000
            end_ms = end_ns // 1_000_000
            cursor = start_ms
            derived: list[int] = []
            successful_sequences: list[int] = []
            expected_symbol = str(repair["instrument_id"]).split(".", 1)[0]
            for retrieval_id in repair["retrieval_ids"]:
                retrieval = by_id[retrieval_id]
                query = self._query(retrieval)
                if (
                    retrieval["request_url"] != BINANCE_SPOT_KLINES
                    or retrieval["final_url"] != BINANCE_SPOT_KLINES
                    or query.get("symbol") != expected_symbol
                    or query.get("interval") != interval
                    or query.get("endTime") != str(end_ms - 1)
                    or query.get("limit") != "1000"
                ):
                    raise ValueError("Binance REST repair query proof mismatch")
                if retrieval["http_status"] != 200:
                    continue
                if query.get("startTime") != str(cursor):
                    raise ValueError("Binance REST repair page cursor mismatch")
                opens = tuple(
                    opened
                    for opened in _strict_reviewed_kline_opens(
                        self._response_body(retrieval, read_artifact),
                        provider_interval=interval,
                    )
                    if cursor <= opened < end_ms
                )
                if not opens:
                    raise ValueError("Binance REST repair proof has an empty page")
                derived.extend(opened * 1_000_000 for opened in opens)
                cursor = opens[-1] + (duration_ns // 1_000_000)
                sequence = retrieval["request_sequence"]
                if type(sequence) is not int:
                    raise TypeError("Binance REST page sequence is invalid")
                successful_sequences.append(sequence)
            if successful_sequences != sorted(set(successful_sequences)):
                raise ValueError("Binance REST page sequence is not canonical")
            if [str(opened) for opened in derived] != repair["repaired_open_ns"]:
                raise ValueError("Binance REST repaired slot union mismatch")

        for record in coverage:
            if type(record) is not dict or record["pre_listing"] is None:
                continue
            pre_listing = record["pre_listing"]
            retrieval = by_id[pre_listing["retrieval_id"]]
            duration_ns = int(record["bar_interval_ns"])
            interval = {300_000_000_000: "5m", 3_600_000_000_000: "1h"}.get(duration_ns)
            if interval is None:
                raise ValueError("Binance first-public interval is unsupported")
            expected_symbol = str(record["instrument_id"]).split(".", 1)[0]
            query = self._query(retrieval)
            if (
                retrieval["request_url"] != BINANCE_SPOT_KLINES
                or retrieval["final_url"] != BINANCE_SPOT_KLINES
                or retrieval["http_status"] != 200
                or query
                != {
                    "symbol": expected_symbol,
                    "interval": interval,
                    "startTime": "0",
                    "limit": "1",
                }
            ):
                raise ValueError("Binance first-public query proof mismatch")
            opens = _strict_reviewed_kline_opens(
                self._response_body(retrieval, read_artifact),
                provider_interval=interval,
            )
            if (
                len(opens) != 1
                or str(opens[0] * 1_000_000) != pre_listing["first_public_open_ns"]
            ):
                raise ValueError("Binance first-public response proof mismatch")


@dataclass(frozen=True)
class StoredRestPageEvidence:
    request_sequence: int
    row_count: int
    first_open_ms: str | None
    last_open_ms: str | None
    response: StoredHttpResponse

    def __post_init__(self) -> None:
        validate_json_count(self.request_sequence)
        validate_json_count(self.row_count)
        if type(self.response) is not StoredHttpResponse:
            raise TypeError("stored REST page response must be exact")


@dataclass(frozen=True)
class StoredRestRepairArtifact:
    provider_symbol: str
    provider_interval: str
    start_time_ms: str
    end_time_ms: str
    status: RestPageStatus
    outcome: OutcomeCode
    errors: tuple[str, ...]
    responses: tuple[StoredHttpResponse, ...]
    pages: tuple[StoredRestPageEvidence, ...]

    def __post_init__(self) -> None:
        if type(self.status) is not RestPageStatus:
            raise TypeError("stored REST repair status must be exact")
        if type(self.outcome) is not OutcomeCode:
            raise TypeError("stored REST repair outcome must be exact")
        if type(self.responses) is not tuple or any(
            type(item) is not StoredHttpResponse for item in self.responses
        ):
            raise TypeError("stored REST repair responses must be exact")
        if type(self.pages) is not tuple or any(
            type(item) is not StoredRestPageEvidence for item in self.pages
        ):
            raise TypeError("stored REST repair pages must be exact")


@dataclass(frozen=True)
class FirstPublicBarArtifact:
    provider_symbol: str
    provider_interval: str
    evidence: FirstPublicBarEvidence | None
    responses: tuple[StoredHttpResponse, ...]
    outcome: OutcomeCode = OutcomeCode.SUCCESS
    errors: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (
            type(self.provider_symbol) is not str
            or _SYMBOL_RE.fullmatch(self.provider_symbol) is None
        ):
            raise ValueError("first-public artifact symbol is invalid")
        if self.provider_interval not in {"5m", "1h"}:
            raise ValueError("first-public artifact interval is invalid")
        if (
            self.evidence is not None
            and type(self.evidence) is not FirstPublicBarEvidence
        ):
            raise TypeError("first-public artifact evidence must be exact or None")
        if type(self.outcome) is not OutcomeCode:
            raise TypeError("first-public artifact outcome must be exact")
        if type(self.errors) is not tuple or any(
            type(error) is not str for error in self.errors
        ):
            raise TypeError("first-public artifact errors must be exact strings")
        if type(self.responses) is not tuple or any(
            type(response) is not StoredHttpResponse for response in self.responses
        ):
            raise ValueError("first-public artifact requires exact responses")
        if self.outcome is OutcomeCode.SUCCESS and not self.responses:
            raise ValueError("successful first-public artifact requires a response")
        if self.outcome is not OutcomeCode.SUCCESS and self.evidence is not None:
            raise ValueError("failed first-public artifact cannot bind evidence")
        if (
            self.evidence is not None
            and self.responses[-1].body_sha256 != self.evidence.response_sha256
        ):
            raise ValueError("first-public artifact evidence binding mismatch")

    @property
    def response(self) -> StoredHttpResponse | None:
        if not self.responses:
            return None
        return self.responses[-1]


@dataclass(frozen=True)
class _ArchiveFetch:
    status: SourceStatus
    outcome: OutcomeCode
    artifact: ArchiveArtifact
    candidates: tuple[ProviderBarCandidate, ...] = ()


@dataclass(frozen=True)
class IdenticalArchiveOverlap:
    instrument_id: str
    bar_interval_ns: str
    source_open_ns: str
    source_artifact_ids: tuple[str, ...]


@dataclass(frozen=True)
class ReconciledArchiveCandidates:
    candidates: tuple[ProviderBarCandidate, ...]
    identical_overlaps: tuple[IdenticalArchiveOverlap, ...]


def _archive_logical_value(candidate: ProviderBarCandidate) -> tuple[object, ...]:
    candidate = ProviderBarCandidate(
        data_requirements_id=candidate.data_requirements_id,
        provider_adapter_id=candidate.provider_adapter_id,
        instrument_id=candidate.instrument_id,
        venue=candidate.venue,
        market_type=candidate.market_type,
        bar_interval_ns=candidate.bar_interval_ns,
        source_open_ns=candidate.source_open_ns,
        source_close_inclusive_ns=candidate.source_close_inclusive_ns,
        source_unit_ns=candidate.source_unit_ns,
        open=candidate.open,
        high=candidate.high,
        low=candidate.low,
        close=candidate.close,
        volume=candidate.volume,
        source_artifact_id=candidate.source_artifact_id,
        source_row_number=candidate.source_row_number,
    )
    return (
        candidate.data_requirements_id,
        candidate.provider_adapter_id,
        candidate.instrument_id,
        candidate.venue,
        candidate.market_type,
        candidate.bar_interval_ns,
        candidate.source_open_ns,
        normalize_decimal_string(candidate.open),
        normalize_decimal_string(candidate.high),
        normalize_decimal_string(candidate.low),
        normalize_decimal_string(candidate.close),
        normalize_decimal_string(candidate.volume),
    )


def reconcile_archive_candidates(
    *sources: tuple[ProviderBarCandidate, ...],
) -> ReconciledArchiveCandidates:
    """Compare every archive overlap before selecting a canonical source row."""

    by_key: dict[tuple[str, str, str], ProviderBarCandidate] = {}
    logical: dict[tuple[str, str, str], tuple[object, ...]] = {}
    artifacts: dict[tuple[str, str, str], list[str]] = {}
    order: list[tuple[str, str, str]] = []
    for source in sources:
        if type(source) is not tuple:
            raise TypeError("archive candidate sources must be exact tuples")
        for candidate in source:
            if type(candidate) is not ProviderBarCandidate:
                raise TypeError("archive candidate source contains an invalid value")
            key = (
                candidate.instrument_id,
                candidate.bar_interval_ns,
                candidate.source_open_ns,
            )
            value = _archive_logical_value(candidate)
            if key not in by_key:
                by_key[key] = candidate
                logical[key] = value
                artifacts[key] = [candidate.source_artifact_id]
                order.append(key)
                continue
            if logical[key] != value:
                raise ValueError(f"conflicting archive overlap: {key}")
            if candidate.source_artifact_id in artifacts[key]:
                raise ValueError(f"duplicate archive row within one artifact: {key}")
            artifacts[key].append(candidate.source_artifact_id)
    return ReconciledArchiveCandidates(
        candidates=tuple(by_key[key] for key in order),
        identical_overlaps=tuple(
            IdenticalArchiveOverlap(
                instrument_id=key[0],
                bar_interval_ns=key[1],
                source_open_ns=key[2],
                source_artifact_ids=tuple(artifacts[key]),
            )
            for key in order
            if len(artifacts[key]) > 1
        ),
    )


class _CandidateTable:
    """Disk-backed candidate/overlap/gap state for bounded P1Y acquisition."""

    def __init__(self, artifact_store: StagingArtifactStore) -> None:
        if type(artifact_store) is not StagingArtifactStore:
            raise TypeError("candidate state requires the exact staging store")
        self._working_fd, self._state_fd = artifact_store._open_working_directory(
            "candidate-state"
        )
        self._name = f"binance-{secrets.token_hex(16)}.sqlite3"
        self._path = Path(f"/proc/self/fd/{self._state_fd}") / self._name
        self._connection: sqlite3.Connection | None = None
        try:
            self._connection = sqlite3.connect(self._path)
            self._connection.execute("PRAGMA journal_mode=DELETE")
            self._connection.execute("PRAGMA synchronous=FULL")
            self._connection.execute("PRAGMA temp_store=MEMORY")
            self._connection.executescript(
                """
                CREATE TABLE candidates (
                    stream_order INTEGER NOT NULL,
                    stream_id TEXT NOT NULL,
                    open_ns INTEGER NOT NULL,
                    logical_sha256 TEXT NOT NULL,
                    candidate BLOB NOT NULL,
                    PRIMARY KEY (stream_id, open_ns)
                );
                CREATE TABLE sources (
                    stream_id TEXT NOT NULL,
                    open_ns INTEGER NOT NULL,
                    source_artifact_id TEXT NOT NULL,
                    source_order INTEGER NOT NULL,
                    PRIMARY KEY (stream_id, open_ns, source_artifact_id)
                );
                CREATE TABLE gaps (
                    stream_id TEXT NOT NULL,
                    gap_order INTEGER NOT NULL,
                    start_ns INTEGER NOT NULL,
                    end_exclusive_ns INTEGER NOT NULL,
                    PRIMARY KEY (stream_id, gap_order)
                );
                """
            )
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        connection = getattr(self, "_connection", None)
        if connection is not None:
            self._connection = None
            connection.close()
        state_fd = getattr(self, "_state_fd", -1)
        working_fd = getattr(self, "_working_fd", -1)
        if state_fd < 0 and working_fd < 0:
            return
        if state_fd >= 0:
            for suffix in ("", "-journal", "-wal", "-shm"):
                try:
                    os.unlink(f"{self._name}{suffix}", dir_fd=state_fd)
                except FileNotFoundError:
                    pass
            os.fsync(state_fd)
        state_identity = os.fstat(state_fd) if state_fd >= 0 else None
        if state_fd >= 0:
            os.close(state_fd)
            self._state_fd = -1
        if working_fd >= 0:
            try:
                metadata = os.stat(
                    "candidate-state",
                    dir_fd=working_fd,
                    follow_symlinks=False,
                )
                if state_identity is not None:
                    matches = (metadata.st_dev, metadata.st_ino) == (
                        state_identity.st_dev,
                        state_identity.st_ino,
                    )
                else:
                    matches = False
                if matches:
                    os.rmdir("candidate-state", dir_fd=working_fd)
                    os.fsync(working_fd)
            except (FileNotFoundError, OSError):
                pass
            os.close(working_fd)
            self._working_fd = -1

    def merge(
        self,
        *,
        stream_order: int,
        stream_id: str,
        candidates: Iterable[ProviderBarCandidate],
        first_open_ns: int | None,
        last_open_ns: int | None,
        duration_ns: int,
    ) -> bool:
        if first_open_ns is None or last_open_ns is None:
            return not candidates
        for candidate in candidates:
            opened = int(candidate.source_open_ns)
            if (
                opened < first_open_ns
                or opened > last_open_ns
                or (opened - first_open_ns) % duration_ns
            ):
                continue
            body = provider_candidate_bytes(candidate)
            logical = hashlib.sha256(
                canonical_json_bytes(list(_archive_logical_value(candidate)))
            ).hexdigest()
            previous = self._connection.execute(
                "SELECT logical_sha256 FROM candidates "
                "WHERE stream_id = ? AND open_ns = ?",
                (stream_id, opened),
            ).fetchone()
            if previous is None:
                self._connection.execute(
                    "INSERT INTO candidates "
                    "(stream_order, stream_id, open_ns, logical_sha256, candidate) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (stream_order, stream_id, opened, logical, body),
                )
                source_order = 0
            elif previous[0] != logical:
                self._connection.rollback()
                return False
            else:
                source_order = self._connection.execute(
                    "SELECT COUNT(*) FROM sources WHERE stream_id = ? AND open_ns = ?",
                    (stream_id, opened),
                ).fetchone()[0]
            try:
                self._connection.execute(
                    "INSERT INTO sources "
                    "(stream_id, open_ns, source_artifact_id, source_order) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        stream_id,
                        opened,
                        candidate.source_artifact_id,
                        source_order,
                    ),
                )
            except sqlite3.IntegrityError:
                self._connection.rollback()
                return False
        self._connection.commit()
        return True

    def is_missing(self, stream_id: str, opened: int) -> bool:
        return (
            self._connection.execute(
                "SELECT 1 FROM candidates WHERE stream_id = ? AND open_ns = ?",
                (stream_id, opened),
            ).fetchone()
            is None
        )

    def rebuild_gaps(
        self,
        *,
        stream_id: str,
        first_open_ns: int | None,
        last_open_ns: int | None,
        duration_ns: int,
    ) -> None:
        self._connection.execute("DELETE FROM gaps WHERE stream_id = ?", (stream_id,))
        if first_open_ns is None or last_open_ns is None:
            self._connection.commit()
            return
        expected = first_open_ns
        end_exclusive = last_open_ns + duration_ns
        gap_order = 0
        cursor = self._connection.execute(
            "SELECT open_ns FROM candidates "
            "WHERE stream_id = ? AND open_ns >= ? AND open_ns <= ? "
            "ORDER BY open_ns",
            (stream_id, first_open_ns, last_open_ns),
        )
        for (opened,) in cursor:
            if opened > expected:
                self._connection.execute(
                    "INSERT INTO gaps "
                    "(stream_id, gap_order, start_ns, end_exclusive_ns) "
                    "VALUES (?, ?, ?, ?)",
                    (stream_id, gap_order, expected, opened),
                )
                gap_order += 1
            expected = opened + duration_ns
        if expected < end_exclusive:
            self._connection.execute(
                "INSERT INTO gaps "
                "(stream_id, gap_order, start_ns, end_exclusive_ns) "
                "VALUES (?, ?, ?, ?)",
                (stream_id, gap_order, expected, end_exclusive),
            )
        self._connection.commit()

    def iter_gaps(self, stream_id: str) -> Iterator[tuple[int, int]]:
        cursor = self._connection.execute(
            "SELECT start_ns, end_exclusive_ns FROM gaps "
            "WHERE stream_id = ? ORDER BY gap_order",
            (stream_id,),
        )
        for row in cursor:
            yield row[0], row[1]

    def first_missing(self, stream_id: str) -> int | None:
        row = self._connection.execute(
            "SELECT start_ns FROM gaps WHERE stream_id = ? ORDER BY gap_order LIMIT 1",
            (stream_id,),
        ).fetchone()
        return None if row is None else row[0]

    def overlaps(self, stream_id: str) -> tuple[IdenticalArchiveOverlap, ...]:
        values: list[IdenticalArchiveOverlap] = []
        cursor = self._connection.execute(
            "SELECT c.open_ns, c.candidate FROM candidates c "
            "WHERE c.stream_id = ? AND (SELECT COUNT(*) FROM sources s "
            "WHERE s.stream_id = c.stream_id AND s.open_ns = c.open_ns) > 1 "
            "ORDER BY c.open_ns",
            (stream_id,),
        )
        for opened, body in cursor:
            candidate = provider_candidate_from_bytes(body)
            source_ids = tuple(
                row[0]
                for row in self._connection.execute(
                    "SELECT source_artifact_id FROM sources "
                    "WHERE stream_id = ? AND open_ns = ? ORDER BY source_order",
                    (stream_id, opened),
                )
            )
            values.append(
                IdenticalArchiveOverlap(
                    instrument_id=candidate.instrument_id,
                    bar_interval_ns=candidate.bar_interval_ns,
                    source_open_ns=candidate.source_open_ns,
                    source_artifact_ids=source_ids,
                )
            )
        return tuple(values)

    def discard_stream(self, stream_id: str) -> None:
        self._connection.execute(
            "DELETE FROM sources WHERE stream_id = ?", (stream_id,)
        )
        self._connection.execute(
            "DELETE FROM candidates WHERE stream_id = ?", (stream_id,)
        )
        self._connection.execute("DELETE FROM gaps WHERE stream_id = ?", (stream_id,))
        self._connection.commit()

    def discard_before(self, stream_id: str, first_open_ns: int) -> None:
        self._connection.execute(
            "DELETE FROM sources WHERE stream_id = ? AND open_ns < ?",
            (stream_id, first_open_ns),
        )
        self._connection.execute(
            "DELETE FROM candidates WHERE stream_id = ? AND open_ns < ?",
            (stream_id, first_open_ns),
        )
        self._connection.commit()

    def first_candidate_open(self, stream_id: str) -> int | None:
        row = self._connection.execute(
            "SELECT MIN(open_ns) FROM candidates WHERE stream_id = ?",
            (stream_id,),
        ).fetchone()
        return None if row is None or row[0] is None else row[0]

    def iter_candidates(self) -> Iterator[ProviderBarCandidate]:
        cursor = self._connection.execute(
            "SELECT candidate FROM candidates ORDER BY stream_order, open_ns"
        )
        for (body,) in cursor:
            yield provider_candidate_from_bytes(body)


def _utc_date_from_ns(value: int) -> date:
    return datetime.fromtimestamp(value // 1_000_000_000, timezone.utc).date()


def _next_month(day: date) -> date:
    return date(
        day.year + (day.month == 12), 1 if day.month == 12 else day.month + 1, 1
    )


def _archive_schedule(
    start_ns: int, end_exclusive_ns: int
) -> tuple[tuple[ArchiveCadence, str], ...]:
    current = _utc_date_from_ns(start_ns)
    last = _utc_date_from_ns(end_exclusive_ns - 1)
    result: list[tuple[ArchiveCadence, str]] = []
    while current <= last:
        month_start = date(current.year, current.month, 1)
        next_month = _next_month(current)
        month_start_ns = int(
            datetime.combine(month_start, datetime.min.time(), timezone.utc).timestamp()
            * 1_000_000_000
        )
        next_month_ns = int(
            datetime.combine(next_month, datetime.min.time(), timezone.utc).timestamp()
            * 1_000_000_000
        )
        if (
            current == month_start
            and start_ns <= month_start_ns
            and end_exclusive_ns >= next_month_ns
        ):
            result.append((ArchiveCadence.MONTHLY, current.strftime("%Y-%m")))
            current = next_month
        else:
            result.append((ArchiveCadence.DAILY, current.isoformat()))
            current += timedelta(days=1)
    return tuple(result)


def _month_days(period: str) -> tuple[str, ...]:
    first = datetime.strptime(period, "%Y-%m").date()
    boundary = _next_month(first)
    days: list[str] = []
    current = first
    while current < boundary:
        days.append(current.isoformat())
        current += timedelta(days=1)
    return tuple(days)


def _planned_archive_requests(
    provider_symbol: str,
    provider_interval: str,
    start_ns: int,
    end_exclusive_ns: int,
) -> tuple[ArchiveRequest, ...]:
    requests: list[ArchiveRequest] = []
    for cadence, period in _archive_schedule(start_ns, end_exclusive_ns):
        periods = ((cadence, period),)
        if cadence is ArchiveCadence.MONTHLY:
            periods += tuple((ArchiveCadence.DAILY, day) for day in _month_days(period))
        for planned_cadence, planned_period in periods:
            zip_url = build_archive_url(
                provider_symbol,
                provider_interval,
                planned_cadence,
                planned_period,
            )
            requests.append(
                ArchiveRequest(
                    cadence=planned_cadence,
                    period=planned_period,
                    zip_url=zip_url,
                    checksum_url=checksum_url(zip_url),
                )
            )
    return tuple(requests)


def _archive_trace_entry(
    *,
    stream_id: str,
    logical_period_id: str,
    request: ArchiveRequest,
    resource_kind: str,
    measured: ArchivePreflightProbe | None,
    disposition: ArchiveProbeDisposition,
    reason: ArchiveProbeReason,
) -> ArchiveSelectionTraceEntry:
    url = request.zip_url if resource_kind == "zip" else request.checksum_url
    return ArchiveSelectionTraceEntry(
        logical_period_id=logical_period_id,
        artifact_id=(
            f"archive:{stream_id}:{request.cadence.value}:"
            f"{request.period}:{resource_kind}"
        ),
        cadence=request.cadence,
        period=request.period,
        resource_kind=resource_kind,
        canonical_url=url,
        status=None if measured is None else measured.status,
        content_length=None if measured is None else measured.content_length,
        disposition=disposition,
        reason=reason,
    )


def _measure_archive_pair(
    request: ArchiveRequest,
    *,
    probe: Callable[[str], ArchivePreflightProbe],
    limits: ArchiveResourceLimits,
) -> tuple[ArchivePreflightProbe, ArchivePreflightProbe]:
    measured: list[ArchivePreflightProbe] = []
    for resource_kind, url in (
        ("zip", request.zip_url),
        ("checksum", request.checksum_url),
    ):
        try:
            value = probe(url)
        except (UnknownContentLengthError, ArchiveSelectionError):
            raise
        except Exception as exc:
            raise ArchiveSelectionError(
                f"archive preflight measurement failed for {url}"
            ) from exc
        if type(value) is not ArchivePreflightProbe:
            raise TypeError("archive preflight probe must return exact evidence")
        snapshot = ArchivePreflightProbe(value.status, value.content_length)
        if snapshot.status == 200:
            if snapshot.content_length is None:
                raise AssertionError("validated preflight lost its content length")
            maximum = (
                limits.maximum_compressed_bytes
                if resource_kind == "zip"
                else MAX_CHECKSUM_RESPONSE_BYTES
            )
            if snapshot.content_length > maximum:
                raise ArchiveSelectionError(
                    f"archive {resource_kind} preflight exceeds its response cap"
                )
        measured.append(snapshot)
    return measured[0], measured[1]


def _select_archive_preflight_sources(
    plan: BinancePlan,
    *,
    probe: Callable[[str], ArchivePreflightProbe],
    limits: ArchiveResourceLimits,
) -> tuple[
    tuple[ExactSourceArtifact, ...],
    tuple[ArchiveSelectionTraceEntry, ...],
]:
    selected: list[ExactSourceArtifact] = []
    trace: list[ArchiveSelectionTraceEntry] = []
    selected_urls: set[str] = set()

    def retain_selected(entries: tuple[ArchiveSelectionTraceEntry, ...]) -> None:
        for entry in entries:
            if entry.content_length is None:
                raise AssertionError("selected provider evidence lost its length")
            if entry.canonical_url in selected_urls:
                raise ArchiveSelectionError(
                    "duplicate archive selection",
                    trace=tuple(trace + list(entries)),
                )
            selected_urls.add(entry.canonical_url)
            selected.append(
                ExactSourceArtifact(
                    artifact_id=entry.artifact_id,
                    canonical_url=entry.canonical_url,
                    content_length=entry.content_length,
                )
            )

    for item in plan.items:
        if item.resolution_error is not None:
            raise ArchiveSelectionError(
                f"unresolved provider item: {item.stream_id}",
                trace=tuple(trace),
            )
        if item.provider_symbol is None or item.provider_interval is None:
            raise ArchiveSelectionError(
                f"unresolved provider identity: {item.stream_id}",
                trace=tuple(trace),
            )
        request_keys = tuple(
            (request.cadence, request.period) for request in item.archive_requests
        )
        request_urls = tuple(
            url
            for request in item.archive_requests
            for url in (request.zip_url, request.checksum_url)
        )
        if len(set(request_keys)) != len(request_keys) or len(set(request_urls)) != len(
            request_urls
        ):
            raise ArchiveSelectionError(
                "duplicate archive request selection",
                trace=tuple(trace),
            )
        expected = _planned_archive_requests(
            item.provider_symbol,
            item.provider_interval,
            int(plan.window.start_ns),
            int(plan.window.end_exclusive_ns),
        )
        if item.archive_requests != expected:
            raise ArchiveSelectionError(
                "plan archive request enumeration is unresolved",
                trace=tuple(trace),
            )
        request_lookup = {
            (request.cadence, request.period): request
            for request in item.archive_requests
        }
        for cadence, period in _archive_schedule(
            int(plan.window.start_ns),
            int(plan.window.end_exclusive_ns),
        ):
            request = request_lookup.get((cadence, period))
            if request is None:
                raise ArchiveSelectionError(
                    "unresolved logical archive period",
                    trace=tuple(trace),
                )
            logical_period_id = f"{item.stream_id}:{cadence.value}:{period}"
            zip_probe, checksum_probe = _measure_archive_pair(
                request,
                probe=probe,
                limits=limits,
            )
            if zip_probe.status != checksum_probe.status:
                disagreement = tuple(
                    _archive_trace_entry(
                        stream_id=item.stream_id,
                        logical_period_id=logical_period_id,
                        request=request,
                        resource_kind=resource_kind,
                        measured=measured,
                        disposition=ArchiveProbeDisposition.EXCLUDED,
                        reason=ArchiveProbeReason.PAIR_DISAGREEMENT,
                    )
                    for resource_kind, measured in (
                        ("zip", zip_probe),
                        ("checksum", checksum_probe),
                    )
                )
                trace.extend(disagreement)
                raise ArchiveSelectionError(
                    "archive ZIP/checksum pair disagrees",
                    trace=tuple(trace),
                )
            if cadence is ArchiveCadence.MONTHLY and zip_probe.status == 200:
                monthly_entries = tuple(
                    _archive_trace_entry(
                        stream_id=item.stream_id,
                        logical_period_id=logical_period_id,
                        request=request,
                        resource_kind=resource_kind,
                        measured=measured,
                        disposition=ArchiveProbeDisposition.SELECTED,
                        reason=ArchiveProbeReason.MONTHLY_PAIR_SELECTED,
                    )
                    for resource_kind, measured in (
                        ("zip", zip_probe),
                        ("checksum", checksum_probe),
                    )
                )
                trace.extend(monthly_entries)
                retain_selected(monthly_entries)
                for day in _month_days(period):
                    daily = request_lookup.get((ArchiveCadence.DAILY, day))
                    if daily is None:
                        raise ArchiveSelectionError(
                            "monthly selection omitted a daily alternative",
                            trace=tuple(trace),
                        )
                    trace.extend(
                        _archive_trace_entry(
                            stream_id=item.stream_id,
                            logical_period_id=logical_period_id,
                            request=daily,
                            resource_kind=resource_kind,
                            measured=None,
                            disposition=ArchiveProbeDisposition.EXCLUDED,
                            reason=ArchiveProbeReason.MONTHLY_PAIR_SELECTED,
                        )
                        for resource_kind in ("zip", "checksum")
                    )
                continue
            if cadence is ArchiveCadence.MONTHLY:
                monthly_absent = tuple(
                    _archive_trace_entry(
                        stream_id=item.stream_id,
                        logical_period_id=logical_period_id,
                        request=request,
                        resource_kind=resource_kind,
                        measured=measured,
                        disposition=ArchiveProbeDisposition.EXCLUDED,
                        reason=ArchiveProbeReason.MONTHLY_PAIR_NOT_FOUND,
                    )
                    for resource_kind, measured in (
                        ("zip", zip_probe),
                        ("checksum", checksum_probe),
                    )
                )
                trace.extend(monthly_absent)
                for day in _month_days(period):
                    daily = request_lookup.get((ArchiveCadence.DAILY, day))
                    if daily is None:
                        raise ArchiveSelectionError(
                            "monthly fallback omitted a necessary daily pair",
                            trace=tuple(trace),
                        )
                    daily_zip, daily_checksum = _measure_archive_pair(
                        daily,
                        probe=probe,
                        limits=limits,
                    )
                    if daily_zip.status != daily_checksum.status:
                        reason = ArchiveProbeReason.PAIR_DISAGREEMENT
                    elif daily_zip.status == 404:
                        reason = ArchiveProbeReason.DAILY_PAIR_NOT_FOUND
                    else:
                        reason = ArchiveProbeReason.DAILY_FALLBACK_SELECTED
                    disposition = (
                        ArchiveProbeDisposition.SELECTED
                        if reason is ArchiveProbeReason.DAILY_FALLBACK_SELECTED
                        else ArchiveProbeDisposition.EXCLUDED
                    )
                    daily_entries = tuple(
                        _archive_trace_entry(
                            stream_id=item.stream_id,
                            logical_period_id=logical_period_id,
                            request=daily,
                            resource_kind=resource_kind,
                            measured=measured,
                            disposition=disposition,
                            reason=reason,
                        )
                        for resource_kind, measured in (
                            ("zip", daily_zip),
                            ("checksum", daily_checksum),
                        )
                    )
                    trace.extend(daily_entries)
                    if disposition is ArchiveProbeDisposition.EXCLUDED:
                        raise ArchiveSelectionError(
                            "necessary daily ZIP/checksum pair is unresolved",
                            trace=tuple(trace),
                        )
                    retain_selected(daily_entries)
                continue
            reason = (
                ArchiveProbeReason.DAILY_PERIOD_SELECTED
                if zip_probe.status == 200
                else ArchiveProbeReason.DAILY_PAIR_NOT_FOUND
            )
            disposition = (
                ArchiveProbeDisposition.SELECTED
                if zip_probe.status == 200
                else ArchiveProbeDisposition.EXCLUDED
            )
            daily_entries = tuple(
                _archive_trace_entry(
                    stream_id=item.stream_id,
                    logical_period_id=logical_period_id,
                    request=request,
                    resource_kind=resource_kind,
                    measured=measured,
                    disposition=disposition,
                    reason=reason,
                )
                for resource_kind, measured in (
                    ("zip", zip_probe),
                    ("checksum", checksum_probe),
                )
            )
            trace.extend(daily_entries)
            if disposition is ArchiveProbeDisposition.EXCLUDED:
                raise ArchiveSelectionError(
                    "logical daily ZIP/checksum pair is unresolved",
                    trace=tuple(trace),
                )
            retain_selected(daily_entries)
    if not selected:
        raise ArchiveSelectionError(
            "provider plan selected no archive sources",
            trace=tuple(trace),
        )
    return tuple(selected), tuple(trace)


def _snapshot_window(window: ResolvedWindow) -> ResolvedWindow:
    return ResolvedWindow(
        schema_version=window.schema_version,
        mode=window.mode,
        start_utc=window.start_utc,
        end_exclusive_utc=window.end_exclusive_utc,
        start_ns=window.start_ns,
        end_exclusive_ns=window.end_exclusive_ns,
        resolution_time_utc=window.resolution_time_utc,
        resolution_time_ns=window.resolution_time_ns,
        settle_buffer_seconds=window.settle_buffer_seconds,
        settled_through_ns=window.settled_through_ns,
        cutoff_alignment_ns=window.cutoff_alignment_ns,
        lookback=window.lookback,
    )


def _snapshot_archive_request(request: ArchiveRequest) -> ArchiveRequest:
    return ArchiveRequest(
        cadence=request.cadence,
        period=request.period,
        zip_url=request.zip_url,
        checksum_url=request.checksum_url,
    )


def _snapshot_plan_item(item: BinancePlanItem) -> BinancePlanItem:
    return BinancePlanItem(
        stream_id=item.stream_id,
        provider_symbol=item.provider_symbol,
        provider_interval=item.provider_interval,
        instrument_id=item.instrument_id,
        duration_ns=item.duration_ns,
        venue=item.venue,
        market_type=item.market_type,
        resolution_error=item.resolution_error,
        archive_requests=tuple(
            _snapshot_archive_request(request) for request in item.archive_requests
        ),
    )


def _snapshot_plan(plan: BinancePlan) -> BinancePlan:
    return BinancePlan(
        data_requirements_id=plan.data_requirements_id,
        window=_snapshot_window(plan.window),
        exchange_info_body=plan.exchange_info_body,
        exchange_info_sha256=plan.exchange_info_sha256,
        upstream_binding_sha256=plan.upstream_binding_sha256,
        items=tuple(_snapshot_plan_item(item) for item in plan.items),
        acquisition_policy_ref=plan.acquisition_policy_ref,
    )


class BinanceSpotPublicAdapter:
    """Resolve reviewed selectors from bound metadata before public retrieval."""

    adapter_id = BINANCE_ADAPTER_ID
    capability = ProviderCapability(
        schema_version=PROVIDER_CAPABILITY_SCHEMA_VERSION,
        capability_id=BINANCE_CAPABILITY_ID,
        provider_adapter_id=BINANCE_ADAPTER_ID,
        venues=("BINANCE",),
        market_types=(MarketType.SPOT,),
        stream_capabilities=(
            ProviderStreamCapability(
                capability_id=BINANCE_FIVE_MINUTE_CAPABILITY_ID,
                data_kind=StreamKind.BAR,
                duration_ns="300000000000",
                price_type="last",
                aggregation_type="external",
            ),
            ProviderStreamCapability(
                capability_id=BINANCE_ONE_HOUR_CAPABILITY_ID,
                data_kind=StreamKind.BAR,
                duration_ns="3600000000000",
                price_type="last",
                aggregation_type="external",
            ),
        ),
        selector_schema_versions=(BINANCE_SELECTOR_SCHEMA,),
    )

    def __init__(
        self,
        *,
        exchange_info_response: RawHttpResponse,
        archive_request: Callable[[str], RawHttpResponse],
        rest_request: Callable[[str, dict[str, str]], RawHttpResponse],
        sleep: Callable[[float], object],
        retry_policy: RetryPolicy | None = None,
        archive_resource_limits: ArchiveResourceLimits = (
            DEFAULT_ARCHIVE_RESOURCE_LIMITS
        ),
        upstream_binding_path: Path | None = None,
        head_content_length: Callable[[str], int | None] | None = None,
        archive_preflight_probe: Callable[[str], ArchivePreflightProbe] | None = None,
        current_free_bytes: Callable[[Path], int] | None = None,
        retrieval_clock: Callable[[], str] | None = None,
        storage_observation_profile: StorageObservationProfile | None = None,
        expected_actor_evaluations: Callable[[BinancePlan], int] | None = None,
        simulation_requirements_id: str | None = None,
    ) -> None:
        if type(exchange_info_response) is not RawHttpResponse:
            raise TypeError("exchange_info_response must be exact")
        exchange_info_response = _snapshot_raw_response(exchange_info_response)
        if (
            not callable(archive_request)
            or not callable(rest_request)
            or not callable(sleep)
        ):
            raise TypeError("provider transports and sleep must be callable")
        if (
            exchange_info_response.final_url != BINANCE_SPOT_INFO
            or not _valid_rest_url(exchange_info_response.final_url)
            or exchange_info_response.status != 200
        ):
            raise ValueError("exchange metadata response route or status is invalid")
        if len(exchange_info_response.body) > MAX_EXCHANGE_INFO_RESPONSE_BYTES:
            raise ValueError("exchange metadata response exceeds its resource limit")
        parsed = load_json_strict(exchange_info_response.body)
        if type(parsed) is not dict or type(parsed.get("symbols")) is not list:
            raise ValueError("exchange metadata has an invalid shape")
        binding = load_upstream_binding(upstream_binding_path)
        self._exchange_info_response = exchange_info_response
        self._exchange_info = parsed
        self._archive_request = archive_request
        self._rest_request = rest_request
        self._sleep = sleep
        selected_retry = retry_policy or RetryPolicy(3, 1, 2)
        if type(selected_retry) is not RetryPolicy:
            raise TypeError("retry_policy must be exact RetryPolicy")
        self._retry_policy = RetryPolicy(
            selected_retry.maximum_attempts,
            selected_retry.initial_backoff_seconds,
            selected_retry.multiplier,
        )
        if type(archive_resource_limits) is not ArchiveResourceLimits:
            raise TypeError("archive_resource_limits must be exact")
        self._archive_resource_limits = ArchiveResourceLimits(
            maximum_compressed_bytes=(archive_resource_limits.maximum_compressed_bytes),
            maximum_uncompressed_bytes=(
                archive_resource_limits.maximum_uncompressed_bytes
            ),
            maximum_compression_ratio=(
                archive_resource_limits.maximum_compression_ratio
            ),
            maximum_rows=archive_resource_limits.maximum_rows,
        )
        if head_content_length is not None and not callable(head_content_length):
            raise TypeError("head_content_length must be callable or None")
        if current_free_bytes is not None and not callable(current_free_bytes):
            raise TypeError("current_free_bytes must be callable or None")
        if archive_preflight_probe is not None and not callable(
            archive_preflight_probe
        ):
            raise TypeError("archive_preflight_probe must be callable or None")
        if retrieval_clock is not None and not callable(retrieval_clock):
            raise TypeError("retrieval_clock must be callable or None")
        evidence_configuration = (
            storage_observation_profile,
            expected_actor_evaluations,
            simulation_requirements_id,
        )
        if any(value is not None for value in evidence_configuration) and not all(
            value is not None for value in evidence_configuration
        ):
            raise ValueError(
                "evidence preflight configuration must be wholly present or absent"
            )
        if storage_observation_profile is None:
            self._storage_observation_profile = None
            self._expected_actor_evaluations = None
            self._simulation_requirements_id = None
        else:
            if not callable(expected_actor_evaluations):
                raise TypeError("expected_actor_evaluations must be callable")
            require_sha256(
                simulation_requirements_id,
                field_name="simulation_requirements_id",
            )
            self._storage_observation_profile = _snapshot_storage_observation_profile(
                storage_observation_profile
            )
            self._expected_actor_evaluations = expected_actor_evaluations
            self._simulation_requirements_id = simulation_requirements_id
        self._head_content_length = head_content_length
        self._archive_preflight_probe = archive_preflight_probe
        self._current_free_bytes = current_free_bytes
        self._retrieval_clock = retrieval_clock or _canonical_retrieval_now
        self._exchange_info_retrieved_at = _capture_retrieval_time(
            self._retrieval_clock
        )
        self._binding = binding

    def preflight_targets(
        self,
        plan: BinancePlan,
    ) -> tuple[RemoteArtifactEstimateTarget, ...]:
        if type(plan) is not BinancePlan:
            raise TypeError("plan must be an exact BinancePlan")
        plan = _snapshot_plan(plan)
        seen: set[str] = set()
        targets: list[RemoteArtifactEstimateTarget] = []
        for item in plan.items:
            for request in item.archive_requests:
                if request.zip_url in seen:
                    continue
                seen.add(request.zip_url)
                symbol = item.provider_symbol
                interval = item.provider_interval
                if symbol is None or interval is None:
                    raise ValueError("preflight target belongs to an unresolved item")
                targets.append(
                    RemoteArtifactEstimateTarget(
                        artifact_id=(
                            f"archive:{symbol}:{interval}:"
                            f"{request.cadence.value}:{request.period}"
                        ),
                        canonical_url=request.zip_url,
                    )
                )
        return tuple(targets)

    def preflight_v2(
        self,
        plan: BinancePlan,
        storage_policy: AcquisitionStoragePolicy,
        *,
        artifact_store: StagingArtifactStore,
        profile: StorageObservationProfile,
        expected_actor_evaluations: int,
        simulation_requirements_id: str,
    ) -> BinanceEvidenceBasedDiskPreflightResult:
        """Select exact provider pairs and apply the generic reviewed formula."""

        if type(storage_policy) is not AcquisitionStoragePolicy:
            raise TypeError("storage_policy must be exact AcquisitionStoragePolicy")
        policy_snapshot = AcquisitionStoragePolicy(
            generation_root=storage_policy.generation_root,
            acquisition_policy_ref=storage_policy.acquisition_policy_ref,
            minimum_free_after_bytes=storage_policy.minimum_free_after_bytes,
        )
        if type(artifact_store) is not StagingArtifactStore:
            raise TypeError("artifact_store must be exact")
        if artifact_store.root != policy_snapshot.generation_root:
            raise ValueError("artifact store and storage generation root disagree")
        artifact_store._require_open()
        profile_snapshot = _snapshot_storage_observation_profile(profile)
        plan_snapshot = _snapshot_plan(plan)
        probe = self._archive_preflight_probe
        if probe is None:
            length = self._head_content_length
            if length is None:
                raise UnknownContentLengthError(
                    "evidence preflight requires exact HEAD measurements"
                )

            def probe(url: str) -> ArchivePreflightProbe:
                return ArchivePreflightProbe(status=200, content_length=length(url))

        selected_sources, selection_trace = _select_archive_preflight_sources(
            plan_snapshot,
            probe=probe,
            limits=self._archive_resource_limits,
        )
        expected_rows = 0
        for item in plan_snapshot.items:
            if item.resolution_error is not None:
                raise ArchiveSelectionError(
                    f"unresolved provider item: {item.stream_id}",
                    trace=selection_trace,
                )
            expected_rows = checked_add_u64(
                expected_rows,
                expected_slot_bounds(
                    start_ns=plan_snapshot.window.start_ns,
                    end_exclusive_ns=plan_snapshot.window.end_exclusive_ns,
                    duration_ns=item.duration_ns,
                ).count,
            )
        try:
            if self._current_free_bytes is not None:
                free = self._current_free_bytes(artifact_store.capability_path())
            else:
                free = artifact_store.free_bytes()
        except Exception as exc:
            raise RuntimeError("free disk measurement failed") from exc
        try:
            result = run_evidence_based_disk_preflight(
                selected_sources=selected_sources,
                expected_normalized_rows=expected_rows,
                expected_actor_evaluations=expected_actor_evaluations,
                data_requirements_id=plan_snapshot.data_requirements_id,
                simulation_requirements_id=simulation_requirements_id,
                profile=profile_snapshot,
                current_free_bytes=free,
                minimum_free_after_bytes=policy_snapshot.minimum_free_after_bytes,
            )
        except InsufficientDiskSpaceError as exc:
            if not isinstance(exc.result, EvidenceBasedDiskPreflightResult):
                raise
            bound = _bind_archive_selection_trace(exc.result, selection_trace)
            raise InsufficientDiskSpaceError(bound) from None
        return _bind_archive_selection_trace(result, selection_trace)

    def preflight(
        self,
        plan: BinancePlan,
        storage_policy: AcquisitionStoragePolicy,
        *,
        artifact_store: StagingArtifactStore,
    ) -> BinanceDiskPreflightResult | BinanceEvidenceBasedDiskPreflightResult | None:
        """Dispatch reviewed v2 estimation or preserve the legacy fixture path."""

        if type(storage_policy) is not AcquisitionStoragePolicy:
            raise TypeError("storage_policy must be exact AcquisitionStoragePolicy")
        if type(artifact_store) is not StagingArtifactStore:
            raise TypeError("artifact_store must be exact")
        if artifact_store.root != storage_policy.generation_root:
            raise ValueError("artifact store and storage generation root disagree")
        artifact_store._require_open()
        plan = _snapshot_plan(plan)
        if self._storage_observation_profile is not None:
            policy_snapshot = AcquisitionStoragePolicy(
                generation_root=storage_policy.generation_root,
                acquisition_policy_ref=storage_policy.acquisition_policy_ref,
                minimum_free_after_bytes=storage_policy.minimum_free_after_bytes,
            )
            profile_snapshot = _snapshot_storage_observation_profile(
                self._storage_observation_profile
            )
            expected_actor_evaluations = self._expected_actor_evaluations
            simulation_requirements_id = self._simulation_requirements_id
            if expected_actor_evaluations is None or simulation_requirements_id is None:
                raise AssertionError(
                    "validated evidence preflight configuration was lost"
                )
            evaluation_count = expected_actor_evaluations(_snapshot_plan(plan))
            return self.preflight_v2(
                plan,
                policy_snapshot,
                artifact_store=artifact_store,
                profile=profile_snapshot,
                expected_actor_evaluations=evaluation_count,
                simulation_requirements_id=simulation_requirements_id,
            )
        targets = self.preflight_targets(plan)
        if not targets:
            return None
        probe = self._archive_preflight_probe
        if probe is None:
            length = self._head_content_length
            if length is None:
                maximum_compressed = (
                    self._archive_resource_limits.maximum_compressed_bytes
                )

                def length(_url: str) -> int:
                    return maximum_compressed

            def probe(url: str) -> ArchivePreflightProbe:
                return ArchivePreflightProbe(status=200, content_length=length(url))

        present_lengths: list[int] = []
        for target in targets:
            try:
                measured = probe(target.canonical_url)
            except UnknownContentLengthError:
                raise
            except Exception as exc:
                raise UnknownContentLengthError(
                    f"archive preflight measurement failed for {target.artifact_id}"
                ) from exc
            if type(measured) is not ArchivePreflightProbe:
                raise TypeError("archive preflight probe must return exact evidence")
            measured = ArchivePreflightProbe(
                status=measured.status,
                content_length=measured.content_length,
            )
            if measured.status == 200:
                if measured.content_length is None:
                    raise AssertionError("validated preflight lost its content length")
                if (
                    measured.content_length
                    > self._archive_resource_limits.maximum_compressed_bytes
                ):
                    raise ValueError("archive preflight exceeds compressed byte cap")
                present_lengths.append(measured.content_length)
        if not present_lengths:
            # All optional archive paths can be absent; REST evidence and working
            # state are still measured below as one logical acquisition target.
            present_lengths.append(1)
            present_count = 0
        else:
            present_count = len(present_lengths)

        row_count = 0
        for item in plan.items:
            if item.resolution_error is not None:
                continue
            row_count += expected_slot_bounds(
                start_ns=plan.window.start_ns,
                end_exclusive_ns=plan.window.end_exclusive_ns,
                duration_ns=item.duration_ns,
            ).count
        row_count = max(row_count, 1)
        page_count = max(1, (row_count + 999) // 1000)
        limits = self._archive_resource_limits
        target_count = max(1, len(targets))
        attempt_count = self._retry_policy.maximum_attempts
        resolved_stream_count = sum(
            item.resolution_error is None for item in plan.items
        )
        archive_zip = target_count * attempt_count * limits.maximum_compressed_bytes
        archive_checksum = target_count * attempt_count * MAX_CHECKSUM_RESPONSE_BYTES
        archive_member = (
            target_count * attempt_count * limits.maximum_uncompressed_bytes
        )
        # Exact response sizes are unknown before GET.  Bound each maximum REST
        # page independently; no corpus-wide body is held in memory.
        rest_responses = (
            1 + ((page_count + resolved_stream_count) * attempt_count)
        ) * MAX_REST_RESPONSE_BYTES
        candidate_spool = (
            row_count * (8 + MAX_CANDIDATE_RECORD_BYTES)
            + CANDIDATE_SPOOL_OVERHEAD_BYTES
        )
        sqlite_state = (
            row_count
            * (
                MAX_CANDIDATE_RECORD_BYTES
                + SQLITE_INDEX_AND_METADATA_BYTES_PER_CANDIDATE
            )
            + SQLITE_STATE_FIXED_OVERHEAD_BYTES
        )
        catalog_component = row_count * 2048 + 1024 * 1024
        receipt_inventory = 16 * 1024 * 1024
        components = {
            "archive_zip": archive_zip,
            "archive_checksum": archive_checksum,
            "archive_member": archive_member,
            "rest_responses": rest_responses,
            "candidate_spool": candidate_spool,
            "sqlite_state": sqlite_state,
            "catalog": catalog_component,
            "receipt_inventory": receipt_inventory,
        }
        for value in components.values():
            validate_json_count(value)

        remote = archive_zip + archive_checksum + rest_responses
        expanded = max(
            remote,
            archive_member + candidate_spool + sqlite_state,
        )
        catalog = max(expanded, catalog_component)
        staging_overhead = 16 * 1024 * 1024
        final_overhead = 16 * 1024 * 1024
        staging = remote + expanded + catalog + receipt_inventory + staging_overhead
        final = remote + catalog + receipt_inventory + final_overhead
        peak = staging + final
        for value in (remote, expanded, catalog, staging, final, peak):
            validate_json_count(value)
        try:
            if self._current_free_bytes is not None:
                free = self._current_free_bytes(artifact_store.capability_path())
            else:
                free = artifact_store.free_bytes()
        except Exception as exc:
            raise RuntimeError("free disk measurement failed") from exc
        if type(free) is not int or free < 0:
            raise TypeError("free disk measurement must be a nonnegative integer")
        validate_json_count(free)
        status = (
            DiskPreflightStatus.PASS
            if free >= peak + storage_policy.minimum_free_after_bytes
            else DiskPreflightStatus.INSUFFICIENT
        )
        result = BinanceDiskPreflightResult(
            schema_version="nt-v4-validation-disk-preflight/v1",
            artifact_count=max(1, present_count),
            remote_source_bytes=remote,
            expanded_working_bytes=expanded,
            catalog_bytes=catalog,
            receipt_and_inventory_bytes=receipt_inventory,
            staging_overhead_bytes=staging_overhead,
            final_overhead_bytes=final_overhead,
            staging_bytes=staging,
            final_generation_bytes=final,
            simultaneous_peak_bytes=peak,
            current_free_bytes=free,
            minimum_free_after_bytes=storage_policy.minimum_free_after_bytes,
            projected_free_after_bytes=max(0, free - peak),
            status=status,
            component_bytes=components,
        )
        if status is DiskPreflightStatus.INSUFFICIENT:
            raise InsufficientDiskSpaceError(result)
        return result

    def _resolve_symbol(self, base_asset: str, quote_asset: str) -> str | None:
        if any(type(entry) is not dict for entry in self._exchange_info["symbols"]):
            raise ValueError("exchange metadata symbol entry is invalid")
        pairs = _binance_public.resolve_active_spot_pairs(
            self._exchange_info,
            quote_asset=quote_asset,
            normalize_base=lambda value: value,
        )
        raw_matches = {
            entry.get("symbol")
            for entry in self._exchange_info["symbols"]
            if entry.get("baseAsset") == base_asset
            and entry.get("quoteAsset") == quote_asset
            and entry.get("status") == "TRADING"
            and entry.get("isSpotTradingAllowed") is not False
            and type(entry.get("symbol")) is str
            and _SYMBOL_RE.fullmatch(entry["symbol"]) is not None
            and entry["symbol"].endswith(quote_asset)
        }
        if len(raw_matches) > 1:
            raise ValueError("exchange metadata selector is ambiguous")
        matches = [symbol for base, symbol in pairs if base == base_asset]
        if len(matches) > 1:
            raise ValueError("exchange metadata selector is ambiguous")
        if matches and _SYMBOL_RE.fullmatch(matches[0]) is None:
            raise ValueError("exchange metadata contains an unsafe symbol")
        return matches[0] if matches else None

    def plan(self, request: ProviderPlanningRequest) -> BinancePlan:
        if type(request) is not ProviderPlanningRequest:
            raise TypeError("request must be an exact ProviderPlanningRequest")
        if request.provider_adapter_id != self.adapter_id:
            raise ValueError("provider planning adapter identity mismatch")
        if request.acquisition_policy_ref != BINANCE_ACQUISITION_POLICY_REF:
            raise ValueError("unsupported Binance acquisition policy")
        selectors: dict[str, tuple[str, str]] = {}
        for selector in request.instrument_selectors:
            if selector.selector_schema_version != BINANCE_SELECTOR_SCHEMA:
                raise ValueError("unsupported provider selector schema")
            if set(selector.selector_payload) != {"base_asset", "quote_asset"}:
                raise ValueError("provider selector has an invalid shape")
            base_asset = selector.selector_payload["base_asset"]
            quote_asset = selector.selector_payload["quote_asset"]
            if (
                type(base_asset) is not str
                or type(quote_asset) is not str
                or _SYMBOL_RE.fullmatch(base_asset) is None
                or _SYMBOL_RE.fullmatch(quote_asset) is None
            ):
                raise ValueError("provider selector asset is invalid")
            selectors[selector.instrument_key] = (base_asset, quote_asset)

        intervals = {"300000000000": "5m", "3600000000000": "1h"}
        items: list[BinancePlanItem] = []
        for stream in request.streams:
            assets = selectors.get(stream.instrument_key)
            provider_interval = intervals.get(stream.duration_ns)
            provider_symbol = (
                self._resolve_symbol(*assets) if assets is not None else None
            )
            errors: list[str] = []
            if assets is None:
                errors.append("selector-not-found")
            if provider_symbol is None:
                errors.append("instrument-not-listed")
            if provider_interval is None:
                errors.append("interval-not-supported")
            items.append(
                BinancePlanItem(
                    stream_id=stream.stream_id,
                    provider_symbol=provider_symbol,
                    provider_interval=provider_interval,
                    instrument_id=(
                        f"{provider_symbol}.{request.venue}"
                        if provider_symbol is not None
                        else None
                    ),
                    duration_ns=stream.duration_ns,
                    venue=request.venue,
                    market_type=request.market_type,
                    resolution_error=",".join(errors) if errors else None,
                    archive_requests=(
                        _planned_archive_requests(
                            provider_symbol,
                            provider_interval,
                            int(request.window.start_ns),
                            int(request.window.end_exclusive_ns),
                        )
                        if not errors
                        and provider_symbol is not None
                        and provider_interval is not None
                        else ()
                    ),
                )
            )
        response = self._exchange_info_response
        retained = _retain_response(
            BINANCE_SPOT_INFO,
            (),
            1,
            response,
            retrieved_at_utc=self._exchange_info_retrieved_at,
        )
        # Constructing the evidence now validates and retains the exact raw bytes;
        # fetch returns it even when one requested selector cannot be resolved.
        self._exchange_artifact = ExchangeInfoArtifact(
            request_url=BINANCE_SPOT_INFO,
            response=retained,
            upstream_binding_sha256=self._binding.document_sha256,
        )
        return BinancePlan(
            data_requirements_id=request.data_requirements_id,
            window=request.window,
            exchange_info_body=response.body,
            exchange_info_sha256=retained.body_sha256,
            upstream_binding_sha256=self._binding.document_sha256,
            items=tuple(items),
            acquisition_policy_ref=request.acquisition_policy_ref,
        )

    def _fetch_archive(
        self,
        *,
        provider_symbol: str,
        provider_interval: str,
        cadence: ArchiveCadence,
        period: str,
        decode_archive: Callable[[VerifiedArchive], tuple[ProviderBarCandidate, ...]],
        artifact_store: StagingArtifactStore,
    ) -> _ArchiveFetch:
        zip_url = build_archive_url(
            provider_symbol,
            provider_interval,
            cadence,
            period,
        )
        sum_url = checksum_url(zip_url)
        basename = zip_url.rsplit("/", 1)[-1]
        member = basename.removesuffix(".zip") + ".csv"
        retained: list[StoredHttpResponse] = []
        terminal_outcome = OutcomeCode.SOURCE_ARTIFACT_MISMATCH
        for attempt in range(1, self._retry_policy.maximum_attempts + 1):
            attempt_outcome = OutcomeCode.SOURCE_ARTIFACT_MISMATCH
            try:
                checksum_response = _snapshot_raw_response(
                    self._archive_request(sum_url)
                )
                if len(checksum_response.body) > MAX_CHECKSUM_RESPONSE_BYTES:
                    raise ValueError("checksum response exceeds its resource limit")
                checksum_evidence = _store_response(
                    artifact_store,
                    sum_url,
                    (),
                    len(retained) + 1,
                    checksum_response,
                    capability="raw",
                    retrieved_at_utc=_capture_retrieval_time(self._retrieval_clock),
                )
                retained.append(checksum_evidence)
                validate_response_route(
                    sum_url,
                    checksum_evidence.final_url,
                    checksum_evidence.status,
                )
                if checksum_evidence.status == 404:
                    zip_response = _snapshot_raw_response(
                        self._archive_request(zip_url)
                    )
                    if (
                        len(zip_response.body)
                        > self._archive_resource_limits.maximum_compressed_bytes
                    ):
                        raise ValueError(
                            "archive response exceeds its compressed resource limit"
                        )
                    zip_evidence = _store_response(
                        artifact_store,
                        zip_url,
                        (),
                        len(retained) + 1,
                        zip_response,
                        capability="raw",
                        retrieved_at_utc=_capture_retrieval_time(self._retrieval_clock),
                    )
                    retained.append(zip_evidence)
                    validate_response_route(
                        zip_url,
                        zip_evidence.final_url,
                        zip_evidence.status,
                    )
                    if zip_evidence.status == 429 or 500 <= zip_evidence.status < 600:
                        attempt_outcome = OutcomeCode.ACQUISITION_UNAVAILABLE
                        raise OSError(
                            "retryable archive response while confirming absence"
                        )
                    if zip_evidence.status == 404:
                        return _ArchiveFetch(
                            SourceStatus.NOT_FOUND,
                            OutcomeCode.SUCCESS,
                            ArchiveArtifact(
                                cadence,
                                period,
                                zip_url,
                                tuple(retained),
                                None,
                                SourceStatus.NOT_FOUND,
                            ),
                        )
                    return _ArchiveFetch(
                        SourceStatus.FAILED,
                        OutcomeCode.SOURCE_ARTIFACT_MISMATCH,
                        ArchiveArtifact(
                            cadence,
                            period,
                            zip_url,
                            tuple(retained),
                            None,
                            SourceStatus.FAILED,
                        ),
                    )
                if (
                    checksum_evidence.status == 429
                    or 500 <= checksum_evidence.status < 600
                ):
                    attempt_outcome = OutcomeCode.ACQUISITION_UNAVAILABLE
                    raise OSError("retryable checksum response")
                if checksum_evidence.status != 200:
                    attempt_outcome = OutcomeCode.ACQUISITION_UNAVAILABLE
                    raise ValueError("terminal checksum response")
                # The checksum record is source-integrity authority.  Parse and
                # bind it before the ZIP request so a malformed 200 can never be
                # reinterpreted as archive absence or repaired by REST.
                expected_zip_sha256 = parse_checksum(
                    checksum_response.body,
                    basename,
                )
                resumed_zip: StoredArtifactReference | None = None
                try:
                    resumed_zip = artifact_store.resume_verified_digest(
                        capability="raw",
                        expected_sha256=expected_zip_sha256,
                    )
                except ValueError:
                    pass
                if resumed_zip is None:
                    zip_response = _snapshot_raw_response(
                        self._archive_request(zip_url)
                    )
                    if (
                        len(zip_response.body)
                        > self._archive_resource_limits.maximum_compressed_bytes
                    ):
                        raise ValueError(
                            "archive response exceeds its compressed resource limit"
                        )
                    zip_evidence = _store_response(
                        artifact_store,
                        zip_url,
                        (),
                        len(retained) + 1,
                        zip_response,
                        capability="raw",
                        retrieved_at_utc=_capture_retrieval_time(self._retrieval_clock),
                    )
                    retained.append(zip_evidence)
                    validate_response_route(
                        zip_url,
                        zip_evidence.final_url,
                        zip_evidence.status,
                    )
                    if zip_evidence.status == 404:
                        return _ArchiveFetch(
                            SourceStatus.FAILED,
                            OutcomeCode.SOURCE_ARTIFACT_MISMATCH,
                            ArchiveArtifact(
                                cadence,
                                period,
                                zip_url,
                                tuple(retained),
                                None,
                                SourceStatus.FAILED,
                            ),
                        )
                    if zip_evidence.status == 429 or 500 <= zip_evidence.status < 600:
                        attempt_outcome = OutcomeCode.ACQUISITION_UNAVAILABLE
                        raise OSError("retryable archive response")
                    if zip_evidence.status != 200:
                        attempt_outcome = OutcomeCode.ACQUISITION_UNAVAILABLE
                        raise ValueError("terminal archive response")
                    zip_bytes = zip_response.body
                    zip_reference = zip_evidence.body_reference
                else:
                    zip_reference = resumed_zip
                    zip_bytes = b"".join(artifact_store.iter_chunks(resumed_zip))
                verified = verify_and_extract_archive(
                    zip_bytes,
                    checksum_response.body,
                    zip_basename=basename,
                    expected_csv_member=member,
                    resource_limits=self._archive_resource_limits,
                )
                if verified.row_count == 0:
                    attempt_outcome = OutcomeCode.DATA_VALIDATION_FAILURE
                    raise ValueError("verified archive CSV is empty")
                checksum_reference = checksum_evidence.body_reference
                member_reference = artifact_store.put_stream(
                    capability="raw",
                    chunks=(verified.member_bytes,),
                    expected_sha256=verified.member_sha256,
                )
                stored_verified = StoredVerifiedArchive(
                    zip_reference=zip_reference,
                    checksum_reference=checksum_reference,
                    member_reference=member_reference,
                    zip_sha256=verified.zip_sha256,
                    member_sha256=verified.member_sha256,
                    row_count=verified.row_count,
                )
                artifact = ArchiveArtifact(
                    cadence,
                    period,
                    zip_url,
                    tuple(retained),
                    stored_verified,
                    SourceStatus.VERIFIED,
                )
                try:
                    decoded = decode_archive(verified)
                    if not decoded and cadence is not ArchiveCadence.DAILY:
                        raise ValueError(
                            "verified archive contains no rows for its requested range"
                        )
                except (TypeError, ValueError):
                    attempt_outcome = OutcomeCode.DATA_VALIDATION_FAILURE
                    raise
                return _ArchiveFetch(
                    SourceStatus.VERIFIED,
                    OutcomeCode.SUCCESS,
                    artifact,
                    decoded,
                )
            except (TimeoutError, OSError):
                attempt_outcome = OutcomeCode.ACQUISITION_UNAVAILABLE
            except (TypeError, ValueError, zipfile.BadZipFile):
                pass
            terminal_outcome = attempt_outcome
            delay = _binance_public.retry_backoff_seconds(
                attempt,
                maximum_attempts=self._retry_policy.maximum_attempts,
                initial_backoff_seconds=(self._retry_policy.initial_backoff_seconds),
                multiplier=self._retry_policy.multiplier,
            )
            if delay is not None:
                self._sleep(delay)
        return _ArchiveFetch(
            SourceStatus.FAILED,
            terminal_outcome,
            ArchiveArtifact(
                cadence,
                period,
                zip_url,
                tuple(retained),
                None,
                SourceStatus.FAILED,
            ),
        )

    @staticmethod
    def _decode_archive(
        plan: BinancePlan,
        item: BinancePlanItem,
        cadence: ArchiveCadence,
        period: str,
        verified: VerifiedArchive,
    ) -> tuple[ProviderBarCandidate, ...]:
        if item.provider_symbol is None or item.instrument_id is None:
            raise ValueError("verified archive and resolved item are required")
        try:
            text = verified.member_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("archive CSV is not valid UTF-8") from exc
        if text.startswith("\ufeff"):
            raise ValueError("archive CSV BOM is forbidden")
        start = int(plan.window.start_ns)
        end = int(plan.window.end_exclusive_ns)
        duration = int(item.duration_ns)
        candidates: list[ProviderBarCandidate] = []
        rows = csv.reader(StringIO(text, newline=""))
        for row_number, row in enumerate(rows, start=1):
            if len(row) != 12:
                raise ValueError("archive CSV row has an invalid shape")
            detected = detect_archive_timestamps(row[0], row[6])
            source_open = int(detected.source_open_ns)
            source_close = int(detected.source_close_inclusive_ns)
            source_unit = int(detected.source_unit_ns)
            if source_open % duration:
                raise ValueError("archive row open is not interval aligned")
            if source_close != source_open + duration - source_unit:
                raise ValueError("archive row inclusive close disagrees with duration")
            opened_date = _utc_date_from_ns(source_open)
            canonical_period = (
                opened_date.strftime("%Y-%m")
                if cadence is ArchiveCadence.MONTHLY
                else opened_date.isoformat()
            )
            if canonical_period != period:
                raise ValueError("archive row is outside its bound period")
            if not (start <= source_open and source_open + duration <= end):
                continue
            candidates.append(
                ProviderBarCandidate(
                    data_requirements_id=plan.data_requirements_id,
                    provider_adapter_id=BINANCE_ADAPTER_ID,
                    instrument_id=item.instrument_id,
                    venue=item.venue,
                    market_type=item.market_type,
                    bar_interval_ns=item.duration_ns,
                    source_open_ns=detected.source_open_ns,
                    source_close_inclusive_ns=detected.source_close_inclusive_ns,
                    source_unit_ns=detected.source_unit_ns,
                    open=row[1],
                    high=row[2],
                    low=row[3],
                    close=row[4],
                    volume=row[5],
                    source_artifact_id=f"archive:{verified.member_sha256}",
                    source_row_number=row_number,
                )
            )
        return tuple(candidates)

    @staticmethod
    def _decode_rest(
        plan: BinancePlan,
        item: BinancePlanItem,
        artifact: RestRepairArtifact,
        missing: set[int] | Callable[[int], bool],
    ) -> tuple[ProviderBarCandidate, ...]:
        if item.instrument_id is None:
            raise ValueError("resolved item is required")
        candidates: list[ProviderBarCandidate] = []
        responses = artifact.result.responses
        if not responses:
            return ()
        page_row_counts: dict[int, int] = {}
        for row in artifact.result.rows:
            if (
                len(row) < 7
                or type(row[0]) not in (int, str)
                or type(row[6]) not in (int, str)
            ):
                raise ValueError("REST kline row has an invalid shape")
            open_text = str(row[0])
            close_text = str(row[6])
            if not open_text.isascii() or not open_text.isdigit():
                raise ValueError("REST open timestamp is invalid")
            if not close_text.isascii() or not close_text.isdigit():
                raise ValueError("REST close timestamp is invalid")
            source_open = int(open_text) * 1_000_000
            duration = int(item.duration_ns)
            source_close = int(close_text) * 1_000_000
            if source_open % duration:
                raise ValueError("REST row open is not interval aligned")
            if source_close != source_open + duration - 1_000_000:
                raise ValueError("REST inclusive close disagrees with duration")
            opened_ms = source_open // 1_000_000
            page_index: int | None = None
            for index, page in enumerate(artifact.result.pages):
                if (
                    page.first_open_ms is not None
                    and page.last_open_ms is not None
                    and int(page.first_open_ms) <= opened_ms <= int(page.last_open_ms)
                ):
                    page_index = index
                    break
            if page_index is None:
                raise ValueError("REST row lacks page-range provenance")
            page = artifact.result.pages[page_index]
            row_number = page_row_counts.get(page_index, 0) + 1
            page_row_counts[page_index] = row_number
            is_missing = (
                missing(source_open) if callable(missing) else source_open in missing
            )
            if not is_missing:
                continue
            if not (
                int(plan.window.start_ns) <= source_open
                and source_open + duration <= int(plan.window.end_exclusive_ns)
            ):
                raise ValueError("REST row is not fully contained in the window")
            prices = row[1:6]
            if any(type(value) is not str for value in prices):
                raise ValueError("REST OHLCV values must be exact strings")
            candidates.append(
                ProviderBarCandidate(
                    data_requirements_id=plan.data_requirements_id,
                    provider_adapter_id=BINANCE_ADAPTER_ID,
                    instrument_id=item.instrument_id,
                    venue=item.venue,
                    market_type=item.market_type,
                    bar_interval_ns=item.duration_ns,
                    source_open_ns=str(source_open),
                    source_close_inclusive_ns=str(source_close),
                    source_unit_ns="1000000",
                    open=prices[0],
                    high=prices[1],
                    low=prices[2],
                    close=prices[3],
                    volume=prices[4],
                    source_artifact_id=f"rest:{page.response.body_sha256}",
                    source_row_number=row_number,
                )
            )
        return tuple(candidates)

    def fetch(
        self,
        plan: BinancePlan,
        storage_policy: AcquisitionStoragePolicy,
        artifact_store: StagingArtifactStore,
    ) -> ProviderFetchResult:
        if type(plan) is not BinancePlan:
            raise TypeError("plan must be an exact BinancePlan")
        if type(storage_policy) is not AcquisitionStoragePolicy:
            raise TypeError("storage_policy must be exact")
        if type(artifact_store) is not StagingArtifactStore:
            raise TypeError("artifact_store must be exact")
        plan = _snapshot_plan(plan)
        policy = AcquisitionStoragePolicy(
            generation_root=storage_policy.generation_root,
            acquisition_policy_ref=storage_policy.acquisition_policy_ref,
            minimum_free_after_bytes=storage_policy.minimum_free_after_bytes,
        )
        if plan.acquisition_policy_ref != policy.acquisition_policy_ref:
            raise ValueError("plan acquisition policy identity mismatch")
        if artifact_store.root != policy.generation_root:
            raise ValueError("artifact store and storage generation root disagree")
        if (
            plan.exchange_info_body != self._exchange_info_response.body
            or plan.exchange_info_sha256
            != hashlib.sha256(self._exchange_info_response.body).hexdigest()
        ):
            raise ValueError("plan exchange metadata identity mismatch")
        if plan.upstream_binding_sha256 != self._binding.document_sha256:
            raise ValueError("plan upstream binding identity mismatch")
        preflight_result = self.preflight(
            plan,
            policy,
            artifact_store=artifact_store,
        )
        outcomes: list[ChildOutcome] = []
        exchange_response = _store_response(
            artifact_store,
            BINANCE_SPOT_INFO,
            (),
            1,
            self._exchange_info_response,
            capability="raw",
            retrieved_at_utc=self._exchange_info_retrieved_at,
        )
        artifacts: list[object] = [
            ExchangeInfoArtifact(
                request_url=BINANCE_SPOT_INFO,
                response=exchange_response,
                upstream_binding_sha256=self._binding.document_sha256,
            )
        ]
        if preflight_result is not None:
            artifacts.append(preflight_result)
        candidate_table = _CandidateTable(artifact_store)
        try:
            for stream_order, item in enumerate(plan.items):
                if item.resolution_error is not None:
                    outcomes.append(
                        ChildOutcome(item.stream_id, OutcomeCode.INVALID_CONFIGURATION)
                    )
                    continue
                if item.provider_symbol is None or item.provider_interval is None:
                    outcomes.append(
                        ChildOutcome(item.stream_id, OutcomeCode.INTERNAL_ERROR)
                    )
                    continue
                expected_requests = _planned_archive_requests(
                    item.provider_symbol,
                    item.provider_interval,
                    int(plan.window.start_ns),
                    int(plan.window.end_exclusive_ns),
                )
                if item.archive_requests != expected_requests:
                    raise ValueError("plan archive request enumeration mismatch")
                bounds = expected_slot_bounds(
                    start_ns=plan.window.start_ns,
                    end_exclusive_ns=plan.window.end_exclusive_ns,
                    duration_ns=item.duration_ns,
                )
                if bounds.first_open_ns is None or bounds.last_open_ns is None:
                    outcomes.append(ChildOutcome(item.stream_id, OutcomeCode.SUCCESS))
                    continue
                first_open_ns: int | None = int(bounds.first_open_ns)
                last_open_ns: int | None = int(bounds.last_open_ns)
                duration = int(item.duration_ns)
                failed_outcome: OutcomeCode | None = None
                request_lookup = {
                    (request.cadence, request.period): request
                    for request in item.archive_requests
                }

                def merge(new_candidates: Iterable[ProviderBarCandidate]) -> bool:
                    return candidate_table.merge(
                        stream_order=stream_order,
                        stream_id=item.stream_id,
                        candidates=new_candidates,
                        first_open_ns=first_open_ns,
                        last_open_ns=last_open_ns,
                        duration_ns=duration,
                    )

                def rebuild_gaps() -> None:
                    candidate_table.rebuild_gaps(
                        stream_id=item.stream_id,
                        first_open_ns=first_open_ns,
                        last_open_ns=last_open_ns,
                        duration_ns=duration,
                    )

                for cadence, period in _archive_schedule(
                    int(plan.window.start_ns),
                    int(plan.window.end_exclusive_ns),
                ):
                    if (cadence, period) not in request_lookup:
                        raise ValueError("plan omitted a required archive request")
                    fetched = self._fetch_archive(
                        provider_symbol=item.provider_symbol,
                        provider_interval=item.provider_interval,
                        cadence=cadence,
                        period=period,
                        decode_archive=(
                            lambda artifact, current=item, current_cadence=cadence, current_period=period: (
                                self._decode_archive(
                                    plan,
                                    current,
                                    current_cadence,
                                    current_period,
                                    artifact,
                                )
                            )
                        ),
                        artifact_store=artifact_store,
                    )
                    artifacts.append(fetched.artifact)
                    if fetched.status is SourceStatus.FAILED:
                        failed_outcome = fetched.outcome
                        break
                    if not merge(fetched.candidates):
                        failed_outcome = OutcomeCode.DATA_VALIDATION_FAILURE
                        break
                    if cadence is not ArchiveCadence.MONTHLY:
                        continue
                    rebuild_gaps()
                    month_start = datetime.strptime(period, "%Y-%m").date()
                    month_end = _next_month(month_start) - timedelta(days=1)
                    applicable_days: set[str] = set()
                    for gap_start, gap_end in candidate_table.iter_gaps(item.stream_id):
                        current_day = max(_utc_date_from_ns(gap_start), month_start)
                        last_day = min(_utc_date_from_ns(gap_end - 1), month_end)
                        while current_day <= last_day:
                            applicable_days.add(current_day.isoformat())
                            current_day += timedelta(days=1)
                    for day in sorted(applicable_days):
                        if (ArchiveCadence.DAILY, day) not in request_lookup:
                            raise ValueError("plan omitted a daily fallback request")
                        daily = self._fetch_archive(
                            provider_symbol=item.provider_symbol,
                            provider_interval=item.provider_interval,
                            cadence=ArchiveCadence.DAILY,
                            period=day,
                            decode_archive=(
                                lambda artifact, current=item, current_day=day: (
                                    self._decode_archive(
                                        plan,
                                        current,
                                        ArchiveCadence.DAILY,
                                        current_day,
                                        artifact,
                                    )
                                )
                            ),
                            artifact_store=artifact_store,
                        )
                        artifacts.append(daily.artifact)
                        if daily.status is SourceStatus.FAILED:
                            failed_outcome = daily.outcome
                            break
                        if not merge(daily.candidates):
                            failed_outcome = OutcomeCode.DATA_VALIDATION_FAILURE
                            break
                    if failed_outcome is not None:
                        break
                if failed_outcome is not None:
                    candidate_table.discard_stream(item.stream_id)
                    outcomes.append(ChildOutcome(item.stream_id, failed_outcome))
                    continue

                artifacts.extend(candidate_table.overlaps(item.stream_id))
                rebuild_gaps()
                for gap_start, gap_end in candidate_table.iter_gaps(item.stream_id):
                    if gap_start % 1_000_000 or gap_end % 1_000_000:
                        failed_outcome = OutcomeCode.DATA_VALIDATION_FAILURE
                        break
                    result = fetch_rest_range(
                        provider_symbol=item.provider_symbol,
                        provider_interval=item.provider_interval,
                        start_time=str(gap_start // 1_000_000),
                        end_time=str(gap_end // 1_000_000),
                        duration_ms=duration // 1_000_000,
                        request=self._rest_request,
                        retry_policy=self._retry_policy,
                        sleep=self._sleep,
                        retrieval_clock=self._retrieval_clock,
                    )
                    rest_artifact = RestRepairArtifact(
                        item.provider_symbol,
                        item.provider_interval,
                        str(gap_start // 1_000_000),
                        str(gap_end // 1_000_000),
                        result,
                    )
                    stored_responses = tuple(
                        _store_retained_response(
                            artifact_store,
                            response,
                            capability="rest",
                        )
                        for response in result.responses
                    )
                    stored_by_sequence = {
                        response.request_sequence: response
                        for response in stored_responses
                    }
                    stored_pages = tuple(
                        StoredRestPageEvidence(
                            request_sequence=page.request_sequence,
                            row_count=page.row_count,
                            first_open_ms=page.first_open_ms,
                            last_open_ms=page.last_open_ms,
                            response=stored_by_sequence[page.response.request_sequence],
                        )
                        for page in result.pages
                    )
                    artifacts.append(
                        StoredRestRepairArtifact(
                            provider_symbol=item.provider_symbol,
                            provider_interval=item.provider_interval,
                            start_time_ms=str(gap_start // 1_000_000),
                            end_time_ms=str(gap_end // 1_000_000),
                            status=result.status,
                            outcome=result.outcome,
                            errors=result.errors,
                            responses=stored_responses,
                            pages=stored_pages,
                        )
                    )
                    if result.status is RestPageStatus.FAILURE:
                        failed_outcome = result.outcome
                        break
                    try:
                        decoded = self._decode_rest(
                            plan,
                            item,
                            rest_artifact,
                            lambda opened, stream_id=item.stream_id: (
                                candidate_table.is_missing(stream_id, opened)
                            ),
                        )
                        if not merge(decoded):
                            raise ValueError("conflicting REST row")
                    except (TypeError, ValueError):
                        failed_outcome = OutcomeCode.DATA_VALIDATION_FAILURE
                        break
                if failed_outcome is not None:
                    candidate_table.discard_stream(item.stream_id)
                    outcomes.append(ChildOutcome(item.stream_id, failed_outcome))
                    continue

                rebuild_gaps()
                if candidate_table.first_missing(item.stream_id) is not None:
                    first_public = fetch_first_public_bar(
                        provider_symbol=item.provider_symbol,
                        provider_interval=item.provider_interval,
                        request=self._rest_request,
                        retry_policy=self._retry_policy,
                        sleep=self._sleep,
                        retrieval_clock=self._retrieval_clock,
                    )
                    stored_first_public = tuple(
                        _store_retained_response(
                            artifact_store,
                            response,
                            capability="rest",
                        )
                        for response in first_public.responses
                    )
                    artifacts.append(
                        FirstPublicBarArtifact(
                            item.provider_symbol,
                            item.provider_interval,
                            first_public.evidence,
                            stored_first_public,
                            outcome=first_public.outcome,
                            errors=first_public.errors,
                        )
                    )
                    if first_public.outcome is not OutcomeCode.SUCCESS:
                        candidate_table.discard_stream(item.stream_id)
                        outcomes.append(
                            ChildOutcome(item.stream_id, first_public.outcome)
                        )
                        continue
                    if first_public.evidence is not None:
                        first_public_open = int(
                            first_public.evidence.first_public_open_ns
                        )
                        observed_first = candidate_table.first_candidate_open(
                            item.stream_id
                        )
                        if (
                            observed_first is not None
                            and observed_first < first_public_open
                        ):
                            candidate_table.discard_stream(item.stream_id)
                            outcomes.append(
                                ChildOutcome(
                                    item.stream_id,
                                    OutcomeCode.DATA_VALIDATION_FAILURE,
                                )
                            )
                            continue
                        if (
                            last_open_ns is not None
                            and first_public_open > last_open_ns
                        ):
                            candidate_table.discard_stream(item.stream_id)
                            first_open_ns = None
                            last_open_ns = None
                        else:
                            if first_open_ns is None:
                                raise AssertionError("slot bounds lost their start")
                            first_open_ns = max(first_open_ns, first_public_open)
                            candidate_table.discard_before(
                                item.stream_id,
                                first_open_ns,
                            )
                        rebuild_gaps()
                if candidate_table.first_missing(item.stream_id) is not None:
                    candidate_table.discard_stream(item.stream_id)
                    outcomes.append(
                        ChildOutcome(
                            item.stream_id,
                            OutcomeCode.ACQUISITION_UNAVAILABLE,
                        )
                    )
                    continue
                outcomes.append(ChildOutcome(item.stream_id, OutcomeCode.SUCCESS))
            candidate_stream = ProviderCandidateStream.create(
                artifact_store,
                candidate_table.iter_candidates(),
                maximum_count=max(
                    1,
                    sum(
                        expected_slot_bounds(
                            start_ns=plan.window.start_ns,
                            end_exclusive_ns=plan.window.end_exclusive_ns,
                            duration_ns=item.duration_ns,
                        ).count
                        for item in plan.items
                        if item.resolution_error is None
                    ),
                ),
            )
        finally:
            candidate_table.close()
        return ProviderFetchResult(
            candidates=candidate_stream,
            artifacts=tuple(artifacts),
            child_outcomes=tuple(outcomes),
        )


def _retain_response(
    request_url: str,
    query_parameters: tuple[tuple[str, str], ...],
    sequence: int,
    response: RawHttpResponse,
    *,
    retrieved_at_utc: str | None = None,
) -> RetainedHttpResponse:
    captured = (
        retrieved_at_utc
        or getattr(response, "_boundary_retrieved_at_utc", None)
        or _canonical_retrieval_now()
    )
    require_canonical_utc_timestamp(captured)
    return RetainedHttpResponse(
        request_url=request_url,
        query_parameters=query_parameters,
        request_sequence=sequence,
        final_url=response.final_url,
        status=response.status,
        content_type=_header(response.headers, "Content-Type"),
        date=_header(response.headers, "Date"),
        etag=_header(response.headers, "ETag"),
        body=response.body,
        body_sha256=hashlib.sha256(response.body).hexdigest(),
        retrieved_at_utc=captured,
    )


def _store_response(
    store: StagingArtifactStore,
    request_url: str,
    query_parameters: tuple[tuple[str, str], ...],
    sequence: int,
    response: RawHttpResponse,
    *,
    capability: str,
    retrieved_at_utc: str | None = None,
) -> StoredHttpResponse:
    response = _snapshot_raw_response(response)
    captured = retrieved_at_utc or _canonical_retrieval_now()
    require_canonical_utc_timestamp(captured)
    reference = store.put_stream(
        capability=capability,
        chunks=(response.body,),
        expected_sha256=hashlib.sha256(response.body).hexdigest(),
    )
    return StoredHttpResponse(
        request_url=request_url,
        query_parameters=query_parameters,
        request_sequence=sequence,
        final_url=response.final_url,
        status=response.status,
        content_type=_header(response.headers, "Content-Type"),
        date=_header(response.headers, "Date"),
        etag=_header(response.headers, "ETag"),
        body_reference=reference,
        body_sha256=reference.sha256,
        retrieved_at_utc=captured,
    )


def _store_retained_response(
    store: StagingArtifactStore,
    response: RetainedHttpResponse,
    *,
    capability: str,
) -> StoredHttpResponse:
    if type(response) is not RetainedHttpResponse:
        raise TypeError("response must be exact RetainedHttpResponse")
    reference = store.put_stream(
        capability=capability,
        chunks=(response.body,),
        expected_sha256=response.body_sha256,
    )
    return StoredHttpResponse(
        request_url=response.request_url,
        query_parameters=response.query_parameters,
        request_sequence=response.request_sequence,
        final_url=response.final_url,
        status=response.status,
        content_type=response.content_type,
        date=response.date,
        etag=response.etag,
        body_reference=reference,
        body_sha256=response.body_sha256,
        retrieved_at_utc=response.retrieved_at_utc,
    )


def _valid_rest_url(url: str) -> bool:
    if type(url) is not str or not url.startswith("https://api.binance.com/"):
        return False
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https"
        and parsed.netloc == "api.binance.com"
        and parsed.hostname == "api.binance.com"
        and parsed.port is None
        and parsed.username is None
        and parsed.password is None
        and parsed.path in {"/api/v3/klines", "/api/v3/exchangeInfo"}
        and not parsed.query
        and not parsed.fragment
        and "%" not in url
    )


def fetch_rest_page(
    *,
    provider_symbol: str,
    provider_interval: str,
    start_time: str,
    end_time: str,
    request: Callable[[str, dict[str, str]], RawHttpResponse],
    retry_policy: RetryPolicy,
    sleep: Callable[[float], object],
    retrieval_clock: Callable[[], str] | None = None,
) -> RestPageResult:
    if type(provider_symbol) is not str or not _SYMBOL_RE.fullmatch(provider_symbol):
        raise ValueError("invalid provider symbol")
    if provider_interval not in {"5m", "1h"}:
        raise ValueError("invalid provider interval")
    for value, field_name in ((start_time, "start_time"), (end_time, "end_time")):
        try:
            require_u64_string(value)
        except (TypeError, ValueError) as exc:
            raise type(exc)(f"{field_name}: {exc}") from exc
    if int(start_time) >= int(end_time):
        raise ValueError("REST repair range must be nonempty")
    if not callable(request) or not callable(sleep):
        raise TypeError("request and sleep must be callable")
    if type(retry_policy) is not RetryPolicy:
        raise TypeError("retry_policy must be an exact RetryPolicy")
    selected_clock = retrieval_clock or _canonical_retrieval_now
    if not callable(selected_clock):
        raise TypeError("retrieval_clock must be callable or None")

    params = {
        "symbol": provider_symbol,
        "interval": provider_interval,
        "startTime": start_time,
        # Binance's endpoint is inclusive while the adapter contract is [start,end).
        "endTime": str(int(end_time) - 1),
        "limit": "1000",
    }
    ordered_params = tuple(sorted(params.items()))
    responses: list[RetainedHttpResponse] = []
    errors: list[str] = []
    malformed = False
    for attempt in range(1, retry_policy.maximum_attempts + 1):
        try:
            response = _snapshot_raw_response(
                request(BINANCE_SPOT_KLINES, dict(params))
            )
        except (TimeoutError, OSError) as exc:
            errors.append(type(exc).__name__)
            delay = _binance_public.retry_backoff_seconds(
                attempt,
                maximum_attempts=retry_policy.maximum_attempts,
                initial_backoff_seconds=retry_policy.initial_backoff_seconds,
                multiplier=retry_policy.multiplier,
            )
            if delay is not None:
                sleep(delay)
                continue
            return RestPageResult(
                RestPageStatus.FAILURE,
                OutcomeCode.ACQUISITION_UNAVAILABLE,
                (),
                tuple(responses),
                tuple(errors),
            )
        if len(response.body) > MAX_REST_RESPONSE_BYTES:
            errors.append("response-resource-size-exceeded")
            return RestPageResult(
                RestPageStatus.FAILURE,
                OutcomeCode.DATA_VALIDATION_FAILURE,
                (),
                tuple(responses),
                tuple(errors),
            )
        object.__setattr__(
            response,
            "_boundary_retrieved_at_utc",
            _capture_retrieval_time(selected_clock),
        )
        evidence = _retain_response(
            BINANCE_SPOT_KLINES,
            ordered_params,
            attempt,
            response,
        )
        responses.append(evidence)
        if (
            not _valid_rest_url(evidence.final_url)
            or evidence.final_url != BINANCE_SPOT_KLINES
        ):
            errors.append("response-route-mismatch")
            return RestPageResult(
                RestPageStatus.FAILURE,
                OutcomeCode.SOURCE_ARTIFACT_MISMATCH,
                (),
                tuple(responses),
                tuple(errors),
            )
        if 300 <= evidence.status < 400:
            errors.append("redirect-forbidden")
            return RestPageResult(
                RestPageStatus.FAILURE,
                OutcomeCode.SOURCE_ARTIFACT_MISMATCH,
                (),
                tuple(responses),
                tuple(errors),
            )
        if evidence.status == 429 or 500 <= evidence.status < 600:
            errors.append(f"retryable-http-{evidence.status}")
            delay = _binance_public.retry_backoff_seconds(
                attempt,
                maximum_attempts=retry_policy.maximum_attempts,
                initial_backoff_seconds=retry_policy.initial_backoff_seconds,
                multiplier=retry_policy.multiplier,
            )
            if delay is not None:
                sleep(delay)
                continue
            return RestPageResult(
                RestPageStatus.FAILURE,
                OutcomeCode.ACQUISITION_UNAVAILABLE,
                (),
                tuple(responses),
                tuple(errors),
            )
        if evidence.status != 200:
            errors.append(f"terminal-http-{evidence.status}")
            return RestPageResult(
                RestPageStatus.FAILURE,
                OutcomeCode.ACQUISITION_UNAVAILABLE,
                (),
                tuple(responses),
                tuple(errors),
            )
        try:
            parsed = load_json_strict(evidence.body)
            if type(parsed) is not list:
                raise ValueError("REST page must be an array")
            rows: list[tuple[object, ...]] = []
            for row in parsed:
                if type(row) is not list or len(row) < 7:
                    raise ValueError("REST kline row has an invalid shape")
                rows.append(tuple(row))
        except (TypeError, ValueError) as exc:
            malformed = True
            errors.append(f"malformed-{type(exc).__name__}")
            delay = _binance_public.retry_backoff_seconds(
                attempt,
                maximum_attempts=retry_policy.maximum_attempts,
                initial_backoff_seconds=retry_policy.initial_backoff_seconds,
                multiplier=retry_policy.multiplier,
            )
            if delay is not None:
                sleep(delay)
                continue
            break
        status = (
            RestPageStatus.SUCCESS if rows else RestPageStatus.NO_DATA_WITH_EVIDENCE
        )
        return RestPageResult(
            status,
            OutcomeCode.SUCCESS,
            tuple(rows),
            tuple(responses),
            tuple(errors),
        )
    return RestPageResult(
        RestPageStatus.FAILURE,
        (
            OutcomeCode.DATA_VALIDATION_FAILURE
            if malformed
            else OutcomeCode.ACQUISITION_UNAVAILABLE
        ),
        (),
        tuple(responses),
        tuple(errors),
    )


def _resequenced_response(
    response: RetainedHttpResponse,
    sequence: int,
) -> RetainedHttpResponse:
    return RetainedHttpResponse(
        request_url=response.request_url,
        query_parameters=response.query_parameters,
        request_sequence=sequence,
        final_url=response.final_url,
        status=response.status,
        content_type=response.content_type,
        date=response.date,
        etag=response.etag,
        body=response.body,
        body_sha256=response.body_sha256,
        retrieved_at_utc=response.retrieved_at_utc,
    )


def fetch_rest_range(
    *,
    provider_symbol: str,
    provider_interval: str,
    start_time: str,
    end_time: str,
    duration_ms: int,
    request: Callable[[str, dict[str, str]], RawHttpResponse],
    retry_policy: RetryPolicy,
    sleep: Callable[[float], object],
    retrieval_clock: Callable[[], str] | None = None,
) -> RestRangeResult:
    """Fetch every REST page with an exact monotonic cursor and page evidence."""

    if type(duration_ms) is not int or duration_ms <= 0:
        raise ValueError("duration_ms must be a positive exact integer")
    validate_json_count(duration_ms)
    require_u64_string(start_time)
    require_u64_string(end_time)
    start = int(start_time)
    end = int(end_time)
    if start >= end:
        raise ValueError("REST repair range must be nonempty")
    cursor = start
    rows: list[tuple[object, ...]] = []
    responses: list[RetainedHttpResponse] = []
    errors: list[str] = []
    pages: list[RestPageEvidence] = []
    maximum_pages = ((end - start + duration_ms - 1) // duration_ms) + 1
    for page_number in range(1, maximum_pages + 1):
        page = fetch_rest_page(
            provider_symbol=provider_symbol,
            provider_interval=provider_interval,
            start_time=str(cursor),
            end_time=end_time,
            request=request,
            retry_policy=retry_policy,
            sleep=sleep,
            retrieval_clock=retrieval_clock,
        )
        page_responses: list[RetainedHttpResponse] = []
        for retained in page.responses:
            resequenced = _resequenced_response(retained, len(responses) + 1)
            responses.append(resequenced)
            page_responses.append(resequenced)
        errors.extend(page.errors)
        if page.status is RestPageStatus.FAILURE:
            return RestRangeResult(
                RestPageStatus.FAILURE,
                page.outcome,
                (),
                tuple(responses),
                tuple(errors),
                tuple(pages),
            )
        if not page_responses:
            errors.append("missing-page-response-evidence")
            return RestRangeResult(
                RestPageStatus.FAILURE,
                OutcomeCode.INTERNAL_ERROR,
                (),
                tuple(responses),
                tuple(errors),
                tuple(pages),
            )
        if len(page.rows) > 1000:
            errors.append("page-row-limit-exceeded")
            return RestRangeResult(
                RestPageStatus.FAILURE,
                OutcomeCode.DATA_VALIDATION_FAILURE,
                (),
                tuple(responses),
                tuple(errors),
                tuple(pages),
            )
        opens: list[int] = []
        accepted_rows: list[tuple[object, ...]] = []
        for row in page.rows:
            if len(row) < 7 or type(row[0]) not in (int, str):
                errors.append("malformed-page-row")
                return RestRangeResult(
                    RestPageStatus.FAILURE,
                    OutcomeCode.DATA_VALIDATION_FAILURE,
                    (),
                    tuple(responses),
                    tuple(errors),
                    tuple(pages),
                )
            open_text = str(row[0])
            if not open_text.isascii() or not open_text.isdigit():
                errors.append("malformed-page-cursor")
                return RestRangeResult(
                    RestPageStatus.FAILURE,
                    OutcomeCode.DATA_VALIDATION_FAILURE,
                    (),
                    tuple(responses),
                    tuple(errors),
                    tuple(pages),
                )
            opened = int(open_text)
            # A defensive boundary filter preserves the exclusive range even if
            # an endpoint/proxy returns the first row beyond inclusive endTime.
            if opened == end:
                continue
            if opened < cursor or opened > end:
                errors.append("page-cursor-outside-request")
                return RestRangeResult(
                    RestPageStatus.FAILURE,
                    OutcomeCode.DATA_VALIDATION_FAILURE,
                    (),
                    tuple(responses),
                    tuple(errors),
                    tuple(pages),
                )
            if opens and opened <= opens[-1]:
                errors.append("page-cursor-did-not-progress")
                return RestRangeResult(
                    RestPageStatus.FAILURE,
                    OutcomeCode.DATA_VALIDATION_FAILURE,
                    (),
                    tuple(responses),
                    tuple(errors),
                    tuple(pages),
                )
            opens.append(opened)
            accepted_rows.append(row)
        pages.append(
            RestPageEvidence(
                request_sequence=page_number,
                row_count=len(accepted_rows),
                first_open_ms=str(opens[0]) if opens else None,
                last_open_ms=str(opens[-1]) if opens else None,
                response=page_responses[-1],
            )
        )
        if not opens:
            break
        next_cursor = _binance_public.advance_kline_cursor(
            cursor,
            opens[-1],
            step_ms=duration_ms,
        )
        if next_cursor is None:
            errors.append("REST page cursor made no progress")
            return RestRangeResult(
                RestPageStatus.FAILURE,
                OutcomeCode.DATA_VALIDATION_FAILURE,
                (),
                tuple(responses),
                tuple(errors),
                tuple(pages),
            )
        rows.extend(accepted_rows)
        cursor = next_cursor
        if cursor >= end:
            break
    else:
        errors.append("REST pagination exceeded its progress bound")
        return RestRangeResult(
            RestPageStatus.FAILURE,
            OutcomeCode.DATA_VALIDATION_FAILURE,
            (),
            tuple(responses),
            tuple(errors),
            tuple(pages),
        )
    return RestRangeResult(
        RestPageStatus.SUCCESS if rows else RestPageStatus.NO_DATA_WITH_EVIDENCE,
        OutcomeCode.SUCCESS,
        tuple(rows),
        tuple(responses),
        tuple(errors),
        tuple(pages),
    )


def fetch_first_public_bar(
    *,
    provider_symbol: str,
    provider_interval: str,
    request: Callable[[str, dict[str, str]], RawHttpResponse],
    retry_policy: RetryPolicy,
    sleep: Callable[[float], object],
    retrieval_clock: Callable[[], str] | None = None,
) -> FirstPublicBarResult:
    if (
        type(provider_symbol) is not str
        or _SYMBOL_RE.fullmatch(provider_symbol) is None
    ):
        raise ValueError("invalid provider symbol")
    if provider_interval not in {"5m", "1h"}:
        raise ValueError("invalid provider interval")
    if type(retry_policy) is not RetryPolicy:
        raise TypeError("retry_policy must be exact")
    selected_clock = retrieval_clock or _canonical_retrieval_now
    if not callable(selected_clock):
        raise TypeError("retrieval_clock must be callable or None")
    params = {
        "symbol": provider_symbol,
        "interval": provider_interval,
        "startTime": "0",
        "limit": "1",
    }
    ordered = tuple(sorted(params.items()))
    errors: list[str] = []
    responses: list[RetainedHttpResponse] = []
    duration_ms = {"5m": 300_000, "1h": 3_600_000}[provider_interval]
    for attempt in range(1, retry_policy.maximum_attempts + 1):
        try:
            response = _snapshot_raw_response(
                request(BINANCE_SPOT_KLINES, dict(params))
            )
        except (TimeoutError, OSError) as exc:
            errors.append(type(exc).__name__)
            delay = _binance_public.retry_backoff_seconds(
                attempt,
                maximum_attempts=retry_policy.maximum_attempts,
                initial_backoff_seconds=retry_policy.initial_backoff_seconds,
                multiplier=retry_policy.multiplier,
            )
            if delay is not None:
                sleep(delay)
                continue
            return FirstPublicBarResult(
                OutcomeCode.ACQUISITION_UNAVAILABLE,
                None,
                tuple(responses),
                tuple(errors),
            )
        if len(response.body) > MAX_REST_RESPONSE_BYTES:
            errors.append("response-resource-size-exceeded")
            return FirstPublicBarResult(
                OutcomeCode.DATA_VALIDATION_FAILURE,
                None,
                tuple(responses),
                tuple(errors),
            )
        object.__setattr__(
            response,
            "_boundary_retrieved_at_utc",
            _capture_retrieval_time(selected_clock),
        )
        retained = _retain_response(
            BINANCE_SPOT_KLINES,
            ordered,
            attempt,
            response,
        )
        responses.append(retained)
        if (
            retained.final_url != BINANCE_SPOT_KLINES
            or not _valid_rest_url(retained.final_url)
            or 300 <= retained.status < 400
        ):
            errors.append("response-route-mismatch")
            return FirstPublicBarResult(
                OutcomeCode.SOURCE_ARTIFACT_MISMATCH,
                None,
                tuple(responses),
                tuple(errors),
            )
        if retained.status == 429 or 500 <= retained.status < 600:
            errors.append(f"retryable-http-{retained.status}")
            delay = _binance_public.retry_backoff_seconds(
                attempt,
                maximum_attempts=retry_policy.maximum_attempts,
                initial_backoff_seconds=retry_policy.initial_backoff_seconds,
                multiplier=retry_policy.multiplier,
            )
            if delay is not None:
                sleep(delay)
                continue
            return FirstPublicBarResult(
                OutcomeCode.ACQUISITION_UNAVAILABLE,
                None,
                tuple(responses),
                tuple(errors),
            )
        if retained.status != 200:
            errors.append(f"terminal-http-{retained.status}")
            return FirstPublicBarResult(
                OutcomeCode.ACQUISITION_UNAVAILABLE,
                None,
                tuple(responses),
                tuple(errors),
            )
        try:
            parsed = load_json_strict(retained.body)
            if type(parsed) is not list or len(parsed) > 1:
                raise ValueError("first-public response must contain at most one row")
            if not parsed:
                return FirstPublicBarResult(
                    OutcomeCode.SUCCESS,
                    None,
                    tuple(responses),
                    tuple(errors),
                )
            row = parsed[0]
            if type(row) is not list or len(row) != 12:
                raise ValueError("first-public row has invalid shape")
            if type(row[0]) not in (int, str) or type(row[6]) not in (int, str):
                raise ValueError("first-public timestamps have invalid types")
            open_text = str(row[0])
            close_text = str(row[6])
            if (
                not open_text.isascii()
                or not open_text.isdigit()
                or not close_text.isascii()
                or not close_text.isdigit()
                or len(open_text) != 13
                or len(close_text) != 13
            ):
                raise ValueError("first-public timestamps are not milliseconds")
            opened_ms = int(open_text)
            closed_ms = int(close_text)
            if not 946_684_800_000 <= opened_ms < 10_413_792_000_000:
                raise ValueError("first-public open timestamp is implausible")
            if opened_ms % duration_ms:
                raise ValueError("first-public open is not interval aligned")
            if closed_ms != opened_ms + duration_ms - 1:
                raise ValueError("first-public inclusive close is invalid")
            if any(type(value) is not str for value in row[1:6]):
                raise TypeError("first-public OHLCV values must be exact strings")
            values = {
                name: Decimal(normalize_decimal_string(value))
                for name, value in zip(
                    ("open", "high", "low", "close", "volume"),
                    row[1:6],
                    strict=True,
                )
            }
            if any(values[name] <= 0 for name in ("open", "high", "low", "close")):
                raise ValueError("first-public OHLC must be positive")
            if values["volume"] < 0:
                raise ValueError("first-public volume must be nonnegative")
            if values["low"] > min(values["open"], values["close"]):
                raise ValueError("first-public low is inconsistent")
            if values["high"] < max(values["open"], values["close"]):
                raise ValueError("first-public high is inconsistent")
            if values["low"] > values["high"]:
                raise ValueError("first-public OHLC bounds are inconsistent")
            first_open_ns = opened_ms * 1_000_000
        except (TypeError, ValueError) as exc:
            errors.append(f"malformed-{type(exc).__name__}")
            delay = _binance_public.retry_backoff_seconds(
                attempt,
                maximum_attempts=retry_policy.maximum_attempts,
                initial_backoff_seconds=retry_policy.initial_backoff_seconds,
                multiplier=retry_policy.multiplier,
            )
            if delay is not None:
                sleep(delay)
                continue
            return FirstPublicBarResult(
                OutcomeCode.DATA_VALIDATION_FAILURE,
                None,
                tuple(responses),
                tuple(errors),
            )
        return FirstPublicBarResult(
            OutcomeCode.SUCCESS,
            FirstPublicBarEvidence(str(first_open_ns), retained.body_sha256),
            tuple(responses),
            tuple(errors),
        )
    raise AssertionError("bounded first-public loop exited unexpectedly")

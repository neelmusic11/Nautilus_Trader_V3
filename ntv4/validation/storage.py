"""Provider- and strategy-neutral exact storage observation profiles."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from math import gcd
from pathlib import Path, PurePosixPath

import yaml

from .canonical import canonical_json_bytes, require_sha256


MAX_U64 = (1 << 64) - 1
STORAGE_PROFILE_SCHEMA_VERSION = "nt-v4-storage-observation-profile/v1"

_PROFILE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_IDENTIFIER_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_SHA1_RE = re.compile(r"^[0-9a-f]{40}$")
_TRACKED_COPY_ORIGINAL_KINDS = frozenset({"git_common_dir"})


class DuplicateYamlKeyError(ValueError):
    """A profile mapping contains the same scalar key more than once."""


class _StrictYamlLoader(yaml.SafeLoader):
    pass


_StrictYamlLoader.yaml_implicit_resolvers = {
    key: [
        resolver
        for resolver in resolvers
        if resolver[0] != "tag:yaml.org,2002:timestamp"
    ]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def _construct_unique_mapping(
    loader: _StrictYamlLoader,
    node: yaml.MappingNode,
    deep: bool = False,
) -> dict[object, object]:
    loader.flatten_mapping(node)
    result: dict[object, object] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in result
        except TypeError as exc:
            raise yaml.constructor.ConstructorError(
                None,
                None,
                "unhashable YAML mapping key",
                key_node.start_mark,
            ) from exc
        if duplicate:
            raise DuplicateYamlKeyError(f"duplicate YAML key: {key}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


_StrictYamlLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


def _require_u64(value: object, field_name: str, *, positive: bool = False) -> int:
    if type(value) is not int:
        raise TypeError(f"{field_name} must be an exact integer")
    if value < 0 or (positive and value == 0):
        qualifier = "positive" if positive else "nonnegative"
        raise ValueError(f"{field_name} must be {qualifier}")
    if value > MAX_U64:
        raise OverflowError(f"{field_name} exceeds unsigned 64-bit range")
    return value


def checked_add_u64(left: int, right: int) -> int:
    """Add two unsigned 64-bit values, rejecting type/range errors."""

    left = _require_u64(left, "left operand")
    right = _require_u64(right, "right operand")
    if left > MAX_U64 - right:
        raise OverflowError("unsigned 64-bit addition overflow")
    return left + right


def checked_mul_u64(left: int, right: int) -> int:
    """Multiply two unsigned 64-bit values, rejecting type/range errors."""

    left = _require_u64(left, "left operand")
    right = _require_u64(right, "right operand")
    if left != 0 and right > MAX_U64 // left:
        raise OverflowError("unsigned 64-bit multiplication overflow")
    return left * right


@dataclass(frozen=True)
class ExactRatio:
    """A positive ratio represented without binary floating-point values."""

    numerator: int
    denominator: int

    def __post_init__(self) -> None:
        _require_u64(self.numerator, "ratio numerator", positive=True)
        _require_u64(self.denominator, "ratio denominator", positive=True)
        if gcd(self.numerator, self.denominator) != 1:
            raise ValueError("ratio terms must be reduced")


def checked_ceil_ratio_u64(value: int, ratio: ExactRatio) -> int:
    """Return ``ceil(value * ratio)`` with every operation range checked."""

    value = _require_u64(value, "ratio input")
    if type(ratio) is not ExactRatio:
        raise TypeError("ratio must be an exact ExactRatio")
    product = checked_mul_u64(value, ratio.numerator)
    quotient, remainder = divmod(product, ratio.denominator)
    return checked_add_u64(quotient, int(remainder != 0))


@dataclass(frozen=True)
class StorageProfileBinding:
    path: str
    sha256: str
    profile_id: str
    canonical_sha256: str

    def __post_init__(self) -> None:
        _require_relative_path(self.path, "profile path")
        require_sha256(self.sha256, field_name="profile sha256")
        _require_profile_id(self.profile_id)
        require_sha256(
            self.canonical_sha256,
            field_name="profile canonical_sha256",
        )


@dataclass(frozen=True)
class EvidenceIdentity:
    path: str
    sha256: str
    provenance_kind: str
    commit: str | None = None
    blob: str | None = None
    original_kind: str | None = None
    tracked_path: str | None = None


@dataclass(frozen=True)
class StorageObservationProfile:
    schema_version: str
    profile_id: str
    canonical_sha256: str
    evidence: tuple[EvidenceIdentity, ...]
    retained_bytes_per_row: ExactRatio
    retained_materialization_count: int
    canonical_trace_bytes_per_evaluation: ExactRatio
    compression_ratio: ExactRatio
    planning_margin: ExactRatio
    fixed_evidence_bytes: int


def _require_profile_id(value: object) -> str:
    if type(value) is not str or _PROFILE_ID_RE.fullmatch(value) is None:
        raise ValueError("profile_id is invalid")
    return value


def _require_relative_path(value: object, field_name: str) -> str:
    if type(value) is not str:
        raise TypeError(f"{field_name} must be an exact string")
    path = PurePosixPath(value)
    if (
        not value
        or path.is_absolute()
        or value != path.as_posix()
        or any(part in {"", ".", ".."} for part in path.parts)
        or "\\" in value
    ):
        raise ValueError(f"{field_name} must be a canonical relative path")
    return value


def _mapping(value: object, field_name: str) -> Mapping[str, object]:
    if type(value) is not dict or any(type(key) is not str for key in value):
        raise TypeError(f"{field_name} must be an exact string-keyed object")
    return value


def _exact_mapping(
    value: object,
    fields: set[str],
    field_name: str,
) -> Mapping[str, object]:
    raw = _mapping(value, field_name)
    unknown = sorted(set(raw) - fields)
    missing = sorted(fields - set(raw))
    if unknown:
        raise ValueError(f"{field_name} has unknown fields: {unknown}")
    if missing:
        raise ValueError(f"{field_name} is missing fields: {missing}")
    return raw


def _list(value: object, field_name: str) -> list[object]:
    if type(value) is not list:
        raise TypeError(f"{field_name} must be an exact list")
    return value


def _string(value: object, field_name: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a nonempty exact string")
    return value


def _identifier(value: object, field_name: str) -> str:
    value = _string(value, field_name)
    if _IDENTIFIER_RE.fullmatch(value) is None:
        raise ValueError(f"{field_name} is not canonical")
    return value


def _sha1(value: object, field_name: str) -> str:
    if type(value) is not str or _SHA1_RE.fullmatch(value) is None:
        raise ValueError(f"{field_name} must be 40 lowercase hexadecimal characters")
    return value


def _ratio(value: object, field_name: str) -> ExactRatio:
    raw = _exact_mapping(value, {"denominator", "numerator"}, field_name)
    return ExactRatio(raw["numerator"], raw["denominator"])


def _canonical_yaml_bytes(value: object) -> bytes:
    return yaml.safe_dump(
        value,
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=True,
        width=4096,
    ).encode("utf-8")


def _load_profile_yaml(body: bytes) -> Mapping[str, object]:
    if len(body) > 1024 * 1024 or body.startswith(b"\xef\xbb\xbf"):
        raise ValueError("storage profile YAML encoding is invalid")
    try:
        text = body.decode("utf-8")
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.events.AliasEvent) or getattr(
                event,
                "anchor",
                None,
            ):
                raise ValueError(
                    "storage profile YAML aliases and anchors are forbidden"
                )
        value = yaml.load(text, Loader=_StrictYamlLoader)
    except DuplicateYamlKeyError:
        raise
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ValueError("storage profile YAML is invalid") from exc
    raw = _mapping(value, "storage profile")
    if body != _canonical_yaml_bytes(value):
        raise ValueError("storage profile YAML serialization is not canonical")
    return raw


def _parse_evidence(value: object) -> tuple[EvidenceIdentity, ...]:
    raw_items = _list(value, "evidence")
    if not raw_items:
        raise ValueError("storage profile evidence is missing")
    identities: list[EvidenceIdentity] = []
    for raw_item in raw_items:
        item = _exact_mapping(
            raw_item,
            {"path", "provenance", "sha256"},
            "evidence identity",
        )
        path = _require_relative_path(item["path"], "evidence path")
        sha256 = require_sha256(item["sha256"], field_name="evidence sha256")
        provenance = _mapping(item["provenance"], "evidence provenance")
        kind = _string(provenance.get("kind"), "evidence provenance kind")
        commit: str | None = None
        blob: str | None = None
        original_kind: str | None = None
        tracked_path: str | None = None
        if kind in {"working_tree", "git_common_dir"}:
            _exact_mapping(provenance, {"kind"}, "evidence provenance")
        elif kind == "git_blob":
            provenance = _exact_mapping(
                provenance,
                {"blob", "commit", "kind"},
                "evidence provenance",
            )
            commit = _sha1(provenance["commit"], "evidence commit")
            blob = _sha1(provenance["blob"], "evidence blob")
        elif kind == "tracked_copy":
            provenance = _exact_mapping(
                provenance,
                {"kind", "original_kind", "tracked_path"},
                "evidence provenance",
            )
            original_kind = _string(
                provenance["original_kind"],
                "evidence original provenance kind",
            )
            if original_kind not in _TRACKED_COPY_ORIGINAL_KINDS:
                raise ValueError("unknown evidence original provenance kind")
            if original_kind == "git_common_dir" and not path.startswith(".git/"):
                raise ValueError("git common-dir evidence path must start with .git/")
            tracked_path = _require_relative_path(
                provenance["tracked_path"],
                "evidence tracked copy path",
            )
            if tracked_path.startswith(".git/"):
                raise ValueError(
                    "evidence tracked copy path must be repository-tracked"
                )
        else:
            raise ValueError(f"unknown evidence provenance kind: {kind}")
        identities.append(
            EvidenceIdentity(
                path,
                sha256,
                kind,
                commit,
                blob,
                original_kind,
                tracked_path,
            )
        )
    paths = [item.path for item in identities]
    if paths != sorted(set(paths)):
        raise ValueError("evidence identities must have canonical unique paths")
    return tuple(identities)


def _parse_creation(value: object) -> None:
    raw = _exact_mapping(
        value,
        {"command", "dependencies", "platform_commit"},
        "profile creation",
    )
    _string(raw["command"], "creation command")
    _sha1(raw["platform_commit"], "creation platform_commit")
    dependencies = _list(raw["dependencies"], "creation dependencies")
    if not dependencies:
        raise ValueError("creation dependencies are missing")
    names: list[str] = []
    for item in dependencies:
        dependency = _exact_mapping(
            item,
            {"name", "version"},
            "creation dependency",
        )
        names.append(_identifier(dependency["name"], "dependency name"))
        _string(dependency["version"], "dependency version")
    if names != sorted(set(names)):
        raise ValueError("creation dependencies must be canonical and unique")


def _parse_retained_market_data(
    value: object,
) -> tuple[ExactRatio, int]:
    raw = _exact_mapping(
        value,
        {"materialization_count", "row_observation"},
        "retained market data",
    )
    materializations = _require_u64(
        raw["materialization_count"],
        "materialization_count",
        positive=True,
    )
    observation = _exact_mapping(
        raw["row_observation"],
        {
            "observed_bytes",
            "observed_rows",
            "retained_bytes_per_row",
            "rounding",
        },
        "retained row observation",
    )
    observed_bytes = _require_u64(
        observation["observed_bytes"],
        "observed retained bytes",
        positive=True,
    )
    observed_rows = _require_u64(
        observation["observed_rows"],
        "observed normalized rows",
        positive=True,
    )
    if observation["rounding"] != "ceiling":
        raise ValueError("retained row observation rounding must be ceiling")
    retained_ratio = _ratio(
        observation["retained_bytes_per_row"],
        "retained_bytes_per_row",
    )
    if retained_ratio.denominator != 1:
        raise ValueError("retained bytes per row must be an exact integer ratio")
    quotient, remainder = divmod(observed_bytes, observed_rows)
    expected = checked_add_u64(quotient, int(remainder != 0))
    if retained_ratio.numerator != expected:
        raise ValueError("retained row observation arithmetic is inconsistent")
    return retained_ratio, materializations


def _parse_trace(
    value: object,
) -> tuple[ExactRatio, ExactRatio]:
    raw = _exact_mapping(
        value,
        {
            "canonical_bytes_per_evaluation",
            "comparison_observation",
            "deterministic_compression",
        },
        "trace observation",
    )
    canonical = _exact_mapping(
        raw["canonical_bytes_per_evaluation"],
        {"mean", "observations_bytes"},
        "canonical trace observation",
    )
    observations = _list(
        canonical["observations_bytes"],
        "canonical trace byte observations",
    )
    if not observations:
        raise ValueError("canonical trace byte observations are missing")
    total = 0
    for observation in observations:
        total = checked_add_u64(
            total,
            _require_u64(observation, "canonical trace bytes", positive=True),
        )
    divisor = len(observations)
    common = gcd(total, divisor)
    expected_mean = ExactRatio(total // common, divisor // common)
    mean = _ratio(canonical["mean"], "canonical trace mean")
    if mean != expected_mean:
        raise ValueError("canonical trace mean arithmetic is inconsistent")

    compression = _exact_mapping(
        raw["deterministic_compression"],
        {"canonical_bytes", "compressed_bytes", "identity", "ratio"},
        "deterministic compression observation",
    )
    canonical_bytes = _require_u64(
        compression["canonical_bytes"],
        "compression canonical bytes",
        positive=True,
    )
    compressed_bytes = _require_u64(
        compression["compressed_bytes"],
        "compression compressed bytes",
        positive=True,
    )
    _identifier(compression["identity"], "compression identity")
    common = gcd(compressed_bytes, canonical_bytes)
    expected_compression = ExactRatio(
        compressed_bytes // common,
        canonical_bytes // common,
    )
    compression_ratio = _ratio(compression["ratio"], "compression ratio")
    if compression_ratio != expected_compression:
        raise ValueError("compression ratio arithmetic is inconsistent")

    comparison = _exact_mapping(
        raw["comparison_observation"],
        {"canonical_bytes", "compressed_bytes"},
        "comparison observation",
    )
    _require_u64(
        comparison["canonical_bytes"],
        "comparison canonical bytes",
        positive=True,
    )
    _require_u64(
        comparison["compressed_bytes"],
        "comparison compressed bytes",
        positive=True,
    )
    return mean, compression_ratio


def _parse_fixed_evidence(value: object) -> int:
    raw = _exact_mapping(
        value,
        {"components", "total_bytes"},
        "fixed evidence",
    )
    components = _list(raw["components"], "fixed evidence components")
    if not components:
        raise ValueError("fixed evidence components are missing")
    total = 0
    component_ids: list[str] = []
    for item in components:
        component = _exact_mapping(
            item,
            {"bytes", "component_id"},
            "fixed evidence component",
        )
        component_ids.append(
            _identifier(component["component_id"], "fixed component_id")
        )
        total = checked_add_u64(
            total,
            _require_u64(component["bytes"], "fixed component bytes"),
        )
    if component_ids != sorted(set(component_ids)):
        raise ValueError("fixed evidence components must be canonical and unique")
    declared_total = _require_u64(raw["total_bytes"], "fixed evidence bytes")
    if declared_total != total:
        raise ValueError("fixed evidence total arithmetic is inconsistent")
    return declared_total


def load_storage_profile(
    path: Path,
    *,
    root: Path,
    binding: StorageProfileBinding,
) -> StorageObservationProfile:
    """Load one path-, byte-, identity-, and canonical-digest-bound profile."""

    if not isinstance(path, Path) or not isinstance(root, Path):
        raise TypeError("profile path and root must be pathlib.Path values")
    if type(binding) is not StorageProfileBinding:
        raise TypeError("storage profile binding is required")
    expected_path = root.joinpath(*PurePosixPath(binding.path).parts)
    if path.resolve(strict=True) != expected_path.resolve(strict=True):
        raise ValueError("storage profile path does not match its binding")
    body = path.read_bytes()
    if hashlib.sha256(body).hexdigest() != binding.sha256:
        raise ValueError("storage profile file sha256 mismatch")
    raw = _load_profile_yaml(body)
    raw = _exact_mapping(
        raw,
        {
            "canonical_sha256",
            "creation",
            "evidence",
            "fixed_evidence",
            "planning_margin",
            "profile_id",
            "retained_market_data",
            "schema_version",
            "trace",
        },
        "storage profile",
    )
    if raw["schema_version"] != STORAGE_PROFILE_SCHEMA_VERSION:
        raise ValueError("storage profile schema_version is invalid")
    profile_id = _require_profile_id(raw["profile_id"])
    if profile_id != binding.profile_id:
        raise ValueError("storage profile ID does not match its binding")
    canonical_sha256 = require_sha256(
        raw["canonical_sha256"],
        field_name="canonical_sha256",
    )
    unsigned = dict(raw)
    del unsigned["canonical_sha256"]
    actual_canonical_sha256 = hashlib.sha256(canonical_json_bytes(unsigned)).hexdigest()
    if canonical_sha256 != actual_canonical_sha256:
        raise ValueError("storage profile canonical_sha256 mismatch")
    if canonical_sha256 != binding.canonical_sha256:
        raise ValueError("storage profile canonical digest is unbound")

    _parse_creation(raw["creation"])
    evidence = _parse_evidence(raw["evidence"])
    retained_ratio, materializations = _parse_retained_market_data(
        raw["retained_market_data"]
    )
    trace_mean, compression_ratio = _parse_trace(raw["trace"])
    planning_margin = _ratio(raw["planning_margin"], "planning margin")
    fixed_evidence_bytes = _parse_fixed_evidence(raw["fixed_evidence"])
    return StorageObservationProfile(
        schema_version=STORAGE_PROFILE_SCHEMA_VERSION,
        profile_id=profile_id,
        canonical_sha256=canonical_sha256,
        evidence=evidence,
        retained_bytes_per_row=retained_ratio,
        retained_materialization_count=materializations,
        canonical_trace_bytes_per_evaluation=trace_mean,
        compression_ratio=compression_ratio,
        planning_margin=planning_margin,
        fixed_evidence_bytes=fixed_evidence_bytes,
    )

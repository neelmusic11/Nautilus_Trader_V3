"""Strategy-neutral, exact field classification for source-bound outcomes."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import hashlib
import re
from types import MappingProxyType
from typing import Final

from .canonical import (
    MAX_JSON_COUNT,
    canonical_json_bytes,
    load_json_strict,
    require_sha256,
)
from .trace import (
    STREAMING_TRACE_MAX_MANIFEST_BYTES,
    STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES,
    STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES,
    STREAMING_TRACE_MAX_SEGMENT_COUNT,
    STREAMING_TRACE_MAX_SEGMENT_RECORDS,
    STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES,
    STREAMING_TRACE_MANIFEST_SCHEMA_VERSION,
    TRACE_ARTIFACT_SCHEMA_VERSION,
    StreamingTraceArtifact,
)
from .contracts import TraceRecordSchema


REPORT_SCHEMA_VERSION: Final = "nt-v4-deployed-delta-report/v1"
PROJECTION_CONTRACT_SCHEMA_VERSION: Final = "nt-v4-bounded-projection-contract/v1"
BOUNDED_PROJECTION_SCHEMA_VERSION: Final = "nt-v4-bounded-comparison-projection/v1"
BOUNDED_REPORT_SCHEMA_VERSION: Final = "nt-v4-bounded-deployed-comparison/v1"
_AGGREGATE_HASH_SCHEMA_VERSION: Final = "nt-v4-bounded-ordered-aggregate-sha256/v1"
_SEGMENT_INVENTORY_SCHEMA_VERSION: Final = "nt-v4-ordered-trace-segment-inventory/v1"
_SEGMENT_INVENTORY_JSON_POINTER: Final = "/segments"
_SEGMENT_DIGEST_FIELDS: Final = (
    "compressed_sha256",
    "uncompressed_sha256",
)
_PROJECTION_SCHEMA_MAX_DEPTH: Final = 64
_PROJECTION_SCHEMA_SCALAR_TYPES: Final = frozenset(
    {"boolean", "integer", "null", "string"}
)
_SHARED_COMPARISON_IDENTITIES: Final = (
    "dataset_sha256",
    "instrument_set_sha256",
    "engine_sha256",
    "trace_schema_sha256",
    "simulation_contract_sha256",
)
_PROJECTION_CONTRACT_SCHEMA_NAMES: Final = frozenset(
    {
        "actor_state",
        "configuration_identity",
        "portfolio_state",
        "strategy_local_accounting",
    }
)
_SHA40_RE = re.compile(r"[0-9a-f]{40}\Z")
_MISSING = object()


def _required_text(value: object, field_name: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a nonempty exact string")
    return value


@dataclass(frozen=True, slots=True)
class ComparisonSourceIdentity:
    """Immutable Git and binding identity for one compared source."""

    repository: str
    commit: str
    tree: str
    source_binding_id: str

    def __post_init__(self) -> None:
        _required_text(self.repository, "repository")
        _required_text(self.source_binding_id, "source_binding_id")
        for value, name in ((self.commit, "commit"), (self.tree, "tree")):
            if type(value) is not str or _SHA40_RE.fullmatch(value) is None:
                raise ValueError(f"{name} must be a lowercase 40-character Git ID")

    def to_dict(self) -> dict[str, str]:
        return {
            "commit": self.commit,
            "repository": self.repository,
            "source_binding_id": self.source_binding_id,
            "tree": self.tree,
        }


@dataclass(frozen=True, slots=True)
class ExactDeltaReport:
    """Canonical immutable report with no aggregate economic judgment."""

    _canonical_bytes: bytes

    def __post_init__(self) -> None:
        if type(self._canonical_bytes) is not bytes:
            raise TypeError("canonical report must be exact bytes")
        document = load_json_strict(self._canonical_bytes)
        if type(document) is not dict or document.get("schema_version") != (
            REPORT_SCHEMA_VERSION
        ):
            raise ValueError("invalid exact delta report")
        if canonical_json_bytes(document) != self._canonical_bytes:
            raise ValueError("exact delta report is not canonical")

    @property
    def canonical_bytes(self) -> bytes:
        return self._canonical_bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self._canonical_bytes).hexdigest()

    def to_dict(self) -> dict[str, object]:
        document = load_json_strict(self._canonical_bytes)
        if type(document) is not dict:
            raise RuntimeError("canonical report root changed type")
        return document


def _escape_pointer_component(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def _decode_pointer_component(value: str) -> str:
    decoded: list[str] = []
    index = 0
    while index < len(value):
        character = value[index]
        if character != "~":
            decoded.append(character)
            index += 1
            continue
        if index + 1 >= len(value) or value[index + 1] not in {"0", "1"}:
            raise ValueError("not_comparable path is not a canonical JSON pointer")
        decoded.append("~" if value[index + 1] == "0" else "/")
        index += 2
    return "".join(decoded)


def _resolve_pointer(document: object, pointer: str) -> tuple[str, object]:
    if type(pointer) is not str or not pointer.startswith("/"):
        raise ValueError("not_comparable path must be a non-root JSON pointer")
    current = document
    for raw_component in pointer[1:].split("/"):
        component = _decode_pointer_component(raw_component)
        if type(current) is dict:
            if component not in current:
                return "missing", _MISSING
            current = current[component]
            continue
        if type(current) is list:
            if (
                not component.isascii()
                or not component.isdigit()
                or (len(component) > 1 and component.startswith("0"))
            ):
                return "invalid", _MISSING
            index = int(component)
            if index >= len(current):
                return "missing", _MISSING
            current = current[index]
            continue
        return "invalid", _MISSING
    return "present", current


def _is_container(value: object) -> bool:
    return type(value) in (dict, list)


def _validate_not_comparable(
    declarations: object,
    baseline: dict[str, object],
    deployed: dict[str, object],
) -> dict[str, str]:
    if declarations is None:
        return {}
    if type(declarations) is not dict:
        raise TypeError("not_comparable must be an exact object")
    validated: dict[str, str] = {}
    for pointer, reason in declarations.items():
        if type(pointer) is not str or type(reason) is not str or not reason:
            raise ValueError("not_comparable declarations require exact text")
        baseline_status, baseline_value = _resolve_pointer(baseline, pointer)
        deployed_status, deployed_value = _resolve_pointer(deployed, pointer)
        if "invalid" in {baseline_status, deployed_status}:
            raise ValueError("not_comparable path descends through a scalar")
        if baseline_status == deployed_status == "missing":
            raise ValueError("not_comparable path is absent from both documents")
        for status, value in (
            (baseline_status, baseline_value),
            (deployed_status, deployed_value),
        ):
            if status == "present" and _is_container(value):
                raise ValueError("not_comparable path must identify a leaf")
        validated[pointer] = reason
    return validated


def _value_hash(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _record(
    *,
    path: str,
    baseline_value: object,
    deployed_value: object,
    classification: str,
    reason: str,
    baseline_source: ComparisonSourceIdentity,
    deployed_source: ComparisonSourceIdentity,
) -> dict[str, object]:
    baseline_present = baseline_value is not _MISSING
    deployed_present = deployed_value is not _MISSING
    return {
        "baseline_present": baseline_present,
        "baseline_source": baseline_source.to_dict(),
        "baseline_value": baseline_value if baseline_present else None,
        "baseline_value_sha256": (
            _value_hash(baseline_value) if baseline_present else None
        ),
        "classification": classification,
        "deployed_present": deployed_present,
        "deployed_source": deployed_source.to_dict(),
        "deployed_value": deployed_value if deployed_present else None,
        "deployed_value_sha256": (
            _value_hash(deployed_value) if deployed_present else None
        ),
        "path": path,
        "reason": reason,
    }


def build_exact_delta_report(
    *,
    baseline: dict[str, object],
    deployed: dict[str, object],
    baseline_source: ComparisonSourceIdentity,
    deployed_source: ComparisonSourceIdentity,
    not_comparable: dict[str, str] | None = None,
) -> ExactDeltaReport:
    """Classify every canonical leaf using strict byte equality only."""

    if type(baseline) is not dict or type(deployed) is not dict:
        raise TypeError("comparison documents must be exact objects")
    if (
        type(baseline_source) is not ComparisonSourceIdentity
        or type(deployed_source) is not ComparisonSourceIdentity
    ):
        raise TypeError("comparison sources must be exact identities")
    if baseline_source == deployed_source:
        raise ValueError("comparison source identities must be distinct")
    canonical_json_bytes(baseline)
    canonical_json_bytes(deployed)
    declarations = _validate_not_comparable(
        not_comparable,
        baseline,
        deployed,
    )
    fields: list[dict[str, object]] = []

    def walk(path: str, baseline_value: object, deployed_value: object) -> None:
        if path in declarations:
            fields.append(
                _record(
                    path=path,
                    baseline_value=baseline_value,
                    deployed_value=deployed_value,
                    classification="not_comparable",
                    reason=declarations[path],
                    baseline_source=baseline_source,
                    deployed_source=deployed_source,
                )
            )
            return

        baseline_present = baseline_value is not _MISSING
        deployed_present = deployed_value is not _MISSING
        if not baseline_present or not deployed_present:
            present_value = baseline_value if baseline_present else deployed_value
            if type(present_value) is dict and present_value:
                for key in sorted(present_value):
                    component = _escape_pointer_component(key)
                    child_path = f"{path}/{component}"
                    walk(
                        child_path,
                        present_value[key] if baseline_present else _MISSING,
                        present_value[key] if deployed_present else _MISSING,
                    )
                return
            if type(present_value) is list and present_value:
                for index, child in enumerate(present_value):
                    child_path = f"{path}/{index}"
                    walk(
                        child_path,
                        child if baseline_present else _MISSING,
                        child if deployed_present else _MISSING,
                    )
                return
            absent_side = "deployed" if baseline_present else "baseline"
            fields.append(
                _record(
                    path=path,
                    baseline_value=baseline_value,
                    deployed_value=deployed_value,
                    classification="not_comparable",
                    reason=f"field_absent_from_{absent_side}",
                    baseline_source=baseline_source,
                    deployed_source=deployed_source,
                )
            )
            return

        if type(baseline_value) is dict and type(deployed_value) is dict:
            keys = sorted(set(baseline_value) | set(deployed_value))
            if keys:
                for key in keys:
                    component = _escape_pointer_component(key)
                    walk(
                        f"{path}/{component}",
                        baseline_value.get(key, _MISSING),
                        deployed_value.get(key, _MISSING),
                    )
                return
        elif type(baseline_value) is list and type(deployed_value) is list:
            length = max(len(baseline_value), len(deployed_value))
            if length:
                for index in range(length):
                    walk(
                        f"{path}/{index}",
                        (
                            baseline_value[index]
                            if index < len(baseline_value)
                            else _MISSING
                        ),
                        (
                            deployed_value[index]
                            if index < len(deployed_value)
                            else _MISSING
                        ),
                    )
                return

        equal = canonical_json_bytes(baseline_value) == canonical_json_bytes(
            deployed_value
        )
        fields.append(
            _record(
                path=path,
                baseline_value=baseline_value,
                deployed_value=deployed_value,
                classification="equal" if equal else "changed",
                reason=(
                    "exact_canonical_match" if equal else "exact_canonical_difference"
                ),
                baseline_source=baseline_source,
                deployed_source=deployed_source,
            )
        )

    walk("", baseline, deployed)
    if not fields or any(field["path"] == "" for field in fields):
        raise ValueError("comparison documents must contain at least one field")
    document = {
        "field_count": len(fields),
        "fields": fields,
        "schema_version": REPORT_SCHEMA_VERSION,
    }
    return ExactDeltaReport(canonical_json_bytes(document))


def _require_count(value: object, field_name: str) -> int:
    if type(value) is not int or not 0 <= value <= MAX_JSON_COUNT:
        raise ValueError(f"{field_name} must be a nonnegative I-JSON integer")
    return value


def _require_exact_fields(
    value: object,
    fields: set[str],
    field_name: str,
) -> dict[str, object]:
    if type(value) is not dict or set(value) != fields:
        raise ValueError(f"{field_name} fields mismatch")
    return value


def _bound_value(value: object, field_name: str) -> dict[str, object]:
    canonical = canonical_json_bytes(value)
    restored = load_json_strict(canonical)
    if type(restored) not in (dict, list):
        raise TypeError(f"{field_name} must be an exact object or array")
    return {
        "sha256": hashlib.sha256(canonical).hexdigest(),
        "value": restored,
    }


def _validate_bound_value(value: object, field_name: str) -> None:
    raw = _require_exact_fields(value, {"sha256", "value"}, field_name)
    require_sha256(raw["sha256"], field_name=f"{field_name}.sha256")
    if type(raw["value"]) not in (dict, list):
        raise TypeError(f"{field_name}.value must be an exact object or array")
    expected = hashlib.sha256(canonical_json_bytes(raw["value"])).hexdigest()
    if raw["sha256"] != expected:
        raise ValueError(f"{field_name} value is not bound to its SHA-256")


def _validate_projection_schema_node(
    value: object,
    field_name: str,
    *,
    depth: int,
) -> dict[str, object]:
    if depth > _PROJECTION_SCHEMA_MAX_DEPTH:
        raise ValueError(f"{field_name} exceeds the schema depth limit")
    if type(value) is not dict or type(value.get("type")) is not str:
        raise ValueError(f"{field_name} must be an exact typed schema node")
    node_type = value["type"]
    if node_type == "object":
        node = _require_exact_fields(value, {"fields", "type"}, field_name)
        fields = node["fields"]
        if type(fields) is not dict or not fields:
            raise ValueError(f"{field_name} object fields must be a nonempty object")
        for name, child in fields.items():
            _required_text(name, f"{field_name} field name")
            _validate_projection_schema_node(
                child,
                f"{field_name}.{name}",
                depth=depth + 1,
            )
        return node
    if node_type == "array":
        node = _require_exact_fields(value, {"items", "type"}, field_name)
        _validate_projection_schema_node(
            node["items"],
            f"{field_name} items",
            depth=depth + 1,
        )
        return node
    if node_type not in _PROJECTION_SCHEMA_SCALAR_TYPES:
        raise ValueError(f"{field_name} has an unsupported type")
    return _require_exact_fields(value, {"type"}, field_name)


def _validate_projection_schema(
    value: object,
    field_name: str,
) -> dict[str, object]:
    schema = _require_exact_fields(
        value,
        {"root", "schema_id", "schema_version"},
        f"{field_name} schema",
    )
    _required_text(schema["schema_id"], f"{field_name} schema_id")
    _required_text(schema["schema_version"], f"{field_name} schema_version")
    root = _validate_projection_schema_node(
        schema["root"],
        f"{field_name} schema root",
        depth=0,
    )
    if root["type"] != "object":
        raise ValueError(f"{field_name} schema root must be an object")
    return schema


def _validate_projection_value(
    value: object,
    schema_node: dict[str, object],
    field_name: str,
) -> None:
    node_type = schema_node["type"]
    if node_type == "object":
        fields = schema_node["fields"]
        assert type(fields) is dict
        if type(value) is not dict or set(value) != set(fields):
            raise ValueError(f"{field_name} fields mismatch")
        for name, child_schema in fields.items():
            assert type(child_schema) is dict
            _validate_projection_value(
                value[name],
                child_schema,
                f"{field_name}.{name}",
            )
        return
    if node_type == "array":
        if type(value) is not list:
            raise TypeError(f"{field_name} must be an exact array")
        item_schema = schema_node["items"]
        assert type(item_schema) is dict
        for index, item in enumerate(value):
            _validate_projection_value(
                item,
                item_schema,
                f"{field_name}[{index}]",
            )
        return
    expected_type = {
        "boolean": bool,
        "integer": int,
        "null": type(None),
        "string": str,
    }[node_type]
    if type(value) is not expected_type:
        raise TypeError(f"{field_name} must be an exact {node_type}")


def _validate_projection_contract_document(document: object) -> dict[str, object]:
    raw = _require_exact_fields(
        document,
        {"schema_version", "schemas", "simulation_contract_sha256"},
        "bounded projection contract",
    )
    if raw["schema_version"] != PROJECTION_CONTRACT_SCHEMA_VERSION:
        raise ValueError("bounded projection contract schema_version mismatch")
    require_sha256(
        raw["simulation_contract_sha256"],
        field_name="projection contract simulation_contract_sha256",
    )
    schemas = _require_exact_fields(
        raw["schemas"],
        set(_PROJECTION_CONTRACT_SCHEMA_NAMES),
        "bounded projection contract schemas",
    )
    for name, schema in schemas.items():
        _validate_projection_schema(schema, f"projection contract {name}")
    return raw


@dataclass(frozen=True, slots=True)
class BoundedProjectionContract:
    """Independently reviewed schemas bound to one simulation contract."""

    _canonical_bytes: bytes

    def __post_init__(self) -> None:
        if type(self._canonical_bytes) is not bytes:
            raise TypeError("bounded projection contract must be exact bytes")
        document = load_json_strict(self._canonical_bytes)
        _validate_projection_contract_document(document)
        if canonical_json_bytes(document) != self._canonical_bytes:
            raise ValueError("bounded projection contract is not canonical")

    @property
    def canonical_bytes(self) -> bytes:
        return self._canonical_bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self._canonical_bytes).hexdigest()

    @property
    def simulation_contract_sha256(self) -> str:
        document = self.to_dict()
        value = document["simulation_contract_sha256"]
        assert type(value) is str
        return value

    def projection_schema(self, name: str) -> dict[str, object]:
        if name not in _PROJECTION_CONTRACT_SCHEMA_NAMES:
            raise ValueError(f"unsupported projection contract schema: {name}")
        document = self.to_dict()
        schemas = document["schemas"]
        assert type(schemas) is dict
        schema = schemas[name]
        assert type(schema) is dict
        return schema

    def to_dict(self) -> dict[str, object]:
        document = load_json_strict(self._canonical_bytes)
        if type(document) is not dict:
            raise RuntimeError("bounded projection contract root changed type")
        return document


def build_bounded_projection_contract(
    *,
    simulation_contract_sha256: str,
    configuration_identity_schema: Mapping[str, object],
    strategy_local_accounting_schema: Mapping[str, object],
    actor_state_schema: Mapping[str, object],
    portfolio_state_schema: Mapping[str, object],
) -> BoundedProjectionContract:
    """Build the reviewable schema authority independently from run values."""

    require_sha256(
        simulation_contract_sha256,
        field_name="projection contract simulation_contract_sha256",
    )
    document = {
        "schema_version": PROJECTION_CONTRACT_SCHEMA_VERSION,
        "simulation_contract_sha256": simulation_contract_sha256,
        "schemas": {
            "configuration_identity": configuration_identity_schema,
            "strategy_local_accounting": strategy_local_accounting_schema,
            "actor_state": actor_state_schema,
            "portfolio_state": portfolio_state_schema,
        },
    }
    return BoundedProjectionContract(canonical_json_bytes(document))


def parse_bounded_projection_contract(
    document: bytes,
    *,
    expected_sha256: str,
) -> BoundedProjectionContract:
    """Load a sealed projection contract only under its reviewed digest."""

    if type(document) is not bytes:
        raise TypeError("bounded projection contract document must be exact bytes")
    expected = require_sha256(
        expected_sha256,
        field_name="expected projection contract SHA-256",
    )
    if hashlib.sha256(document).hexdigest() != expected:
        raise ValueError("bounded projection contract SHA-256 mismatch")
    return BoundedProjectionContract(document)


def _bound_projection(
    value: object,
    schema: object,
    field_name: str,
) -> dict[str, object]:
    validated_schema = _validate_projection_schema(schema, field_name)
    bound = _bound_value(value, field_name)
    root = validated_schema["root"]
    assert type(root) is dict
    _validate_projection_value(bound["value"], root, field_name)
    return bound


def _validate_bound_projection(
    value: object,
    schema: object,
    field_name: str,
) -> None:
    _validate_bound_value(value, field_name)
    raw = value
    assert type(raw) is dict
    validated_schema = _validate_projection_schema(schema, field_name)
    root = validated_schema["root"]
    assert type(root) is dict
    _validate_projection_value(raw["value"], root, field_name)


def _validate_native_accounting(value: object) -> None:
    if type(value) is not list:
        raise TypeError("native accounting must be an exact array")
    if not value:
        raise ValueError("native accounting must contain an account")
    account_ids: list[str] = []
    for account_value in value:
        account = _require_exact_fields(
            account_value,
            {
                "account_id",
                "account_type",
                "balances",
                "commissions",
                "event_count",
            },
            "native account",
        )
        account_ids.append(_required_text(account["account_id"], "native account_id"))
        _required_text(account["account_type"], "native account_type")
        _require_count(account["event_count"], "native account event_count")

        balances = account["balances"]
        if type(balances) is not list:
            raise TypeError("native account balances must be an exact array")
        if not balances:
            raise ValueError("native account balances must not be empty")
        balance_currencies: list[str] = []
        for balance_value in balances:
            balance = _require_exact_fields(
                balance_value,
                {"currency", "free", "locked", "total"},
                "native balance",
            )
            balance_currencies.append(
                _required_text(balance["currency"], "native balance currency")
            )
            for field_name in ("free", "locked", "total"):
                _required_text(
                    balance[field_name],
                    f"native balance {field_name}",
                )
        if balance_currencies != sorted(set(balance_currencies)):
            raise ValueError(
                "native account balances must have unique sorted currencies"
            )

        commissions = account["commissions"]
        if type(commissions) is not list:
            raise TypeError("native account commissions must be an exact array")
        commission_currencies: list[str] = []
        for commission_value in commissions:
            commission = _require_exact_fields(
                commission_value,
                {"currency", "money"},
                "native commission",
            )
            commission_currencies.append(
                _required_text(commission["currency"], "native commission currency")
            )
            _required_text(commission["money"], "native commission money")
        if commission_currencies != sorted(set(commission_currencies)):
            raise ValueError(
                "native account commissions must have unique sorted currencies"
            )
    if account_ids != sorted(set(account_ids)):
        raise ValueError("native accounting must have unique sorted account IDs")


def _ordered_aggregate_identity(
    records: Iterable[Mapping[str, object]],
    aggregate_name: str,
) -> dict[str, object]:
    if type(records) in (str, bytes, dict):
        raise TypeError(f"{aggregate_name} must be an iterable of exact objects")
    digest = hashlib.sha256()
    schema = _AGGREGATE_HASH_SCHEMA_VERSION.encode("ascii")
    name = aggregate_name.encode("ascii")
    digest.update(len(schema).to_bytes(4, "big"))
    digest.update(schema)
    digest.update(len(name).to_bytes(4, "big"))
    digest.update(name)
    count = 0
    for record in records:
        if type(record) not in (dict, MappingProxyType):
            raise TypeError(f"{aggregate_name} records must be exact objects")
        document = canonical_json_bytes(record)
        digest.update(len(document).to_bytes(8, "big"))
        digest.update(document)
        count += 1
        if count > MAX_JSON_COUNT:
            raise ValueError(f"{aggregate_name} count exceeds I-JSON range")
    return {
        "count": count,
        "ordered_sha256": digest.hexdigest(),
    }


def _validate_aggregate_identity(value: object, aggregate_name: str) -> None:
    raw = _require_exact_fields(
        value,
        {"count", "ordered_sha256"},
        f"{aggregate_name} aggregate identity",
    )
    _require_count(raw["count"], f"{aggregate_name} count")
    require_sha256(
        raw["ordered_sha256"],
        field_name=f"{aggregate_name} ordered_sha256",
    )


def _source_from_dict(value: object, field_name: str) -> ComparisonSourceIdentity:
    raw = _require_exact_fields(
        value,
        {"commit", "repository", "source_binding_id", "tree"},
        field_name,
    )
    return ComparisonSourceIdentity(
        repository=raw["repository"],
        commit=raw["commit"],
        tree=raw["tree"],
        source_binding_id=raw["source_binding_id"],
    )


def _validate_streaming_manifest_identity(
    trace: object,
) -> dict[str, object]:
    raw_trace = _require_exact_fields(
        trace,
        {"manifest", "manifest_sha256", "storage_mode"},
        "trace identity",
    )
    if raw_trace["storage_mode"] not in {
        "content_addressed_primary",
        "digest_only",
    }:
        raise ValueError("trace storage_mode is unsupported")
    require_sha256(
        raw_trace["manifest_sha256"],
        field_name="trace manifest_sha256",
    )
    manifest = _require_exact_fields(
        raw_trace["manifest"],
        {
            "canonical_trace_sha256",
            "canonical_trace_size",
            "compression",
            "evaluation_count",
            "limits",
            "observation_binding_sha256",
            "record_count",
            "schema_version",
            "segments",
            "trace_artifact_schema_version",
            "trace_schemas",
            "trace_sequence_range",
        },
        "trace manifest",
    )
    expected_manifest_sha256 = hashlib.sha256(
        canonical_json_bytes(manifest)
    ).hexdigest()
    if raw_trace["manifest_sha256"] != expected_manifest_sha256:
        raise ValueError("trace manifest is not bound to its SHA-256")
    if manifest["schema_version"] != STREAMING_TRACE_MANIFEST_SCHEMA_VERSION:
        raise ValueError("trace manifest schema_version mismatch")
    if manifest["trace_artifact_schema_version"] != TRACE_ARTIFACT_SCHEMA_VERSION:
        raise ValueError("trace artifact schema_version mismatch")
    limit_fields = {
        "segment_count_limit",
        "segment_record_limit",
        "segment_uncompressed_limit",
        "supported_manifest_bytes",
        "supported_maximum_segment_count",
        "supported_maximum_segment_records",
        "supported_reconstructed_trace_bytes",
        "supported_segment_compressed_bytes",
        "supported_segment_uncompressed_bytes",
    }
    limits = _require_exact_fields(
        manifest["limits"],
        limit_fields | {"sha256"},
        "trace manifest limits",
    )
    limit_payload = {field: limits[field] for field in limit_fields}
    require_sha256(limits["sha256"], field_name="trace manifest limits SHA-256")
    if (
        limits["sha256"]
        != hashlib.sha256(canonical_json_bytes(limit_payload)).hexdigest()
    ):
        raise ValueError("trace manifest limits are not bound to their SHA-256")
    supported_limits = {
        "supported_manifest_bytes": STREAMING_TRACE_MAX_MANIFEST_BYTES,
        "supported_maximum_segment_count": STREAMING_TRACE_MAX_SEGMENT_COUNT,
        "supported_maximum_segment_records": STREAMING_TRACE_MAX_SEGMENT_RECORDS,
        "supported_reconstructed_trace_bytes": (
            STREAMING_TRACE_MAX_RECONSTRUCTED_BYTES
        ),
        "supported_segment_compressed_bytes": (
            STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES
        ),
        "supported_segment_uncompressed_bytes": (
            STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES
        ),
    }
    if any(limits[field] != value for field, value in supported_limits.items()):
        raise ValueError("trace manifest supported limits mismatch")
    segment_count_limit = _require_count(
        limits["segment_count_limit"], "trace manifest segment_count_limit"
    )
    segment_record_limit = _require_count(
        limits["segment_record_limit"], "trace manifest segment_record_limit"
    )
    segment_uncompressed_limit = _require_count(
        limits["segment_uncompressed_limit"],
        "trace manifest segment_uncompressed_limit",
    )
    if not (
        0 < segment_count_limit <= STREAMING_TRACE_MAX_SEGMENT_COUNT
        and 0 < segment_record_limit <= STREAMING_TRACE_MAX_SEGMENT_RECORDS
        and 0
        < segment_uncompressed_limit
        <= STREAMING_TRACE_MAX_SEGMENT_UNCOMPRESSED_BYTES
    ):
        raise ValueError("trace manifest configured limits are out of range")
    for field in (
        "observation_binding_sha256",
        "canonical_trace_sha256",
    ):
        require_sha256(manifest[field], field_name=f"trace manifest {field}")
    record_count = _require_count(
        manifest["record_count"], "trace manifest record_count"
    )
    _require_count(manifest["evaluation_count"], "trace manifest evaluation_count")
    _require_count(
        manifest["canonical_trace_size"], "trace manifest canonical_trace_size"
    )
    sequence_range = _require_exact_fields(
        manifest["trace_sequence_range"],
        {"end_exclusive", "start"},
        "trace manifest sequence range",
    )
    if sequence_range != {"start": 0, "end_exclusive": record_count}:
        raise ValueError("trace manifest sequence range mismatch")
    compression = _require_exact_fields(
        manifest["compression"],
        {
            "algorithm",
            "compresslevel",
            "member_format",
            "mtime",
            "original_filename",
        },
        "trace manifest compression identity",
    )
    if compression != {
        "algorithm": "gzip",
        "compresslevel": 9,
        "member_format": "canonical-json-lines/v1",
        "mtime": 0,
        "original_filename": "",
    }:
        raise ValueError("trace manifest compression identity mismatch")
    schemas = manifest["trace_schemas"]
    if type(schemas) is not list or any(type(item) is not dict for item in schemas):
        raise TypeError("trace manifest schemas must be an array of exact objects")
    tuple(TraceRecordSchema.from_dict(item) for item in schemas)
    segments = manifest["segments"]
    if type(segments) is not list:
        raise TypeError("trace manifest segments must be an exact array")
    if len(segments) > segment_count_limit:
        raise ValueError("trace manifest exceeds its segment count limit")
    next_sequence = 0
    total_records = 0
    for ordinal, segment_value in enumerate(segments):
        segment = _require_exact_fields(
            segment_value,
            {
                "compressed_sha256",
                "compressed_size",
                "file_name",
                "ordinal",
                "record_count",
                "trace_sequence_end_exclusive",
                "trace_sequence_start",
                "uncompressed_sha256",
                "uncompressed_size",
            },
            "trace segment",
        )
        if segment["ordinal"] != ordinal:
            raise ValueError("trace segment ordinal is not contiguous")
        segment_count = _require_count(
            segment["record_count"], "trace segment record_count"
        )
        if segment_count == 0:
            raise ValueError("trace segment record_count must be positive")
        if segment_count > segment_record_limit:
            raise ValueError("trace segment record_count exceeds its limit")
        start = _require_count(
            segment["trace_sequence_start"], "trace segment sequence start"
        )
        end = _require_count(
            segment["trace_sequence_end_exclusive"],
            "trace segment sequence end",
        )
        if start != next_sequence or end - start != segment_count:
            raise ValueError("trace segment sequence range mismatch")
        compressed_sha256 = require_sha256(
            segment["compressed_sha256"],
            field_name="trace segment compressed_sha256",
        )
        require_sha256(
            segment["uncompressed_sha256"],
            field_name="trace segment uncompressed_sha256",
        )
        compressed_size = _require_count(
            segment["compressed_size"], "trace segment compressed_size"
        )
        uncompressed_size = _require_count(
            segment["uncompressed_size"], "trace segment uncompressed_size"
        )
        if (
            compressed_size == 0
            or compressed_size > STREAMING_TRACE_MAX_SEGMENT_COMPRESSED_BYTES
            or uncompressed_size == 0
            or uncompressed_size > segment_uncompressed_limit
        ):
            raise ValueError("trace segment size exceeds its bound")
        expected_file_name = f"{ordinal:08d}-{compressed_sha256}.jsonl.gz"
        if segment["file_name"] != expected_file_name:
            raise ValueError("trace segment is not content-addressed")
        next_sequence = end
        total_records += segment_count
    if total_records != record_count or next_sequence != record_count:
        raise ValueError("trace manifest segments do not cover its record count")
    return manifest


def _ordered_segment_inventory_sha256(
    manifest: dict[str, object],
    manifest_sha256: str,
) -> str:
    segments = manifest["segments"]
    assert type(segments) is list
    inventory = {
        "schema_version": _SEGMENT_INVENTORY_SCHEMA_VERSION,
        "manifest_sha256": manifest_sha256,
        "ordered_segment_count": len(segments),
        "segments": [
            {
                "ordinal": segment["ordinal"],
                "record_count": segment["record_count"],
                "compressed_sha256": segment["compressed_sha256"],
                "uncompressed_sha256": segment["uncompressed_sha256"],
            }
            for segment in segments
        ],
    }
    return hashlib.sha256(canonical_json_bytes(inventory)).hexdigest()


def _bounded_trace_identity(
    manifest: dict[str, object],
    *,
    manifest_sha256: str,
    storage_mode: str,
) -> dict[str, object]:
    segments = manifest["segments"]
    assert type(segments) is list
    return {
        "evaluation_count": manifest["evaluation_count"],
        "manifest_sha256": manifest_sha256,
        "ordered_segment_count": len(segments),
        "ordered_segment_inventory_sha256": _ordered_segment_inventory_sha256(
            manifest,
            manifest_sha256,
        ),
        "record_count": manifest["record_count"],
        "segment_inventory_json_pointer": _SEGMENT_INVENTORY_JSON_POINTER,
        "storage_mode": storage_mode,
    }


def _validate_bounded_trace_identity(
    trace: object,
    expected_manifest_bytes: bytes,
) -> dict[str, object]:
    raw = _require_exact_fields(
        trace,
        {
            "evaluation_count",
            "manifest_sha256",
            "ordered_segment_count",
            "ordered_segment_inventory_sha256",
            "record_count",
            "segment_inventory_json_pointer",
            "storage_mode",
        },
        "bounded trace identity",
    )
    if raw["storage_mode"] not in {
        "content_addressed_primary",
        "digest_only",
    }:
        raise ValueError("trace storage_mode is unsupported")
    if type(expected_manifest_bytes) is not bytes:
        raise TypeError("expected trace manifest must be exact bytes")
    if len(expected_manifest_bytes) > STREAMING_TRACE_MAX_MANIFEST_BYTES:
        raise ValueError("expected trace manifest exceeds supported byte ceiling")
    manifest_document = load_json_strict(expected_manifest_bytes)
    if canonical_json_bytes(manifest_document) != expected_manifest_bytes:
        raise ValueError("expected trace manifest is not canonical")
    manifest_sha256 = hashlib.sha256(expected_manifest_bytes).hexdigest()
    manifest = _validate_streaming_manifest_identity(
        {
            "manifest": manifest_document,
            "manifest_sha256": manifest_sha256,
            "storage_mode": raw["storage_mode"],
        }
    )
    expected = _bounded_trace_identity(
        manifest,
        manifest_sha256=manifest_sha256,
        storage_mode=raw["storage_mode"],
    )
    if raw != expected:
        raise ValueError(
            "bounded trace identity is not bound to its expected manifest inventory"
        )
    return manifest


def _validate_bounded_projection_document(
    document: object,
    expected_contract: BoundedProjectionContract,
    expected_manifest_bytes: bytes,
) -> ComparisonSourceIdentity:
    if type(expected_contract) is not BoundedProjectionContract:
        raise TypeError("expected_contract must be an exact projection contract")
    raw = _require_exact_fields(
        document,
        {
            "accounting",
            "aggregates",
            "configuration_identity",
            "final_state",
            "identities",
            "projection_contract_sha256",
            "schema_version",
            "source_identity",
            "trace",
        },
        "bounded comparison projection",
    )
    if raw["schema_version"] != BOUNDED_PROJECTION_SCHEMA_VERSION:
        raise ValueError("bounded comparison projection schema_version mismatch")
    contract_sha256 = require_sha256(
        raw["projection_contract_sha256"],
        field_name="bounded projection contract SHA-256",
    )
    if contract_sha256 != expected_contract.sha256:
        raise ValueError("bounded projection contract SHA-256 mismatch")
    identities = _require_exact_fields(
        raw["identities"],
        {
            "dataset_sha256",
            "engine_sha256",
            "instrument_set_sha256",
            "simulation_contract_sha256",
            "trace_schema_sha256",
        },
        "comparison identities",
    )
    for name, value in identities.items():
        require_sha256(value, field_name=f"comparison identity {name}")
    if (
        identities["simulation_contract_sha256"]
        != expected_contract.simulation_contract_sha256
    ):
        raise ValueError(
            "simulation contract identity does not match projection contract"
        )
    source = _source_from_dict(raw["source_identity"], "source identity")
    _validate_bound_projection(
        raw["configuration_identity"],
        expected_contract.projection_schema("configuration_identity"),
        "configuration identity",
    )
    manifest = _validate_bounded_trace_identity(
        raw["trace"],
        expected_manifest_bytes,
    )
    expected_schema_sha256 = hashlib.sha256(
        canonical_json_bytes(manifest["trace_schemas"])
    ).hexdigest()
    if identities["trace_schema_sha256"] != expected_schema_sha256:
        raise ValueError("trace schema identity does not bind the trace manifest")
    accounting = _require_exact_fields(
        raw["accounting"],
        {"native_account_and_commission_summary", "strategy_local"},
        "accounting projection",
    )
    _validate_bound_projection(
        accounting["strategy_local"],
        expected_contract.projection_schema("strategy_local_accounting"),
        "accounting strategy_local",
    )
    native_summary = accounting["native_account_and_commission_summary"]
    _validate_bound_value(
        native_summary,
        "accounting native_account_and_commission_summary",
    )
    assert type(native_summary) is dict
    _validate_native_accounting(native_summary["value"])
    aggregates = _require_exact_fields(
        raw["aggregates"],
        {"fills", "orders", "positions"},
        "aggregate projection",
    )
    for name, value in aggregates.items():
        _validate_aggregate_identity(value, name)
    final_state = _require_exact_fields(
        raw["final_state"],
        {"actor", "portfolio"},
        "final state projection",
    )
    for name, value in final_state.items():
        _validate_bound_projection(
            value,
            expected_contract.projection_schema(f"{name}_state"),
            f"final state {name}",
        )
    return source


@dataclass(frozen=True, slots=True)
class BoundedComparisonProjection:
    """Canonical, source-bound projection that never contains full trace records."""

    _canonical_bytes: bytes
    _expected_contract: BoundedProjectionContract
    _expected_manifest_bytes: bytes

    def __post_init__(self) -> None:
        if type(self._canonical_bytes) is not bytes:
            raise TypeError("bounded comparison projection must be exact bytes")
        if type(self._expected_contract) is not BoundedProjectionContract:
            raise TypeError("expected contract must be an exact projection contract")
        document = load_json_strict(self._canonical_bytes)
        _validate_bounded_projection_document(
            document,
            self._expected_contract,
            self._expected_manifest_bytes,
        )
        if canonical_json_bytes(document) != self._canonical_bytes:
            raise ValueError("bounded comparison projection is not canonical")

    @property
    def canonical_bytes(self) -> bytes:
        return self._canonical_bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self._canonical_bytes).hexdigest()

    @property
    def source_identity(self) -> ComparisonSourceIdentity:
        document = self.to_dict()
        return _source_from_dict(document["source_identity"], "source identity")

    @property
    def projection_contract_sha256(self) -> str:
        document = self.to_dict()
        value = document["projection_contract_sha256"]
        assert type(value) is str
        return value

    def to_dict(self) -> dict[str, object]:
        document = load_json_strict(self._canonical_bytes)
        if type(document) is not dict:
            raise RuntimeError("bounded projection root changed type")
        return document


def parse_bounded_comparison_projection(
    document: bytes,
    *,
    expected_contract: BoundedProjectionContract,
    expected_manifest_bytes: bytes,
) -> BoundedComparisonProjection:
    """Parse a projection against its content-addressed manifest authority."""

    return BoundedComparisonProjection(
        document,
        expected_contract,
        expected_manifest_bytes,
    )


def build_bounded_comparison_projection(
    *,
    projection_contract: BoundedProjectionContract,
    source_identity: ComparisonSourceIdentity,
    configuration_identity: Mapping[str, object],
    dataset_identity_sha256: str,
    instrument_set_identity_sha256: str,
    engine_identity_sha256: str,
    trace_artifact: StreamingTraceArtifact,
    strategy_local_accounting: Mapping[str, object],
    native_accounting: Iterable[Mapping[str, object]],
    orders: Iterable[Mapping[str, object]],
    fills: Iterable[Mapping[str, object]],
    positions: Iterable[Mapping[str, object]],
    actor_state: Mapping[str, object],
    portfolio_state: Mapping[str, object],
) -> BoundedComparisonProjection:
    """Build the complete bounded run projection from streamed identities."""

    if type(projection_contract) is not BoundedProjectionContract:
        raise TypeError("projection_contract must be an exact projection contract")
    if type(source_identity) is not ComparisonSourceIdentity:
        raise TypeError("source_identity must be an exact comparison identity")
    if type(trace_artifact) is not StreamingTraceArtifact:
        raise TypeError("trace_artifact must be an exact StreamingTraceArtifact")
    for value, name in (
        (dataset_identity_sha256, "dataset_identity_sha256"),
        (instrument_set_identity_sha256, "instrument_set_identity_sha256"),
        (engine_identity_sha256, "engine_identity_sha256"),
    ):
        require_sha256(value, field_name=name)
    native_rows = tuple(native_accounting)
    if any(type(item) not in (dict, MappingProxyType) for item in native_rows):
        raise TypeError("native_accounting must contain exact objects")
    manifest = trace_artifact.manifest.to_dict()
    document = {
        "schema_version": BOUNDED_PROJECTION_SCHEMA_VERSION,
        "projection_contract_sha256": projection_contract.sha256,
        "source_identity": source_identity.to_dict(),
        "configuration_identity": _bound_projection(
            configuration_identity,
            projection_contract.projection_schema("configuration_identity"),
            "configuration_identity",
        ),
        "identities": {
            "dataset_sha256": dataset_identity_sha256,
            "instrument_set_sha256": instrument_set_identity_sha256,
            "engine_sha256": engine_identity_sha256,
            "trace_schema_sha256": hashlib.sha256(
                canonical_json_bytes(manifest["trace_schemas"])
            ).hexdigest(),
            "simulation_contract_sha256": (
                projection_contract.simulation_contract_sha256
            ),
        },
        "trace": _bounded_trace_identity(
            manifest,
            manifest_sha256=trace_artifact.manifest_sha256,
            storage_mode=(
                "digest_only"
                if trace_artifact.output_directory is None
                else "content_addressed_primary"
            ),
        ),
        "accounting": {
            "strategy_local": _bound_projection(
                strategy_local_accounting,
                projection_contract.projection_schema("strategy_local_accounting"),
                "strategy_local_accounting",
            ),
            "native_account_and_commission_summary": _bound_value(
                native_rows,
                "native_accounting",
            ),
        },
        "aggregates": {
            "orders": _ordered_aggregate_identity(orders, "orders"),
            "fills": _ordered_aggregate_identity(fills, "fills"),
            "positions": _ordered_aggregate_identity(positions, "positions"),
        },
        "final_state": {
            "actor": _bound_projection(
                actor_state,
                projection_contract.projection_schema("actor_state"),
                "actor_state",
            ),
            "portfolio": _bound_projection(
                portfolio_state,
                projection_contract.projection_schema("portfolio_state"),
                "portfolio_state",
            ),
        },
    }
    return BoundedComparisonProjection(
        canonical_json_bytes(document),
        projection_contract,
        trace_artifact.manifest_bytes,
    )


def _segment_inventory_reference(trace: dict[str, object]) -> dict[str, object]:
    return {
        "manifest_sha256": trace["manifest_sha256"],
        "ordered_segment_count": trace["ordered_segment_count"],
        "ordered_segment_inventory_sha256": trace["ordered_segment_inventory_sha256"],
        "segment_inventory_json_pointer": trace["segment_inventory_json_pointer"],
    }


def _segment_inventory_linkage(
    baseline: dict[str, object],
    deployed: dict[str, object],
) -> dict[str, object]:
    baseline_trace = baseline["trace"]
    deployed_trace = deployed["trace"]
    assert type(baseline_trace) is dict and type(deployed_trace) is dict
    return {
        "primary": _segment_inventory_reference(baseline_trace),
        "deployed": _segment_inventory_reference(deployed_trace),
        "ordinal_field": "ordinal",
        "digest_fields": list(_SEGMENT_DIGEST_FIELDS),
        "record_count_field": "record_count",
    }


def _validate_report_field(
    value: object,
    *,
    baseline_source: ComparisonSourceIdentity,
    deployed_source: ComparisonSourceIdentity,
) -> str:
    field = _require_exact_fields(
        value,
        {
            "baseline_present",
            "baseline_source",
            "baseline_value",
            "baseline_value_sha256",
            "classification",
            "deployed_present",
            "deployed_source",
            "deployed_value",
            "deployed_value_sha256",
            "path",
            "reason",
        },
        "bounded comparison field",
    )
    path = field["path"]
    if type(path) is not str or not path.startswith("/"):
        raise ValueError("bounded comparison field path must be a JSON pointer")
    if (
        _source_from_dict(field["baseline_source"], "field baseline source")
        != baseline_source
        or _source_from_dict(field["deployed_source"], "field deployed source")
        != deployed_source
    ):
        raise ValueError("bounded comparison field source identity mismatch")
    values: list[object] = []
    for side in ("baseline", "deployed"):
        present = field[f"{side}_present"]
        item = field[f"{side}_value"]
        item_sha256 = field[f"{side}_value_sha256"]
        if type(present) is not bool:
            raise TypeError(f"bounded comparison {side}_present must be a boolean")
        if not present:
            if item is not None or item_sha256 is not None:
                raise ValueError(f"absent {side} value must have null value and hash")
            values.append(_MISSING)
            continue
        require_sha256(
            item_sha256,
            field_name=f"bounded comparison {side}_value_sha256",
        )
        if item_sha256 != _value_hash(item):
            raise ValueError(f"bounded comparison {side} value hash mismatch")
        values.append(item)
    classification = field["classification"]
    if classification not in {"equal", "changed", "not_comparable"}:
        raise ValueError("bounded comparison field classification is unsupported")
    reason = field["reason"]
    if type(reason) is not str or not reason:
        raise ValueError("bounded comparison field reason must be exact text")
    baseline_value, deployed_value = values
    if classification == "equal":
        if any(item is _MISSING for item in values) or canonical_json_bytes(
            baseline_value
        ) != canonical_json_bytes(deployed_value):
            raise ValueError("equal classification does not match exact values")
        if reason != "exact_canonical_match":
            raise ValueError("equal classification reason mismatch")
    elif classification == "changed":
        if any(item is _MISSING for item in values) or canonical_json_bytes(
            baseline_value
        ) == canonical_json_bytes(deployed_value):
            raise ValueError("changed classification does not match exact values")
        if reason != "exact_canonical_difference":
            raise ValueError("changed classification reason mismatch")
    return path


def _validate_segment_inventory_reference(
    value: object,
    field_name: str,
) -> None:
    reference = _require_exact_fields(
        value,
        {
            "manifest_sha256",
            "ordered_segment_count",
            "ordered_segment_inventory_sha256",
            "segment_inventory_json_pointer",
        },
        field_name,
    )
    require_sha256(
        reference["manifest_sha256"],
        field_name=f"{field_name} manifest_sha256",
    )
    require_sha256(
        reference["ordered_segment_inventory_sha256"],
        field_name=f"{field_name} ordered segment inventory SHA-256",
    )
    _require_count(
        reference["ordered_segment_count"],
        f"{field_name} ordered segment count",
    )
    if reference["segment_inventory_json_pointer"] != (_SEGMENT_INVENTORY_JSON_POINTER):
        raise ValueError(f"{field_name} JSON pointer mismatch")


def _validate_segment_inventory_linkage(value: object) -> None:
    linkage = _require_exact_fields(
        value,
        {
            "deployed",
            "digest_fields",
            "ordinal_field",
            "primary",
            "record_count_field",
        },
        "segment inventory linkage",
    )
    _validate_segment_inventory_reference(
        linkage["primary"],
        "primary segment inventory reference",
    )
    _validate_segment_inventory_reference(
        linkage["deployed"],
        "deployed segment inventory reference",
    )
    if linkage["ordinal_field"] != "ordinal":
        raise ValueError("segment inventory ordinal field mismatch")
    if linkage["digest_fields"] != list(_SEGMENT_DIGEST_FIELDS):
        raise ValueError("segment inventory digest fields mismatch")
    if linkage["record_count_field"] != "record_count":
        raise ValueError("segment inventory record count field mismatch")


def _build_bounded_deployed_comparison_document(
    *,
    expected_contract: BoundedProjectionContract,
    baseline: BoundedComparisonProjection,
    deployed: BoundedComparisonProjection,
    not_comparable: dict[str, str] | None,
) -> dict[str, object]:
    """Return the full expected report without constructing a report object."""

    if type(expected_contract) is not BoundedProjectionContract:
        raise TypeError("expected_contract must be an exact projection contract")
    if (
        type(baseline) is not BoundedComparisonProjection
        or type(deployed) is not BoundedComparisonProjection
    ):
        raise TypeError("bounded comparison inputs must be exact projections")
    baseline_document = baseline.to_dict()
    deployed_document = deployed.to_dict()
    _validate_bounded_projection_document(
        baseline_document,
        expected_contract,
        baseline._expected_manifest_bytes,
    )
    _validate_bounded_projection_document(
        deployed_document,
        expected_contract,
        deployed._expected_manifest_bytes,
    )
    baseline_identities = baseline_document["identities"]
    deployed_identities = deployed_document["identities"]
    assert type(baseline_identities) is dict and type(deployed_identities) is dict
    for identity_name in _SHARED_COMPARISON_IDENTITIES:
        if baseline_identities[identity_name] != deployed_identities[identity_name]:
            raise ValueError(f"shared {identity_name} mismatch")
    baseline_trace = baseline_document["trace"]
    deployed_trace = deployed_document["trace"]
    assert type(baseline_trace) is dict and type(deployed_trace) is dict
    if baseline_trace["storage_mode"] != "content_addressed_primary":
        raise ValueError("baseline trace must use content-addressed primary storage")
    if deployed_trace["storage_mode"] != "digest_only":
        raise ValueError("deployed trace must be digest-only")
    baseline_source = baseline.source_identity
    deployed_source = deployed.source_identity
    exact = build_exact_delta_report(
        baseline=baseline_document,
        deployed=deployed_document,
        baseline_source=baseline_source,
        deployed_source=deployed_source,
        not_comparable=not_comparable,
    ).to_dict()
    return {
        "schema_version": BOUNDED_REPORT_SCHEMA_VERSION,
        "projection_contract_sha256": expected_contract.sha256,
        "baseline_projection_sha256": baseline.sha256,
        "deployed_projection_sha256": deployed.sha256,
        "baseline_source": baseline_source.to_dict(),
        "deployed_source": deployed_source.to_dict(),
        "segment_inventory_linkage": _segment_inventory_linkage(
            baseline_document,
            deployed_document,
        ),
        "field_count": exact["field_count"],
        "fields": exact["fields"],
    }


@dataclass(frozen=True, slots=True)
class BoundedDeployedComparisonReport:
    """Exact leaf classifications over two bounded external projections."""

    _canonical_bytes: bytes
    _expected_contract: BoundedProjectionContract
    _expected_baseline: BoundedComparisonProjection
    _expected_deployed: BoundedComparisonProjection
    _expected_not_comparable: dict[str, str] | None = None

    def __post_init__(self) -> None:
        if type(self._canonical_bytes) is not bytes:
            raise TypeError("bounded deployed comparison must be exact bytes")
        if type(self._expected_contract) is not BoundedProjectionContract:
            raise TypeError("expected contract must be an exact projection contract")
        raw = load_json_strict(self._canonical_bytes)
        document = _require_exact_fields(
            raw,
            {
                "baseline_projection_sha256",
                "baseline_source",
                "deployed_projection_sha256",
                "deployed_source",
                "field_count",
                "fields",
                "projection_contract_sha256",
                "schema_version",
                "segment_inventory_linkage",
            },
            "bounded deployed comparison report",
        )
        if document["schema_version"] != BOUNDED_REPORT_SCHEMA_VERSION:
            raise ValueError("bounded comparison report schema_version mismatch")
        contract_sha256 = require_sha256(
            document["projection_contract_sha256"],
            field_name="bounded report projection contract SHA-256",
        )
        if contract_sha256 != self._expected_contract.sha256:
            raise ValueError("bounded report projection contract SHA-256 mismatch")
        require_sha256(
            document["baseline_projection_sha256"],
            field_name="baseline projection SHA-256",
        )
        require_sha256(
            document["deployed_projection_sha256"],
            field_name="deployed projection SHA-256",
        )
        baseline_source = _source_from_dict(
            document["baseline_source"], "baseline source"
        )
        deployed_source = _source_from_dict(
            document["deployed_source"], "deployed source"
        )
        if baseline_source == deployed_source:
            raise ValueError("bounded comparison sources must be distinct")
        fields = document["fields"]
        if type(fields) is not list or not fields:
            raise ValueError("bounded comparison fields must be a nonempty array")
        field_count = _require_count(
            document["field_count"], "bounded comparison field_count"
        )
        if field_count != len(fields):
            raise ValueError("bounded comparison field_count mismatch")
        paths = [
            _validate_report_field(
                field,
                baseline_source=baseline_source,
                deployed_source=deployed_source,
            )
            for field in fields
        ]
        if len(paths) != len(set(paths)):
            raise ValueError("bounded comparison field paths must be unique")
        _validate_segment_inventory_linkage(document["segment_inventory_linkage"])
        if canonical_json_bytes(document) != self._canonical_bytes:
            raise ValueError("bounded comparison report is not canonical")
        expected_document = _build_bounded_deployed_comparison_document(
            expected_contract=self._expected_contract,
            baseline=self._expected_baseline,
            deployed=self._expected_deployed,
            not_comparable=self._expected_not_comparable,
        )
        if canonical_json_bytes(expected_document) != self._canonical_bytes:
            raise ValueError(
                "bounded report does not match independently expected inputs"
            )

    @property
    def canonical_bytes(self) -> bytes:
        return self._canonical_bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self._canonical_bytes).hexdigest()

    def to_dict(self) -> dict[str, object]:
        document = load_json_strict(self._canonical_bytes)
        if type(document) is not dict:
            raise RuntimeError("bounded report root changed type")
        return document


def parse_bounded_deployed_comparison_report(
    document: bytes,
    *,
    expected_contract: BoundedProjectionContract,
    expected_baseline: BoundedComparisonProjection,
    expected_deployed: BoundedComparisonProjection,
    not_comparable: dict[str, str] | None = None,
) -> BoundedDeployedComparisonReport:
    """Parse a persisted report only against all independent authorities."""

    return BoundedDeployedComparisonReport(
        document,
        expected_contract,
        expected_baseline,
        expected_deployed,
        not_comparable,
    )


def build_bounded_deployed_comparison(
    *,
    expected_contract: BoundedProjectionContract,
    baseline: BoundedComparisonProjection,
    deployed: BoundedComparisonProjection,
    not_comparable: dict[str, str] | None = None,
) -> BoundedDeployedComparisonReport:
    """Classify every bounded projection leaf with no score or tolerance."""

    document = _build_bounded_deployed_comparison_document(
        expected_contract=expected_contract,
        baseline=baseline,
        deployed=deployed,
        not_comparable=not_comparable,
    )
    return BoundedDeployedComparisonReport(
        canonical_json_bytes(document),
        expected_contract,
        baseline,
        deployed,
        not_comparable,
    )


__all__ = [
    "BOUNDED_PROJECTION_SCHEMA_VERSION",
    "BOUNDED_REPORT_SCHEMA_VERSION",
    "BoundedComparisonProjection",
    "BoundedDeployedComparisonReport",
    "BoundedProjectionContract",
    "ComparisonSourceIdentity",
    "ExactDeltaReport",
    "PROJECTION_CONTRACT_SCHEMA_VERSION",
    "REPORT_SCHEMA_VERSION",
    "build_bounded_comparison_projection",
    "build_bounded_deployed_comparison",
    "build_bounded_projection_contract",
    "build_exact_delta_report",
    "parse_bounded_comparison_projection",
    "parse_bounded_deployed_comparison_report",
    "parse_bounded_projection_contract",
]

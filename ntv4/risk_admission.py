"""Pure, disabled-by-default PF4.1 account-bound admission seam.

This module evaluates evidence immediately before a future native submission
caller. It never creates a lease, opens a database connection, contacts a
venue, submits an order, or performs accounting calculations. NautilusTrader
remains the only execution and native-risk authority.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from enum import Enum
from decimal import Decimal, InvalidOperation
import re
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from nui.sdk.pnl_calculator import GrossExposure, GrossInventory, PendingIncrease


SCHEMA_VERSION = "nt-v4-pf4-account-admission/v3"
DEFAULT_ADMISSION_ENABLED = False
PF5_EVIDENCE_MAX_AGE_NS = 30_000_000_000
PF5_CALCULATOR_VERSION = "nt-v4-pnl/v1"
PF5_FINANCIAL_ADMISSION_SCHEMA_VERSION = "nt-v4-pf5-financial-admission/v3"
PF5_CALCULATOR_ID = "nt-v4-pnl"
PF5_CALCULATOR_RELEASE_VERSION = "1.0.0"
PF5_REQUIRED_METRICS = (
    "capital",
    "margin_used",
    "realized_pnl",
    "unrealized_pnl",
    "net_pnl",
    "negative_upnl",
)

IDENTITY_FIELDS = (
    "account_uid",
    "account_mode",
    "credential_version",
    "strategy_id",
    "strategy_version",
    "config_id",
    "config_sha256",
    "source_commit",
    "source_tree",
    "livenode_id",
    "deployment_id",
    "deployment_digest",
    "accounting_epoch",
    "desired_state_owner",
    "fencing_generation",
)
_IDENTITY_FIELD_SET = frozenset(IDENTITY_FIELDS)
_LEASE_FIELDS = frozenset(
    {"owner_id", "generation", "version", "state", "expires_at_ns"}
)
_NATIVE_RISK_FIELDS = frozenset({"authority", "ready", "bypass"})
_FINANCIAL_EVIDENCE_FIELDS = frozenset(
    {
        "account_type",
        "instrument_id",
        "identity",
        "accounting_epoch",
        "as_of_ns",
        "journal_root_sha256",
        "signature_ref_sha256",
        "signature_key_version",
        "signature_verified",
        "calculator_version",
        "source_generation",
        "journal_watermark",
        "complete",
        "pending_open_gross_proven",
        "negative_upnl_proven",
    }
)
_FINANCIAL_EVIDENCE_OPTIONAL_FIELDS = frozenset(
    {"source_generation", "journal_watermark"}
)
_FINANCIAL_EVIDENCE_REQUIRED_FIELDS = (
    _FINANCIAL_EVIDENCE_FIELDS - _FINANCIAL_EVIDENCE_OPTIONAL_FIELDS
)
_REQUEST_FIELDS = frozenset(
    {
        "schema_version",
        "seam_enabled",
        "database_available",
        "now_ns",
        "durable_identity",
        "presented_identity",
        "durable_lease",
        "presented_lease",
        "expected_lease_version",
        "desired_state",
        "reconciliation_complete",
        "uncertain_commands",
        "native_risk",
        "financial_evidence",
        "direct_venue_dispatch_requested",
    }
)
_PF5_PROOF_FIELDS = frozenset(
    {
        "schema_version",
        "identity",
        "accounting_epoch",
        "as_of_ns",
        "source_generation",
        "signature",
        "signal",
        "intent",
        "native_order",
        "economic_events",
        "position",
        "journal",
        "projection",
    }
)
_PF5_SIGNATURE_FIELDS = frozenset({"ref_sha256", "key_version", "verified"})
_PF5_SIGNAL_FIELDS = frozenset(
    {"signal_id", "strategy_id", "account_uid", "instrument_id", "event_identity"}
)
_PF5_INTENT_FIELDS = frozenset(
    {
        "intent_id",
        "signal_id",
        "strategy_id",
        "account_uid",
        "instrument_id",
        "event_identity",
    }
)
_PF5_ORDER_FIELDS = frozenset(
    {
        "order_id",
        "intent_id",
        "strategy_id",
        "account_uid",
        "instrument_id",
        "event_identity",
        "status",
    }
)
_PF5_ECONOMIC_EVENT_FIELDS = frozenset(
    {
        "event_id",
        "kind",
        "native_event_id",
        "order_id",
        "strategy_id",
        "account_uid",
        "instrument_id",
        "journal_id",
    }
)
_PF5_POSITION_FIELDS = frozenset(
    {
        "position_id",
        "strategy_id",
        "account_uid",
        "instrument_id",
        "event_identity",
        "fill_ids",
        "journal_ids",
    }
)
_PF5_JOURNAL_FIELDS = frozenset(
    {
        "account_uid",
        "strategy_id",
        "instrument_id",
        "fact_ids",
        "root_sha256",
        "watermark",
        "source_generation",
    }
)
_PF5_PROJECTION_FIELDS = frozenset(
    {
        "account_uid",
        "strategy_id",
        "instrument_id",
        "status",
        "calculator_id",
        "calculator_version",
        "admission_binding_version",
        "as_of_ns",
        "journal_watermark",
        "source_generation",
        "journal_root_sha256",
        "metrics",
    }
)
_PF5_METRIC_FIELDS = frozenset({"state", "value", "source_ids"})

_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_SHA64 = re.compile(r"^[0-9a-f]{64}$")


class AdmissionStatus(str, Enum):
    DENY = "DENY"
    ALLOW = "ALLOW"


class AdmissionReason(str, Enum):
    ADMISSION_DISABLED = "ADMISSION_DISABLED"
    ADMITTED_TO_NATIVE_RISK = "ADMITTED_TO_NATIVE_RISK"
    AUTHORITY_STORE_UNAVAILABLE = "AUTHORITY_STORE_UNAVAILABLE"
    DIRECT_VENUE_DISPATCH_FORBIDDEN = "DIRECT_VENUE_DISPATCH_FORBIDDEN"
    ENTRY_STATE_BLOCKED = "ENTRY_STATE_BLOCKED"
    IDENTITY_MISMATCH = "IDENTITY_MISMATCH"
    INVALID_REQUEST = "INVALID_REQUEST"
    NATIVE_RISK_BYPASS_FORBIDDEN = "NATIVE_RISK_BYPASS_FORBIDDEN"
    NATIVE_RISK_NOT_READY = "NATIVE_RISK_NOT_READY"
    PF5_EVIDENCE_REQUIRED = "PF5_EVIDENCE_REQUIRED"
    PF5_EVIDENCE_MISMATCH = "PF5_EVIDENCE_MISMATCH"
    PF5_EVIDENCE_STALE = "PF5_EVIDENCE_STALE"
    PF5_SIGNATURE_UNVERIFIED = "PF5_SIGNATURE_UNVERIFIED"
    PF5_CALCULATOR_UNBOUND = "PF5_CALCULATOR_UNBOUND"
    PF5_EVENT_CHAIN_INVALID = "PF5_EVENT_CHAIN_INVALID"
    PF5_PROJECTION_NOT_TIED = "PF5_PROJECTION_NOT_TIED"
    PF5_CAPITAL_EVIDENCE_INCOMPLETE = "PF5_CAPITAL_EVIDENCE_INCOMPLETE"
    PF5_GROSS_LIMIT_EXCEEDED = "PF5_GROSS_LIMIT_EXCEEDED"
    RECONCILIATION_INCOMPLETE = "RECONCILIATION_INCOMPLETE"
    STALE_LEASE = "STALE_LEASE"
    UNCERTAIN_COMMANDS = "UNCERTAIN_COMMANDS"


def _require_exact_mapping(
    raw: Mapping[str, Any], expected: frozenset[str], name: str
) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise TypeError(f"{name} must be an exact object")
    if any(type(key) is not str for key in raw):
        raise TypeError(f"{name} keys must be strings")
    unknown = sorted(set(raw) - expected)
    missing = sorted(expected - set(raw))
    if unknown:
        raise ValueError(f"{name} has unknown fields: {unknown}")
    if missing:
        raise ValueError(f"{name} is missing fields: {missing}")
    return dict(raw)


def _text(value: Any, name: str) -> str:
    if type(value) is not str or not value or value != value.strip() or not value.isprintable():
        raise ValueError(f"{name} must be a non-empty trimmed printable string")
    return value


def _boolean(value: Any, name: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"{name} must be a boolean")
    return value


def _nonnegative_int(value: Any, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def _positive_int(value: Any, name: str) -> int:
    value = _nonnegative_int(value, name)
    if value == 0:
        raise ValueError(f"{name} must be positive")
    return value


def _sha(value: Any, name: str, pattern: re.Pattern[str]) -> str:
    value = _text(value, name)
    if pattern.fullmatch(value) is None or value == "0" * len(value):
        raise ValueError(f"{name} must be a nonzero lowercase hexadecimal digest")
    return value


def _identity(raw: Mapping[str, Any], name: str) -> dict[str, Any]:
    identity = _require_exact_mapping(raw, _IDENTITY_FIELD_SET, name)
    for field in (
        "account_uid",
        "account_mode",
        "credential_version",
        "strategy_id",
        "strategy_version",
        "config_id",
        "livenode_id",
        "deployment_id",
        "accounting_epoch",
        "desired_state_owner",
    ):
        _text(identity[field], f"{name}.{field}")
    if identity["account_mode"] not in {"HEDGING", "NETTING"}:
        raise ValueError(f"{name}.account_mode must be HEDGING or NETTING")
    _sha(identity["config_sha256"], f"{name}.config_sha256", _SHA64)
    _sha(identity["source_commit"], f"{name}.source_commit", _SHA40)
    _sha(identity["source_tree"], f"{name}.source_tree", _SHA40)
    _sha(identity["deployment_digest"], f"{name}.deployment_digest", _SHA64)
    _positive_int(identity["fencing_generation"], f"{name}.fencing_generation")
    return identity


def _lease(raw: Mapping[str, Any], name: str) -> dict[str, Any]:
    lease = _require_exact_mapping(raw, _LEASE_FIELDS, name)
    _text(lease["owner_id"], f"{name}.owner_id")
    _positive_int(lease["generation"], f"{name}.generation")
    _positive_int(lease["version"], f"{name}.version")
    _text(lease["state"], f"{name}.state")
    _positive_int(lease["expires_at_ns"], f"{name}.expires_at_ns")
    return lease


def _native_risk(raw: Mapping[str, Any]) -> dict[str, Any]:
    risk = _require_exact_mapping(raw, _NATIVE_RISK_FIELDS, "native_risk")
    _text(risk["authority"], "native_risk.authority")
    _boolean(risk["ready"], "native_risk.ready")
    _boolean(risk["bypass"], "native_risk.bypass")
    return risk


def _financial_evidence(raw: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise TypeError("financial_evidence must be an exact object")
    if any(type(key) is not str for key in raw):
        raise TypeError("financial_evidence keys must be strings")
    unknown = sorted(set(raw) - _FINANCIAL_EVIDENCE_FIELDS)
    missing = sorted(_FINANCIAL_EVIDENCE_REQUIRED_FIELDS - set(raw))
    if unknown:
        raise ValueError(f"financial_evidence has unknown fields: {unknown}")
    if missing:
        raise ValueError(f"financial_evidence is missing fields: {missing}")
    evidence = dict(raw)
    _text(evidence["account_type"], "financial_evidence.account_type")
    _text(evidence["instrument_id"], "financial_evidence.instrument_id")
    evidence["identity"] = _identity(
        evidence["identity"], "financial_evidence.identity"
    )
    _text(evidence["accounting_epoch"], "financial_evidence.accounting_epoch")
    _nonnegative_int(evidence["as_of_ns"], "financial_evidence.as_of_ns")
    _sha(
        evidence["journal_root_sha256"],
        "financial_evidence.journal_root_sha256",
        _SHA64,
    )
    _sha(
        evidence["signature_ref_sha256"],
        "financial_evidence.signature_ref_sha256",
        _SHA64,
    )
    _text(
        evidence["signature_key_version"],
        "financial_evidence.signature_key_version",
    )
    _boolean(evidence["signature_verified"], "financial_evidence.signature_verified")
    _text(evidence["calculator_version"], "financial_evidence.calculator_version")
    for field in _FINANCIAL_EVIDENCE_OPTIONAL_FIELDS.intersection(evidence):
        _text(evidence[field], f"financial_evidence.{field}")
    for field in (
        "complete",
        "pending_open_gross_proven",
        "negative_upnl_proven",
    ):
        _boolean(evidence[field], f"financial_evidence.{field}")
    return evidence


def _freeze_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType(
            {key: _freeze_value(nested) for key, nested in value.items()}
        )
    if isinstance(value, list):
        return tuple(_freeze_value(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze_value(item) for item in value)
    if isinstance(value, set):
        return frozenset(_freeze_value(item) for item in value)
    return value


@dataclass(frozen=True, slots=True)
class AdmissionRequest:
    """Validated, immutable evidence presented to the admission seam."""

    schema_version: str
    seam_enabled: bool
    database_available: bool
    now_ns: int
    durable_identity: Mapping[str, Any]
    presented_identity: Mapping[str, Any]
    durable_lease: Mapping[str, Any]
    presented_lease: Mapping[str, Any]
    expected_lease_version: int
    desired_state: str
    reconciliation_complete: bool
    uncertain_commands: int
    native_risk: Mapping[str, Any]
    financial_evidence: Mapping[str, Any]
    direct_venue_dispatch_requested: bool

    def __post_init__(self) -> None:
        schema_version = _text(self.schema_version, "schema_version")
        if schema_version != SCHEMA_VERSION:
            raise ValueError("schema_version is not the PF4.1 contract version")
        _boolean(self.seam_enabled, "seam_enabled")
        _boolean(self.database_available, "database_available")
        _nonnegative_int(self.now_ns, "now_ns")
        durable_identity = _identity(self.durable_identity, "durable_identity")
        presented_identity = _identity(self.presented_identity, "presented_identity")
        durable_lease = _lease(self.durable_lease, "durable_lease")
        presented_lease = _lease(self.presented_lease, "presented_lease")
        _positive_int(self.expected_lease_version, "expected_lease_version")
        _text(self.desired_state, "desired_state")
        _boolean(self.reconciliation_complete, "reconciliation_complete")
        _nonnegative_int(self.uncertain_commands, "uncertain_commands")
        native_risk = _native_risk(self.native_risk)
        financial_evidence = _financial_evidence(self.financial_evidence)
        _boolean(
            self.direct_venue_dispatch_requested,
            "direct_venue_dispatch_requested",
        )
        object.__setattr__(self, "schema_version", schema_version)
        object.__setattr__(self, "durable_identity", _freeze_value(durable_identity))
        object.__setattr__(
            self, "presented_identity", _freeze_value(presented_identity)
        )
        object.__setattr__(self, "durable_lease", _freeze_value(durable_lease))
        object.__setattr__(self, "presented_lease", _freeze_value(presented_lease))
        object.__setattr__(self, "native_risk", _freeze_value(native_risk))
        object.__setattr__(
            self, "financial_evidence", _freeze_value(financial_evidence)
        )

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "AdmissionRequest":
        request = _require_exact_mapping(raw, _REQUEST_FIELDS, "admission request")
        schema_version = _text(request["schema_version"], "schema_version")
        if schema_version != SCHEMA_VERSION:
            raise ValueError("schema_version is not the PF4.1 contract version")
        return cls(
            schema_version=schema_version,
            seam_enabled=_boolean(request["seam_enabled"], "seam_enabled"),
            database_available=_boolean(
                request["database_available"], "database_available"
            ),
            now_ns=_nonnegative_int(request["now_ns"], "now_ns"),
            durable_identity=_identity(request["durable_identity"], "durable_identity"),
            presented_identity=_identity(
                request["presented_identity"], "presented_identity"
            ),
            durable_lease=_lease(request["durable_lease"], "durable_lease"),
            presented_lease=_lease(request["presented_lease"], "presented_lease"),
            expected_lease_version=_positive_int(
                request["expected_lease_version"], "expected_lease_version"
            ),
            desired_state=_text(request["desired_state"], "desired_state"),
            reconciliation_complete=_boolean(
                request["reconciliation_complete"], "reconciliation_complete"
            ),
            uncertain_commands=_nonnegative_int(
                request["uncertain_commands"], "uncertain_commands"
            ),
            native_risk=_native_risk(request["native_risk"]),
            financial_evidence=_financial_evidence(request["financial_evidence"]),
            direct_venue_dispatch_requested=_boolean(
                request["direct_venue_dispatch_requested"],
                "direct_venue_dispatch_requested",
            ),
        )


@dataclass(frozen=True, slots=True)
class AdmissionDecision:
    """A pure decision; venue dispatch is deliberately impossible here."""

    status: AdmissionStatus
    reason: AdmissionReason
    entry_admitted: bool
    venue_dispatch: bool = False
    binding: "AdmissionBinding | None" = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, AdmissionStatus):
            raise ValueError("status must be an AdmissionStatus")
        if not isinstance(self.reason, AdmissionReason):
            raise ValueError("reason must be an AdmissionReason")
        if type(self.entry_admitted) is not bool:
            raise ValueError("entry_admitted must be a boolean")
        if type(self.venue_dispatch) is not bool:
            raise ValueError("venue_dispatch must be a boolean")
        if self.binding is not None and not isinstance(self.binding, AdmissionBinding):
            raise ValueError("binding must be an AdmissionBinding")
        if self.venue_dispatch:
            raise ValueError("PF4.1 cannot dispatch directly to a venue")
        if self.status is AdmissionStatus.DENY and self.entry_admitted:
            raise ValueError("DENY cannot admit an entry")
        if self.status is AdmissionStatus.ALLOW and not self.entry_admitted:
            raise ValueError("ALLOW must admit an entry to the native authority")
        if self.status is AdmissionStatus.ALLOW and self.binding is None:
            raise ValueError("ALLOW must carry immutable proof binding")

    @classmethod
    def deny_invalid_request(cls) -> "AdmissionDecision":
        return cls(
            status=AdmissionStatus.DENY,
            reason=AdmissionReason.INVALID_REQUEST,
            entry_admitted=False,
            venue_dispatch=False,
        )


@dataclass(frozen=True, slots=True)
class AdmissionBinding:
    """Immutable proof binding carried with every non-parse-error decision."""

    identity: Mapping[str, Any]
    lease: Mapping[str, Any]
    financial_evidence: Mapping[str, Any]
    gross_exposure: GrossExposure | None = None
    gross_inventory: GrossInventory | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.identity, Mapping):
            raise TypeError("binding.identity must be a mapping")
        if not isinstance(self.lease, Mapping):
            raise TypeError("binding.lease must be a mapping")
        if not isinstance(self.financial_evidence, Mapping):
            raise TypeError("binding.financial_evidence must be a mapping")
        object.__setattr__(self, "identity", _freeze_value(self.identity))
        object.__setattr__(self, "lease", _freeze_value(self.lease))
        object.__setattr__(
            self, "financial_evidence", _freeze_value(self.financial_evidence)
        )


def _deny(
    reason: AdmissionReason, binding: AdmissionBinding | None = None
) -> AdmissionDecision:
    return AdmissionDecision(
        status=AdmissionStatus.DENY,
        reason=reason,
        entry_admitted=False,
        venue_dispatch=False,
        binding=binding,
    )


class _PF5ValidationError(ValueError):
    def __init__(self, reason: AdmissionReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _pf5_exact_text_list(value: Any, name: str) -> list[str]:
    if type(value) is not list or not value:
        raise ValueError(f"{name} must be a non-empty list")
    result = [_text(item, f"{name}[{index}]") for index, item in enumerate(value)]
    if len(result) != len(set(result)):
        raise ValueError(f"{name} must not contain duplicates")
    return result


def _pf5_optional_text(value: Any, name: str) -> str | None:
    if value is None:
        return None
    return _text(value, name)


def _pf5_decimal_text(value: Any, name: str) -> Decimal:
    value = _text(value, name)
    # Match PF5.2 fixed-point output, including its unique spelling of zero.
    if not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value):
        raise ValueError(f"{name} must be calculator decimal text")
    try:
        parsed = Decimal(value)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{name} must be an exact decimal string") from None
    if not parsed.is_finite() or (parsed.is_zero() and value != "0"):
        raise ValueError(f"{name} must be canonical and finite")
    return parsed


def _pf5_consistent_context(
    record: Mapping[str, Any],
    *,
    account_uid: str,
    strategy_id: str,
    instrument_id: str,
    name: str,
) -> None:
    for field, expected in (
        ("account_uid", account_uid),
        ("strategy_id", strategy_id),
        ("instrument_id", instrument_id),
    ):
        if record[field] != expected:
            raise ValueError(f"{name}.{field} does not match the admission context")


def _validate_pf5_financial_proof(
    request: AdmissionRequest, raw: Mapping[str, Any]
) -> None:
    try:
        proof = _require_exact_mapping(
            raw, _PF5_PROOF_FIELDS, "financial admission proof"
        )
        if proof["schema_version"] != PF5_FINANCIAL_ADMISSION_SCHEMA_VERSION:
            raise ValueError("unsupported PF5.3 financial admission schema")
        accounting_epoch = _text(proof["accounting_epoch"], "accounting_epoch")
        as_of_ns = _nonnegative_int(proof["as_of_ns"], "as_of_ns")
        source_generation = _text(proof["source_generation"], "source_generation")
        durable_identity = request.durable_identity
        financial_evidence = request.financial_evidence
        if _identity(proof["identity"], "proof.identity") != durable_identity:
            raise _PF5ValidationError(
                AdmissionReason.PF5_EVIDENCE_MISMATCH,
                "PF5.3 proof does not match execution authority",
            )
        if accounting_epoch != durable_identity["accounting_epoch"]:
            raise _PF5ValidationError(
                AdmissionReason.PF5_EVIDENCE_MISMATCH,
                "PF5.3 proof accounting epoch does not match authority identity",
            )
        if as_of_ns != financial_evidence["as_of_ns"]:
            raise _PF5ValidationError(
                AdmissionReason.PF5_EVIDENCE_MISMATCH,
                "PF5.3 proof as-of does not match signed financial evidence",
            )
        signed_source_generation = financial_evidence.get("source_generation")
        signed_journal_watermark = financial_evidence.get("journal_watermark")
        if signed_source_generation is None or signed_journal_watermark is None:
            raise _PF5ValidationError(
                AdmissionReason.PF5_EVIDENCE_REQUIRED,
                "PF5.3 signed financial evidence lacks generation or watermark",
            )
        if source_generation != signed_source_generation:
            raise _PF5ValidationError(
                AdmissionReason.PF5_EVIDENCE_MISMATCH,
                "PF5.3 source generation does not match signed financial evidence",
            )

        signature = _require_exact_mapping(
            proof["signature"], _PF5_SIGNATURE_FIELDS, "signature"
        )
        if (
            _sha(signature["ref_sha256"], "signature.ref_sha256", _SHA64)
            != financial_evidence["signature_ref_sha256"]
            or _text(signature["key_version"], "signature.key_version")
            != financial_evidence["signature_key_version"]
            or _boolean(signature["verified"], "signature.verified")
            is not financial_evidence["signature_verified"]
        ):
            raise _PF5ValidationError(
                AdmissionReason.PF5_SIGNATURE_UNVERIFIED,
                "PF5.3 signature proof does not match signed admission evidence",
            )

        signal = _require_exact_mapping(proof["signal"], _PF5_SIGNAL_FIELDS, "signal")
        intent = _require_exact_mapping(proof["intent"], _PF5_INTENT_FIELDS, "intent")
        native_order = _require_exact_mapping(
            proof["native_order"], _PF5_ORDER_FIELDS, "native_order"
        )
        canonical_instrument_id = financial_evidence["instrument_id"]
        if _text(signal["instrument_id"], "signal.instrument_id") != canonical_instrument_id:
            raise _PF5ValidationError(
                AdmissionReason.PF5_EVIDENCE_MISMATCH,
                "signal instrument does not match signed financial evidence",
            )
        for name, record in (
            ("signal", signal),
            ("intent", intent),
            ("native_order", native_order),
        ):
            for field in ("signal_id", "intent_id", "order_id", "event_identity"):
                if field in record:
                    _text(record[field], f"{name}.{field}")
            _pf5_consistent_context(
                record,
                account_uid=durable_identity["account_uid"],
                strategy_id=durable_identity["strategy_id"],
                instrument_id=canonical_instrument_id,
                name=name,
            )
        if signal["signal_id"] != intent["signal_id"]:
            raise ValueError("intent does not reference the signal")
        if intent["intent_id"] != native_order["intent_id"]:
            raise ValueError("native order does not reference the intent")
        if native_order["status"] != "FILLED":
            raise ValueError("native order is not durably filled")
        event_identities = [
            signal["event_identity"],
            intent["event_identity"],
            native_order["event_identity"],
        ]
        if len(event_identities) != len(set(event_identities)):
            raise ValueError("signal/order event identities are not unique")

        economic_events = proof["economic_events"]
        if type(economic_events) is not list or not economic_events:
            raise ValueError("economic_events must be a non-empty list")
        normalized_events: list[dict[str, Any]] = []
        for index, item in enumerate(economic_events):
            event = _require_exact_mapping(
                item, _PF5_ECONOMIC_EVENT_FIELDS, f"economic_events[{index}]"
            )
            event["event_id"] = _text(
                event["event_id"], f"economic_events[{index}].event_id"
            )
            event["native_event_id"] = _text(
                event["native_event_id"], f"economic_events[{index}].native_event_id"
            )
            event["journal_id"] = _text(
                event["journal_id"], f"economic_events[{index}].journal_id"
            )
            event["kind"] = _text(event["kind"], f"economic_events[{index}].kind")
            if event["kind"] not in {"FILL", "FEE", "FUNDING"}:
                raise ValueError("economic event kind is not supported")
            event["order_id"] = _pf5_optional_text(
                event["order_id"], f"economic_events[{index}].order_id"
            )
            _pf5_consistent_context(
                event,
                account_uid=durable_identity["account_uid"],
                strategy_id=durable_identity["strategy_id"],
                instrument_id=canonical_instrument_id,
                name=f"economic_events[{index}]",
            )
            if event["kind"] in {"FILL", "FEE"} and event["order_id"] != native_order["order_id"]:
                raise ValueError("fill/fee does not reference the native order")
            if event["kind"] == "FUNDING" and event["order_id"] is not None:
                raise ValueError("funding must not be attributed to an order")
            normalized_events.append(event)
        for key in ("event_id", "native_event_id", "journal_id"):
            values = [event[key] for event in normalized_events]
            if len(values) != len(set(values)):
                raise ValueError(f"economic event {key} values are not unique")
        spot = financial_evidence["account_type"] == "SPOT"
        required_kinds = {"FILL", "FEE"} if spot else {"FILL", "FEE", "FUNDING"}
        if {event["kind"] for event in normalized_events} != required_kinds:
            raise ValueError("economic event kinds do not match the admitted product")

        position = _require_exact_mapping(
            proof["position"], _PF5_POSITION_FIELDS, "position"
        )
        for field in ("position_id", "event_identity"):
            _text(position[field], f"position.{field}")
        if position["event_identity"] in event_identities:
            raise ValueError("position reuses an upstream event identity")
        _pf5_consistent_context(
            position,
            account_uid=durable_identity["account_uid"],
            strategy_id=durable_identity["strategy_id"],
            instrument_id=canonical_instrument_id,
            name="position",
        )
        fill_ids = _pf5_exact_text_list(position["fill_ids"], "position.fill_ids")
        journal_ids = _pf5_exact_text_list(
            position["journal_ids"], "position.journal_ids"
        )
        expected_fill_ids = [
            event["event_id"] for event in normalized_events if event["kind"] == "FILL"
        ]
        expected_journal_ids = [event["journal_id"] for event in normalized_events]
        if set(fill_ids) != set(expected_fill_ids):
            raise ValueError("position does not bind every native fill")
        if set(journal_ids) != set(expected_journal_ids):
            raise ValueError("position does not bind every economic journal fact")

        journal = _require_exact_mapping(
            proof["journal"], _PF5_JOURNAL_FIELDS, "journal"
        )
        _pf5_consistent_context(
            journal,
            account_uid=durable_identity["account_uid"],
            strategy_id=durable_identity["strategy_id"],
            instrument_id=canonical_instrument_id,
            name="journal",
        )
        fact_ids = _pf5_exact_text_list(journal["fact_ids"], "journal.fact_ids")
        journal_root = _sha(journal["root_sha256"], "journal.root_sha256", _SHA64)
        journal_watermark = _text(journal["watermark"], "journal.watermark")
        if journal_watermark != signed_journal_watermark:
            raise _PF5ValidationError(
                AdmissionReason.PF5_EVIDENCE_MISMATCH,
                "journal watermark does not match signed financial evidence",
            )
        if _text(journal["source_generation"], "journal.source_generation") != source_generation:
            raise ValueError("journal source generation differs from proof")
        if set(fact_ids) != set(expected_journal_ids):
            raise ValueError("journal facts do not bind every economic event")
        if journal_root != financial_evidence["journal_root_sha256"]:
            raise _PF5ValidationError(
                AdmissionReason.PF5_EVIDENCE_MISMATCH,
                "journal root does not match signed financial evidence",
            )

        projection = _require_exact_mapping(
            proof["projection"], _PF5_PROJECTION_FIELDS, "projection"
        )
        _pf5_consistent_context(
            projection,
            account_uid=durable_identity["account_uid"],
            strategy_id=durable_identity["strategy_id"],
            instrument_id=canonical_instrument_id,
            name="projection",
        )
        if projection["status"] != "COMPLETE":
            raise _PF5ValidationError(
                AdmissionReason.PF5_CAPITAL_EVIDENCE_INCOMPLETE,
                "financial projection is not complete",
            )
        if projection["calculator_id"] != PF5_CALCULATOR_ID:
            raise _PF5ValidationError(
                AdmissionReason.PF5_CALCULATOR_UNBOUND,
                "projection calculator identity is not canonical",
            )
        if projection["calculator_version"] != PF5_CALCULATOR_RELEASE_VERSION:
            raise _PF5ValidationError(
                AdmissionReason.PF5_CALCULATOR_UNBOUND,
                "projection calculator release is not canonical",
            )
        if projection["admission_binding_version"] != financial_evidence["calculator_version"]:
            raise _PF5ValidationError(
                AdmissionReason.PF5_CALCULATOR_UNBOUND,
                "projection admission binding version is not the PF4/PF5 seam version",
            )
        if _nonnegative_int(projection["as_of_ns"], "projection.as_of_ns") != as_of_ns:
            raise _PF5ValidationError(
                AdmissionReason.PF5_PROJECTION_NOT_TIED,
                "projection as-of does not match the financial proof",
            )
        if _text(projection["journal_watermark"], "projection.journal_watermark") != journal["watermark"]:
            raise _PF5ValidationError(
                AdmissionReason.PF5_PROJECTION_NOT_TIED,
                "projection watermark does not match the journal",
            )
        if _text(projection["source_generation"], "projection.source_generation") != source_generation:
            raise _PF5ValidationError(
                AdmissionReason.PF5_PROJECTION_NOT_TIED,
                "projection generation does not match the journal",
            )
        if _sha(projection["journal_root_sha256"], "projection.journal_root_sha256", _SHA64) != journal_root:
            raise _PF5ValidationError(
                AdmissionReason.PF5_PROJECTION_NOT_TIED,
                "projection root does not match the journal root",
            )
        metrics = projection["metrics"]
        metrics = _require_exact_mapping(metrics, frozenset(PF5_REQUIRED_METRICS), "projection.metrics")
        values: dict[str, Decimal] = {}
        for metric_name in PF5_REQUIRED_METRICS:
            metric = _require_exact_mapping(
                metrics[metric_name], _PF5_METRIC_FIELDS, f"projection.metrics.{metric_name}"
            )
            if metric["state"] != "KNOWN":
                raise _PF5ValidationError(
                    AdmissionReason.PF5_CAPITAL_EVIDENCE_INCOMPLETE,
                    f"projection metric {metric_name} is not known",
                )
            values[metric_name] = _pf5_decimal_text(
                metric["value"], f"projection.metrics.{metric_name}.value"
            )
            source_ids = _pf5_exact_text_list(
                metric["source_ids"], f"projection.metrics.{metric_name}.source_ids"
            )
            if not set(source_ids).issubset(set(fact_ids)):
                raise _PF5ValidationError(
                    AdmissionReason.PF5_PROJECTION_NOT_TIED,
                    f"projection metric {metric_name} references an unknown journal fact",
                )
        # Check the producer's §7.2 loss claim, never apply a second haircut.
        upnl = values["unrealized_pnl"]
        haircut = values["negative_upnl"]
        if (
            values["margin_used"] < 0
            or (spot and values["margin_used"] != 0)
            or (upnl < 0 and haircut != upnl)
            or (upnl >= 0 and haircut != 0)
        ):
            raise _PF5ValidationError(
                AdmissionReason.PF5_PROJECTION_NOT_TIED,
                "inconsistent loss or margin evidence",
            )
    except _PF5ValidationError:
        raise
    except (TypeError, ValueError) as error:
        raise _PF5ValidationError(
            AdmissionReason.PF5_EVENT_CHAIN_INVALID, str(error)
        ) from error


def _launch_product_matches(mode: str, evidence: Mapping[str, Any]) -> bool:
    # A spelling check cannot establish instrument identity. The exact ID
    # comes from independent financial evidence, not from the signal.
    product = evidence["account_type"]
    instrument = evidence["instrument_id"]
    # PF1.2 launch bindings, not a strategy registry or account attestation.
    strategy = evidence["identity"]["strategy_id"]
    if product == "USDT_FUTURES" and mode == "HEDGING":
        if strategy not in {"S1_V1C", "S3", "S4", "S5", "S6", "S8"}:
            return False
        return re.fullmatch(r"[A-Z0-9]+USDT-PERP\.BINANCE", instrument) is not None
    if product == "SPOT" and mode == "NETTING" and strategy == "S11":
        return re.fullmatch(r"[A-Z0-9]+\.BINANCE", instrument) is not None
    return False


def evaluate_account_bound_admission(
    request: AdmissionRequest | Mapping[str, Any],
) -> AdmissionDecision:
    """Evaluate entry admission without creating authority or dispatching.

    The hypothetical ``ALLOW`` result means only that a future caller may
    proceed to NautilusTrader's native risk/submission path. It never submits
    an order itself. The default fixture and all current runtime callers keep
    ``seam_enabled`` false until the separately gated PF5 financial proof.
    """

    if isinstance(request, Mapping):
        try:
            request = AdmissionRequest.from_dict(request)
        except (TypeError, ValueError):
            return AdmissionDecision.deny_invalid_request()
    if not isinstance(request, AdmissionRequest):
        return AdmissionDecision.deny_invalid_request()
    binding = AdmissionBinding(
        identity=request.durable_identity,
        lease=request.durable_lease,
        financial_evidence=request.financial_evidence,
    )
    if request.direct_venue_dispatch_requested:
        return _deny(AdmissionReason.DIRECT_VENUE_DISPATCH_FORBIDDEN, binding)
    if not request.seam_enabled:
        return _deny(AdmissionReason.ADMISSION_DISABLED, binding)
    if not request.database_available:
        return _deny(AdmissionReason.AUTHORITY_STORE_UNAVAILABLE, binding)
    if request.durable_identity != request.presented_identity:
        return _deny(AdmissionReason.IDENTITY_MISMATCH, binding)

    durable_lease = request.durable_lease
    presented_lease = request.presented_lease
    if (
        durable_lease["state"] != "ACTIVE"
        or presented_lease != durable_lease
        or request.expected_lease_version != durable_lease["version"]
        or durable_lease["owner_id"] != request.durable_identity["desired_state_owner"]
        or durable_lease["generation"] != request.durable_identity["fencing_generation"]
        or durable_lease["expires_at_ns"] <= request.now_ns
    ):
        return _deny(AdmissionReason.STALE_LEASE, binding)

    if request.desired_state != "RUNNING":
        return _deny(AdmissionReason.ENTRY_STATE_BLOCKED, binding)
    if not request.reconciliation_complete:
        return _deny(AdmissionReason.RECONCILIATION_INCOMPLETE, binding)
    if request.uncertain_commands != 0:
        return _deny(AdmissionReason.UNCERTAIN_COMMANDS, binding)

    native_risk = request.native_risk
    if native_risk["bypass"]:
        return _deny(AdmissionReason.NATIVE_RISK_BYPASS_FORBIDDEN, binding)
    if native_risk["authority"] != "nautilus_trader" or not native_risk["ready"]:
        return _deny(AdmissionReason.NATIVE_RISK_NOT_READY, binding)

    financial_evidence = request.financial_evidence
    if (
        not _launch_product_matches(request.durable_identity["account_mode"], financial_evidence)
        or financial_evidence["identity"] != request.durable_identity
        or financial_evidence["accounting_epoch"]
        != request.durable_identity["accounting_epoch"]
    ):
        return _deny(AdmissionReason.PF5_EVIDENCE_MISMATCH, binding)
    as_of_ns = financial_evidence["as_of_ns"]
    if as_of_ns > request.now_ns or request.now_ns - as_of_ns >= PF5_EVIDENCE_MAX_AGE_NS:
        return _deny(AdmissionReason.PF5_EVIDENCE_STALE, binding)
    if not financial_evidence["signature_verified"]:
        return _deny(AdmissionReason.PF5_SIGNATURE_UNVERIFIED, binding)
    if financial_evidence["calculator_version"] != PF5_CALCULATOR_VERSION:
        return _deny(AdmissionReason.PF5_CALCULATOR_UNBOUND, binding)
    if not all(
        financial_evidence[field]
        for field in (
            "complete",
            "pending_open_gross_proven",
            "negative_upnl_proven",
        )
    ):
        return _deny(AdmissionReason.PF5_EVIDENCE_REQUIRED, binding)

    return AdmissionDecision(
        status=AdmissionStatus.ALLOW,
        reason=AdmissionReason.ADMITTED_TO_NATIVE_RISK,
        entry_admitted=True,
        venue_dispatch=False,
        binding=binding,
    )


def evaluate_financial_admission(
    request: AdmissionRequest | Mapping[str, Any],
    proof: Mapping[str, Any],
) -> AdmissionDecision:
    """Evaluate the PF5.3 financial lineage proof after PF4.1 admission.

    Invalid requests and non-mapping proofs are denied without a binding.
    Once PF4.1 evaluates the request, its binding is retained. This pure
    gate never submits, cancels, or mutates venue state.
    """

    if isinstance(request, Mapping):
        try:
            request = AdmissionRequest.from_dict(request)
        except (TypeError, ValueError):
            return AdmissionDecision.deny_invalid_request()
    if not isinstance(request, AdmissionRequest) or not isinstance(proof, Mapping):
        return AdmissionDecision.deny_invalid_request()

    base = evaluate_account_bound_admission(request)
    if base.status is not AdmissionStatus.ALLOW:
        return base

    try:
        _validate_pf5_financial_proof(request, proof)
    except _PF5ValidationError as error:
        return _deny(error.reason, base.binding)

    return base


def _snapshot_proof(value: Any, depth: int = 0) -> Any:
    """Copy only the bounded JSON vocabulary used by a PF5 proof."""
    if depth > 5:
        raise ValueError("excess proof nesting")
    if type(value) is dict and all(type(key) is str for key in value):
        return {key: _snapshot_proof(item, depth + 1) for key, item in value.items()}
    if type(value) is list:
        return [_snapshot_proof(item, depth + 1) for item in value]
    if type(value) in (str, int, bool) or value is None:
        return value
    raise TypeError("expected plain proof data")


def _same_request_value(left, right, depth=0) -> bool:
    if type(left) is not type(right):
        return False
    if left is right:
        return True
    if type(left) in (bool, int, str):
        return left == right
    if depth >= 2 or not isinstance(left, Mapping):
        return False
    # Defensive copies are valid. Never equate True, 1 and 1.0.
    # A separate copy can have coherent storage but contradictory lookups.
    # Validate both views, carrying the two-level financial-identity bound.
    a = _checked_fields(left, depth=depth + 1)
    b = _checked_fields(right, depth=depth + 1)
    return a.keys() == b.keys() and all(
        _same_request_value(value, b[key], depth + 1) for key, value in a.items()
    )


def _checked_fields(value: Mapping, *, frozen=False, depth=0) -> dict:
    """Require a consistent snapshot before checking field sets or comparing values."""
    snapshot = dict(value)
    if (
        len(value) != len(snapshot) or tuple(value) != tuple(snapshot)
        or tuple(value.keys()) != tuple(snapshot)
        or any(type(key) is not str for key in snapshot)
    ):
        raise ValueError("inconsistent evidence keys")
    for key, (name, item), other in zip(snapshot, value.items(), value.values(), strict=True):
        if type(name) is not str or name != key:
            raise ValueError("inconsistent evidence field")
        for observed in (item, other, value[key]):
            if observed is not snapshot[key] and (
                frozen or not _same_request_value(snapshot[key], observed, depth)
            ):
                raise ValueError("inconsistent evidence values")
    return snapshot


def _frozen_host_values(value: object, checked: object) -> bool:
    # Compare against the bounded PF2.1 copy. It preserves scalar objects.
    if type(checked) is MappingProxyType:
        if type(value) is not MappingProxyType:
            return False
        fields = _checked_fields(value, frozen=True)
        return fields.keys() == checked.keys() and all(
            _frozen_host_values(fields[k], child) for k, child in checked.items()
        )
    if type(checked) is tuple:
        return type(value) is tuple and len(value) == len(checked) and all(
            _frozen_host_values(a, b) for a, b in zip(value, checked, strict=True)
        )
    return value is checked


def _calculator_request(request: object) -> AdmissionRequest:
    typed = type(request) is AdmissionRequest
    if typed:
        raw = {key: getattr(request, key) for key in _REQUEST_FIELDS}
    elif isinstance(request, Mapping):
        raw = _checked_fields(request)
    else:
        raise TypeError("expected admission evidence")

    def record(value):
        if typed and type(value) is not MappingProxyType:
            raise TypeError("expected frozen request evidence")
        if not isinstance(value, Mapping):
            raise TypeError("expected request fields")
        return _checked_fields(value)

    for name in ("durable_identity", "presented_identity", "durable_lease", "presented_lease",
                 "native_risk", "financial_evidence"):
        raw[name] = record(raw[name])
    evidence = raw["financial_evidence"]
    evidence["identity"] = record(evidence["identity"])
    return AdmissionRequest.from_dict(raw)


def _matches_disabled_host(
    host: object, request: AdmissionRequest, expected_source_identity_sha256: str | None,
) -> bool:
    """Compare declared PF2.1 configuration, not an attestation of a running host."""
    from dataclasses import asdict
    from hashlib import sha256
    import json

    from ntv4.runtime.native_host import AccountMode, HostMode, NativeHostConfig, NativeSourceIdentity

    try:
        if not (
            type(host) is NativeHostConfig and type(host.identity) is NativeSourceIdentity
            and host.mode is HostMode.LIVE and host.enable_live is False
            and host.credential_ref is None and host.native_risk_bypass is False
            and type(host.account_type) is str and type(host.account_mode) is AccountMode
            and type(host.instrument_ids) is tuple
        ):
            return False
        # Re-run the immutable configuration's validation without client construction.
        checked = replace(host, identity=replace(host.identity))
        if not _frozen_host_values(host.strategy_config, checked.strategy_config):
            return False
        evidence = request.financial_evidence
        if (
            checked.account_type != evidence["account_type"]
            or evidence["instrument_id"] not in checked.instrument_ids
            or not all(
                _launch_product_matches(checked.account_mode.value, {**evidence, "instrument_id": symbol})
                for symbol in checked.instrument_ids
            )
        ):
            return False
        source = checked.identity
        # File and import paths and the executable hash are outside the
        # shared lease fields. Use the independent onboarding identity pin.
        encoded = json.dumps(asdict(source), sort_keys=True, separators=(",", ":"))
        if (
            type(expected_source_identity_sha256) is not str
            or source.strategy_path == source.config_path
            or sha256(encoded.encode("ascii")).hexdigest() != expected_source_identity_sha256
        ):
            return False
        identity = {
            "account_uid": checked.account_uid, "account_mode": checked.account_mode.value,
            "credential_version": checked.credential_version,
            "strategy_id": source.strategy_id, "strategy_version": source.strategy_version,
            "config_id": source.config_id, "config_sha256": source.config_sha256,
            "source_commit": source.source_commit, "source_tree": source.source_tree,
            "livenode_id": checked.livenode_id, "deployment_id": checked.deployment_id,
            "deployment_digest": checked.deployment_digest, "accounting_epoch": checked.accounting_epoch,
            "desired_state_owner": checked.desired_state_owner,
            "fencing_generation": checked.fencing_generation,
        }
        return identity == request.durable_identity
    except Exception:  # Unreadable external evidence must never reach comparison.
        return False


def _complete_pin_record(value: object, schema: type) -> bool:
    """Require the declared fields, not per-instance dataclass metadata."""
    if type(value) is not schema:
        return False
    data = vars(value)
    return (
        type(data) is dict and all(type(key) is str for key in data)
        and data.keys() == {field.name for field in fields(schema)}
    )


def _matches_proposal(row: PendingIncrease, expected: PendingIncrease) -> bool:
    """PF5.2 validated the row. Compare the independent record without coercion."""
    for field in fields(type(row)):
        actual = getattr(row, field.name)
        intended = getattr(expected, field.name)
        if type(actual) is not type(intended):
            return False
        if type(actual) is Decimal:
            if actual.as_tuple() != intended.as_tuple():
                return False
        elif actual != intended:
            return False
    return True


def _plain_report_inputs(cut: object) -> bool:
    """Check operands PF5.2 reads before we can compare the returned report."""
    from nui.sdk.pnl_calculator import CalculatorInput, CapitalSnapshot, JournalFact, PositionMark, ValuationEvidence

    def observation(mark):
        return (
            type(mark) is ValuationEvidence and type(mark.generation) is str
            and type(mark.valuation_time_ms) is int and type(mark.observed_time_ms) is int
            and type(mark.price) is Decimal
        )

    return (
        type(cut) is CalculatorInput and type(cut.journal_watermark) is str
        and type(cut.source_generation) is str and type(cut.as_of_ms) is int
        and type(cut.valuation_max_age_ms) is int
        and type(cut.capital) is CapitalSnapshot and type(cut.capital.generation) is str
        and type(cut.capital.as_of_ms) is int
        and type(cut.capital.opening_capital) is Decimal and type(cut.capital.current_capital) is Decimal
        and type(cut.capital.margin_used) is Decimal
        and type(cut.journal_facts) is tuple and all(
            type(f) is JournalFact and type(f.identity) is str and type(f.component) is str
            and type(f.generation) is str and type(f.amount) is Decimal and type(f.event_time_ms) is int
            for f in cut.journal_facts
        )
        and type(cut.positions) is tuple and all(
            type(p) is PositionMark and type(p.identity) is str
            and type(p.quote_currency) is str and type(p.side) is str
            and type(p.quantity) is Decimal and type(p.entry_price) is Decimal and type(p.mark_price) is Decimal
            and observation(p.valuation) and (p.conversion is None or observation(p.conversion))
            for p in cut.positions
        )
    )


def _account_coverage(reconciliation, proof, host, pending):
    """Replay the independent account cut; never consume a caller's verdict."""
    from nui.manager.order_reconciler import evaluate_reconciliation_completeness

    try:
        cut = _snapshot_proof(reconciliation)
        if type(cut) is not dict or cut.keys() != {
            "pages", "account_inventory", "retry_counts", "observed_generation", "as_of_ns",
            "uncertain_items", "stale_streams", "dedupe_conflicts", "manual_activity", "external_activity",
        }:
            return False
        as_of_ns = _nonnegative_int(cut.pop("as_of_ns"), "reconciliation.as_of_ns")
        if as_of_ns != proof["as_of_ns"] or cut["observed_generation"] != proof["source_generation"]:
            return False
        identity = proof["identity"]
        result = evaluate_reconciliation_completeness(
            account_uid=identity["account_uid"], account_mode=identity["account_mode"],
            generation=proof["source_generation"], **cut,
        )
        if (
            result["account_coverage_complete"] is not True
            or result["external_activity"] or result["manual_activity"]
            or set(cut["account_inventory"]["selected_instruments"]) != set(host.instrument_ids)
        ):
            return False

        # This comparison covers one open leg. Complete pages for another
        # position, or a working order absent from gross, cannot clear it.
        reports = result["records_by_stream"]
        instrument = proof["projection"]["instrument_id"]
        orders = {proof["native_order"]["order_id"]}
        orders.update(row.native_id for row in pending if row.native_id is not None)
        fills = {event["native_event_id"] for event in proof["economic_events"] if event["kind"] == "FILL"}
        return (
            all(row["instrument_id"] == instrument for stream in ("orders", "fills", "positions", "protection")
                for row in reports[stream])
            and {row["identity"] for row in reports["orders"]} == orders
            and {row["identity"] for row in reports["fills"]} == fills
            and [row["identity"] for row in reports["positions"]] == [proof["position"]["position_id"]]
        )
    except (KeyError, TypeError, ValueError, RuntimeError):
        return False


def evaluate_calculator_bound_admission(
    request: AdmissionRequest | Mapping[str, Any],
    proof: Mapping[str, Any],
    *,
    account_uid: str,
    accounting_epoch: str,
    journal_root_sha256: str,
    base_asset: str,
    calculator_input: object,
    host_config: object = None,
    expected_source_identity_sha256: str | None = None,
    gross_evidence: dict[str, Any] | None = None,
    expected_proposal: PendingIncrease | None = None,
    reconciliation: dict[str, Any] | None = None,
) -> AdmissionDecision:
    """Cross-check a synthetic single-position proof against an independent cut.

    The caller supplies verified facts and their enclosing account, epoch
    and root. This does not authenticate those inputs or enable execution.
    """
    try:
        request = _calculator_request(request)
    except Exception:  # Fail closed even if an input mapping raises during snapshot.
        return AdmissionDecision.deny_invalid_request()
    decision = evaluate_account_bound_admission(request)
    if decision.status is not AdmissionStatus.ALLOW:
        return decision

    # Compare the same snapshot that passed the structural checks.
    try:
        snapshot = _snapshot_proof(proof)
        _validate_pf5_financial_proof(request, snapshot)
    except _PF5ValidationError as error:
        return _deny(error.reason, decision.binding)
    except (TypeError, ValueError, RuntimeError):
        return _deny(AdmissionReason.INVALID_REQUEST, decision.binding)

    if not _matches_disabled_host(host_config, request, expected_source_identity_sha256):
        return _deny(AdmissionReason.IDENTITY_MISMATCH, decision.binding)

    from nui.sdk.pnl_calculator import JournalFact, PositionMark, calculate_admission_values

    identity = snapshot["identity"]
    claimed = snapshot["projection"]
    mismatch = _deny(AdmissionReason.PF5_PROJECTION_NOT_TIED, decision.binding)
    if (
        type(account_uid) is not str or account_uid != identity["account_uid"]
        or type(accounting_epoch) is not str or accounting_epoch != identity["accounting_epoch"]
        or type(journal_root_sha256) is not str or journal_root_sha256 != claimed["journal_root_sha256"]
    ):
        return mismatch

    unbound = _deny(AdmissionReason.PF5_CALCULATOR_UNBOUND, decision.binding)
    try:
        if not _plain_report_inputs(calculator_input):
            return unbound
        # Admission requires unique facts. Do not ask PF5.2 to compare
        # duplicate rows (including economic roots) for report deduplication.
        facts = calculator_input.journal_facts
        if len({fact.identity for fact in facts}) != len(facts):
            return mismatch
        view = calculate_admission_values(calculator_input, strategy_id=identity["strategy_id"])
    except (ArithmeticError, AttributeError, TypeError, ValueError):
        return unbound
    report = view.projection
    if (
        report.calculator_id != claimed["calculator_id"]
        or report.calculator_version != claimed["calculator_version"]
        or report.source_generation != claimed["source_generation"]
        or report.journal_watermark != claimed["journal_watermark"]
        or report.as_of_ms * 1_000_000 != claimed["as_of_ns"]
    ):
        return mismatch
    positions = calculator_input.positions
    if len(positions) != 1:
        return mismatch
    # The six report values need not consume every link. Never invoke a
    # supplied object's equality; defer missing links until after report denials.
    position = positions[0]
    links = (
        (position.identity, snapshot["position"]["position_id"]),
        (getattr(position, "instrument_id", None), claimed["instrument_id"]),
        (getattr(position, "base_asset", None), base_asset),
        (position.quote_currency, "USDT"),
    )
    if (
        type(base_asset) is not str or position.conversion is not None
        or any(type(value) is str and value != wanted for value, wanted in links)
    ):
        return mismatch
    incomplete = any(type(value) is not str for value, _ in links)

    now = request.now_ns
    if now - calculator_input.capital.as_of_ms * 1_000_000 >= PF5_EVIDENCE_MAX_AGE_NS:
        return _deny(AdmissionReason.PF5_EVIDENCE_STALE, decision.binding)
    mark = positions[0].valuation
    if now > (mark.valuation_time_ms + calculator_input.valuation_max_age_ms) * 1_000_000:
        return _deny(AdmissionReason.PF5_EVIDENCE_STALE, decision.binding)

    # Bounded example: one realized component per fill, plus independent
    # commission and funding components. No synthetic balancing entries.
    components = {"FILL": "TRADE_REALIZED_PNL", "FEE": "COMMISSION", "FUNDING": "FUNDING"}
    expected = {
        event["journal_id"]: (event["native_event_id"], components[event["kind"]])
        for event in snapshot["economic_events"]
    }
    if len(facts) != len(expected):
        return mismatch
    for fact in facts:
        if fact.identity not in expected:
            return mismatch
        root, component = expected[fact.identity]
        for value, wanted in ((getattr(fact, "economic_root", None), root), (fact.component, component)):
            if type(value) is not str:
                incomplete = True
            elif value != wanted:
                return mismatch

    for key in PF5_REQUIRED_METRICS:
        metric = claimed["metrics"][key]
        if metric["value"] != view.values[key] or set(metric["source_ids"]) != expected.keys():
            return mismatch

    # Structural attestations and the six report values do not prove
    # that the proposed increase fits the account's current gross limit.
    from hashlib import sha256
    import json
    from nui.sdk.pnl_calculator import (
        CapitalSnapshot, EntitlementCheckpoint, GrossInventory, GrossLimits, NormalizedCollateral,
        CalculatorInput, PendingIncrease, PolicyCut, ValuationEvidence, calculate_gross_exposure,
    )

    unavailable = _deny(AdmissionReason.PF5_CAPITAL_EVIDENCE_INCOMPLETE, decision.binding)
    if (
        incomplete or not _complete_pin_record(position, PositionMark)
        or not all(_complete_pin_record(fact, JournalFact) for fact in facts)
        or type(gross_evidence) is not dict or any(type(k) is not str for k in gross_evidence)
    ):
        return unavailable
    evidence = gross_evidence.copy()
    if set(evidence) != {
        "expected", "collateral", "limits", "pending", "proposed_client_id",
        "inventory_complete", "expected_collateral_sha256", "expected_limits_sha256",
        "expected_exposure_sha256",
    }:
        return unavailable
    try:
        # PF5.2 rejects expired rows as invalid input. Check ages first so
        # expiry at the cut and expiry before the decision agree.
        funds, pending = evidence["collateral"], evidence["pending"]
        # Validate all three pin inputs before PF5.2 serializes them. Even
        # equal cuts can be distinct objects with different field metadata.
        limits = evidence["limits"]
        if not (
            _complete_pin_record(calculator_input, CalculatorInput)
            and _complete_pin_record(calculator_input.capital, CapitalSnapshot)
            and _complete_pin_record(evidence["expected"], PolicyCut)
            and _complete_pin_record(funds, NormalizedCollateral)
            and _complete_pin_record(funds.cut, PolicyCut)
            and _complete_pin_record(limits, GrossLimits)
            and _complete_pin_record(limits.checkpoint, EntitlementCheckpoint)
            and _complete_pin_record(limits.checkpoint.cut, PolicyCut)
            and _complete_pin_record(mark, ValuationEvidence)
            and type(pending) is tuple
            and all(_complete_pin_record(row, PendingIncrease) for row in pending)
        ):
            return unavailable
        # A matching pin covers bytes, not constructor invariants. Rebuild the
        # validated input bottom-up; never repair or normalize supplied evidence.
        capital = calculator_input.capital
        if not all(type(value) is str for value in (
            capital.source_identity, capital.payload_hash, mark.source_identity, mark.payload_hash,
            *(fact.source_payload_hash for fact in facts),
        )):
            return unavailable
        replace(
            calculator_input,
            capital=replace(capital),
            journal_facts=tuple(replace(fact) for fact in facts),
            positions=(replace(position, valuation=replace(mark)),),
        )
        times = [mark.valuation_time_ms, funds.observed_ms]
        times.extend(row.observed_ms for row in pending)
        if any(type(t) is not int or not 0 <= t <= report.as_of_ms for t in times):
            return unavailable
        if any(now - t * 1_000_000 >= PF5_EVIDENCE_MAX_AGE_NS for t in times):
            return _deny(AdmissionReason.PF5_EVIDENCE_STALE, decision.binding)
        comparison = calculate_gross_exposure(calculator_input, **evidence)
        if not _complete_pin_record(expected_proposal, PendingIncrease):
            return unavailable
        # Compare the selected client, not just any matching pending order.
        # Require every replay of that client to preserve Decimal precision.
        for row in pending:
            if row.client_id == evidence["proposed_client_id"] and not _matches_proposal(row, expected_proposal):
                return mismatch
        cut = evidence["expected"]
        product = request.financial_evidence["account_type"]
        instrument = claimed["instrument_id"]
        scope = dict(identity=dict(request.durable_identity), account_type=product, instrument_id=instrument)
        raw = json.dumps(scope, sort_keys=True, separators=(",", ":")).encode("ascii")
        if (
            product != "USDT_FUTURES" or cut.execution_identity_sha256 != sha256(raw).hexdigest()
            or cut.account_uid != account_uid or cut.accounting_epoch != accounting_epoch
            or cut.strategy_id != identity["strategy_id"] or cut.journal_root_sha256 != journal_root_sha256
            or any(row.instrument_id != instrument or row.native_id == snapshot["native_order"]["order_id"]
                   for row in evidence["pending"])
        ):
            return mismatch
    except (ArithmeticError, AttributeError, TypeError, ValueError):
        return unavailable

    inventory = GrossInventory(
        cut, positions, calculator_input.valuation_max_age_ms, evidence["pending"],
        evidence["proposed_client_id"], evidence["inventory_complete"],
    )
    binding = replace(decision.binding, gross_exposure=comparison, gross_inventory=inventory)
    if not comparison.within_ceiling:
        return _deny(AdmissionReason.PF5_GROSS_LIMIT_EXCEEDED, binding)
    if not _account_coverage(reconciliation, snapshot, host_config, pending):
        return _deny(AdmissionReason.RECONCILIATION_INCOMPLETE, binding)
    return replace(decision, binding=binding)

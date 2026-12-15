"""Pure, disabled-by-default PF4.1 account-bound admission seam.

This module evaluates evidence immediately before a future native submission
caller. It never creates a lease, opens a database connection, contacts a
venue, submits an order, or performs accounting calculations. NautilusTrader
remains the only execution and native-risk authority.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
import re
from types import MappingProxyType
from typing import Any


SCHEMA_VERSION = "nt-v4-pf4-account-admission/v1"
DEFAULT_ADMISSION_ENABLED = False
PF5_EVIDENCE_MAX_AGE_NS = 30_000_000_000
PF5_CALCULATOR_VERSION = "nt-v4-pnl/v1"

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
        "identity",
        "accounting_epoch",
        "as_of_ns",
        "journal_root_sha256",
        "signature_ref_sha256",
        "signature_key_version",
        "signature_verified",
        "calculator_version",
        "complete",
        "pending_open_gross_proven",
        "negative_upnl_proven",
    }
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
    if type(value) is not str or not value or value != value.strip():
        raise ValueError(f"{name} must be a non-empty trimmed string")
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
    if pattern.fullmatch(value) is None:
        raise ValueError(f"{name} must be a lowercase hexadecimal digest")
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
    evidence = _require_exact_mapping(
        raw, _FINANCIAL_EVIDENCE_FIELDS, "financial_evidence"
    )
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
        financial_evidence["identity"] != request.durable_identity
        or financial_evidence["accounting_epoch"]
        != request.durable_identity["accounting_epoch"]
    ):
        return _deny(AdmissionReason.PF5_EVIDENCE_MISMATCH, binding)
    as_of_ns = financial_evidence["as_of_ns"]
    if as_of_ns > request.now_ns or request.now_ns - as_of_ns > PF5_EVIDENCE_MAX_AGE_NS:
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

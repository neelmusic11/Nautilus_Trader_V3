"""Crash-safe, capability-confined publication of validation generations."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
import errno
import fcntl
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import stat
from collections.abc import Iterator, Mapping
from typing import Callable
import weakref

from .acquisition import StagingArtifactStore, StoredArtifactReference
from .canonical import (
    canonical_json_bytes,
    load_json_strict,
    require_canonical_utc_timestamp,
    require_sha256,
    require_u64_string,
    validate_json_count,
)
from .coverage import (
    CanonicalObservationEvidence,
    CoverageResult,
    IdenticalOverlapEvidence,
    INHERITED_MINIMUM_FREE_AFTER_BYTES,
    expected_slot_bounds,
)
from .dataset import DatasetContentIdentity
from .normalization import NORMALIZED_BAR_SCHEMA_VERSION
from .registry import ReviewedRegistry, SourceLock, validate_registry_id
from .window import (
    ResolvedWindow,
    WindowMode,
    shift_canonical_utc_calendar_months,
)


REQUEST_LOCK_SCHEMA_VERSION = "nt-v4-validation-request-lock/v1"
GENERATION_SCHEMA_VERSION = "nt-v4-validation-generation/v1"
ARTIFACT_INVENTORY_SCHEMA_VERSION = "nt-v4-validation-artifact-inventory/v1"
CATALOG_INVENTORY_SCHEMA_VERSION = "nt-v4-validation-catalog-inventory/v1"
TRACE_MANIFEST_SCHEMA_VERSION = "nt-v4-validation-trace-manifest/v1"
RECEIPT_SCHEMA_VERSION = "nt-v4-validation-receipt/v1"

_REQUEST_LOCK_FIELDS = frozenset(
    {
        "schema_version",
        "strategy_adapter_id",
        "provider_adapter_id",
        "source_binding_id",
        "data_requirements_id",
        "resolved_window",
        "settle_policy",
        "acquisition_policy_ref",
        "normalization_schema_version",
    }
)
_COMMIT_FIELDS = frozenset(
    {
        "schema_version",
        "request_lock_id",
        "dataset_content_id",
        "run_id",
        "receipt",
        "catalog_inventory",
        "trace_manifest",
        "artifact_inventory",
    }
)
_FIXED_DIRECTORIES = ("raw", "rest", "catalog", "receipt", "trace")
_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class RequestLockContendedError(RuntimeError):
    """Another writer currently owns the same logical request."""


class PublicationIntegrityError(RuntimeError):
    """Published or finalized bytes do not match their bound hashes."""


_STORAGE_PHASE_COMPONENT = {
    "after_acquisition": "source",
    "after_catalog": "retained_market",
    "during_trace": "trace",
    "before_publication": "fixed",
    "after_publication": None,
}
_STORAGE_PHASE_ORDER = tuple(_STORAGE_PHASE_COMPONENT)
_STORAGE_MATERIALIZED_COMPONENTS = {
    "after_acquisition": frozenset({"source"}),
    "after_catalog": frozenset({"source", "retained_market"}),
    "during_trace": frozenset({"source", "retained_market", "trace"}),
    "before_publication": frozenset(
        {"fixed", "margin_reserve", "retained_market", "source", "trace"}
    ),
    "after_publication": frozenset(
        {"fixed", "margin_reserve", "retained_market", "source", "trace"}
    ),
}


def _storage_bytes(value: object, label: str, *, positive: bool = False) -> int:
    if type(value) is not int:
        raise TypeError(f"{label} must be an exact integer")
    if value < 0 or (positive and value == 0):
        qualifier = "positive" if positive else "nonnegative"
        raise ValueError(f"{label} must be {qualifier}")
    if value > (1 << 64) - 1:
        raise OverflowError(f"{label} exceeds unsigned 64-bit range")
    return value


def _document_u64(value: object, label: str) -> int:
    if type(value) is not str:
        raise TypeError(f"{label} must be a canonical integer string")
    return int(require_u64_string(value))


@dataclass(frozen=True)
class StoragePhaseMeasurement:
    phase: str
    actual_component_bytes: tuple[tuple[str, int], ...]
    current_free_bytes: int
    projected_working_bytes: int
    projected_headroom_bytes: int
    measured_headroom_bytes: int
    effective_headroom_bytes: int
    generation_bytes: int | None

    def to_dict(self) -> dict[str, object]:
        return {
            "phase": self.phase,
            "actual_component_bytes": {
                name: str(value) for name, value in self.actual_component_bytes
            },
            "current_free_bytes": str(self.current_free_bytes),
            "projected_working_bytes": str(self.projected_working_bytes),
            "projected_headroom_bytes": str(self.projected_headroom_bytes),
            "measured_headroom_bytes": str(self.measured_headroom_bytes),
            "effective_headroom_bytes": str(self.effective_headroom_bytes),
            "generation_bytes": (
                None if self.generation_bytes is None else str(self.generation_bytes)
            ),
        }


@dataclass(frozen=True)
class StoragePhaseLedger:
    """Immutable, identity-bound replacement ledger for exact phase bytes."""

    preflight_result_sha256: str
    source_identity_sha256: str
    data_identity_sha256: str
    initial_free_bytes: int
    minimum_free_after_bytes: int
    initial_components: tuple[tuple[str, int], ...]
    initial_working_bytes: int
    projected_components: tuple[tuple[str, int], ...]
    projected_working_bytes: int
    projected_headroom_bytes: int
    measured_headroom_bytes: int
    effective_headroom_bytes: int
    measurements: tuple[StoragePhaseMeasurement, ...]
    rename_occupancy_bytes: int | None
    complete: bool

    @classmethod
    def from_preflight(
        cls,
        preflight: dict[str, object],
        *,
        result_sha256: str,
        source_identity_sha256: str,
        data_identity_sha256: str,
    ) -> StoragePhaseLedger:
        if type(preflight) is not dict:
            raise TypeError("disk preflight must be an exact object")
        snapshot = load_json_strict(canonical_json_bytes(preflight))
        if type(snapshot) is not dict:
            raise AssertionError("disk preflight snapshot changed type")
        result_digest = require_sha256(
            result_sha256,
            field_name="preflight result SHA-256",
        )
        if _sha256(canonical_json_bytes(snapshot)) != result_digest:
            raise PublicationIntegrityError("preflight result hash mismatch")
        source_digest = require_sha256(
            source_identity_sha256,
            field_name="source identity SHA-256",
        )
        data_digest = require_sha256(
            data_identity_sha256,
            field_name="data identity SHA-256",
        )
        if snapshot.get("schema_version") != "nt-v4-validation-disk-preflight/v2":
            raise ValueError("storage phase ledger requires disk preflight v2")
        if snapshot.get("formula_id") != "nt-v4-evidence-storage-formula/v1":
            raise ValueError("storage phase ledger formula identity mismatch")
        if snapshot.get("status") != "pass":
            raise ValueError("storage phase ledger requires a passing preflight")
        source = _document_u64(snapshot.get("exact_source_bytes"), "source bytes")
        retained = _document_u64(
            snapshot.get("retained_market_state_bytes"),
            "retained market bytes",
        )
        trace = _document_u64(snapshot.get("trace_bytes"), "trace bytes")
        fixed = _document_u64(
            snapshot.get("fixed_metadata_and_comparison_bytes"),
            "fixed evidence bytes",
        )
        variable = _document_u64(snapshot.get("variable_bytes"), "variable bytes")
        margin_adjusted = _document_u64(
            snapshot.get("margin_adjusted_variable_bytes"),
            "margin-adjusted bytes",
        )
        working = _document_u64(snapshot.get("working_bytes"), "working bytes")
        current_free = _document_u64(
            snapshot.get("current_free_bytes"),
            "current free bytes",
        )
        floor = _document_u64(
            snapshot.get("minimum_free_after_bytes"),
            "minimum free after bytes",
        )
        if floor < INHERITED_MINIMUM_FREE_AFTER_BYTES:
            raise ValueError("storage phase ledger cannot lower the inherited floor")
        if margin_adjusted < variable:
            raise ValueError("preflight margin arithmetic is inconsistent")
        margin_reserve = margin_adjusted - variable
        components = (
            ("fixed", fixed),
            ("margin_reserve", margin_reserve),
            ("retained_market", retained),
            ("source", source),
            ("trace", trace),
        )
        if sum(value for _, value in components) != working:
            raise ValueError("preflight component arithmetic is inconsistent")
        if current_free < working + floor:
            raise ValueError("preflight no longer preserves the inherited floor")
        headroom = current_free - working - floor
        return cls(
            preflight_result_sha256=result_digest,
            source_identity_sha256=source_digest,
            data_identity_sha256=data_digest,
            initial_free_bytes=current_free,
            minimum_free_after_bytes=floor,
            initial_components=components,
            initial_working_bytes=working,
            projected_components=components,
            projected_working_bytes=working,
            projected_headroom_bytes=headroom,
            measured_headroom_bytes=headroom,
            effective_headroom_bytes=headroom,
            measurements=(),
            rename_occupancy_bytes=None,
            complete=False,
        )

    @classmethod
    def from_dict(cls, value: object) -> StoragePhaseLedger:
        """Rebuild a ledger by replaying every identity-bound measurement."""

        if type(value) is not dict:
            raise TypeError("storage phase ledger must be an exact object")
        snapshot = load_json_strict(canonical_json_bytes(value))
        if type(snapshot) is not dict:
            raise AssertionError("storage phase ledger snapshot changed type")
        fields = {
            "schema_version",
            "preflight_result_sha256",
            "source_identity_sha256",
            "data_identity_sha256",
            "initial_free_bytes",
            "minimum_free_after_bytes",
            "initial_component_bytes",
            "initial_working_bytes",
            "projected_component_bytes",
            "projected_working_bytes",
            "projected_headroom_bytes",
            "measured_headroom_bytes",
            "effective_headroom_bytes",
            "measurements",
            "rename_occupancy_model",
            "rename_occupancy_bytes",
            "complete",
        }
        if set(snapshot) != fields:
            raise ValueError("storage phase ledger field shape mismatch")
        if snapshot["schema_version"] != "nt-v4-storage-phase-ledger/v1":
            raise ValueError("storage phase ledger schema mismatch")
        if snapshot["rename_occupancy_model"] != "same_device_atomic_rename_once":
            raise ValueError("storage phase ledger rename model mismatch")
        if type(snapshot["complete"]) is not bool:
            raise TypeError("storage phase ledger complete must be an exact boolean")
        component_names = {
            "fixed",
            "margin_reserve",
            "retained_market",
            "source",
            "trace",
        }

        def components(field_name: str) -> tuple[tuple[str, int], ...]:
            raw = snapshot[field_name]
            if type(raw) is not dict or set(raw) != component_names:
                raise ValueError(f"storage phase ledger {field_name} shape mismatch")
            return tuple(
                sorted(
                    (
                        name,
                        _document_u64(raw[name], f"{field_name}.{name}"),
                    )
                    for name in component_names
                )
            )

        initial_components = components("initial_component_bytes")
        initial_working = _document_u64(
            snapshot["initial_working_bytes"],
            "initial working bytes",
        )
        if sum(amount for _, amount in initial_components) != initial_working:
            raise ValueError("storage phase ledger initial arithmetic mismatch")
        initial_free = _document_u64(
            snapshot["initial_free_bytes"],
            "initial free bytes",
        )
        floor = _document_u64(
            snapshot["minimum_free_after_bytes"],
            "minimum free after bytes",
        )
        if (
            floor < INHERITED_MINIMUM_FREE_AFTER_BYTES
            or initial_free < initial_working + floor
        ):
            raise ValueError("storage phase ledger initial floor mismatch")
        initial_headroom = initial_free - initial_working - floor
        ledger = cls(
            preflight_result_sha256=require_sha256(
                snapshot["preflight_result_sha256"],
                field_name="preflight result SHA-256",
            ),
            source_identity_sha256=require_sha256(
                snapshot["source_identity_sha256"],
                field_name="source identity SHA-256",
            ),
            data_identity_sha256=require_sha256(
                snapshot["data_identity_sha256"],
                field_name="data identity SHA-256",
            ),
            initial_free_bytes=initial_free,
            minimum_free_after_bytes=floor,
            initial_components=initial_components,
            initial_working_bytes=initial_working,
            projected_components=initial_components,
            projected_working_bytes=initial_working,
            projected_headroom_bytes=initial_headroom,
            measured_headroom_bytes=initial_headroom,
            effective_headroom_bytes=initial_headroom,
            measurements=(),
            rename_occupancy_bytes=None,
            complete=False,
        )
        raw_measurements = snapshot["measurements"]
        if type(raw_measurements) is not list:
            raise TypeError("storage phase ledger measurements must be an exact list")
        measurement_fields = {
            "phase",
            "actual_component_bytes",
            "current_free_bytes",
            "projected_working_bytes",
            "projected_headroom_bytes",
            "measured_headroom_bytes",
            "effective_headroom_bytes",
            "generation_bytes",
        }
        for index, raw in enumerate(raw_measurements):
            if type(raw) is not dict or set(raw) != measurement_fields:
                raise ValueError(
                    f"storage phase ledger measurement[{index}] shape mismatch"
                )
            actual_raw = raw["actual_component_bytes"]
            if type(actual_raw) is not dict:
                raise TypeError("storage phase actual bytes must be an exact object")
            actual = {
                name: _document_u64(amount, f"actual {name} bytes")
                for name, amount in actual_raw.items()
            }
            generation_raw = raw["generation_bytes"]
            generation = (
                None
                if generation_raw is None
                else _document_u64(generation_raw, "generation bytes")
            )
            ledger = ledger.advance(
                phase=raw["phase"],
                actual_component_bytes=actual,
                source_identity_sha256=ledger.source_identity_sha256,
                data_identity_sha256=ledger.data_identity_sha256,
                current_free_bytes=_document_u64(
                    raw["current_free_bytes"],
                    "measurement current free bytes",
                ),
                generation_bytes=generation,
            )
            if ledger.measurements[-1].to_dict() != raw:
                raise ValueError(
                    f"storage phase ledger measurement[{index}] arithmetic mismatch"
                )
        if ledger.to_dict() != snapshot:
            raise ValueError("storage phase ledger terminal state mismatch")
        return ledger

    def check_trace_boundary(self, *, current_free_bytes: int) -> int:
        current = _storage_bytes(current_free_bytes, "current free bytes")
        if current < self.minimum_free_after_bytes:
            raise RuntimeError("trace boundary would cross the inherited disk floor")
        return current - self.minimum_free_after_bytes

    def advance(
        self,
        *,
        phase: str,
        actual_component_bytes: Mapping[str, int],
        source_identity_sha256: str,
        data_identity_sha256: str,
        current_free_bytes: int,
        generation_bytes: int | None = None,
    ) -> StoragePhaseLedger:
        if self.complete:
            raise RuntimeError("storage phase ledger is already complete")
        expected_phase = _STORAGE_PHASE_ORDER[len(self.measurements)]
        if phase != expected_phase:
            raise ValueError(
                f"storage phase order mismatch: expected {expected_phase}, got {phase}"
            )
        if (
            require_sha256(
                source_identity_sha256,
                field_name="source identity SHA-256",
            )
            != self.source_identity_sha256
            or require_sha256(
                data_identity_sha256,
                field_name="data identity SHA-256",
            )
            != self.data_identity_sha256
        ):
            raise ValueError("source or data identity changed during byte replacement")
        if type(actual_component_bytes) is not dict or any(
            type(key) is not str for key in actual_component_bytes
        ):
            raise TypeError("actual component bytes must be an exact mapping")
        component_name = _STORAGE_PHASE_COMPONENT[phase]
        expected_fields = set() if component_name is None else {component_name}
        if set(actual_component_bytes) != expected_fields:
            raise ValueError("actual component byte fields do not match the phase")
        actual_items = tuple(
            (name, _storage_bytes(value, f"actual {name} bytes"))
            for name, value in sorted(actual_component_bytes.items())
        )
        components = dict(self.projected_components)
        working = self.projected_working_bytes
        if component_name is not None:
            actual_value = dict(actual_items)[component_name]
            projected_value = components[component_name]
            working = working - projected_value + actual_value
            components[component_name] = actual_value
        if phase == "before_publication":
            working -= components["margin_reserve"]
            components["margin_reserve"] = 0
        current = _storage_bytes(current_free_bytes, "current free bytes")
        materialized = _STORAGE_MATERIALIZED_COMPONENTS[phase]
        remaining = sum(
            value for name, value in components.items() if name not in materialized
        )
        if current < self.minimum_free_after_bytes + remaining:
            raise RuntimeError(
                f"{phase} measurement cannot preserve the inherited disk floor "
                "after remaining projected work"
            )
        if self.initial_free_bytes < working + self.minimum_free_after_bytes:
            raise RuntimeError(f"{phase} replacement exhausts projected disk headroom")
        projected_headroom = (
            self.initial_free_bytes - working - self.minimum_free_after_bytes
        )
        measured_headroom = current - self.minimum_free_after_bytes - remaining
        effective_headroom = min(projected_headroom, measured_headroom)
        rename_occupancy = self.rename_occupancy_bytes
        selected_generation: int | None = None
        if phase == "before_publication":
            selected_generation = _storage_bytes(
                generation_bytes,
                "staging generation bytes",
                positive=True,
            )
            if selected_generation != working:
                raise ValueError(
                    "before-publication inventory differs from accounted working bytes"
                )
            rename_occupancy = selected_generation
        elif phase == "after_publication":
            selected_generation = _storage_bytes(
                generation_bytes,
                "final generation bytes",
                positive=True,
            )
            if rename_occupancy is None or selected_generation != rename_occupancy:
                raise PublicationIntegrityError(
                    "atomic rename changed generation occupancy or charged a copy"
                )
        elif generation_bytes is not None:
            raise ValueError("generation_bytes is allowed only at publication gates")
        measurement = StoragePhaseMeasurement(
            phase=phase,
            actual_component_bytes=actual_items,
            current_free_bytes=current,
            projected_working_bytes=working,
            projected_headroom_bytes=projected_headroom,
            measured_headroom_bytes=measured_headroom,
            effective_headroom_bytes=effective_headroom,
            generation_bytes=selected_generation,
        )
        return StoragePhaseLedger(
            preflight_result_sha256=self.preflight_result_sha256,
            source_identity_sha256=self.source_identity_sha256,
            data_identity_sha256=self.data_identity_sha256,
            initial_free_bytes=self.initial_free_bytes,
            minimum_free_after_bytes=self.minimum_free_after_bytes,
            initial_components=self.initial_components,
            initial_working_bytes=self.initial_working_bytes,
            projected_components=tuple(sorted(components.items())),
            projected_working_bytes=working,
            projected_headroom_bytes=projected_headroom,
            measured_headroom_bytes=measured_headroom,
            effective_headroom_bytes=effective_headroom,
            measurements=self.measurements + (measurement,),
            rename_occupancy_bytes=rename_occupancy,
            complete=phase == "after_publication",
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": "nt-v4-storage-phase-ledger/v1",
            "preflight_result_sha256": self.preflight_result_sha256,
            "source_identity_sha256": self.source_identity_sha256,
            "data_identity_sha256": self.data_identity_sha256,
            "initial_free_bytes": str(self.initial_free_bytes),
            "minimum_free_after_bytes": str(self.minimum_free_after_bytes),
            "initial_component_bytes": {
                name: str(value) for name, value in self.initial_components
            },
            "initial_working_bytes": str(self.initial_working_bytes),
            "projected_component_bytes": {
                name: str(value) for name, value in self.projected_components
            },
            "projected_working_bytes": str(self.projected_working_bytes),
            "projected_headroom_bytes": str(self.projected_headroom_bytes),
            "measured_headroom_bytes": str(self.measured_headroom_bytes),
            "effective_headroom_bytes": str(self.effective_headroom_bytes),
            "measurements": [item.to_dict() for item in self.measurements],
            "rename_occupancy_model": "same_device_atomic_rename_once",
            "rename_occupancy_bytes": (
                None
                if self.rename_occupancy_bytes is None
                else str(self.rename_occupancy_bytes)
            ),
            "complete": self.complete,
        }


_PILOT_COMMANDS = (
    "preflight",
    "acquire",
    "verify",
    "catalog",
    "simulate",
    "comparison",
)
_PILOT_MANIFESTS = frozenset(
    {"acquisition", "catalog", "comparison", "simulation", "trace", "verification"}
)
_PILOT_RECEIPT_FIELDS = {
    "schema_version",
    "status",
    "data_classification",
    "window",
    "requirements",
    "universe",
    "preflight",
    "output_manifests",
    "commands",
    "external_p1y_qualified",
    "external_qualification_complete",
    "release_eligible",
}


def _validate_six_month_window(value: object) -> dict[str, object]:
    if type(value) is not dict or set(value) not in (
        {"start_utc", "end_exclusive_utc"},
        {"start_utc", "end_exclusive_utc", "sha256"},
    ):
        raise ValueError("pilot window field shape mismatch")
    start_text = require_canonical_utc_timestamp(value["start_utc"])
    end_text = require_canonical_utc_timestamp(value["end_exclusive_utc"])
    if start_text != shift_canonical_utc_calendar_months(end_text, -6):
        raise ValueError(
            "pilot window endpoints must be exactly six calendar months apart"
        )
    unsigned = {
        "start_utc": start_text,
        "end_exclusive_utc": end_text,
    }
    digest = _sha256(canonical_json_bytes(unsigned))
    if (
        "sha256" in value
        and require_sha256(
            value["sha256"],
            field_name="pilot window SHA-256",
        )
        != digest
    ):
        raise ValueError("pilot window hash mismatch")
    return {**unsigned, "sha256": digest}


def validate_pilot_only_receipt(value: object) -> dict[str, object]:
    """Validate the non-qualification receipt emitted by a six-month pilot."""

    receipt = _validate_document_object(value, label="pilot-only receipt")
    if set(receipt) != _PILOT_RECEIPT_FIELDS:
        raise ValueError("pilot-only receipt field shape mismatch")
    if receipt["schema_version"] != "nt-v4-m2b-pilot-only-receipt/v1":
        raise ValueError("pilot-only receipt schema mismatch")
    if receipt["status"] != "pilot_only":
        raise ValueError("pilot receipt status must be exactly pilot_only")
    if receipt["data_classification"] != "external_public_six_month_pilot":
        raise ValueError("pilot data classification mismatch")
    window = _validate_six_month_window(receipt["window"])

    requirements = receipt["requirements"]
    if type(requirements) is not dict or set(requirements) != {
        "complete",
        "data_requirements_id",
        "stream_count",
    }:
        raise ValueError("pilot requirements field shape mismatch")
    require_sha256(
        requirements["data_requirements_id"],
        field_name="pilot data requirements ID",
    )
    if requirements["complete"] is not True:
        raise ValueError("pilot requirements must be complete")
    if (
        type(requirements["stream_count"]) is not int
        or validate_json_count(requirements["stream_count"]) <= 0
    ):
        raise ValueError("pilot requirements stream count must be positive")

    universe = receipt["universe"]
    if type(universe) is not dict or set(universe) != {
        "complete",
        "count",
        "sha256",
    }:
        raise ValueError("pilot universe field shape mismatch")
    require_sha256(universe["sha256"], field_name="pilot universe SHA-256")
    if universe["complete"] is not True:
        raise ValueError("pilot universe must be complete")
    if (
        type(universe["count"]) is not int
        or validate_json_count(universe["count"]) <= 0
    ):
        raise ValueError("pilot universe count must be positive")

    preflight = receipt["preflight"]
    if type(preflight) is not dict or set(preflight) != {
        "formula_id",
        "profile_canonical_sha256",
        "profile_id",
        "result_sha256",
    }:
        raise ValueError("pilot preflight field shape mismatch")
    if preflight["formula_id"] != "nt-v4-evidence-storage-formula/v1":
        raise ValueError("pilot preflight formula mismatch")
    if type(preflight["profile_id"]) is not str or not preflight["profile_id"]:
        raise ValueError("pilot preflight profile ID is invalid")
    require_sha256(
        preflight["profile_canonical_sha256"],
        field_name="pilot profile SHA-256",
    )
    require_sha256(
        preflight["result_sha256"],
        field_name="pilot preflight result SHA-256",
    )

    manifests = receipt["output_manifests"]
    if type(manifests) is not dict or set(manifests) != _PILOT_MANIFESTS:
        raise ValueError("pilot output manifests are incomplete")
    for name, digest in manifests.items():
        require_sha256(digest, field_name=f"pilot {name} manifest SHA-256")
    if receipt["commands"] != list(_PILOT_COMMANDS):
        raise ValueError("pilot commands exceed the allowed phase set or order")
    for field_name in (
        "external_p1y_qualified",
        "external_qualification_complete",
        "release_eligible",
    ):
        if receipt[field_name] is not False:
            raise ValueError(f"pilot {field_name} must remain false")
    receipt["window"] = window
    return receipt


def create_pilot_only_receipt(
    *,
    window: dict[str, object],
    requirements: dict[str, object],
    universe: dict[str, object],
    preflight: dict[str, object],
    output_manifests: dict[str, object],
    commands: tuple[str, ...],
) -> dict[str, object]:
    """Create a strict pilot receipt that cannot represent P1Y qualification."""

    if type(commands) is not tuple:
        raise TypeError("pilot commands must be an exact tuple")
    receipt = {
        "schema_version": "nt-v4-m2b-pilot-only-receipt/v1",
        "status": "pilot_only",
        "data_classification": "external_public_six_month_pilot",
        "window": _validate_six_month_window(window),
        "requirements": requirements,
        "universe": universe,
        "preflight": preflight,
        "output_manifests": output_manifests,
        "commands": list(commands),
        "external_p1y_qualified": False,
        "external_qualification_complete": False,
        "release_eligible": False,
    }
    return validate_pilot_only_receipt(receipt)


def _literal_id(schema_version: str, document: object) -> str:
    return hashlib.sha256(
        schema_version.encode("ascii") + b"\0" + canonical_json_bytes(document)
    ).hexdigest()


def _sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _slot_set_sha256(open_ns: Iterator[str]) -> str:
    digest = hashlib.sha256(b"nt-v4-validation-slot-set/v1\0")
    for value in open_ns:
        require_u64_string(value)
        digest.update(value.encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _validate_document_object(document: object, *, label: str) -> dict[str, object]:
    if type(document) is not dict:
        raise TypeError(f"{label} must be an exact object")
    parsed = load_json_strict(canonical_json_bytes(document))
    if type(parsed) is not dict:
        raise AssertionError("canonical object changed type")
    return parsed


@dataclass(frozen=True)
class RequestLock:
    _document_bytes: bytes
    request_lock_id: str

    @property
    def document(self) -> dict[str, object]:
        parsed = load_json_strict(self._document_bytes)
        if type(parsed) is not dict:
            raise AssertionError("validated request lock changed type")
        return parsed


def create_request_lock(document: dict[str, object]) -> RequestLock:
    """Validate and identify the fixed provider-neutral request-lock document."""

    parsed = _validate_document_object(document, label="request lock")
    fields = frozenset(parsed)
    if fields != _REQUEST_LOCK_FIELDS:
        unknown = sorted(fields - _REQUEST_LOCK_FIELDS)
        missing = sorted(_REQUEST_LOCK_FIELDS - fields)
        raise ValueError(
            f"request lock unknown fields={unknown}; missing fields={missing}"
        )
    if parsed["schema_version"] != REQUEST_LOCK_SCHEMA_VERSION:
        raise ValueError("request lock schema version mismatch")
    for field_name in (
        "strategy_adapter_id",
        "provider_adapter_id",
        "acquisition_policy_ref",
    ):
        value = parsed[field_name]
        if type(value) is not str:
            raise TypeError(f"{field_name} must be an exact string")
        validate_registry_id(value)
    for field_name in ("source_binding_id", "normalization_schema_version"):
        value = parsed[field_name]
        if type(value) is not str or not value:
            raise ValueError(f"{field_name} must be a nonempty exact string")
    if parsed["normalization_schema_version"] != NORMALIZED_BAR_SCHEMA_VERSION:
        raise ValueError("request lock normalization schema mismatch")
    require_sha256(parsed["data_requirements_id"], field_name="data_requirements_id")
    window_document = parsed["resolved_window"]
    if type(window_document) is not dict:
        raise TypeError("resolved_window must be an exact object")
    if set(window_document) != {
        "schema_version",
        "mode",
        "start_utc",
        "end_exclusive_utc",
        "start_ns",
        "end_exclusive_ns",
        "resolution_time_utc",
        "resolution_time_ns",
        "settle_buffer_seconds",
        "settled_through_ns",
        "cutoff_alignment_ns",
        "lookback",
    }:
        raise ValueError("resolved_window field shape mismatch")
    try:
        mode = WindowMode(window_document["mode"])
        window = ResolvedWindow(
            schema_version=window_document["schema_version"],
            mode=mode,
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
    except (TypeError, ValueError) as exc:
        raise ValueError("resolved_window is invalid") from exc
    if window.to_dict() != window_document:
        raise ValueError("resolved_window is not the exact canonical document")
    settle_policy = parsed["settle_policy"]
    if type(settle_policy) is not dict:
        raise TypeError("settle_policy must be an exact object")
    if set(settle_policy) != {"end_policy", "settle_buffer_seconds"}:
        raise ValueError("settle_policy field shape mismatch")
    if settle_policy["end_policy"] != "last_fully_closed_bar":
        raise ValueError("settle_policy end_policy mismatch")
    if (
        type(settle_policy["settle_buffer_seconds"]) is not int
        or settle_policy["settle_buffer_seconds"] != window.settle_buffer_seconds
    ):
        raise ValueError("settle_policy is not bound to the resolved window")
    body = canonical_json_bytes(parsed)
    return RequestLock(
        _document_bytes=body,
        request_lock_id=_literal_id(REQUEST_LOCK_SCHEMA_VERSION, parsed),
    )


def _reconstruct_request_lock(value: RequestLock) -> RequestLock:
    if type(value._document_bytes) is not bytes:
        raise PublicationIntegrityError("request lock document bytes are invalid")
    try:
        parsed = load_json_strict(value._document_bytes)
        if canonical_json_bytes(parsed) != value._document_bytes:
            raise ValueError("request lock document is not canonical")
        if type(parsed) is not dict:
            raise TypeError("request lock document must be an object")
        reconstructed = create_request_lock(parsed)
    except (TypeError, ValueError) as exc:
        raise PublicationIntegrityError("request lock document is invalid") from exc
    if (
        reconstructed.request_lock_id != value.request_lock_id
        or reconstructed._document_bytes != value._document_bytes
    ):
        raise PublicationIntegrityError("request lock identity mismatch")
    return reconstructed


class DurabilityOps:
    """Injectable durable writes and a Linux no-replace directory rename."""

    def write_bytes(self, path: Path, body: bytes, *, exclusive: bool) -> None:
        if type(body) is not bytes:
            raise TypeError("published body must be exact bytes")
        flags = os.O_WRONLY | os.O_CREAT
        flags |= os.O_EXCL if exclusive else os.O_TRUNC
        flags |= getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags, 0o600)
        try:
            os.fchmod(descriptor, 0o600)
            view = memoryview(body)
            while view:
                written = os.write(descriptor, view)
                if written <= 0:
                    raise OSError("short write while publishing")
                view = view[written:]
        finally:
            os.close(descriptor)

    def fsync_file(self, path: Path) -> None:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def fsync_directory(self, path: Path) -> None:
        descriptor = os.open(
            path,
            os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0),
        )
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def fsync_directory_fd(self, descriptor: int) -> None:
        if type(descriptor) is not int:
            raise TypeError("directory descriptor must be an exact integer")
        metadata = os.fstat(descriptor)
        if not stat.S_ISDIR(metadata.st_mode):
            raise ValueError("directory descriptor does not reference a directory")
        os.fsync(descriptor)

    def atomic_rename_at(
        self,
        source_parent_fd: int,
        source_name: str,
        destination_parent_fd: int,
        destination_name: str,
    ) -> None:
        """Rename one directory relative to held parents without replacement."""

        for descriptor in (source_parent_fd, destination_parent_fd):
            if type(descriptor) is not int or not stat.S_ISDIR(
                os.fstat(descriptor).st_mode
            ):
                raise ValueError("rename parent must be a held directory descriptor")
        for name in (source_name, destination_name):
            if type(name) is not str or not name or "/" in name or "\\" in name:
                raise ValueError("rename member name is unsafe")
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is None:
            raise OSError(errno.ENOSYS, "renameat2 is required for no-replace publish")
        renameat2.argtypes = (
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        )
        renameat2.restype = ctypes.c_int
        result = renameat2(
            source_parent_fd,
            os.fsencode(source_name),
            destination_parent_fd,
            os.fsencode(destination_name),
            1,
        )
        if result != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error), destination_name)

    def atomic_rename(self, source: Path, destination: Path) -> None:
        # renameat2(RENAME_NOREPLACE) closes the existence-check race for
        # directory publication.  The fallback remains fail-closed when the
        # destination already exists on platforms without renameat2.
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is not None:
            renameat2.argtypes = (
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_uint,
            )
            renameat2.restype = ctypes.c_int
            result = renameat2(
                -100,
                os.fsencode(source),
                -100,
                os.fsencode(destination),
                1,
            )
            if result == 0:
                return
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error), str(destination))
        try:
            destination.lstat()
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError(errno.EEXIST, "destination exists", destination)
        os.rename(source, destination)


def _absolute_lexical(path: Path) -> Path:
    candidate = path if path.is_absolute() else Path.cwd() / path
    return Path(os.path.abspath(os.fspath(candidate)))


def _directory_flags() -> int:
    return os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)


def _record_directory_fsync(durability: object, path: Path) -> None:
    getattr(durability, "fsync_directory")(path)


def _ensure_directory_path(path: Path, durability: object) -> tuple[Path, int]:
    absolute = _absolute_lexical(path)
    descriptor = os.open("/", _directory_flags())
    current = Path("/")
    try:
        for part in absolute.parts[1:]:
            created = False
            try:
                child = os.open(part, _directory_flags(), dir_fd=descriptor)
            except FileNotFoundError:
                os.mkdir(part, mode=0o700, dir_fd=descriptor)
                created = True
                child = os.open(part, _directory_flags(), dir_fd=descriptor)
            except OSError as exc:
                raise PublicationIntegrityError(
                    f"publication directory is unsafe or a symlink: {part}"
                ) from exc
            metadata = os.fstat(child)
            if not stat.S_ISDIR(metadata.st_mode):
                os.close(child)
                raise PublicationIntegrityError(
                    f"publication directory is unsafe: {part}"
                )
            next_path = current / part
            if created:
                os.fsync(child)
                os.fsync(descriptor)
                _record_directory_fsync(durability, next_path)
                _record_directory_fsync(durability, current)
            os.close(descriptor)
            descriptor = child
            current = next_path
        return absolute, descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _open_directory_path(path: Path) -> tuple[Path, int]:
    absolute = _absolute_lexical(path)
    descriptor = os.open("/", _directory_flags())
    try:
        for part in absolute.parts[1:]:
            try:
                child = os.open(part, _directory_flags(), dir_fd=descriptor)
            except OSError as exc:
                raise PublicationIntegrityError(
                    f"publication path contains an unsafe directory: {part}"
                ) from exc
            os.close(descriptor)
            descriptor = child
        return absolute, descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _open_directory_at(parent_fd: int, name: str, *, label: str) -> int:
    try:
        descriptor = os.open(name, _directory_flags(), dir_fd=parent_fd)
    except OSError as exc:
        raise PublicationIntegrityError(f"unsafe {label} directory") from exc
    if not stat.S_ISDIR(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise PublicationIntegrityError(f"unsafe {label} directory")
    return descriptor


def _create_directory_at(
    parent_fd: int,
    name: str,
    *,
    parent_path: Path,
    durability: object,
    exist_ok: bool,
) -> tuple[int, bool]:
    created = False
    try:
        os.mkdir(name, mode=0o700, dir_fd=parent_fd)
        created = True
    except FileExistsError:
        if not exist_ok:
            raise
    descriptor = _open_directory_at(parent_fd, name, label=name)
    if created:
        os.fsync(descriptor)
        os.fsync(parent_fd)
        _record_directory_fsync(durability, parent_path / name)
        _record_directory_fsync(durability, parent_path)
    return descriptor, created


def _relative_name(value: str) -> str:
    if type(value) is not str or not value or "\\" in value:
        raise ValueError("artifact path must be a nonempty POSIX relative path")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("artifact path must not escape its capability root")
    return path.as_posix()


def _open_parent_beneath(
    root_fd: int,
    relative: str,
    *,
    create: bool,
    root_path: Path,
    durability: object,
) -> tuple[int, str, Path]:
    normalized = _relative_name(relative)
    parts = PurePosixPath(normalized).parts
    descriptor = os.dup(root_fd)
    current_path = root_path
    try:
        for part in parts[:-1]:
            if create:
                child, _ = _create_directory_at(
                    descriptor,
                    part,
                    parent_path=current_path,
                    durability=durability,
                    exist_ok=True,
                )
            else:
                child = _open_directory_at(descriptor, part, label=relative)
            os.close(descriptor)
            descriptor = child
            current_path /= part
        return descriptor, parts[-1], current_path
    except BaseException:
        os.close(descriptor)
        raise


def _read_regular_at(root_fd: int, relative: str, *, label: str) -> bytes:
    parent_fd, name, _ = _open_parent_beneath(
        root_fd,
        relative,
        create=False,
        root_path=Path("/capability"),
        durability=DurabilityOps(),
    )
    try:
        try:
            descriptor = os.open(
                name,
                os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
                dir_fd=parent_fd,
            )
        except OSError as exc:
            raise PublicationIntegrityError(f"missing or unsafe {label} file") from exc
        try:
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode):
                raise PublicationIntegrityError(f"unsafe {label} file")
            chunks: list[bytes] = []
            while True:
                chunk = os.read(descriptor, 64 * 1024)
                if not chunk:
                    break
                chunks.append(chunk)
            return b"".join(chunks)
        finally:
            os.close(descriptor)
    finally:
        os.close(parent_fd)


def _secure_write(
    root_fd: int,
    root_path: Path,
    relative: str,
    body: bytes,
    *,
    durability: object,
) -> None:
    parent_fd, name, parent_path = _open_parent_beneath(
        root_fd,
        relative,
        create=True,
        root_path=root_path,
        durability=durability,
    )
    proc_path = Path(f"/proc/self/fd/{parent_fd}") / name
    try:
        getattr(durability, "write_bytes")(proc_path, body, exclusive=True)
        getattr(durability, "fsync_file")(proc_path)
        os.fsync(parent_fd)
        _record_directory_fsync(durability, parent_path)
    except FileExistsError:
        raise
    except OSError as exc:
        raise PublicationIntegrityError(
            f"unsafe publication destination for {relative}"
        ) from exc
    finally:
        os.close(parent_fd)


def _tree_snapshot(
    root_fd: int,
    prefix: str,
) -> tuple[dict[str, bytes], set[str]]:
    base_fd = _open_directory_at(root_fd, prefix, label=prefix)
    files: dict[str, bytes] = {}
    directories: set[str] = set()

    def visit(descriptor: int, relative_directory: str) -> None:
        for name in sorted(os.listdir(descriptor)):
            metadata = os.stat(
                name,
                dir_fd=descriptor,
                follow_symlinks=False,
            )
            relative = f"{relative_directory}/{name}"
            if stat.S_ISLNK(metadata.st_mode):
                raise PublicationIntegrityError(
                    f"unsafe symlink in {prefix} capability"
                )
            if stat.S_ISDIR(metadata.st_mode):
                directories.add(relative)
                child = _open_directory_at(descriptor, name, label=prefix)
                try:
                    visit(child, relative)
                finally:
                    os.close(child)
            elif stat.S_ISREG(metadata.st_mode):
                files[relative] = _read_regular_at(root_fd, relative, label=prefix)
            else:
                raise PublicationIntegrityError(
                    f"unsafe non-regular member in {prefix} capability"
                )

    try:
        visit(base_fd, prefix)
    finally:
        os.close(base_fd)
    return files, directories


def _generation_file_snapshot(root_fd: int) -> dict[str, tuple[int, str]]:
    """Capture compact file identities after committed-generation verification."""

    paths = {"COMMITTED.json"}
    for prefix in _FIXED_DIRECTORIES:
        members, _directories = _tree_members(root_fd, prefix)
        paths.update(members)
    snapshot: dict[str, tuple[int, str]] = {}
    for relative in sorted(paths, key=lambda value: value.encode("utf-8")):
        reference = _stream_file_reference(
            root_fd,
            relative,
            label="published generation snapshot",
        )
        snapshot[relative] = (reference["size_bytes"], reference["sha256"])
    return snapshot


def _generation_inventory_bytes(root_fd: int) -> int:
    total = 0
    for size, _digest in _generation_file_snapshot(root_fd).values():
        total = _storage_bytes(total + size, "generation inventory bytes")
    return total


def _current_free_bytes(root_fd: int) -> int:
    filesystem = os.fstatvfs(root_fd)
    return _storage_bytes(
        filesystem.f_bavail * filesystem.f_frsize,
        "current filesystem free bytes",
    )


def _reference(path: str, body: bytes) -> dict[str, object]:
    return {"path": path, "sha256": _sha256(body), "size_bytes": len(body)}


def _stream_file_reference(
    root_fd: int,
    relative: str,
    *,
    label: str,
) -> dict[str, object]:
    parent_fd, name, _ = _open_parent_beneath(
        root_fd,
        relative,
        create=False,
        root_path=Path("/capability"),
        durability=DurabilityOps(),
    )
    descriptor: int | None = None
    try:
        try:
            descriptor = os.open(
                name,
                os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
                dir_fd=parent_fd,
            )
        except OSError as exc:
            raise PublicationIntegrityError(f"missing or unsafe {label} file") from exc
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise PublicationIntegrityError(f"unsafe {label} file")
        digest = hashlib.sha256()
        size = 0
        while True:
            chunk = os.read(descriptor, 64 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
        if size != metadata.st_size:
            raise PublicationIntegrityError(f"{label} changed while hashing")
        return {"path": relative, "sha256": digest.hexdigest(), "size_bytes": size}
    finally:
        if descriptor is not None:
            os.close(descriptor)
        os.close(parent_fd)


def _tree_members(root_fd: int, prefix: str) -> tuple[set[str], set[str]]:
    base_fd = _open_directory_at(root_fd, prefix, label=prefix)
    files: set[str] = set()
    directories: set[str] = set()

    def visit(descriptor: int, relative_directory: str) -> None:
        for name in sorted(os.listdir(descriptor)):
            metadata = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
            relative = f"{relative_directory}/{name}"
            if stat.S_ISLNK(metadata.st_mode):
                raise PublicationIntegrityError(
                    f"unsafe symlink in {prefix} capability"
                )
            if stat.S_ISDIR(metadata.st_mode):
                directories.add(relative)
                child = _open_directory_at(descriptor, name, label=prefix)
                try:
                    visit(child, relative)
                finally:
                    os.close(child)
            elif stat.S_ISREG(metadata.st_mode):
                files.add(relative)
            else:
                raise PublicationIntegrityError(
                    f"unsafe non-regular member in {prefix} capability"
                )

    try:
        visit(base_fd, prefix)
    finally:
        os.close(base_fd)
    return files, directories


def _inventory_document(
    schema_version: str,
    root_fd: int,
    prefixes: tuple[str, ...],
) -> dict[str, object]:
    files: list[dict[str, object]] = []
    for prefix in prefixes:
        members, _ = _tree_members(root_fd, prefix)
        for relative in members:
            files.append(
                _stream_file_reference(root_fd, relative, label=f"{prefix} inventory")
            )
    files.sort(key=lambda entry: str(entry["path"]).encode("utf-8"))
    return {"schema_version": schema_version, "files": files}


def _ancestor_directories(paths: set[str], prefix: str) -> set[str]:
    result: set[str] = set()
    for relative in paths:
        if not relative.startswith(prefix + "/"):
            continue
        parent = PurePosixPath(relative).parent
        while parent.as_posix() != prefix:
            if parent.as_posix() in ("", "."):
                raise PublicationIntegrityError(
                    "inventory path escaped its capability prefix"
                )
            result.add(parent.as_posix())
            parent = parent.parent
    return result


def _validate_inventory(
    root_fd: int,
    document: object,
    *,
    schema_version: str,
    prefixes: tuple[str, ...],
    label: str,
    excluded: frozenset[str],
) -> None:
    if type(document) is not dict or set(document) != {"schema_version", "files"}:
        raise PublicationIntegrityError(f"malformed {label} inventory")
    if (
        document["schema_version"] != schema_version
        or type(document["files"]) is not list
    ):
        raise PublicationIntegrityError(f"invalid {label} inventory schema")
    expected: set[str] = set()
    for entry in document["files"]:
        if type(entry) is not dict or set(entry) != {"path", "sha256", "size_bytes"}:
            raise PublicationIntegrityError(f"malformed {label} inventory entry")
        relative = _relative_name(entry["path"])
        if not any(relative.startswith(prefix + "/") for prefix in prefixes):
            raise PublicationIntegrityError(f"out-of-scope {label} inventory path")
        if relative in expected:
            raise PublicationIntegrityError(f"duplicate {label} inventory path")
        expected.add(relative)
        actual_reference = _stream_file_reference(root_fd, relative, label=label)
        if (
            type(entry["size_bytes"]) is not int
            or entry["size_bytes"] != actual_reference["size_bytes"]
        ):
            raise PublicationIntegrityError(f"{label} inventory size mismatch")
        if (
            type(entry["sha256"]) is not str
            or entry["sha256"] != actual_reference["sha256"]
        ):
            raise PublicationIntegrityError(f"{label} inventory hash mismatch")
    actual: set[str] = set()
    actual_directories: set[str] = set()
    for prefix in prefixes:
        files, directories = _tree_members(root_fd, prefix)
        actual.update(files - excluded)
        actual_directories.update(directories)
    if actual != expected:
        raise PublicationIntegrityError(f"{label} inventory membership mismatch")
    allowed_directories: set[str] = set()
    for prefix in prefixes:
        allowed_directories.update(_ancestor_directories(actual, prefix))
    if actual_directories != allowed_directories:
        raise PublicationIntegrityError(f"{label} inventory has unbound directories")


def _inventory_entries(
    root_fd: int,
    relative_path: str,
    *,
    schema_version: str,
    prefixes: tuple[str, ...],
    label: str,
    excluded: frozenset[str],
) -> dict[str, dict[str, object]]:
    body = _read_regular_at(root_fd, relative_path, label=label)
    document = load_json_strict(body)
    if canonical_json_bytes(document) != body:
        raise PublicationIntegrityError(f"{label} inventory is not canonical")
    _validate_inventory(
        root_fd,
        document,
        schema_version=schema_version,
        prefixes=prefixes,
        label=label,
        excluded=excluded,
    )
    if type(document) is not dict or type(document.get("files")) is not list:
        raise AssertionError("validated inventory changed shape")
    return {str(entry["path"]): entry for entry in document["files"]}


def _validate_bound_artifact_reference(
    value: object,
    inventory: dict[str, dict[str, object]],
    *,
    label: str,
) -> str:
    if type(value) is not dict or set(value) != {"path", "sha256", "size_bytes"}:
        raise PublicationIntegrityError(f"{label} artifact reference is malformed")
    path = _relative_name(value["path"])
    expected = inventory.get(path)
    if expected is None or value != expected:
        raise PublicationIntegrityError(f"{label} artifact is missing or unbound")
    return path


def _bind_nested_artifact_references(
    value: object,
    inventory: dict[str, dict[str, object]],
    bound_artifacts: set[str],
    *,
    label: str,
) -> None:
    """Bind provider-neutral artifact references nested in provenance payloads."""

    if type(value) is dict:
        if set(value) == {"path", "sha256", "size_bytes"}:
            bound_artifacts.add(
                _validate_bound_artifact_reference(
                    value,
                    inventory,
                    label=label,
                )
            )
            return
        for key, nested in value.items():
            if type(key) is not str:
                raise TypeError(f"{label} keys must be exact strings")
            _bind_nested_artifact_references(
                nested,
                inventory,
                bound_artifacts,
                label=f"{label}.{key}",
            )
        return
    if type(value) is list:
        for index, nested in enumerate(value):
            _bind_nested_artifact_references(
                nested,
                inventory,
                bound_artifacts,
                label=f"{label}[{index}]",
            )


def _validate_identity_component(value: object, *, label: str) -> None:
    if type(value) is not dict or set(value) != {
        "component_id",
        "version",
        "source_sha256",
    }:
        raise ValueError(f"{label} source identity is malformed")
    for field in ("component_id", "version"):
        if type(value[field]) is not str or not value[field]:
            raise ValueError(f"{label} {field} is invalid")
    require_sha256(value["source_sha256"], field_name=f"{label}.source_sha256")


def _require_content_addressed_artifact(
    reference: object,
    *,
    label: str,
) -> None:
    if type(reference) is not dict or set(reference) != {
        "path",
        "sha256",
        "size_bytes",
    }:
        raise PublicationIntegrityError(f"{label} artifact reference is malformed")
    path = _relative_name(reference["path"])
    digest = require_sha256(reference["sha256"], field_name=f"{label}.sha256")
    parts = path.split("/")
    if len(parts) != 3 or parts[0] not in {"raw", "rest"} or parts[1] != "sha256":
        raise PublicationIntegrityError(
            f"{label} artifact path is not content addressed"
        )
    if parts[2] != digest:
        raise PublicationIntegrityError(f"{label} artifact path/hash mismatch")


def _validate_provider_provenance(
    provider: object,
    *,
    artifact_inventory: dict[str, dict[str, object]],
    bound_artifacts: set[str],
    label: str,
) -> dict[str, object]:
    if type(provider) is not dict or set(provider) != {
        "schema_version",
        "payload_sha256",
        "payload",
    }:
        raise ValueError(f"{label} provider_provenance field shape mismatch")
    if type(provider["schema_version"]) is not str or not provider["schema_version"]:
        raise ValueError(f"{label} provider provenance schema is invalid")
    require_sha256(
        provider["payload_sha256"],
        field_name=f"{label}.provider_provenance.payload_sha256",
    )
    if provider["payload_sha256"] != _sha256(canonical_json_bytes(provider["payload"])):
        raise ValueError(f"{label} provider provenance payload hash mismatch")
    _bind_nested_artifact_references(
        provider["payload"],
        artifact_inventory,
        bound_artifacts,
        label=f"{label} provider provenance",
    )
    return provider


def _materialize_retrieval(
    retrieval: object,
    *,
    index: int,
    root_fd: int,
    artifact_inventory: dict[str, dict[str, object]],
    bound_artifacts: set[str],
) -> dict[str, object]:
    compact_fields = {
        "schema_version",
        "retrieval_id",
        "transport_evidence_artifact",
        "provider_provenance",
    }
    materialized_fields = compact_fields | {
        "request_url",
        "query_parameters",
        "request_sequence",
        "retrieved_at_utc",
        "final_url",
        "http_status",
        "headers",
        "response_artifact",
    }
    if type(retrieval) is not dict or frozenset(retrieval) not in {
        frozenset(compact_fields),
        frozenset(materialized_fields),
    }:
        raise ValueError(f"retrievals[{index}] field shape mismatch")
    if retrieval["schema_version"] != "nt-v4-validation-retrieval/v1":
        raise ValueError(f"retrievals[{index}] schema mismatch")
    retrieval_id = retrieval["retrieval_id"]
    if type(retrieval_id) is not str or not retrieval_id:
        raise ValueError("retrieval_id is invalid")
    transport = retrieval["transport_evidence_artifact"]
    transport_path = _validate_bound_artifact_reference(
        transport,
        artifact_inventory,
        label=f"retrieval {retrieval_id} transport evidence",
    )
    _require_content_addressed_artifact(
        transport,
        label=f"retrieval {retrieval_id} transport evidence",
    )
    bound_artifacts.add(transport_path)
    attempt_body = _read_regular_at(
        root_fd,
        transport_path,
        label=f"retrieval {retrieval_id} transport evidence",
    )
    attempt = load_json_strict(attempt_body)
    if canonical_json_bytes(attempt) != attempt_body:
        raise PublicationIntegrityError("HTTP attempt evidence is not canonical")
    attempt_fields = {
        "schema_version",
        "request_url",
        "query_parameters",
        "request_sequence",
        "retrieved_at_utc",
        "final_url",
        "http_status",
        "headers",
        "response_artifact",
    }
    if type(attempt) is not dict or set(attempt) != attempt_fields:
        raise ValueError("HTTP attempt evidence field shape mismatch")
    if attempt["schema_version"] != "nt-v4-validation-http-attempt/v1":
        raise ValueError("HTTP attempt evidence schema mismatch")
    for field_name in ("request_url", "final_url"):
        if type(attempt[field_name]) is not str or not attempt[field_name]:
            raise ValueError(f"HTTP attempt {field_name} is invalid")
    query = attempt["query_parameters"]
    if type(query) is not list or any(
        type(item) is not list
        or len(item) != 2
        or any(type(value) is not str for value in item)
        for item in query
    ):
        raise ValueError("HTTP attempt query_parameters are invalid")
    if query != sorted(query) or len({tuple(item) for item in query}) != len(query):
        raise ValueError("HTTP attempt query_parameters are not canonical")
    if type(attempt["request_sequence"]) is not int:
        raise TypeError("HTTP attempt request_sequence must be an exact integer")
    validate_json_count(attempt["request_sequence"])
    if attempt["request_sequence"] <= 0:
        raise ValueError("HTTP attempt request_sequence must be positive")
    require_canonical_utc_timestamp(attempt["retrieved_at_utc"])
    if (
        type(attempt["http_status"]) is not int
        or not 100 <= attempt["http_status"] <= 599
    ):
        raise ValueError("HTTP attempt status is invalid")
    headers = attempt["headers"]
    if type(headers) is not dict or set(headers) != {
        "content_type",
        "date",
        "etag",
    }:
        raise ValueError("HTTP attempt headers field shape mismatch")
    if any(value is not None and type(value) is not str for value in headers.values()):
        raise TypeError("HTTP attempt headers must be strings or null")
    response_path = _validate_bound_artifact_reference(
        attempt["response_artifact"],
        artifact_inventory,
        label=f"retrieval {retrieval_id} response",
    )
    _require_content_addressed_artifact(
        attempt["response_artifact"],
        label=f"retrieval {retrieval_id} response",
    )
    bound_artifacts.add(response_path)
    provider = _validate_provider_provenance(
        retrieval["provider_provenance"],
        artifact_inventory=artifact_inventory,
        bound_artifacts=bound_artifacts,
        label=f"retrieval {retrieval_id}",
    )
    materialized = {
        "schema_version": "nt-v4-validation-retrieval/v1",
        "retrieval_id": retrieval_id,
        "transport_evidence_artifact": transport,
        "request_url": attempt["request_url"],
        "query_parameters": attempt["query_parameters"],
        "request_sequence": attempt["request_sequence"],
        "retrieved_at_utc": attempt["retrieved_at_utc"],
        "final_url": attempt["final_url"],
        "http_status": attempt["http_status"],
        "headers": headers,
        "response_artifact": attempt["response_artifact"],
        "provider_provenance": provider,
    }
    if set(retrieval) == materialized_fields and retrieval != materialized:
        raise PublicationIntegrityError(
            f"retrieval {retrieval_id} differs from transport evidence"
        )
    return materialized


def _validate_rest_repairs(
    value: object,
    *,
    retrievals: dict[str, dict[str, object]],
    artifact_inventory: dict[str, dict[str, object]],
    bound_artifacts: set[str],
) -> dict[str, dict[str, object]]:
    if type(value) is not list:
        raise TypeError("rest_repairs must be an exact list")
    expected_fields = {
        "schema_version",
        "repair_id",
        "instrument_id",
        "bar_interval_ns",
        "start_ns",
        "end_exclusive_ns",
        "first_source_open_ns",
        "last_source_open_ns",
        "row_count",
        "repaired_open_ns",
        "retrieval_ids",
        "response_artifacts",
        "status",
    }
    repairs: dict[str, dict[str, object]] = {}
    for index, repair in enumerate(value):
        if type(repair) is not dict or set(repair) != expected_fields:
            raise ValueError(f"rest_repairs[{index}] field shape mismatch")
        if repair["schema_version"] != "nt-v4-validation-rest-repair/v1":
            raise ValueError("REST repair schema mismatch")
        repair_id = repair["repair_id"]
        if type(repair_id) is not str or not repair_id or repair_id in repairs:
            raise ValueError("REST repair identity is invalid or duplicate")
        if type(repair["instrument_id"]) is not str or not repair["instrument_id"]:
            raise ValueError("REST repair instrument is invalid")
        for name in (
            "bar_interval_ns",
            "start_ns",
            "end_exclusive_ns",
            "first_source_open_ns",
            "last_source_open_ns",
        ):
            require_u64_string(repair[name])
        if int(repair["bar_interval_ns"]) <= 0 or int(repair["start_ns"]) >= int(
            repair["end_exclusive_ns"]
        ):
            raise ValueError("REST repair range is invalid")
        if not (
            int(repair["start_ns"])
            <= int(repair["first_source_open_ns"])
            <= int(repair["last_source_open_ns"])
            < int(repair["end_exclusive_ns"])
        ):
            raise ValueError("REST repair returned range is invalid")
        if type(repair["row_count"]) is not int:
            raise TypeError("REST repair row_count must be an exact integer")
        validate_json_count(repair["row_count"])
        if repair["row_count"] <= 0:
            raise ValueError("REST repair row_count must be positive")
        repaired_open_ns = repair["repaired_open_ns"]
        if (
            type(repaired_open_ns) is not list
            or not repaired_open_ns
            or any(type(item) is not str for item in repaired_open_ns)
        ):
            raise TypeError("REST repair slots must be a nonempty exact list")
        repaired_opens = tuple(
            int(require_u64_string(item)) for item in repaired_open_ns
        )
        if any(
            left >= right for left, right in zip(repaired_opens, repaired_opens[1:])
        ):
            raise ValueError("REST repair slots must be strictly ordered")
        duration = int(repair["bar_interval_ns"])
        start = int(repair["start_ns"])
        end = int(repair["end_exclusive_ns"])
        if any(
            opened < start or opened >= end or opened % duration
            for opened in repaired_opens
        ):
            raise ValueError("REST repair slots do not match its canonical range")
        if (
            len(repaired_opens) != repair["row_count"]
            or str(repaired_opens[0]) != repair["first_source_open_ns"]
            or str(repaired_opens[-1]) != repair["last_source_open_ns"]
        ):
            raise ValueError("REST repair slot bounds or count mismatch")
        ids = repair["retrieval_ids"]
        if (
            type(ids) is not list
            or not ids
            or any(type(item) is not str or item not in retrievals for item in ids)
            or ids != sorted(set(ids))
        ):
            raise ValueError("REST repair references an unknown retrieval")
        artifacts = repair["response_artifacts"]
        if type(artifacts) is not list:
            raise TypeError("REST repair response_artifacts must be an exact list")
        expected_artifacts = [retrievals[item]["response_artifact"] for item in ids]
        if artifacts != expected_artifacts:
            raise ValueError(
                "REST repair response artifacts do not match its retrievals"
            )
        for artifact in artifacts:
            path = _validate_bound_artifact_reference(
                artifact,
                artifact_inventory,
                label=f"REST repair {repair_id} response",
            )
            _require_content_addressed_artifact(
                artifact,
                label=f"REST repair {repair_id} response",
            )
            bound_artifacts.add(path)
        if repair["status"] != "complete":
            raise ValueError("REST repair status is not complete")
        repairs[repair_id] = repair
    return repairs


def _validate_series_coverage(
    value: object,
    *,
    request_lock: RequestLock,
    dataset_content: DatasetContentIdentity,
    retrievals: dict[str, dict[str, object]],
    repairs: dict[str, dict[str, object]],
) -> None:
    if type(value) is not list or not value:
        raise ValueError("coverage must be a nonempty exact list")
    fields = {
        "schema_version",
        "instrument_id",
        "bar_interval_ns",
        "window_start_ns",
        "window_end_exclusive_ns",
        "expected_open_ns_sha256",
        "expected_first_source_open_ns",
        "expected_last_source_open_ns",
        "observed_first_source_open_ns",
        "observed_last_source_open_ns",
        "expected_row_count",
        "observed_row_count",
        "identical_overlap_count",
        "repaired_row_count",
        "missing_row_count",
        "conflicting_row_count",
        "row_stream_sha256",
        "rest_repair_ids",
        "repaired_open_ns",
        "pre_listing",
        "status",
    }
    expected_series = {
        (item["instrument_id"], item["bar_interval_ns"]): item
        for item in _catalog_series_from_document(dataset_content.document)
    }
    request_window = request_lock.document["resolved_window"]
    if type(request_window) is not dict:
        raise AssertionError("validated request lock lost its resolved window")
    seen: set[tuple[str, str]] = set()
    referenced_repairs: set[str] = set()
    for index, record in enumerate(value):
        if type(record) is not dict or set(record) != fields:
            raise ValueError(f"coverage[{index}] field shape mismatch")
        if record["schema_version"] != "nt-v4-validation-series-coverage/v1":
            raise ValueError("coverage schema mismatch")
        key = (record["instrument_id"], record["bar_interval_ns"])
        series = expected_series.get(key)
        if series is None or key in seen:
            raise ValueError("coverage series is unknown or duplicate")
        seen.add(key)
        for name in ("window_start_ns", "window_end_exclusive_ns"):
            require_u64_string(record[name])
        if (
            record["window_start_ns"] != request_window["start_ns"]
            or record["window_end_exclusive_ns"] != request_window["end_exclusive_ns"]
        ):
            raise ValueError("coverage window does not match the request lock")
        expected_slots = expected_slot_bounds(
            start_ns=record["window_start_ns"],
            end_exclusive_ns=record["window_end_exclusive_ns"],
            duration_ns=record["bar_interval_ns"],
        )
        if expected_slots.first_open_ns is None or expected_slots.last_open_ns is None:
            raise ValueError("coverage request window has no canonical slots")
        require_sha256(
            record["expected_open_ns_sha256"],
            field_name="expected_open_ns_sha256",
        )
        if record["expected_open_ns_sha256"] != _slot_set_sha256(
            expected_slots.iter_open_times_ns()
        ):
            raise ValueError("coverage expected slot digest mismatch")
        for name in (
            "expected_first_source_open_ns",
            "expected_last_source_open_ns",
            "observed_first_source_open_ns",
            "observed_last_source_open_ns",
        ):
            require_u64_string(record[name])
        for name in (
            "expected_row_count",
            "observed_row_count",
            "identical_overlap_count",
            "repaired_row_count",
            "missing_row_count",
            "conflicting_row_count",
        ):
            if type(record[name]) is not int:
                raise TypeError(f"coverage {name} must be an exact integer")
            validate_json_count(record[name])
        if (
            record["expected_first_source_open_ns"] != expected_slots.first_open_ns
            or record["expected_last_source_open_ns"] != expected_slots.last_open_ns
            or record["expected_row_count"] != expected_slots.count
        ):
            raise ValueError("coverage expected slots do not match the request window")
        if (
            record["observed_row_count"] != series["row_count"]
            or record["observed_first_source_open_ns"] != series["first_source_open_ns"]
            or record["observed_last_source_open_ns"] != series["last_source_open_ns"]
            or record["row_stream_sha256"] != series["row_stream_sha256"]
        ):
            raise ValueError("coverage series count, bounds, or digest mismatch")
        require_sha256(record["row_stream_sha256"], field_name="coverage digest")
        if record["missing_row_count"] != 0 or record["conflicting_row_count"] != 0:
            raise ValueError("coverage contains missing or conflicting rows")
        repair_ids = record["rest_repair_ids"]
        if (
            type(repair_ids) is not list
            or repair_ids != sorted(set(repair_ids))
            or any(item not in repairs for item in repair_ids)
        ):
            raise ValueError("coverage REST repair references are invalid")
        repaired_count = 0
        repaired_slots: list[str] = []
        for repair_id in repair_ids:
            repair = repairs[repair_id]
            if repair["instrument_id"] != key[0] or repair["bar_interval_ns"] != key[1]:
                raise ValueError("coverage REST repair series mismatch")
            repaired_count += repair["row_count"]
            repaired_slots.extend(repair["repaired_open_ns"])
            referenced_repairs.add(repair_id)
        record_repaired_slots = record["repaired_open_ns"]
        if (
            type(record_repaired_slots) is not list
            or any(type(item) is not str for item in record_repaired_slots)
            or record_repaired_slots != sorted(set(record_repaired_slots), key=int)
        ):
            raise ValueError("coverage repaired slots are not canonical")
        for item in record_repaired_slots:
            require_u64_string(item)
        canonical_repaired_slots = sorted(set(repaired_slots), key=int)
        if (
            len(canonical_repaired_slots) != len(repaired_slots)
            or canonical_repaired_slots != record_repaired_slots
            or repaired_count != record["repaired_row_count"]
            or repaired_count != len(record_repaired_slots)
        ):
            raise ValueError("coverage repaired row count mismatch")
        pre_listing = record["pre_listing"]
        pre_listing_count = 0
        if pre_listing is not None:
            if type(pre_listing) is not dict or set(pre_listing) != {
                "schema_version",
                "first_public_open_ns",
                "retrieval_id",
                "evidence_id",
                "response_sha256",
            }:
                raise ValueError("coverage pre-listing field shape mismatch")
            if (
                pre_listing["schema_version"] != "nt-v4-validation-pre-listing/v1"
                or pre_listing["retrieval_id"] not in retrievals
            ):
                raise ValueError("coverage pre-listing retrieval is invalid")
            retrieval = retrievals[pre_listing["retrieval_id"]]
            response_artifact = retrieval["response_artifact"]
            if type(response_artifact) is not dict:
                raise AssertionError("materialized retrieval lost its response")
            require_sha256(
                pre_listing["response_sha256"],
                field_name="pre-listing response_sha256",
            )
            if (
                pre_listing["evidence_id"] != pre_listing["retrieval_id"]
                or pre_listing["response_sha256"] != response_artifact["sha256"]
            ):
                raise ValueError(
                    "coverage pre-listing evidence does not match its retrieval response"
                )
            require_u64_string(pre_listing["first_public_open_ns"])
            duration = int(key[1])
            expected_first = int(record["expected_first_source_open_ns"])
            first_public = int(pre_listing["first_public_open_ns"])
            if (
                first_public != int(record["observed_first_source_open_ns"])
                or first_public < expected_first
                or (first_public - expected_first) % duration
            ):
                raise ValueError("coverage pre-listing bounds are invalid")
            pre_listing_count = (first_public - expected_first) // duration
        elif (
            record["expected_first_source_open_ns"]
            != record["observed_first_source_open_ns"]
        ):
            raise ValueError("coverage leading range lacks pre-listing evidence")
        if (
            record["expected_last_source_open_ns"]
            != record["observed_last_source_open_ns"]
            or record["expected_row_count"]
            != record["observed_row_count"] + pre_listing_count
            or record["status"] != "complete"
        ):
            raise ValueError("coverage completion arithmetic is invalid")
    if seen != set(expected_series):
        raise ValueError("coverage does not bind every dataset series")
    if referenced_repairs != set(repairs):
        raise ValueError("REST repair evidence is not bound to coverage")


def _validate_success_provenance(
    value: dict[str, object],
    *,
    root_fd: int,
    artifact_inventory: dict[str, dict[str, object]],
    request_lock: RequestLock,
    dataset_content: DatasetContentIdentity,
) -> dict[str, object]:
    parsed = _validate_document_object(value, label="receipt provenance")
    expected_fields = {
        "source_identities",
        "configuration",
        "resolved_universe",
        "retrievals",
        "rest_repairs",
        "coverage",
        "tool_versions",
    }
    if set(parsed) != expected_fields:
        raise ValueError("receipt provenance field shape mismatch")
    source_identities = parsed["source_identities"]
    if type(source_identities) is not dict or set(source_identities) != {
        "platform",
        "strategy",
        "nautilus",
    }:
        raise ValueError("receipt source_identities field shape mismatch")
    for name, component in source_identities.items():
        _validate_identity_component(component, label=name)

    configuration_path = _validate_bound_artifact_reference(
        parsed["configuration"],
        artifact_inventory,
        label="configuration",
    )
    _require_content_addressed_artifact(parsed["configuration"], label="configuration")
    bound_artifacts = {configuration_path}
    for path, reference in artifact_inventory.items():
        _require_content_addressed_artifact(reference, label=path)
    universe = parsed["resolved_universe"]
    if type(universe) is not dict or set(universe) != {"instrument_ids", "sha256"}:
        raise ValueError("resolved_universe field shape mismatch")
    instrument_ids = universe["instrument_ids"]
    if (
        type(instrument_ids) is not list
        or not instrument_ids
        or any(type(item) is not str or not item for item in instrument_ids)
    ):
        raise ValueError("resolved_universe instrument_ids are invalid")
    if instrument_ids != sorted(
        set(instrument_ids), key=lambda item: item.encode("utf-8")
    ):
        raise ValueError("resolved_universe instrument_ids are not canonical")
    require_sha256(universe["sha256"], field_name="resolved_universe.sha256")
    if universe["sha256"] != _sha256(canonical_json_bytes(instrument_ids)):
        raise ValueError("resolved_universe hash mismatch")
    expected_instruments = sorted(
        {
            item["instrument_id"]
            for item in _catalog_series_from_document(dataset_content.document)
        },
        key=lambda item: item.encode("utf-8"),
    )
    if instrument_ids != expected_instruments:
        raise ValueError("resolved_universe does not match dataset series")

    retrievals = parsed["retrievals"]
    if type(retrievals) is not list:
        raise TypeError("receipt retrievals must be an exact list")
    retrieval_ids: set[str] = set()
    materialized_retrievals: list[dict[str, object]] = []
    materialized_by_id: dict[str, dict[str, object]] = {}
    for index, retrieval in enumerate(retrievals):
        materialized = _materialize_retrieval(
            retrieval,
            index=index,
            root_fd=root_fd,
            artifact_inventory=artifact_inventory,
            bound_artifacts=bound_artifacts,
        )
        retrieval_id = materialized["retrieval_id"]
        if retrieval_id in retrieval_ids:
            raise ValueError("duplicate retrieval_id")
        retrieval_ids.add(retrieval_id)
        materialized_retrievals.append(materialized)
        materialized_by_id[retrieval_id] = materialized

    repairs = _validate_rest_repairs(
        parsed["rest_repairs"],
        retrievals=materialized_by_id,
        artifact_inventory=artifact_inventory,
        bound_artifacts=bound_artifacts,
    )
    if set(artifact_inventory) != bound_artifacts:
        missing = sorted(set(artifact_inventory) - bound_artifacts)
        raise PublicationIntegrityError(
            f"artifact inventory contains unbound retrieval evidence: {missing}"
        )
    _validate_series_coverage(
        parsed["coverage"],
        request_lock=request_lock,
        dataset_content=dataset_content,
        retrievals=materialized_by_id,
        repairs=repairs,
    )
    tool_versions = parsed["tool_versions"]
    if type(tool_versions) is not list or not tool_versions:
        raise ValueError("tool_versions must be a nonempty exact list")
    for index, component in enumerate(tool_versions):
        _validate_identity_component(component, label=f"tool_versions[{index}]")
    parsed["retrievals"] = materialized_retrievals
    return parsed


class PublishedGeneration:
    """Identity-bound read capability for one already verified generation."""

    __slots__ = (
        "generation_id",
        "_PublishedGeneration__commit_body_bytes",
        "_PublishedGeneration__file_snapshot",
        "_PublishedGeneration__generation_fd",
        "_PublishedGeneration__finalizer",
        "_PublishedGeneration__storage_phase_ledger",
        "__weakref__",
    )

    def __init__(
        self,
        *,
        generation_fd: int,
        generation_id: str,
        commit_body: dict[str, object],
        storage_phase_ledger: StoragePhaseLedger | None = None,
    ) -> None:
        require_sha256(generation_id, field_name="generation_id")
        if type(generation_fd) is not int or generation_fd < 0:
            raise ValueError("published generation requires a directory capability")
        metadata = os.fstat(generation_fd)
        if not stat.S_ISDIR(metadata.st_mode):
            raise ValueError("published generation capability is not a directory")
        body = canonical_json_bytes(commit_body)
        parsed = load_json_strict(body)
        if type(parsed) is not dict:
            raise TypeError("published generation commit body must be an object")
        verified_commit = _verify_generation_payload_fd(
            generation_fd,
            require_marker=True,
        )
        if verified_commit != parsed:
            raise PublicationIntegrityError(
                "published generation commit changed before capability issuance"
            )
        marker_body = _read_regular_at(
            generation_fd,
            "COMMITTED.json",
            label="published generation commit marker",
        )
        if marker_body != canonical_json_bytes(
            {"generation_id": generation_id, "commit_body": parsed}
        ):
            raise PublicationIntegrityError(
                "published generation marker changed before capability issuance"
            )
        if storage_phase_ledger is not None and (
            type(storage_phase_ledger) is not StoragePhaseLedger
            or not storage_phase_ledger.complete
        ):
            raise ValueError(
                "published generation storage ledger must be exact and complete"
            )
        self.generation_id = generation_id
        self.__commit_body_bytes = body
        self.__file_snapshot = _generation_file_snapshot(generation_fd)
        self.__generation_fd = generation_fd
        self.__storage_phase_ledger = storage_phase_ledger
        self.__finalizer = weakref.finalize(self, os.close, generation_fd)

    @property
    def commit_body(self) -> dict[str, object]:
        parsed = load_json_strict(self.__commit_body_bytes)
        if type(parsed) is not dict:
            raise AssertionError("published commit body changed type")
        return parsed

    @property
    def storage_phase_ledger(self) -> StoragePhaseLedger | None:
        return self.__storage_phase_ledger

    def _require_open(self) -> int:
        if not self.__finalizer.alive:
            raise RuntimeError("published generation reader is closed")
        metadata = os.fstat(self.__generation_fd)
        if not stat.S_ISDIR(metadata.st_mode):
            raise PublicationIntegrityError(
                "published generation directory capability changed"
            )
        return self.__generation_fd

    def read_bytes(self, relative_path: str) -> bytes:
        self.__verify_snapshot_anchors()
        return self.__read_verified(relative_path)

    def open_catalog_reader(self) -> _CatalogReader:
        root_fd = self._require_open()
        self.__verify_snapshot_anchors()
        prefix = "catalog/"
        entries = {
            path.removeprefix(prefix): expected
            for path, expected in self.__file_snapshot.items()
            if path.startswith(prefix) and path != "catalog/inventory.json"
        }
        catalog_fd = _open_directory_at(root_fd, "catalog", label="catalog")
        return _CatalogReader(catalog_fd, entries, {"active": 0})

    def __read_verified(self, relative_path: str) -> bytes:
        relative = _relative_name(relative_path)
        expected = self.__file_snapshot.get(relative)
        if expected is None:
            raise PublicationIntegrityError(
                "published generation member is outside the verified snapshot"
            )
        body = _read_regular_at(
            self._require_open(),
            relative,
            label="published generation member",
        )
        if (len(body), _sha256(body)) != expected:
            raise PublicationIntegrityError(
                "published generation member differs from verified snapshot"
            )
        return body

    def __verify_snapshot_anchors(self) -> None:
        for relative in (
            "COMMITTED.json",
            "catalog/inventory.json",
            "receipt/artifact-inventory.json",
            "trace/manifest.json",
        ):
            self.__read_verified(relative)

    def close(self) -> None:
        self.__finalizer()

    def __enter__(self) -> PublishedGeneration:
        self._require_open()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


@dataclass(frozen=True)
class VerifiedCatalogSeries:
    instrument_id: str
    bar_interval_ns: str
    row_count: int
    first_source_open_ns: str | None
    last_source_open_ns: str | None
    row_stream_sha256: str

    def __post_init__(self) -> None:
        if type(self.instrument_id) is not str or not self.instrument_id:
            raise ValueError("verified catalog instrument_id is invalid")
        require_u64_string(self.bar_interval_ns)
        if int(self.bar_interval_ns) <= 0:
            raise ValueError("verified catalog duration must be positive")
        validate_json_count(self.row_count)
        if self.row_count <= 0:
            raise ValueError("verified catalog series cannot be empty")
        if self.first_source_open_ns is None or self.last_source_open_ns is None:
            raise ValueError("verified catalog series requires exact row bounds")
        require_u64_string(self.first_source_open_ns)
        require_u64_string(self.last_source_open_ns)
        if int(self.first_source_open_ns) > int(self.last_source_open_ns):
            raise ValueError("verified catalog row bounds are reversed")
        require_sha256(self.row_stream_sha256, field_name="row_stream_sha256")

    def to_dict(self) -> dict[str, object]:
        return {
            "instrument_id": self.instrument_id,
            "bar_interval_ns": self.bar_interval_ns,
            "row_count": self.row_count,
            "first_source_open_ns": self.first_source_open_ns,
            "last_source_open_ns": self.last_source_open_ns,
            "row_stream_sha256": self.row_stream_sha256,
        }


@dataclass(frozen=True)
class CatalogVerification:
    verifier_id: str
    dataset_content_id: str
    series: tuple[VerifiedCatalogSeries, ...]

    def __post_init__(self) -> None:
        validate_registry_id(self.verifier_id)
        require_sha256(self.dataset_content_id, field_name="dataset_content_id")
        if type(self.series) is not tuple or not self.series:
            raise ValueError("catalog verification requires exact series")
        if any(type(item) is not VerifiedCatalogSeries for item in self.series):
            raise TypeError("catalog verification series values must be exact")
        keys = tuple(
            (item.instrument_id.encode("utf-8"), int(item.bar_interval_ns))
            for item in self.series
        )
        if keys != tuple(sorted(keys)) or len(keys) != len(set(keys)):
            raise ValueError("catalog verification series are not canonical")

    def to_dict(self) -> dict[str, object]:
        return {
            "verifier_id": self.verifier_id,
            "dataset_content_id": self.dataset_content_id,
            "series": [item.to_dict() for item in self.series],
        }


@dataclass(frozen=True)
class _BoundCatalogVerification:
    verification: CatalogVerification
    source_lock: SourceLock

    def __post_init__(self) -> None:
        if type(self.verification) is not CatalogVerification:
            raise TypeError("bound catalog verification result must be exact")
        if type(self.source_lock) is not SourceLock:
            raise TypeError("bound catalog verifier source lock must be exact")
        object.__setattr__(
            self,
            "source_lock",
            SourceLock(
                source_id=self.source_lock.source_id,
                source_sha256=self.source_lock.source_sha256,
            ),
        )

    def to_dict(self) -> dict[str, object]:
        document = self.verification.to_dict()
        document["verifier_source_lock"] = {
            "source_id": self.source_lock.source_id,
            "source_sha256": self.source_lock.source_sha256,
        }
        return document


def _snapshot_dataset(value: DatasetContentIdentity) -> DatasetContentIdentity:
    if type(value) is not DatasetContentIdentity:
        raise TypeError("dataset_content must be exact DatasetContentIdentity")
    try:
        return DatasetContentIdentity(value.canonical_bytes, value.dataset_content_id)
    except (TypeError, ValueError) as exc:
        raise PublicationIntegrityError("dataset content identity is invalid") from exc


def _catalog_series_from_document(
    document: dict[str, object],
) -> tuple[dict[str, object], ...]:
    series = document.get("series")
    if type(series) is not list:
        raise PublicationIntegrityError("dataset content series are malformed")
    return tuple(series)


def _snapshot_coverage_result(value: CoverageResult) -> CoverageResult:
    if type(value) is not CoverageResult:
        raise TypeError("coverage_result must be an exact CoverageResult")
    try:
        return CoverageResult(
            schema_version=value.schema_version,
            stream_id=value.stream_id,
            instrument_id=value.instrument_id,
            duration_ns=value.duration_ns,
            window_start_ns=value.window_start_ns,
            window_end_exclusive_ns=value.window_end_exclusive_ns,
            expected_first_open_ns=value.expected_first_open_ns,
            expected_last_open_ns=value.expected_last_open_ns,
            observed_first_open_ns=value.observed_first_open_ns,
            observed_last_open_ns=value.observed_last_open_ns,
            expected_count=value.expected_count,
            observed_count=value.observed_count,
            identical_overlap_count=value.identical_overlap_count,
            identical_overlap_evidence=tuple(
                IdenticalOverlapEvidence(
                    source_open_ns=item.source_open_ns,
                    logical_payload_sha256=item.logical_payload_sha256,
                    source_artifact_ids=tuple(item.source_artifact_ids),
                )
                for item in value.identical_overlap_evidence
            ),
            observation_evidence=tuple(
                CanonicalObservationEvidence(
                    source_open_ns=item.source_open_ns,
                    logical_payload_sha256=item.logical_payload_sha256,
                    source_artifact_ids=tuple(item.source_artifact_ids),
                    repaired_source_artifact_ids=tuple(
                        item.repaired_source_artifact_ids
                    ),
                )
                for item in value.observation_evidence
            ),
            repaired_count=value.repaired_count,
            missing_count=value.missing_count,
            pre_listing_count=value.pre_listing_count,
            first_public_open_ns=value.first_public_open_ns,
            pre_listing_first_open_ns=value.pre_listing_first_open_ns,
            pre_listing_last_open_ns=value.pre_listing_last_open_ns,
            pre_listing_evidence_id=value.pre_listing_evidence_id,
            pre_listing_response_sha256=value.pre_listing_response_sha256,
            repaired_open_ns=tuple(value.repaired_open_ns),
            missing_open_ns=tuple(value.missing_open_ns),
            status=value.status,
        )
    except (TypeError, ValueError) as exc:
        raise PublicationIntegrityError("coverage result is invalid") from exc


def build_series_coverage_evidence(
    coverage_result: CoverageResult,
    *,
    request_lock: RequestLock,
    dataset_content: DatasetContentIdentity,
    rest_repair_ids: tuple[str, ...],
    pre_listing_retrieval_id: str | None,
) -> dict[str, object]:
    """Build receipt coverage solely from qualified acquisition/dataset facts."""

    coverage = _snapshot_coverage_result(coverage_result)
    coverage.require_qualified()
    request = _reconstruct_request_lock(request_lock)
    dataset = _snapshot_dataset(dataset_content)
    if dataset.document.get("request_lock_id") != request.request_lock_id:
        raise PublicationIntegrityError(
            "coverage dataset does not match the request lock"
        )
    request_window = request.document["resolved_window"]
    if type(request_window) is not dict:
        raise AssertionError("validated request lock lost its resolved window")
    if (
        coverage.window_start_ns != request_window["start_ns"]
        or coverage.window_end_exclusive_ns != request_window["end_exclusive_ns"]
    ):
        raise PublicationIntegrityError(
            "coverage window does not match the request lock"
        )
    expected_slots = expected_slot_bounds(
        start_ns=coverage.window_start_ns,
        end_exclusive_ns=coverage.window_end_exclusive_ns,
        duration_ns=coverage.duration_ns,
    )
    if type(rest_repair_ids) is not tuple or any(
        type(item) is not str or not item for item in rest_repair_ids
    ):
        raise TypeError("rest_repair_ids must contain exact nonempty strings")
    if rest_repair_ids != tuple(sorted(set(rest_repair_ids))):
        raise ValueError("rest_repair_ids must be unique and canonically ordered")
    if pre_listing_retrieval_id is not None and (
        type(pre_listing_retrieval_id) is not str or not pre_listing_retrieval_id
    ):
        raise TypeError(
            "pre_listing_retrieval_id must be an exact nonempty string or None"
        )

    matches = tuple(
        item
        for item in _catalog_series_from_document(dataset.document)
        if item.get("instrument_id") == coverage.instrument_id
        and item.get("bar_interval_ns") == coverage.duration_ns
    )
    if len(matches) != 1:
        raise PublicationIntegrityError(
            "coverage result does not identify exactly one dataset series"
        )
    series = matches[0]
    if (
        series.get("row_count") != coverage.observed_count
        or series.get("first_source_open_ns") != coverage.observed_first_open_ns
        or series.get("last_source_open_ns") != coverage.observed_last_open_ns
    ):
        raise PublicationIntegrityError(
            "coverage observations disagree with dataset content facts"
        )
    row_stream_sha256 = series.get("row_stream_sha256")
    if type(row_stream_sha256) is not str:
        raise PublicationIntegrityError("dataset series digest is malformed")
    require_sha256(row_stream_sha256, field_name="dataset series digest")
    if bool(rest_repair_ids) != bool(coverage.repaired_count):
        raise ValueError("REST repair identifiers disagree with repaired coverage")

    pre_listing: dict[str, object] | None
    if coverage.pre_listing_count:
        if pre_listing_retrieval_id is None:
            raise ValueError("pre-listing coverage requires a retrieval identifier")
        if (
            coverage.first_public_open_ns is None
            or coverage.pre_listing_evidence_id is None
            or coverage.pre_listing_response_sha256 is None
        ):
            raise PublicationIntegrityError("pre-listing coverage lost its first bar")
        if coverage.pre_listing_evidence_id != pre_listing_retrieval_id:
            raise PublicationIntegrityError(
                "pre-listing evidence does not match its retrieval"
            )
        pre_listing = {
            "schema_version": "nt-v4-validation-pre-listing/v1",
            "first_public_open_ns": coverage.first_public_open_ns,
            "retrieval_id": pre_listing_retrieval_id,
            "evidence_id": coverage.pre_listing_evidence_id,
            "response_sha256": coverage.pre_listing_response_sha256,
        }
        expected_first_open_ns = coverage.pre_listing_first_open_ns
    else:
        if pre_listing_retrieval_id is not None:
            raise ValueError(
                "pre-listing retrieval cannot accompany zero pre-listing rows"
            )
        pre_listing = None
        expected_first_open_ns = coverage.expected_first_open_ns
    if (
        expected_first_open_ns is None
        or coverage.expected_last_open_ns is None
        or coverage.observed_first_open_ns is None
        or coverage.observed_last_open_ns is None
    ):
        raise PublicationIntegrityError("receipt coverage requires nonempty bounds")

    return {
        "schema_version": "nt-v4-validation-series-coverage/v1",
        "instrument_id": coverage.instrument_id,
        "bar_interval_ns": coverage.duration_ns,
        "window_start_ns": coverage.window_start_ns,
        "window_end_exclusive_ns": coverage.window_end_exclusive_ns,
        "expected_open_ns_sha256": _slot_set_sha256(
            expected_slots.iter_open_times_ns()
        ),
        "expected_first_source_open_ns": expected_first_open_ns,
        "expected_last_source_open_ns": coverage.expected_last_open_ns,
        "observed_first_source_open_ns": coverage.observed_first_open_ns,
        "observed_last_source_open_ns": coverage.observed_last_open_ns,
        "expected_row_count": coverage.expected_count + coverage.pre_listing_count,
        "observed_row_count": coverage.observed_count,
        "identical_overlap_count": coverage.identical_overlap_count,
        "repaired_row_count": coverage.repaired_count,
        "missing_row_count": coverage.missing_count,
        "conflicting_row_count": 0,
        "row_stream_sha256": row_stream_sha256,
        "rest_repair_ids": list(rest_repair_ids),
        "repaired_open_ns": list(coverage.repaired_open_ns),
        "pre_listing": pre_listing,
        "status": "complete",
    }


def _validate_catalog_verification(
    verification: CatalogVerification,
    *,
    dataset_content: DatasetContentIdentity,
    verifier_id: str,
) -> CatalogVerification:
    if type(verification) is not CatalogVerification:
        raise TypeError("catalog verifier returned an invalid result")
    snapshot = CatalogVerification(
        verifier_id=verification.verifier_id,
        dataset_content_id=verification.dataset_content_id,
        series=tuple(
            VerifiedCatalogSeries(
                instrument_id=item.instrument_id,
                bar_interval_ns=item.bar_interval_ns,
                row_count=item.row_count,
                first_source_open_ns=item.first_source_open_ns,
                last_source_open_ns=item.last_source_open_ns,
                row_stream_sha256=item.row_stream_sha256,
            )
            for item in verification.series
        ),
    )
    if snapshot.verifier_id != verifier_id:
        raise PublicationIntegrityError("catalog verifier identity mismatch")
    if snapshot.dataset_content_id != dataset_content.dataset_content_id:
        raise PublicationIntegrityError(
            "catalog verification dataset identity mismatch"
        )
    expected = _catalog_series_from_document(dataset_content.document)
    actual = tuple(item.to_dict() for item in snapshot.series)
    if actual != expected:
        raise PublicationIntegrityError(
            "catalog verification does not match dataset content series"
        )
    return snapshot


class _CatalogCapability:
    __slots__ = (
        "descriptor",
        "entries",
        "reader_state",
        "closed",
        "iterators",
        "next_iterator_id",
        "__weakref__",
    )

    def __init__(
        self,
        catalog_fd: int,
        entries: dict[str, tuple[int, str]],
        reader_state: dict[str, int],
    ) -> None:
        self.descriptor = catalog_fd
        self.entries = entries
        self.closed = False
        self.reader_state = reader_state
        self.iterators: dict[int, tuple[int, int]] = {}
        self.next_iterator_id = 1
        reader_state["active"] += 1

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            for token in tuple(self.iterators):
                self.close_iterator(token)
            self.reader_state["active"] -= 1
            os.close(self.descriptor)

    def close_iterator(self, token: int) -> None:
        descriptors = self.iterators.pop(token, None)
        if descriptors is None:
            return
        descriptor, parent_fd = descriptors
        for item in (descriptor, parent_fd):
            try:
                os.close(item)
            except OSError:
                pass

    def read_bytes(self, relative_path: str) -> bytes:
        if self.closed:
            raise RuntimeError("catalog reader is closed")
        relative = _relative_name(relative_path)
        expected = self.entries.get(relative)
        if expected is None:
            raise ValueError("catalog path is not present in finalized inventory")
        body = _read_regular_at(self.descriptor, relative, label="catalog")
        if (len(body), _sha256(body)) != expected:
            raise PublicationIntegrityError(
                "catalog file differs from finalized inventory"
            )
        return body

    def paths(self) -> tuple[str, ...]:
        if self.closed:
            raise RuntimeError("catalog reader is closed")
        return tuple(sorted(self.entries, key=lambda value: value.encode("utf-8")))

    def iter_chunks(
        self,
        relative_path: str,
        *,
        chunk_size: int,
    ) -> _CatalogChunkIterator:
        if self.closed:
            raise RuntimeError("catalog reader is closed")
        if type(chunk_size) is not int or chunk_size <= 0:
            raise ValueError("catalog chunk_size must be a positive exact integer")
        relative = _relative_name(relative_path)
        expected = self.entries.get(relative)
        if expected is None:
            raise ValueError("catalog path is not present in finalized inventory")
        parent_fd, name, _ = _open_parent_beneath(
            self.descriptor,
            relative,
            create=False,
            root_path=Path("/catalog"),
            durability=DurabilityOps(),
        )
        try:
            descriptor = os.open(
                name,
                os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
                dir_fd=parent_fd,
            )
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise PublicationIntegrityError("unsafe catalog file")
        except BaseException:
            os.close(parent_fd)
            raise
        token = self.next_iterator_id
        self.next_iterator_id += 1
        self.iterators[token] = (descriptor, parent_fd)
        return _CatalogChunkIterator(
            self,
            token=token,
            descriptor=descriptor,
            chunk_size=chunk_size,
            expected=expected,
        )


class _CatalogChunkIterator:
    __slots__ = (
        "_capability",
        "_token",
        "_descriptor",
        "_chunk_size",
        "_expected",
        "_digest",
        "_size",
        "_closed",
        "_finalizer",
        "__weakref__",
    )

    def __init__(
        self,
        capability: _CatalogCapability,
        *,
        token: int,
        descriptor: int,
        chunk_size: int,
        expected: tuple[int, str],
    ) -> None:
        self._capability = capability
        self._token = token
        self._descriptor = descriptor
        self._chunk_size = chunk_size
        self._expected = expected
        self._digest = hashlib.sha256()
        self._size = 0
        self._closed = False
        self._finalizer = weakref.finalize(
            self,
            capability.close_iterator,
            token,
        )

    def __iter__(self) -> _CatalogChunkIterator:
        return self

    def __next__(self) -> bytes:
        if self._closed or self._capability.closed:
            raise RuntimeError("catalog reader closed its chunk iterator")
        if self._token not in self._capability.iterators:
            self._closed = True
            raise RuntimeError("catalog reader closed its chunk iterator")
        chunk = os.read(self._descriptor, self._chunk_size)
        if chunk:
            self._digest.update(chunk)
            self._size += len(chunk)
            return chunk
        if (self._size, self._digest.hexdigest()) != self._expected:
            self.close()
            raise PublicationIntegrityError(
                "catalog file differs from finalized inventory"
            )
        self.close()
        raise StopIteration

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._finalizer()


class _CatalogReader:
    __slots__ = ("__capability", "__finalizer", "__weakref__")

    def __init__(
        self,
        catalog_fd: int,
        entries: dict[str, tuple[int, str]],
        reader_state: dict[str, int],
    ) -> None:
        capability = _CatalogCapability(catalog_fd, entries, reader_state)
        self.__capability = capability
        self.__finalizer = weakref.finalize(self, capability.close)

    def __enter__(self) -> _CatalogReader:
        return self

    def __exit__(self, _type: object, _value: object, _traceback: object) -> None:
        self.close()

    def close(self) -> None:
        self.__finalizer()

    def read_bytes(self, relative_path: str) -> bytes:
        return self.__capability.read_bytes(relative_path)

    def paths(self) -> tuple[str, ...]:
        return self.__capability.paths()

    def iter_chunks(
        self,
        relative_path: str,
        *,
        chunk_size: int = 64 * 1024,
    ) -> Iterator[bytes]:
        return self.__capability.iter_chunks(
            relative_path,
            chunk_size=chunk_size,
        )


def _run_catalog_verifier(
    *,
    reader: _CatalogReader,
    dataset_content: DatasetContentIdentity,
    verifier_id: str,
    verifier_registry: ReviewedRegistry[object],
    expected_source_lock: SourceLock | None = None,
) -> _BoundCatalogVerification:
    validate_registry_id(verifier_id)
    if type(verifier_registry) is not ReviewedRegistry:
        raise TypeError("catalog_verifier_registry must be exact ReviewedRegistry")
    try:
        registration = verifier_registry.resolve(
            verifier_id,
            expected_source_lock=expected_source_lock,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise PublicationIntegrityError(
            "catalog verifier registry source-lock mismatch"
        ) from exc
    verifier = registration.factory()
    if getattr(verifier, "verifier_id", None) != verifier_id:
        raise PublicationIntegrityError("registered catalog verifier identity mismatch")
    verify = getattr(verifier, "verify", None)
    if not callable(verify):
        raise TypeError("registered catalog verifier must implement verify")
    try:
        result = verify(reader, dataset_content)
    except PublicationIntegrityError:
        raise
    except (AssertionError, TypeError, ValueError) as exc:
        raise PublicationIntegrityError("catalog verification failed") from exc
    return _BoundCatalogVerification(
        verification=_validate_catalog_verification(
            result,
            dataset_content=dataset_content,
            verifier_id=verifier_id,
        ),
        source_lock=registration.source_lock,
    )


def _run_provider_proof_validator(
    *,
    provider_adapter_id: str,
    parsed_provenance: dict[str, object],
    root_fd: int,
    artifact_inventory: dict[str, dict[str, object]],
    validator_registry: ReviewedRegistry[object] | None,
    expected_source_lock: SourceLock | None = None,
) -> dict[str, object] | None:
    repairs = parsed_provenance["rest_repairs"]
    coverage = parsed_provenance["coverage"]
    retrievals = parsed_provenance["retrievals"]
    needs_validation = bool(repairs) or any(
        type(record) is dict and record.get("pre_listing") is not None
        for record in coverage
    )
    if not needs_validation:
        return None
    if type(validator_registry) is not ReviewedRegistry:
        raise PublicationIntegrityError(
            "provider proof registry is required for REST or pre-listing evidence"
        )
    try:
        registration = validator_registry.resolve(
            provider_adapter_id,
            expected_source_lock=expected_source_lock,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise PublicationIntegrityError(
            "provider proof registry source-lock mismatch"
        ) from exc
    validator = registration.factory()
    if getattr(validator, "provider_adapter_id", None) != provider_adapter_id:
        raise PublicationIntegrityError(
            "registered provider proof validator identity mismatch"
        )
    validate = getattr(validator, "validate_publication_proofs", None)
    if not callable(validate):
        raise TypeError(
            "registered provider proof validator must implement "
            "validate_publication_proofs"
        )

    def read_artifact(relative_path: str) -> bytes:
        relative = _relative_name(relative_path)
        if relative not in artifact_inventory:
            raise PublicationIntegrityError(
                "provider proof requested an unbound artifact"
            )
        return _read_regular_at(
            root_fd,
            relative,
            label="provider proof artifact",
        )

    try:
        validate(
            rest_repairs=repairs,
            coverage=coverage,
            retrievals=retrievals,
            read_artifact=read_artifact,
        )
    except PublicationIntegrityError:
        raise
    except (AssertionError, TypeError, ValueError) as exc:
        raise PublicationIntegrityError(
            f"provider proof validation failed: {exc}"
        ) from exc
    return {
        "provider_adapter_id": provider_adapter_id,
        "validator_source_lock": {
            "source_id": registration.source_lock.source_id,
            "source_sha256": registration.source_lock.source_sha256,
        },
    }


def _catalog_verification_from_document(value: object) -> _BoundCatalogVerification:
    if type(value) is not dict or set(value) != {
        "verifier_id",
        "verifier_source_lock",
        "dataset_content_id",
        "series",
    }:
        raise PublicationIntegrityError("catalog verification field shape mismatch")
    raw_series = value["series"]
    if type(raw_series) is not list:
        raise PublicationIntegrityError("catalog verification series are malformed")
    try:
        rebuilt: list[VerifiedCatalogSeries] = []
        fields = {
            "instrument_id",
            "bar_interval_ns",
            "row_count",
            "first_source_open_ns",
            "last_source_open_ns",
            "row_stream_sha256",
        }
        for item in raw_series:
            if type(item) is not dict or set(item) != fields:
                raise ValueError("catalog verification series field shape mismatch")
            rebuilt.append(VerifiedCatalogSeries(**item))
        series = tuple(rebuilt)
        raw_source_lock = value["verifier_source_lock"]
        if type(raw_source_lock) is not dict or set(raw_source_lock) != {
            "source_id",
            "source_sha256",
        }:
            raise ValueError("catalog verifier source lock is malformed")
        return _BoundCatalogVerification(
            verification=CatalogVerification(
                verifier_id=value["verifier_id"],
                dataset_content_id=value["dataset_content_id"],
                series=series,
            ),
            source_lock=SourceLock(
                source_id=raw_source_lock["source_id"],
                source_sha256=raw_source_lock["source_sha256"],
            ),
        )
    except (TypeError, ValueError) as exc:
        raise PublicationIntegrityError("catalog verification is malformed") from exc


def _catalog_reader_from_generation(root_fd: int) -> _CatalogReader:
    entries = _inventory_entries(
        root_fd,
        "catalog/inventory.json",
        schema_version=CATALOG_INVENTORY_SCHEMA_VERSION,
        prefixes=("catalog",),
        label="catalog",
        excluded=frozenset({"catalog/inventory.json"}),
    )
    relative_entries = {
        path.removeprefix("catalog/"): (
            entry["size_bytes"],
            entry["sha256"],
        )
        for path, entry in entries.items()
    }
    catalog_fd = _open_directory_at(root_fd, "catalog", label="catalog")
    return _CatalogReader(catalog_fd, relative_entries, {"active": 0})


class GenerationPublisher:
    """Own one publication root and issue request-scoped staging sessions."""

    def __init__(
        self,
        root: Path,
        *,
        durability: object | None = None,
        device_id: Callable[[Path], int] | None = None,
    ) -> None:
        if not isinstance(root, Path):
            raise TypeError("publication root must be a pathlib Path")
        self.durability = durability if durability is not None else DurabilityOps()
        self.root, root_fd = _ensure_directory_path(root, self.durability)
        self._device_id = (
            device_id if device_id is not None else lambda path: path.stat().st_dev
        )
        try:
            for name in ("staging", "generations", "locks"):
                child, _ = _create_directory_at(
                    root_fd,
                    name,
                    parent_path=self.root,
                    durability=self.durability,
                    exist_ok=True,
                )
                os.close(child)
        except BaseException:
            os.close(root_fd)
            raise
        self._root_fd: int | None = root_fd
        root_metadata = os.fstat(root_fd)
        self._root_identity = (root_metadata.st_dev, root_metadata.st_ino)
        self._root_finalizer = weakref.finalize(self, os.close, root_fd)

    def close(self) -> None:
        if self._root_fd is not None:
            self._root_fd = None
            self._root_finalizer()

    def _pinned_root_descriptor(self) -> int:
        if self._root_fd is None:
            raise RuntimeError("generation publisher is closed")
        try:
            _, lexical_fd = _open_directory_path(self.root)
        except PublicationIntegrityError as exc:
            raise PublicationIntegrityError(
                "publication root capability path changed"
            ) from exc
        try:
            metadata = os.fstat(lexical_fd)
            if (metadata.st_dev, metadata.st_ino) != self._root_identity:
                raise PublicationIntegrityError(
                    "publication root inode or device changed"
                )
        finally:
            os.close(lexical_fd)
        return os.dup(self._root_fd)

    def begin(self, request_lock: RequestLock, *, run_id: str) -> _PublicationSession:
        if type(request_lock) is not RequestLock:
            raise TypeError("request_lock must be an exact RequestLock")
        request_lock = _reconstruct_request_lock(request_lock)
        if type(run_id) is not str or _RUN_ID_RE.fullmatch(run_id) is None:
            raise ValueError("run_id has an unsafe or unsupported form")
        root_fd = self._pinned_root_descriptor()
        locks_fd = staging_fd = generations_fd = None
        lock_descriptor: int | None = None
        run_fd: int | None = None
        try:
            locks_fd = _open_directory_at(root_fd, "locks", label="locks")
            staging_fd = _open_directory_at(root_fd, "staging", label="staging")
            generations_fd = _open_directory_at(
                root_fd, "generations", label="generations"
            )
            lock_name = f"{request_lock.request_lock_id}.lock"
            existed = True
            try:
                os.stat(lock_name, dir_fd=locks_fd, follow_symlinks=False)
            except FileNotFoundError:
                existed = False
            lock_descriptor = os.open(
                lock_name,
                os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0),
                0o600,
                dir_fd=locks_fd,
            )
            if not stat.S_ISREG(os.fstat(lock_descriptor).st_mode):
                raise PublicationIntegrityError("request lock file is unsafe")
            os.fchmod(lock_descriptor, 0o600)
            if not existed:
                os.fsync(lock_descriptor)
                os.fsync(locks_fd)
                _record_directory_fsync(self.durability, self.root / "locks")
            try:
                fcntl.flock(lock_descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno in (errno.EACCES, errno.EAGAIN):
                    raise RequestLockContendedError(
                        "request lock is already held"
                    ) from exc
                raise
            try:
                run_fd, _ = _create_directory_at(
                    staging_fd,
                    run_id,
                    parent_path=self.root / "staging",
                    durability=self.durability,
                    exist_ok=False,
                )
            except FileExistsError as exc:
                raise RuntimeError(
                    "staging run already exists and is quarantined"
                ) from exc
            run_root = self.root / "staging" / run_id
            generations_path = self.root / "generations"
            if os.fstat(run_fd).st_dev != os.fstat(
                generations_fd
            ).st_dev or self._device_id(run_root) != self._device_id(generations_path):
                raise RuntimeError(
                    "staging and generation destination are on different devices"
                )
            for name in _FIXED_DIRECTORIES:
                child, _ = _create_directory_at(
                    run_fd,
                    name,
                    parent_path=run_root,
                    durability=self.durability,
                    exist_ok=False,
                )
                os.close(child)
            session = _PublicationSession(
                publisher=self,
                request_lock=request_lock,
                run_id=run_id,
                run_root=run_root,
                run_fd=run_fd,
                lock_descriptor=lock_descriptor,
                root_fd=root_fd,
                staging_fd=staging_fd,
                generations_fd=generations_fd,
            )
            run_fd = None
            lock_descriptor = None
            root_fd = None
            staging_fd = None
            generations_fd = None
            return session
        except BaseException:
            if lock_descriptor is not None:
                os.close(lock_descriptor)
            if run_fd is not None:
                os.close(run_fd)
            raise
        finally:
            for descriptor in (locks_fd, staging_fd, generations_fd, root_fd):
                if descriptor is not None:
                    os.close(descriptor)


def _release_session_resources(resources: dict[str, int | None]) -> None:
    run_fd = resources.get("run_fd")
    if run_fd is not None:
        resources["run_fd"] = None
        try:
            os.close(run_fd)
        except OSError:
            pass
    lock_descriptor = resources.get("lock_descriptor")
    if lock_descriptor is not None:
        resources["lock_descriptor"] = None
        try:
            fcntl.flock(lock_descriptor, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(lock_descriptor)
        except OSError:
            pass
    for key in ("staging_fd", "generations_fd", "root_fd"):
        descriptor = resources.get(key)
        if descriptor is not None:
            resources[key] = None
            try:
                os.close(descriptor)
            except OSError:
                pass


class _PublicationSession:
    def __init__(
        self,
        *,
        publisher: GenerationPublisher,
        request_lock: RequestLock,
        run_id: str,
        run_root: Path,
        run_fd: int,
        lock_descriptor: int,
        root_fd: int,
        staging_fd: int,
        generations_fd: int,
    ) -> None:
        self._publisher = publisher
        self._request_lock = request_lock
        self._run_id = run_id
        self._run_root = run_root
        self._run_fd: int | None = run_fd
        self._lock_descriptor: int | None = lock_descriptor
        self._root_fd: int | None = root_fd
        self._staging_fd: int | None = staging_fd
        self._generations_fd: int | None = generations_fd
        self._artifact_final = False
        self._catalog_final = False
        self._receipt_final = False
        self._trace_final = False
        self._catalog_reads_closed = False
        self._reader_state = {"active": 0}
        self._published: PublishedGeneration | None = None
        self._catalog_verifier_id: str | None = None
        self._catalog_verifier_source_lock: SourceLock | None = None
        self._catalog_verifier_registry: ReviewedRegistry[object] | None = None
        self._provider_proof_registry: ReviewedRegistry[object] | None = None
        self._dataset_content: DatasetContentIdentity | None = None
        self._artifact_store: StagingArtifactStore | None = None
        self._resource_state: dict[str, int | None] = {
            "run_fd": run_fd,
            "lock_descriptor": lock_descriptor,
            "root_fd": root_fd,
            "staging_fd": staging_fd,
            "generations_fd": generations_fd,
        }
        self._resource_finalizer = weakref.finalize(
            self,
            _release_session_resources,
            self._resource_state,
        )

    def __enter__(self) -> _PublicationSession:
        return self

    def __exit__(self, _type: object, _value: object, _traceback: object) -> None:
        self.close()

    def close(self) -> None:
        if self._artifact_store is not None:
            self._artifact_store.revoke()
        self._resource_finalizer()
        self._run_fd = None
        self._lock_descriptor = None
        self._staging_fd = None
        self._generations_fd = None
        self._root_fd = None

    def _ensure_open(self) -> int:
        if (
            self._lock_descriptor is None
            or self._run_fd is None
            or self._root_fd is None
            or self._staging_fd is None
            or self._generations_fd is None
        ):
            raise RuntimeError("publication session is closed")
        return self._run_fd

    def _validate_held_publication_parents(self) -> None:
        self._ensure_open()
        if (
            self._root_fd is None
            or self._staging_fd is None
            or self._generations_fd is None
        ):
            raise AssertionError("open session lost held publication parents")
        try:
            _, lexical_root_fd = _open_directory_path(self._publisher.root)
        except PublicationIntegrityError as exc:
            raise PublicationIntegrityError(
                "publication root path changed before final rename"
            ) from exc
        try:
            root_expected = os.fstat(self._root_fd)
            root_actual = os.fstat(lexical_root_fd)
            if (root_expected.st_dev, root_expected.st_ino) != (
                root_actual.st_dev,
                root_actual.st_ino,
            ):
                raise PublicationIntegrityError(
                    "publication root inode changed before final rename"
                )
        finally:
            os.close(lexical_root_fd)
        for name, held_fd in (
            ("staging", self._staging_fd),
            ("generations", self._generations_fd),
        ):
            current = _open_directory_at(self._root_fd, name, label=name)
            try:
                expected = os.fstat(held_fd)
                actual = os.fstat(current)
                if (expected.st_dev, expected.st_ino) != (
                    actual.st_dev,
                    actual.st_ino,
                ):
                    raise PublicationIntegrityError(
                        f"publication {name} parent inode changed"
                    )
            finally:
                os.close(current)

    def _write(self, capability: str, relative_path: str, body: bytes) -> None:
        run_fd = self._ensure_open()
        relative = _relative_name(relative_path)
        _secure_write(
            run_fd,
            self._run_root,
            f"{capability}/{relative}",
            body,
            durability=self._publisher.durability,
        )

    def write_raw(self, relative_path: str, body: bytes) -> None:
        if self._artifact_final:
            raise RuntimeError("artifact inventory is finalized and immutable")
        self._write("raw", relative_path, body)

    def write_rest(self, relative_path: str, body: bytes) -> None:
        if self._artifact_final:
            raise RuntimeError("artifact inventory is finalized and immutable")
        self._write("rest", relative_path, body)

    def write_catalog(self, relative_path: str, body: bytes) -> None:
        if self._catalog_final:
            raise RuntimeError("catalog is finalized and immutable")
        self._write("catalog", relative_path, body)

    def write_trace(self, relative_path: str, body: bytes) -> None:
        if self._trace_final:
            raise RuntimeError("trace is finalized and immutable")
        self._write("trace", relative_path, body)

    def open_artifact_store(self) -> StagingArtifactStore:
        """Issue the sole raw/REST store capability for this staging session."""

        run_fd = self._ensure_open()
        if self._artifact_final:
            raise RuntimeError("artifact inventory is finalized and immutable")
        if self._artifact_store is not None:
            raise RuntimeError("artifact staging capability was already issued")
        store = StagingArtifactStore._from_directory_fd(
            self._run_root,
            os.dup(run_fd),
        )
        self._artifact_store = store
        return store

    def bind_artifact_reference(
        self,
        reference: StoredArtifactReference,
    ) -> dict[str, object]:
        """Convert one store-scoped reference into canonical receipt evidence."""

        run_fd = self._ensure_open()
        if type(reference) is not StoredArtifactReference:
            raise TypeError("artifact reference must be exact")
        if self._artifact_store is None or not self._artifact_store.owns_reference(
            reference
        ):
            raise PublicationIntegrityError(
                "artifact reference belongs to a foreign staging capability"
            )
        expected = _stream_file_reference(
            run_fd,
            reference.relative_path,
            label="staged artifact",
        )
        bound = {
            "path": reference.relative_path,
            "sha256": reference.sha256,
            "size_bytes": reference.size_bytes,
        }
        if expected != bound:
            raise PublicationIntegrityError(
                "staged artifact reference failed content-address validation"
            )
        return bound

    def _write_canonical(self, relative_path: str, document: object) -> bytes:
        body = canonical_json_bytes(document)
        _secure_write(
            self._ensure_open(),
            self._run_root,
            relative_path,
            body,
            durability=self._publisher.durability,
        )
        return body

    def finalize_artifact_inventory(self) -> None:
        run_fd = self._ensure_open()
        if self._artifact_final:
            raise RuntimeError("artifact inventory is already finalized")
        document = _inventory_document(
            ARTIFACT_INVENTORY_SCHEMA_VERSION,
            run_fd,
            ("raw", "rest"),
        )
        self._write_canonical("receipt/artifact-inventory.json", document)
        self._artifact_final = True

    def finalize_catalog_inventory(self) -> None:
        run_fd = self._ensure_open()
        if self._catalog_final:
            raise RuntimeError("catalog inventory is already finalized")
        document = _inventory_document(
            CATALOG_INVENTORY_SCHEMA_VERSION,
            run_fd,
            ("catalog",),
        )
        self._write_canonical("catalog/inventory.json", document)
        self._catalog_final = True

    def finalize_receipt(self, document: dict[str, object]) -> None:
        self._ensure_open()
        if self._receipt_final:
            raise RuntimeError("receipt is already finalized")
        parsed = _validate_document_object(document, label="receipt")
        if set(parsed) != {
            "schema_version",
            "run_id",
            "request_lock_id",
            "dataset_content_id",
            "dataset_row_proof",
            "status",
            "retrievals",
        }:
            raise ValueError("receipt field shape mismatch")
        if parsed.get("schema_version") != "nt-v4-validation-receipt/v1":
            raise ValueError("receipt schema version mismatch")
        if parsed.get("run_id") != self._run_id:
            raise ValueError("receipt run identity mismatch")
        require_sha256(parsed["request_lock_id"], field_name="request_lock_id")
        require_sha256(parsed["dataset_content_id"], field_name="dataset_content_id")
        proof_reference = parsed["dataset_row_proof"]
        if type(proof_reference) is not dict or set(proof_reference) != {
            "path",
            "sha256",
            "size_bytes",
        }:
            raise ValueError("receipt dataset row proof reference is malformed")
        if proof_reference["path"] != "receipt/dataset-row-proof.json":
            raise ValueError("receipt dataset row proof path mismatch")
        require_sha256(
            proof_reference["sha256"],
            field_name="dataset_row_proof.sha256",
        )
        if (
            type(proof_reference["size_bytes"]) is not int
            or proof_reference["size_bytes"] < 0
        ):
            raise ValueError("receipt dataset row proof size is invalid")
        if type(parsed["status"]) is not str or not parsed["status"]:
            raise ValueError("receipt status must be a nonempty exact string")
        if type(parsed["retrievals"]) is not list:
            raise TypeError("receipt retrievals must be an exact list")
        self._write_canonical("receipt/receipt.json", parsed)
        self._receipt_final = True

    def finalize_success_receipt(
        self,
        provenance: dict[str, object],
        *,
        dataset_content: DatasetContentIdentity,
        catalog_verifier_id: str,
        catalog_verifier_registry: ReviewedRegistry[object],
        provider_proof_registry: ReviewedRegistry[object] | None = None,
    ) -> None:
        run_fd = self._ensure_open()
        if self._receipt_final:
            raise RuntimeError("receipt is already finalized")
        if not self._artifact_final or not self._catalog_final:
            raise RuntimeError(
                "artifact and catalog inventories must precede success receipt"
            )
        if self._trace_final:
            raise RuntimeError("success receipt must precede trace finalization")
        dataset = _snapshot_dataset(dataset_content)
        request_document = self._request_lock.document
        dataset_document = dataset.document
        if (
            dataset_document.get("request_lock_id")
            != self._request_lock.request_lock_id
            or dataset_document.get("strategy_adapter_id")
            != request_document["strategy_adapter_id"]
            or dataset_document.get("provider_adapter_id")
            != request_document["provider_adapter_id"]
            or dataset_document.get("data_requirements_id")
            != request_document["data_requirements_id"]
        ):
            raise PublicationIntegrityError("dataset/request identity mismatch")
        artifact_entries = _inventory_entries(
            run_fd,
            "receipt/artifact-inventory.json",
            schema_version=ARTIFACT_INVENTORY_SCHEMA_VERSION,
            prefixes=("raw", "rest"),
            label="artifact",
            excluded=frozenset(),
        )
        parsed_provenance = _validate_success_provenance(
            provenance,
            root_fd=run_fd,
            artifact_inventory=artifact_entries,
            request_lock=self._request_lock,
            dataset_content=dataset,
        )
        provider_proof_verification = _run_provider_proof_validator(
            provider_adapter_id=request_document["provider_adapter_id"],
            parsed_provenance=parsed_provenance,
            root_fd=run_fd,
            artifact_inventory=artifact_entries,
            validator_registry=provider_proof_registry,
        )
        with self._open_catalog_reader_internal(allow_after_trace=False) as reader:
            verification = _run_catalog_verifier(
                reader=reader,
                dataset_content=dataset,
                verifier_id=catalog_verifier_id,
                verifier_registry=catalog_verifier_registry,
            )
        _secure_write(
            run_fd,
            self._run_root,
            "receipt/request-lock.json",
            self._request_lock._document_bytes,
            durability=self._publisher.durability,
        )
        _secure_write(
            run_fd,
            self._run_root,
            "receipt/dataset-content.json",
            dataset.canonical_bytes,
            durability=self._publisher.durability,
        )
        receipt = {
            "schema_version": RECEIPT_SCHEMA_VERSION,
            "run_id": self._run_id,
            "request_lock_id": self._request_lock.request_lock_id,
            "dataset_content_id": dataset.dataset_content_id,
            "source_identities": parsed_provenance["source_identities"],
            "configuration": parsed_provenance["configuration"],
            "resolved_universe": parsed_provenance["resolved_universe"],
            "resolved_window": request_document["resolved_window"],
            "retrievals": parsed_provenance["retrievals"],
            "rest_repairs": parsed_provenance["rest_repairs"],
            "coverage": parsed_provenance["coverage"],
            "catalog_inventory": self._bound_reference(
                "catalog/inventory.json",
                label="catalog inventory",
            ),
            "artifact_inventory": self._bound_reference(
                "receipt/artifact-inventory.json",
                label="artifact inventory",
            ),
            "catalog_verification": verification.to_dict(),
            "provider_proof_verification": provider_proof_verification,
            "tool_versions": parsed_provenance["tool_versions"],
            "terminal_status": "success",
        }
        self._write_canonical("receipt/receipt.json", receipt)
        self._dataset_content = dataset
        self._catalog_verifier_id = catalog_verifier_id
        self._catalog_verifier_source_lock = verification.source_lock
        self._catalog_verifier_registry = catalog_verifier_registry
        self._provider_proof_registry = provider_proof_registry
        self._receipt_final = True

    def open_catalog_reader(self) -> _CatalogReader:
        return self._open_catalog_reader_internal(allow_after_trace=False)

    def _open_catalog_reader_internal(
        self,
        *,
        allow_after_trace: bool,
    ) -> _CatalogReader:
        run_fd = self._ensure_open()
        if not self._catalog_final:
            raise RuntimeError("catalog inventory is not finalized")
        if not allow_after_trace and (self._catalog_reads_closed or self._trace_final):
            raise RuntimeError(
                "catalog read capability closed after trace finalization"
            )
        body = _read_regular_at(run_fd, "catalog/inventory.json", label="catalog")
        document = load_json_strict(body)
        if canonical_json_bytes(document) != body:
            raise PublicationIntegrityError("catalog inventory is not canonical")
        _validate_inventory(
            run_fd,
            document,
            schema_version=CATALOG_INVENTORY_SCHEMA_VERSION,
            prefixes=("catalog",),
            label="catalog",
            excluded=frozenset({"catalog/inventory.json"}),
        )
        if type(document) is not dict or type(document["files"]) is not list:
            raise AssertionError("validated catalog inventory changed type")
        entries = {
            str(entry["path"]).removeprefix("catalog/"): (
                entry["size_bytes"],
                entry["sha256"],
            )
            for entry in document["files"]
        }
        catalog_fd = _open_directory_at(run_fd, "catalog", label="catalog")
        return _CatalogReader(catalog_fd, entries, self._reader_state)

    def finalize_trace_manifest(self) -> None:
        run_fd = self._ensure_open()
        if self._reader_state["active"]:
            raise RuntimeError("cannot finalize trace while a catalog reader is active")
        if self._trace_final:
            raise RuntimeError("trace manifest is already finalized")
        document = _inventory_document(
            TRACE_MANIFEST_SCHEMA_VERSION,
            run_fd,
            ("trace",),
        )
        self._write_canonical("trace/manifest.json", document)
        self._trace_final = True
        self._catalog_reads_closed = True

    def _bound_reference(self, relative_path: str, *, label: str) -> dict[str, object]:
        body = _read_regular_at(self._ensure_open(), relative_path, label=label)
        parsed = load_json_strict(body)
        if canonical_json_bytes(parsed) != body:
            raise PublicationIntegrityError(f"{label} is not canonical")
        return _reference(relative_path, body)

    def _discard_exact_retry(self) -> None:
        run_fd = self._ensure_open()
        if self._staging_fd is None:
            raise AssertionError("open session lost the staging parent")
        _remove_tree_contents(run_fd)
        os.fsync(run_fd)
        os.close(run_fd)
        self._run_fd = None
        self._resource_state["run_fd"] = None
        os.rmdir(self._run_id, dir_fd=self._staging_fd)
        os.fsync(self._staging_fd)
        _record_directory_fsync(
            self._publisher.durability,
            self._publisher.root / "staging",
        )

    def publish(
        self,
        *,
        dataset_content: DatasetContentIdentity,
        storage_phase_ledger: StoragePhaseLedger | None = None,
    ) -> PublishedGeneration:
        run_fd = self._ensure_open()
        if storage_phase_ledger is None:
            raise ValueError("storage phase ledger is required for publication")
        if type(storage_phase_ledger) is not StoragePhaseLedger:
            raise TypeError("storage_phase_ledger must be exact")
        try:
            publication_input_ledger = StoragePhaseLedger.from_dict(
                storage_phase_ledger.to_dict()
            )
        except (TypeError, ValueError, RuntimeError) as exc:
            raise PublicationIntegrityError(
                "storage phase ledger failed canonical replay"
            ) from exc
        if publication_input_ledger != storage_phase_ledger:
            raise PublicationIntegrityError(
                "storage phase ledger differs from its canonical replay"
            )
        storage_phase_ledger = publication_input_ledger
        if storage_phase_ledger.complete or tuple(
            item.phase for item in storage_phase_ledger.measurements
        ) != ("after_acquisition", "after_catalog", "during_trace"):
            raise ValueError("publication requires storage gates through during_trace")
        dataset = _snapshot_dataset(dataset_content)
        request_document = self._request_lock.document
        dataset_document = dataset.document
        if (
            dataset_document.get("request_lock_id")
            != self._request_lock.request_lock_id
            or dataset_document.get("strategy_adapter_id")
            != request_document["strategy_adapter_id"]
            or dataset_document.get("provider_adapter_id")
            != request_document["provider_adapter_id"]
            or dataset_document.get("data_requirements_id")
            != request_document["data_requirements_id"]
        ):
            raise PublicationIntegrityError("dataset/request identity mismatch")
        if (
            storage_phase_ledger.data_identity_sha256
            != dataset_document["data_requirements_id"]
        ):
            raise PublicationIntegrityError(
                "storage ledger data identity differs from dataset requirements"
            )
        if self._reader_state["active"]:
            raise RuntimeError("catalog reader is active")
        if not all(
            (
                self._artifact_final,
                self._catalog_final,
                self._receipt_final,
                self._trace_final,
            )
        ):
            raise RuntimeError("all inventories, receipt, and trace must be finalized")
        if (
            self._dataset_content is None
            or self._catalog_verifier_id is None
            or self._catalog_verifier_source_lock is None
            or self._catalog_verifier_registry is None
            or self._dataset_content.dataset_content_id != dataset.dataset_content_id
            or self._dataset_content.canonical_bytes != dataset.canonical_bytes
        ):
            raise PublicationIntegrityError(
                "success receipt lacks the bound dataset catalog verification"
            )
        receipt_bytes = _read_regular_at(
            run_fd, "receipt/receipt.json", label="receipt"
        )
        receipt = load_json_strict(receipt_bytes)
        if type(receipt) is not dict:
            raise PublicationIntegrityError("receipt must be an exact object")
        if (
            receipt.get("run_id") != self._run_id
            or receipt.get("request_lock_id") != self._request_lock.request_lock_id
            or receipt.get("dataset_content_id") != dataset.dataset_content_id
        ):
            raise PublicationIntegrityError(
                "receipt run/request/dataset identity mismatch"
            )
        with self._open_catalog_reader_internal(allow_after_trace=True) as reader:
            verification = _run_catalog_verifier(
                reader=reader,
                dataset_content=dataset,
                verifier_id=self._catalog_verifier_id,
                verifier_registry=self._catalog_verifier_registry,
                expected_source_lock=self._catalog_verifier_source_lock,
            )
        if receipt.get("catalog_verification") != verification.to_dict():
            raise PublicationIntegrityError(
                "receipt catalog verification binding mismatch"
            )
        if self._artifact_store is not None:
            self._artifact_store.revoke()
        _verify_generation_payload_fd(run_fd, require_marker=False)
        commit_body: dict[str, object] = {
            "schema_version": GENERATION_SCHEMA_VERSION,
            "request_lock_id": self._request_lock.request_lock_id,
            "dataset_content_id": dataset.dataset_content_id,
            "run_id": self._run_id,
            "receipt": self._bound_reference("receipt/receipt.json", label="receipt"),
            "catalog_inventory": self._bound_reference(
                "catalog/inventory.json", label="catalog inventory"
            ),
            "trace_manifest": self._bound_reference(
                "trace/manifest.json", label="trace manifest"
            ),
            "artifact_inventory": self._bound_reference(
                "receipt/artifact-inventory.json", label="artifact inventory"
            ),
        }
        generation_id = _literal_id(GENERATION_SCHEMA_VERSION, commit_body)
        marker = {"generation_id": generation_id, "commit_body": commit_body}
        marker_bytes = canonical_json_bytes(marker)
        _secure_write(
            run_fd,
            self._run_root,
            "COMMITTED.json",
            marker_bytes,
            durability=self._publisher.durability,
        )
        os.fsync(run_fd)
        _record_directory_fsync(self._publisher.durability, self._run_root)

        if self._root_fd is None:
            raise AssertionError("open session lost the publication root")
        generation_bytes = _generation_inventory_bytes(run_fd)
        measured = dict(storage_phase_ledger.projected_components)
        attributed = (
            measured["source"] + measured["retained_market"] + measured["trace"]
        )
        if generation_bytes < attributed:
            raise PublicationIntegrityError(
                "final inventory is smaller than its measured phase components"
            )
        publication_ledger = storage_phase_ledger.advance(
            phase="before_publication",
            actual_component_bytes={"fixed": generation_bytes - attributed},
            source_identity_sha256=(storage_phase_ledger.source_identity_sha256),
            data_identity_sha256=storage_phase_ledger.data_identity_sha256,
            current_free_bytes=_current_free_bytes(self._root_fd),
            generation_bytes=generation_bytes,
        )

        def exact_existing() -> PublishedGeneration:
            self._validate_held_publication_parents()
            if self._generations_fd is None:
                raise AssertionError("open session lost held generations parent")
            existing_fd: int | None = None
            try:
                existing_fd = _open_directory_at(
                    self._generations_fd,
                    generation_id,
                    label="committed generation",
                )
                existing_commit = _validate_committed_generation_fd(
                    existing_fd,
                    generation_id,
                    catalog_verifier_registry=(self._catalog_verifier_registry),
                    provider_proof_registry=self._provider_proof_registry,
                )
                existing_marker = _read_regular_at(
                    existing_fd,
                    "COMMITTED.json",
                    label="commit marker",
                )
            except (FileNotFoundError, OSError, PublicationIntegrityError) as exc:
                if existing_fd is not None:
                    os.close(existing_fd)
                raise PublicationIntegrityError(
                    "generation destination exists but is not an exact retry"
                ) from exc
            if existing_marker != marker_bytes:
                os.close(existing_fd)
                raise PublicationIntegrityError(
                    "existing generation marker differs from idempotent retry"
                )
            self._validate_held_publication_parents()
            self._discard_exact_retry()
            try:
                if self._root_fd is None:
                    raise AssertionError("open session lost the publication root")
                completed_ledger = publication_ledger.advance(
                    phase="after_publication",
                    actual_component_bytes={},
                    source_identity_sha256=(publication_ledger.source_identity_sha256),
                    data_identity_sha256=publication_ledger.data_identity_sha256,
                    current_free_bytes=_current_free_bytes(self._root_fd),
                    generation_bytes=_generation_inventory_bytes(existing_fd),
                )
                opened = PublishedGeneration(
                    generation_fd=existing_fd,
                    generation_id=generation_id,
                    commit_body=existing_commit,
                    storage_phase_ledger=completed_ledger,
                )
            except BaseException:
                os.close(existing_fd)
                raise
            self._published = opened
            return opened

        self._validate_held_publication_parents()
        if self._generations_fd is None or self._staging_fd is None:
            raise AssertionError("open session lost held rename parents")
        committed_fd: int | None = None
        completed_ledger: StoragePhaseLedger | None = None
        try:
            destination_stat = os.stat(
                generation_id,
                dir_fd=self._generations_fd,
                follow_symlinks=False,
            )
        except FileNotFoundError:
            destination_stat = None
        if destination_stat is not None:
            if not stat.S_ISDIR(destination_stat.st_mode):
                raise PublicationIntegrityError("generation destination is unsafe")
            return exact_existing()
        try:
            getattr(self._publisher.durability, "atomic_rename_at")(
                self._staging_fd,
                self._run_id,
                self._generations_fd,
                generation_id,
            )
        except OSError as exc:
            if exc.errno in (errno.EEXIST, errno.ENOTEMPTY):
                return exact_existing()
            raise PublicationIntegrityError("atomic generation rename failed") from exc
        try:
            getattr(self._publisher.durability, "fsync_directory_fd")(
                self._generations_fd
            )
            self._validate_held_publication_parents()
            committed_fd = _open_directory_at(
                self._generations_fd,
                generation_id,
                label="post-rename committed generation",
            )
            post_commit = _validate_committed_generation_fd(
                committed_fd,
                generation_id,
                catalog_verifier_registry=self._catalog_verifier_registry,
                provider_proof_registry=self._provider_proof_registry,
            )
            if post_commit != commit_body:
                raise PublicationIntegrityError(
                    "post-rename generation commit body changed"
                )
            if self._root_fd is None:
                raise AssertionError("open session lost the publication root")
            completed_ledger = publication_ledger.advance(
                phase="after_publication",
                actual_component_bytes={},
                source_identity_sha256=(publication_ledger.source_identity_sha256),
                data_identity_sha256=publication_ledger.data_identity_sha256,
                current_free_bytes=_current_free_bytes(self._root_fd),
                generation_bytes=_generation_inventory_bytes(committed_fd),
            )
        except BaseException as exc:
            if committed_fd is not None:
                os.close(committed_fd)
                committed_fd = None
            try:
                getattr(self._publisher.durability, "atomic_rename_at")(
                    self._generations_fd,
                    generation_id,
                    self._staging_fd,
                    self._run_id,
                )
                getattr(self._publisher.durability, "fsync_directory_fd")(
                    self._generations_fd
                )
                getattr(self._publisher.durability, "fsync_directory_fd")(
                    self._staging_fd
                )
            except BaseException as rollback_exc:
                raise PublicationIntegrityError(
                    "post-rename generation validation failed and quarantine failed"
                ) from rollback_exc
            raise PublicationIntegrityError(
                "post-rename generation validation failed; generation quarantined"
            ) from exc
        published = PublishedGeneration(
            generation_fd=committed_fd,
            generation_id=generation_id,
            commit_body=commit_body,
            storage_phase_ledger=completed_ledger,
        )
        self._published = published
        return published


def _remove_tree_contents(root_fd: int) -> None:
    for name in os.listdir(root_fd):
        metadata = os.stat(name, dir_fd=root_fd, follow_symlinks=False)
        if stat.S_ISDIR(metadata.st_mode):
            child = _open_directory_at(root_fd, name, label="retry staging")
            try:
                _remove_tree_contents(child)
            finally:
                os.close(child)
            os.rmdir(name, dir_fd=root_fd)
        elif stat.S_ISREG(metadata.st_mode):
            os.unlink(name, dir_fd=root_fd)
        else:
            raise PublicationIntegrityError(
                "exact-retry staging contains an unsafe member"
            )


def _verify_reference(
    root_fd: int,
    reference: object,
    expected_path: str,
    label: str,
) -> bytes:
    if type(reference) is not dict or set(reference) != {
        "path",
        "sha256",
        "size_bytes",
    }:
        raise PublicationIntegrityError(f"malformed {label} reference")
    if reference["path"] != expected_path:
        raise PublicationIntegrityError(f"{label} reference path mismatch")
    body = _read_regular_at(root_fd, expected_path, label=label)
    if type(reference["size_bytes"]) is not int or reference["size_bytes"] != len(body):
        raise PublicationIntegrityError(f"{label} reference size mismatch")
    if type(reference["sha256"]) is not str or reference["sha256"] != _sha256(body):
        raise PublicationIntegrityError(f"{label} reference hash mismatch")
    parsed = load_json_strict(body)
    if canonical_json_bytes(parsed) != body:
        raise PublicationIntegrityError(f"{label} is not canonical")
    return body


def _validate_fixed_members(root_fd: int, *, require_marker: bool) -> None:
    names = set(os.listdir(root_fd))
    expected = set(_FIXED_DIRECTORIES)
    if require_marker:
        expected.add("COMMITTED.json")
    if names != expected:
        raise PublicationIntegrityError("generation has an unbound top-level member")
    for name in _FIXED_DIRECTORIES:
        descriptor = _open_directory_at(root_fd, name, label=name)
        os.close(descriptor)
    if require_marker:
        _read_regular_at(root_fd, "COMMITTED.json", label="commit marker")


def _verify_generation_payload_fd(
    root_fd: int,
    *,
    require_marker: bool,
) -> dict[str, object] | None:
    _validate_fixed_members(root_fd, require_marker=require_marker)
    commit_body: dict[str, object] | None = None
    if require_marker:
        marker_bytes = _read_regular_at(
            root_fd, "COMMITTED.json", label="commit marker"
        )
        marker = load_json_strict(marker_bytes)
        if canonical_json_bytes(marker) != marker_bytes:
            raise PublicationIntegrityError("commit marker is not canonical")
        if type(marker) is not dict or set(marker) != {"generation_id", "commit_body"}:
            raise PublicationIntegrityError("malformed commit marker")
        if type(marker["commit_body"]) is not dict:
            raise PublicationIntegrityError("malformed generation commit body")
        commit_body = marker["commit_body"]
    paths = (
        (
            "receipt/artifact-inventory.json",
            ARTIFACT_INVENTORY_SCHEMA_VERSION,
            ("raw", "rest"),
            "artifact",
            frozenset(),
        ),
        (
            "catalog/inventory.json",
            CATALOG_INVENTORY_SCHEMA_VERSION,
            ("catalog",),
            "catalog",
            frozenset({"catalog/inventory.json"}),
        ),
        (
            "trace/manifest.json",
            TRACE_MANIFEST_SCHEMA_VERSION,
            ("trace",),
            "trace",
            frozenset({"trace/manifest.json"}),
        ),
    )
    for relative, schema, prefixes, label, excluded in paths:
        body = _read_regular_at(root_fd, relative, label=f"{label} inventory")
        document = load_json_strict(body)
        if canonical_json_bytes(document) != body:
            raise PublicationIntegrityError(f"{label} inventory is not canonical")
        _validate_inventory(
            root_fd,
            document,
            schema_version=schema,
            prefixes=prefixes,
            label=label,
            excluded=excluded,
        )
    receipt_files, receipt_directories = _tree_snapshot(root_fd, "receipt")
    expected_receipt = {
        "receipt/receipt.json",
        "receipt/artifact-inventory.json",
        "receipt/request-lock.json",
        "receipt/dataset-content.json",
    }
    if set(receipt_files) != expected_receipt or receipt_directories:
        raise PublicationIntegrityError("receipt has an unbound member")
    for relative in expected_receipt:
        body = receipt_files[relative]
        parsed = load_json_strict(body)
        if canonical_json_bytes(parsed) != body:
            raise PublicationIntegrityError(f"{relative} is not canonical")
    return commit_body


def _validate_committed_generation_fd(
    generation_fd: int,
    generation_id: str,
    *,
    catalog_verifier_registry: ReviewedRegistry[object] | None,
    provider_proof_registry: ReviewedRegistry[object] | None = None,
) -> dict[str, object]:
    """Cross-verify one generation through an already confined directory fd."""

    require_sha256(generation_id, field_name="generation_id")
    commit_body = _verify_generation_payload_fd(
        generation_fd,
        require_marker=True,
    )
    if commit_body is None or set(commit_body) != _COMMIT_FIELDS:
        raise PublicationIntegrityError("malformed generation commit body")
    if commit_body["schema_version"] != GENERATION_SCHEMA_VERSION:
        raise PublicationIntegrityError("generation schema mismatch")
    marker_body = _read_regular_at(
        generation_fd, "COMMITTED.json", label="commit marker"
    )
    marker = load_json_strict(marker_body)
    if type(marker) is not dict:
        raise PublicationIntegrityError("malformed commit marker")
    calculated = _literal_id(GENERATION_SCHEMA_VERSION, commit_body)
    if marker.get("generation_id") != generation_id or calculated != generation_id:
        raise PublicationIntegrityError("generation marker identity mismatch")
    try:
        require_sha256(commit_body["request_lock_id"], field_name="request_lock_id")
        require_sha256(
            commit_body["dataset_content_id"],
            field_name="dataset_content_id",
        )
    except (TypeError, ValueError) as exc:
        raise PublicationIntegrityError(
            "generation identity field is malformed"
        ) from exc
    run_id = commit_body["run_id"]
    if type(run_id) is not str or _RUN_ID_RE.fullmatch(run_id) is None:
        raise PublicationIntegrityError("generation run identity is malformed")
    references = (
        ("receipt", "receipt/receipt.json", "receipt"),
        ("catalog_inventory", "catalog/inventory.json", "catalog inventory"),
        ("trace_manifest", "trace/manifest.json", "trace manifest"),
        (
            "artifact_inventory",
            "receipt/artifact-inventory.json",
            "artifact inventory",
        ),
    )
    for field_name, relative, label in references:
        _verify_reference(generation_fd, commit_body[field_name], relative, label)
    request_body = _read_regular_at(
        generation_fd,
        "receipt/request-lock.json",
        label="request lock document",
    )
    request_parsed = load_json_strict(request_body)
    if (
        canonical_json_bytes(request_parsed) != request_body
        or type(request_parsed) is not dict
    ):
        raise PublicationIntegrityError("request lock document is not canonical")
    try:
        request_lock = create_request_lock(request_parsed)
    except (TypeError, ValueError) as exc:
        raise PublicationIntegrityError("request lock document is invalid") from exc
    if request_lock.request_lock_id != commit_body["request_lock_id"]:
        raise PublicationIntegrityError("request lock identity mismatch")
    dataset_body = _read_regular_at(
        generation_fd,
        "receipt/dataset-content.json",
        label="dataset content document",
    )
    try:
        dataset = DatasetContentIdentity(
            dataset_body,
            commit_body["dataset_content_id"],
        )
    except (TypeError, ValueError) as exc:
        raise PublicationIntegrityError("dataset content identity mismatch") from exc
    dataset_document = dataset.document
    if (
        dataset_document.get("request_lock_id") != request_lock.request_lock_id
        or dataset_document.get("strategy_adapter_id")
        != request_lock.document["strategy_adapter_id"]
        or dataset_document.get("provider_adapter_id")
        != request_lock.document["provider_adapter_id"]
        or dataset_document.get("data_requirements_id")
        != request_lock.document["data_requirements_id"]
    ):
        raise PublicationIntegrityError("dataset/request document binding mismatch")
    receipt_body = _read_regular_at(
        generation_fd,
        "receipt/receipt.json",
        label="receipt",
    )
    receipt = load_json_strict(receipt_body)
    receipt_fields = {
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
    if type(receipt) is not dict or set(receipt) != receipt_fields:
        raise PublicationIntegrityError("receipt field shape mismatch")
    if (
        receipt.get("schema_version") != RECEIPT_SCHEMA_VERSION
        or receipt.get("run_id") != run_id
        or receipt.get("request_lock_id") != request_lock.request_lock_id
        or receipt.get("dataset_content_id") != dataset.dataset_content_id
        or receipt.get("resolved_window") != request_lock.document["resolved_window"]
        or receipt.get("terminal_status") != "success"
    ):
        raise PublicationIntegrityError("receipt identity binding mismatch")
    catalog_inventory_body = _read_regular_at(
        generation_fd,
        "catalog/inventory.json",
        label="catalog inventory",
    )
    artifact_inventory_body = _read_regular_at(
        generation_fd,
        "receipt/artifact-inventory.json",
        label="artifact inventory",
    )
    if receipt.get("catalog_inventory") != _reference(
        "catalog/inventory.json",
        catalog_inventory_body,
    ) or receipt.get("artifact_inventory") != _reference(
        "receipt/artifact-inventory.json",
        artifact_inventory_body,
    ):
        raise PublicationIntegrityError("receipt inventory binding mismatch")
    artifact_entries = _inventory_entries(
        generation_fd,
        "receipt/artifact-inventory.json",
        schema_version=ARTIFACT_INVENTORY_SCHEMA_VERSION,
        prefixes=("raw", "rest"),
        label="artifact",
        excluded=frozenset(),
    )
    provenance = {
        field: receipt[field]
        for field in (
            "source_identities",
            "configuration",
            "resolved_universe",
            "retrievals",
            "rest_repairs",
            "coverage",
            "tool_versions",
        )
    }
    try:
        parsed_provenance = _validate_success_provenance(
            provenance,
            root_fd=generation_fd,
            artifact_inventory=artifact_entries,
            request_lock=request_lock,
            dataset_content=dataset,
        )
    except (TypeError, ValueError) as exc:
        raise PublicationIntegrityError("receipt provenance is invalid") from exc
    raw_provider_verification = receipt["provider_proof_verification"]
    expected_provider_source_lock: SourceLock | None = None
    if raw_provider_verification is not None:
        if type(raw_provider_verification) is not dict or set(
            raw_provider_verification
        ) != {"provider_adapter_id", "validator_source_lock"}:
            raise PublicationIntegrityError(
                "provider proof verification field shape mismatch"
            )
        raw_source_lock = raw_provider_verification["validator_source_lock"]
        if type(raw_source_lock) is not dict or set(raw_source_lock) != {
            "source_id",
            "source_sha256",
        }:
            raise PublicationIntegrityError("provider proof source lock is malformed")
        try:
            expected_provider_source_lock = SourceLock(
                source_id=raw_source_lock["source_id"],
                source_sha256=raw_source_lock["source_sha256"],
            )
        except (TypeError, ValueError) as exc:
            raise PublicationIntegrityError(
                "provider proof source lock is malformed"
            ) from exc
    recomputed_provider_verification = _run_provider_proof_validator(
        provider_adapter_id=request_lock.document["provider_adapter_id"],
        parsed_provenance=parsed_provenance,
        root_fd=generation_fd,
        artifact_inventory=artifact_entries,
        validator_registry=provider_proof_registry,
        expected_source_lock=expected_provider_source_lock,
    )
    if recomputed_provider_verification != raw_provider_verification:
        raise PublicationIntegrityError("provider proof verification binding mismatch")
    recorded_verification = _catalog_verification_from_document(
        receipt["catalog_verification"]
    )
    _validate_catalog_verification(
        recorded_verification.verification,
        dataset_content=dataset,
        verifier_id=recorded_verification.verification.verifier_id,
    )
    if catalog_verifier_registry is None:
        raise PublicationIntegrityError(
            "catalog verifier registry is required to open a generation"
        )
    with _catalog_reader_from_generation(generation_fd) as reader:
        recomputed = _run_catalog_verifier(
            reader=reader,
            dataset_content=dataset,
            verifier_id=recorded_verification.verification.verifier_id,
            verifier_registry=catalog_verifier_registry,
            expected_source_lock=recorded_verification.source_lock,
        )
    if recomputed.to_dict() != recorded_verification.to_dict():
        raise PublicationIntegrityError("catalog verifier result changed")
    # The verifier is reviewed code but still executes inside the publication
    # process.  Recheck every committed byte after it returns so a malicious or
    # buggy verifier cannot mutate a payload after computing a valid result.
    post_verifier_commit = _verify_generation_payload_fd(
        generation_fd,
        require_marker=True,
    )
    if post_verifier_commit != commit_body:
        raise PublicationIntegrityError(
            "post-verifier committed payload or marker changed"
        )
    if (
        _read_regular_at(generation_fd, "COMMITTED.json", label="commit marker")
        != marker_body
    ):
        raise PublicationIntegrityError("post-verifier commit marker bytes changed")
    for field_name, relative, label in references:
        _verify_reference(generation_fd, commit_body[field_name], relative, label)
    for relative, before, label in (
        ("receipt/request-lock.json", request_body, "request lock document"),
        ("receipt/dataset-content.json", dataset_body, "dataset content document"),
        ("receipt/receipt.json", receipt_body, "receipt"),
        ("catalog/inventory.json", catalog_inventory_body, "catalog inventory"),
        (
            "receipt/artifact-inventory.json",
            artifact_inventory_body,
            "artifact inventory",
        ),
    ):
        if _read_regular_at(generation_fd, relative, label=label) != before:
            raise PublicationIntegrityError(f"post-verifier {label} bytes changed")
    return commit_body


def open_committed_generation(
    root: Path,
    generation_id: str,
    *,
    catalog_verifier_registry: ReviewedRegistry[object] | None = None,
    provider_proof_registry: ReviewedRegistry[object] | None = None,
) -> PublishedGeneration:
    """Open a final generation only after all identities and members verify."""

    if not isinstance(root, Path):
        raise TypeError("publication root must be a pathlib Path")
    require_sha256(generation_id, field_name="generation_id")
    _root_path, root_fd = _open_directory_path(root)
    generations_fd = generation_fd = None
    try:
        generations_fd = _open_directory_at(root_fd, "generations", label="generations")
        try:
            generation_fd = _open_directory_at(
                generations_fd,
                generation_id,
                label="committed generation",
            )
        except PublicationIntegrityError as exc:
            raise FileNotFoundError("committed generation does not exist") from exc
        commit_body = _validate_committed_generation_fd(
            generation_fd,
            generation_id,
            catalog_verifier_registry=catalog_verifier_registry,
            provider_proof_registry=provider_proof_registry,
        )
        opened = PublishedGeneration(
            generation_fd=generation_fd,
            generation_id=generation_id,
            commit_body=commit_body,
        )
        generation_fd = None
        return opened
    finally:
        if generation_fd is not None:
            os.close(generation_fd)
        if generations_fd is not None:
            os.close(generations_fd)
        os.close(root_fd)


__all__ = [
    "ARTIFACT_INVENTORY_SCHEMA_VERSION",
    "CATALOG_INVENTORY_SCHEMA_VERSION",
    "CatalogVerification",
    "DurabilityOps",
    "GENERATION_SCHEMA_VERSION",
    "GenerationPublisher",
    "PublicationIntegrityError",
    "PublishedGeneration",
    "RECEIPT_SCHEMA_VERSION",
    "REQUEST_LOCK_SCHEMA_VERSION",
    "RequestLock",
    "RequestLockContendedError",
    "TRACE_MANIFEST_SCHEMA_VERSION",
    "VerifiedCatalogSeries",
    "build_series_coverage_evidence",
    "create_request_lock",
    "open_committed_generation",
]

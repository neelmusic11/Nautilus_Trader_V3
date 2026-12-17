"""Reviewed strategy adapters and their immutable observation bindings."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256 as _sha256
from pathlib import Path
import re

from ..canonical import canonical_json_bytes, load_json_strict
from ..registry import FactoryRegistration, ReviewedRegistry, SourceLock


OBSERVATION_BINDING_SCHEMA_VERSION = "nt-v4-validation-observation-binding/v1"
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


def _require_text(value: str, field_name: str) -> None:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a nonempty string")


@dataclass(frozen=True)
class ObservationStageBinding:
    """One strategy-owned stage which may emit a non-returning observation."""

    component_kind: str
    component_id: str
    component_version: str
    output_payload_schema_version: str

    def __post_init__(self) -> None:
        for value, field_name in (
            (self.component_kind, "component_kind"),
            (self.component_id, "component_id"),
            (self.component_version, "component_version"),
            (
                self.output_payload_schema_version,
                "output_payload_schema_version",
            ),
        ):
            _require_text(value, field_name)

    def to_dict(self) -> dict[str, str]:
        return {
            "component_kind": self.component_kind,
            "component_id": self.component_id,
            "component_version": self.component_version,
            "output_payload_schema_version": (self.output_payload_schema_version),
        }


@dataclass(frozen=True)
class ObservationBinding:
    """Ordered observer stages declared by one strategy adapter."""

    schema_version: str
    strategy_adapter_id: str
    configuration_digest: str
    observer_source_sha256: str
    stages: tuple[ObservationStageBinding, ...]

    def __post_init__(self) -> None:
        if self.schema_version != OBSERVATION_BINDING_SCHEMA_VERSION:
            raise ValueError("invalid observation binding schema_version")
        _require_text(self.strategy_adapter_id, "strategy_adapter_id")
        for value, field_name in (
            (self.configuration_digest, "configuration_digest"),
            (self.observer_source_sha256, "observer_source_sha256"),
        ):
            if type(value) is not str or _SHA256_RE.fullmatch(value) is None:
                raise ValueError(f"{field_name} must be a lowercase SHA-256")
        if type(self.stages) is not tuple or not self.stages:
            raise ValueError("observation binding requires an exact nonempty tuple")
        if any(type(stage) is not ObservationStageBinding for stage in self.stages):
            raise TypeError("observation stages must be exact binding values")
        identifiers = tuple(stage.component_id for stage in self.stages)
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("observation component IDs must be unique")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "strategy_adapter_id": self.strategy_adapter_id,
            "configuration_digest": self.configuration_digest,
            "observer_source_sha256": self.observer_source_sha256,
            "stages": [stage.to_dict() for stage in self.stages],
        }


from .s11_ns4dca import S11Ns4dcaAdapter as _S11Ns4dcaAdapter  # noqa: E402
from .synthetic import (  # noqa: E402
    SyntheticValidationAdapter as _SyntheticValidationAdapter,
)


_FACTORY_SOURCE_PATHS = (
    ("adapter_contract", Path(__file__)),
    ("s11_adapter", Path(__file__).with_name("s11_ns4dca.py")),
    ("synthetic_adapter", Path(__file__).with_name("synthetic.py")),
    ("generic_registry", Path(__file__).parents[1] / "registry.py"),
)


def _sha256_bytes(value: bytes) -> str:
    return _sha256(value).hexdigest()


def _factory_source_locks() -> tuple[tuple[str, str, str], ...]:
    return tuple(
        (role, str(path.resolve()), _sha256_bytes(path.read_bytes()))
        for role, path in _FACTORY_SOURCE_PATHS
    )


def _verify_factory_source_locks(
    locks: tuple[tuple[str, str, str], ...],
) -> None:
    for _role, raw_path, expected_sha256 in locks:
        try:
            with open(raw_path, "rb") as source_stream:
                body = source_stream.read()
        except OSError as exc:
            raise ValueError("reviewed adapter factory source is unreadable") from exc
        if _sha256_bytes(body) != expected_sha256:
            raise ValueError("reviewed adapter factory source-lock mismatch")


def _reviewed_source_digest(
    *,
    adapter_id: str,
    factory_source_locks: tuple[tuple[str, str, str], ...],
    target_document: bytes | None = None,
    source_files: tuple[tuple[str, bytes], ...] = (),
) -> str:
    binding: dict[str, object] = {
        "schema_version": "nt-v4-reviewed-adapter-source-lock/v1",
        "adapter_id": adapter_id,
        "factory_sources": [
            {"role": role, "sha256": sha256}
            for role, _path, sha256 in factory_source_locks
        ],
    }
    if target_document is not None:
        binding["target_sha256"] = _sha256_bytes(target_document)
        binding["component_sources"] = [
            {"path": path, "sha256": _sha256_bytes(body)} for path, body in source_files
        ]
    return _sha256_bytes(canonical_json_bytes(binding))


@dataclass(frozen=True)
class _SyntheticAdapterFactory:
    factory_source_locks: tuple[tuple[str, str, str], ...]

    def __call__(self) -> object:
        _verify_factory_source_locks(self.factory_source_locks)
        return _SyntheticValidationAdapter()


@dataclass(frozen=True)
class _S11AdapterFactory:
    target: dict[str, object]
    source_binding_id: str
    component_sha256: tuple[tuple[str, str], ...]
    bases: tuple[str, ...]
    instrument_keys: tuple[str, ...]
    config_values: tuple[tuple[str, object], ...]
    factory_source_locks: tuple[tuple[str, str, str], ...]

    def __call__(self) -> object:
        _verify_factory_source_locks(self.factory_source_locks)
        return _S11Ns4dcaAdapter(
            target=self.target,
            source_binding_id=self.source_binding_id,
            component_sha256=dict(self.component_sha256),
            bases=self.bases,
            instrument_keys=self.instrument_keys,
            config_values=dict(self.config_values),
        )


def build_reviewed_adapter_registry(
    *,
    s11_target: Mapping[str, object],
    s11_source_files: Mapping[str, bytes],
) -> ReviewedRegistry[object]:
    """Build the two explicitly reviewed adapter factories from frozen inputs."""

    if type(s11_target) is not dict:
        raise TypeError("s11_target must be an exact dict")
    if type(s11_source_files) is not dict:
        raise TypeError("s11_source_files must be an exact dict")
    target_document = canonical_json_bytes(s11_target)
    target = load_json_strict(target_document)
    if type(target) is not dict:
        raise ValueError("reviewed S11 adapter target must be an object")
    source_files = tuple(sorted(s11_source_files.items()))
    if any(
        type(path) is not str or type(body) is not bytes for path, body in source_files
    ):
        raise TypeError("S11 source files must map exact strings to bytes")

    factory_source_locks = _factory_source_locks()
    synthetic_id = "synthetic_portable/v1"
    s11_id = "s11_ns4dca/v1"
    source_binding_id = s11_target.get("source_binding_id")
    if type(source_binding_id) is not str or not source_binding_id:
        raise ValueError("S11 source binding ID must be a nonempty string")
    prepared_s11_adapter = _S11Ns4dcaAdapter.from_source_files(
        target,
        dict(source_files),
    )
    return ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id=synthetic_id,
                source_lock=SourceLock(
                    source_id="synthetic-portability-fixture/v1",
                    source_sha256=_reviewed_source_digest(
                        adapter_id=synthetic_id,
                        factory_source_locks=factory_source_locks,
                    ),
                ),
                factory=_SyntheticAdapterFactory(factory_source_locks),
                require_fresh_product=True,
            ),
            FactoryRegistration(
                registry_id=s11_id,
                source_lock=SourceLock(
                    source_id=source_binding_id,
                    source_sha256=_reviewed_source_digest(
                        adapter_id=s11_id,
                        factory_source_locks=factory_source_locks,
                        target_document=target_document,
                        source_files=source_files,
                    ),
                ),
                factory=_S11AdapterFactory(
                    target=target,
                    source_binding_id=prepared_s11_adapter._source_binding_id,
                    component_sha256=tuple(
                        sorted(prepared_s11_adapter._component_sha256.items())
                    ),
                    bases=prepared_s11_adapter._bases,
                    instrument_keys=prepared_s11_adapter._instrument_keys,
                    config_values=tuple(
                        sorted(prepared_s11_adapter._config_values.items())
                    ),
                    factory_source_locks=factory_source_locks,
                ),
                require_fresh_product=True,
            ),
        )
    )


def build_attested_adapter_registry(
    *,
    target: Mapping[str, object],
    source_files: Mapping[str, bytes],
) -> ReviewedRegistry[object]:
    """Dispatch one source-lock target through an explicitly reviewed binding."""

    if type(target) is not dict:
        raise TypeError("target must be an exact dict")
    if type(source_files) is not dict:
        raise TypeError("source_files must be an exact dict")
    adapter_id = target.get("adapter_id")
    if adapter_id != "s11_ns4dca/v1":
        raise ValueError("unreviewed adapter ID")
    return build_reviewed_adapter_registry(
        s11_target=target,
        s11_source_files=source_files,
    )


__all__ = [
    "OBSERVATION_BINDING_SCHEMA_VERSION",
    "ObservationBinding",
    "ObservationStageBinding",
    "build_attested_adapter_registry",
    "build_reviewed_adapter_registry",
]

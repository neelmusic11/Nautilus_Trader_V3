"""Explicit, reviewed factory registries with source-lock enforcement."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Generic, Protocol, TypeVar

from .canonical import require_sha256


T = TypeVar("T")
T_co = TypeVar("T_co", covariant=True)

_REGISTRY_ID_RE = re.compile(r"^[a-z][a-z0-9_-]*/v[1-9][0-9]*$")
_SOURCE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


def validate_registry_id(value: str) -> str:
    """Accept only a reviewed ``name/vN`` identifier, never executable text."""

    if type(value) is not str or not _REGISTRY_ID_RE.fullmatch(value):
        raise ValueError(f"invalid registry ID: {value!r}")
    return value


@dataclass(frozen=True)
class SourceLock:
    source_id: str
    source_sha256: str

    def __post_init__(self) -> None:
        if type(self.source_id) is not str or not _SOURCE_ID_RE.fullmatch(
            self.source_id
        ):
            raise ValueError(f"invalid reviewed source ID: {self.source_id!r}")
        require_sha256(self.source_sha256, field_name="source_sha256")


class Factory(Protocol[T_co]):
    def __call__(self) -> T_co: ...


@dataclass(frozen=True)
class FactoryRegistration(Generic[T]):
    registry_id: str
    source_lock: SourceLock
    factory: Callable[[], T]

    def __post_init__(self) -> None:
        validate_registry_id(self.registry_id)
        if type(self.source_lock) is not SourceLock:
            raise TypeError("source_lock must be SourceLock")
        if not callable(self.factory):
            raise TypeError("factory must be callable")


class ReviewedRegistry(Generic[T]):
    """An immutable lookup table assembled from reviewed source registrations."""

    __slots__ = ("_by_id", "_ids")

    def __setattr__(self, name: str, value: object) -> None:
        if name in self.__slots__ and hasattr(self, name):
            raise AttributeError("ReviewedRegistry is immutable")
        object.__setattr__(self, name, value)

    def __init__(self, registrations: Sequence[FactoryRegistration[T]]) -> None:
        if type(registrations) not in (list, tuple):
            raise TypeError("registrations must be a list or tuple")
        by_id: dict[str, FactoryRegistration[T]] = {}
        ordered_ids: list[str] = []
        for registration in registrations:
            if type(registration) is not FactoryRegistration:
                raise TypeError(
                    "registry values must be exact FactoryRegistration instances"
                )
            registry_id = registration.registry_id
            if registry_id in by_id:
                raise ValueError(f"duplicate registry ID: {registry_id}")
            by_id[registry_id] = registration
            ordered_ids.append(registry_id)
        self._by_id = MappingProxyType(by_id)
        self._ids = tuple(ordered_ids)

    @property
    def ids(self) -> tuple[str, ...]:
        return self._ids

    def resolve(
        self, registry_id: str, *, expected_source_lock: SourceLock | None = None
    ) -> FactoryRegistration[T]:
        validate_registry_id(registry_id)
        if (
            expected_source_lock is not None
            and type(expected_source_lock) is not SourceLock
        ):
            raise TypeError("expected_source_lock must be SourceLock")
        try:
            registration = self._by_id[registry_id]
        except KeyError as exc:
            raise KeyError(f"unknown registry ID: {registry_id}") from exc
        if (
            expected_source_lock is not None
            and registration.source_lock != expected_source_lock
        ):
            raise ValueError(f"source-lock mismatch for registry ID: {registry_id}")
        return registration

    def create(
        self, registry_id: str, *, expected_source_lock: SourceLock | None = None
    ) -> T:
        registration = self.resolve(
            registry_id, expected_source_lock=expected_source_lock
        )
        return registration.factory()

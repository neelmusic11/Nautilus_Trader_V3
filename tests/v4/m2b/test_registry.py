from __future__ import annotations

import inspect

import pytest

import ntv4.validation.registry as registry_module
from ntv4.validation.registry import (
    FactoryRegistration,
    ReviewedRegistry,
    SourceLock,
    validate_registry_id,
)


LOCK = SourceLock(
    source_id="fixture-strategy-tree/v1",
    source_sha256="a" * 64,
)


class TextSubclass(str):
    pass


class HashSkewRegistryId(str):
    def __hash__(self) -> int:
        return super().__hash__() + 1


def _registration(
    registry_id: str = "fixture_strategy/v1",
) -> FactoryRegistration[object]:
    return FactoryRegistration(
        registry_id=registry_id,
        source_lock=LOCK,
        factory=object,
    )


def test_reviewed_registry_resolves_only_explicit_factories() -> None:
    registry = ReviewedRegistry((_registration(),))

    assert registry.ids == ("fixture_strategy/v1",)
    assert isinstance(
        registry.create("fixture_strategy/v1", expected_source_lock=LOCK), object
    )


def test_reviewed_registry_rejects_duplicates_and_unknown_ids() -> None:
    with pytest.raises(ValueError, match="duplicate registry ID"):
        ReviewedRegistry((_registration(), _registration()))

    registry = ReviewedRegistry((_registration(),))
    with pytest.raises(KeyError, match="unknown registry ID"):
        registry.resolve("other_strategy/v1")


def test_registry_rejects_str_subclass_ids_and_source_fields() -> None:
    with pytest.raises(ValueError, match="registry ID"):
        validate_registry_id(TextSubclass("fixture_strategy/v1"))
    with pytest.raises(ValueError, match="source ID"):
        SourceLock(TextSubclass("fixture-source/v1"), "a" * 64)
    with pytest.raises((TypeError, ValueError)):
        SourceLock("fixture-source/v1", TextSubclass("a" * 64))

    registry = ReviewedRegistry((_registration(),))
    with pytest.raises(ValueError, match="registry ID"):
        registry.resolve(TextSubclass("fixture_strategy/v1"))


def test_registry_duplicate_detection_cannot_be_bypassed_by_str_subclass_hash() -> None:
    duplicate = HashSkewRegistryId("fixture_strategy/v1")

    with pytest.raises(ValueError, match="registry ID"):
        ReviewedRegistry((_registration(), _registration(duplicate)))


def test_reviewed_registry_rejects_one_shot_registration_iterables() -> None:
    registrations = (_registration() for _ in range(1))

    with pytest.raises(TypeError, match="list or tuple"):
        ReviewedRegistry(registrations)  # type: ignore[arg-type]


def test_reviewed_registry_rejects_source_lock_mismatch() -> None:
    registry = ReviewedRegistry((_registration(),))
    mismatched = SourceLock(
        source_id=LOCK.source_id,
        source_sha256="b" * 64,
    )

    with pytest.raises(ValueError, match="source-lock mismatch"):
        registry.resolve("fixture_strategy/v1", expected_source_lock=mismatched)


def test_reviewed_registry_rejects_ordinary_internal_rebinding() -> None:
    registry = ReviewedRegistry((_registration(),))

    with pytest.raises(AttributeError):
        registry._ids = ("attacker/v1",)  # type: ignore[misc]
    with pytest.raises(AttributeError):
        registry._by_id = {}  # type: ignore[misc]
    assert registry.ids == ("fixture_strategy/v1",)


def test_registry_rejects_malicious_nested_dataclass_subclasses() -> None:
    class EvilSourceLock(SourceLock):
        pass

    class EvilRegistration(FactoryRegistration[object]):
        pass

    with pytest.raises(TypeError, match="SourceLock"):
        FactoryRegistration(
            registry_id="fixture_strategy/v1",
            source_lock=EvilSourceLock(LOCK.source_id, LOCK.source_sha256),
            factory=object,
        )
    with pytest.raises(TypeError, match="FactoryRegistration"):
        ReviewedRegistry((EvilRegistration("fixture_strategy/v1", LOCK, object),))


@pytest.mark.parametrize(
    "candidate",
    [
        "package.module.Factory",
        "package.module:factory",
        "import os",
        "lambda: object()",
        "../factory/v1",
        "fixture_strategy/v1\nimport os",
        "fixture_strategy/latest",
    ],
)
def test_registry_ids_reject_paths_entry_points_and_code(candidate: str) -> None:
    with pytest.raises(ValueError, match="registry ID"):
        validate_registry_id(candidate)


def test_registry_contains_no_dynamic_discovery_imports() -> None:
    source = inspect.getsource(registry_module)

    assert "importlib" not in source
    assert "entry_points" not in source

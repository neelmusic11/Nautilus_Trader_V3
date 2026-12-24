from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import datetime
import json

import pytest
import yaml

from ntv4.validation.config import (
    DataManifest,
    OPERATOR_MANIFEST_SCHEMA_VERSION,
    OperatorManifest,
    StorageManifest,
    StrategyManifest,
    WindowManifest,
    load_operator_manifest,
    parse_operator_manifest,
)
from ntv4.validation.registry import (
    FactoryRegistration,
    ReviewedRegistry,
    SourceLock,
)


LOCK = SourceLock("fixture-source/v1", "a" * 64)


class TextSubclass(str):
    pass


class BytesSubclass(bytes):
    pass


class DictionarySubclass(dict[str, object]):
    pass


class MasqueradingKey(str):
    def __new__(cls, physical: str, expected: str):
        instance = super().__new__(cls, physical)
        instance.expected = expected
        return instance

    def __hash__(self) -> int:
        return hash(self.expected)

    def __eq__(self, other: object) -> bool:
        return other == self.expected


class PermissiveRegistrySubclass(ReviewedRegistry[object]):
    def resolve(
        self,
        registry_id: str,
        *,
        expected_source_lock: SourceLock | None = None,
    ) -> object:
        del registry_id, expected_source_lock
        return object()


class PermissiveRegistryDuck:
    def resolve(self, registry_id: str) -> object:
        del registry_id
        return object()


def _registry(*registry_ids: str) -> ReviewedRegistry[object]:
    return ReviewedRegistry(
        tuple(
            FactoryRegistration(registry_id, LOCK, object)
            for registry_id in registry_ids
        )
    )


@pytest.fixture
def registries() -> tuple[
    ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
]:
    return (
        _registry("fixture_strategy/v2"),
        _registry("fixture_public/v2"),
        _registry("fixture_archive_rest/v1"),
    )


def _manifest() -> dict[str, object]:
    return {
        "schema_version": OPERATOR_MANIFEST_SCHEMA_VERSION,
        "strategy": {
            "adapter_id": "fixture_strategy/v2",
            "binding_ref": "validation_targets.fixture_strategy_v2",
            "config_ref": "approved_eur_crosses",
        },
        "data": {
            "provider_adapter_id": "fixture_public/v2",
            "acquisition_policy_ref": "fixture_archive_rest/v1",
        },
        "window": {
            "start": "2025-01-01T00:00:00Z",
            "end_exclusive": "2025-02-01T00:00:00Z",
            "lookback": None,
            "timezone": "UTC",
            "end_policy": "last_fully_closed_bar",
            "settle_buffer_seconds": 9,
        },
        "storage": {
            "generation_root": "/tmp/nt-v4-validation",
            "minimum_free_after_bytes": 25_000_000_000,
        },
    }


def _parse(
    raw: dict[str, object],
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
):
    strategy_registry, provider_registry, policy_registry = registries
    return parse_operator_manifest(
        raw,
        strategy_registry=strategy_registry,
        provider_registry=provider_registry,
        acquisition_policy_registry=policy_registry,
    )


def test_operator_manifest_has_one_strict_frozen_shape(
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    manifest = _parse(_manifest(), registries)

    assert manifest.schema_version == "nt-v4-validation/v1"
    assert manifest.strategy.adapter_id == "fixture_strategy/v2"
    assert manifest.window.start == "2025-01-01T00:00:00Z"
    with pytest.raises(FrozenInstanceError):
        manifest.window.timezone = "Asia/Dubai"  # type: ignore[misc]


@pytest.mark.parametrize(
    "registry_argument",
    [
        "strategy_registry",
        "provider_registry",
        "acquisition_policy_registry",
    ],
)
@pytest.mark.parametrize(
    "replacement",
    [PermissiveRegistrySubclass(()), PermissiveRegistryDuck()],
)
def test_operator_manifest_requires_exact_reviewed_registries(
    registry_argument: str,
    replacement: object,
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    strategy_registry, provider_registry, policy_registry = registries
    kwargs: dict[str, object] = {
        "strategy_registry": strategy_registry,
        "provider_registry": provider_registry,
        "acquisition_policy_registry": policy_registry,
    }
    kwargs[registry_argument] = replacement

    with pytest.raises(TypeError, match=registry_argument):
        parse_operator_manifest(_manifest(), **kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("section", "extra"),
    [
        ("strategy", {"symbols": ["BTCUSDT"]}),
        ("data", {"intervals": ["5m"]}),
        ("window", {"resolve_now": True}),
        ("storage", {"catalog_root": "/tmp/other"}),
    ],
)
def test_operator_manifest_rejects_unknown_fields_and_strategy_restatement(
    section: str,
    extra: dict[str, object],
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    raw = _manifest()
    raw[section] = {**raw[section], **extra}  # type: ignore[dict-item]

    with pytest.raises(ValueError, match="unknown fields"):
        _parse(raw, registries)


def test_operator_manifest_rejects_wrong_version_and_noncanonical_timestamp(
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    with pytest.raises(ValueError, match="schema_version"):
        _parse({**_manifest(), "schema_version": "nt-v4-validation/v2"}, registries)

    raw = _manifest()
    raw["window"] = {
        **raw["window"],  # type: ignore[dict-item]
        "start": "2025-01-01T00:00:00+00:00",
    }
    with pytest.raises(ValueError, match="canonical RFC 3339"):
        _parse(raw, registries)


def test_manifest_fixed_and_symbolic_fields_reject_str_subclasses(
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    manifest = _parse(_manifest(), registries)
    with pytest.raises((TypeError, ValueError)):
        replace(
            manifest,
            schema_version=TextSubclass(OPERATOR_MANIFEST_SCHEMA_VERSION),
        )

    raw = _manifest()
    raw["strategy"] = {
        **raw["strategy"],  # type: ignore[dict-item]
        "binding_ref": TextSubclass("validation_targets.fixture_strategy_v2"),
    }
    with pytest.raises((TypeError, ValueError)):
        _parse(raw, registries)


def test_manifest_parser_rejects_masquerading_keys_and_mapping_subclasses(
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    raw = _manifest()
    schema_version = raw.pop("schema_version")
    key = MasqueradingKey("physically_unknown", "schema_version")
    raw[key] = schema_version
    assert str(key) == "physically_unknown"
    with pytest.raises(TypeError, match="keys"):
        _parse(raw, registries)

    with pytest.raises(TypeError, match="object"):
        _parse(DictionarySubclass(_manifest()), registries)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("adapter_id", "strategy.module:factory"),
        ("binding_ref", "../config/binding.yaml"),
        ("config_ref", "/tmp/strategy.yaml"),
        ("config_ref", "strategy.yaml"),
        ("config_ref", "approved.strategy"),
        ("config_ref", "lambda: unsafe()"),
    ],
)
def test_strategy_selection_rejects_dynamic_or_filesystem_values(
    field: str,
    value: str,
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    raw = _manifest()
    raw["strategy"] = {**raw["strategy"], field: value}  # type: ignore[dict-item]

    with pytest.raises((ValueError, KeyError)):
        _parse(raw, registries)


@pytest.mark.parametrize(
    ("section", "field", "unknown"),
    [
        ("strategy", "adapter_id", "unknown_strategy/v1"),
        ("data", "provider_adapter_id", "unknown_provider/v1"),
        ("data", "acquisition_policy_ref", "unknown_policy/v1"),
    ],
)
def test_operator_manifest_rejects_unknown_registry_ids(
    section: str,
    field: str,
    unknown: str,
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    raw = _manifest()
    raw[section] = {**raw[section], field: unknown}  # type: ignore[dict-item]

    with pytest.raises(KeyError, match="unknown registry ID"):
        _parse(raw, registries)


def test_json_and_yaml_duplicate_keys_are_rejected_before_manifest_parsing(
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    strategy_registry, provider_registry, policy_registry = registries
    kwargs = {
        "strategy_registry": strategy_registry,
        "provider_registry": provider_registry,
        "acquisition_policy_registry": policy_registry,
    }
    with pytest.raises(ValueError, match="duplicate JSON key"):
        load_operator_manifest(
            '{"schema_version":"nt-v4-validation/v1",'
            '"schema_version":"nt-v4-validation/v1"}',
            document_format="json",
            **kwargs,
        )

    duplicate_yaml = """
schema_version: nt-v4-validation/v1
schema_version: nt-v4-validation/v1
"""
    with pytest.raises(ValueError, match="duplicate YAML key"):
        load_operator_manifest(
            duplicate_yaml,
            document_format="yaml",
            **kwargs,
        )


@pytest.mark.parametrize(
    ("document_format", "document_type"),
    [
        ("json", TextSubclass),
        ("json", BytesSubclass),
        ("yaml", TextSubclass),
        ("yaml", BytesSubclass),
    ],
)
def test_manifest_loaders_reject_document_subclasses(
    document_format: str,
    document_type: type[str] | type[bytes],
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    strategy_registry, provider_registry, policy_registry = registries
    text = (
        json.dumps(_manifest())
        if document_format == "json"
        else yaml.safe_dump(_manifest())
    )
    document = document_type(text if document_type is TextSubclass else text.encode())

    with pytest.raises(TypeError, match="document must be str or bytes"):
        load_operator_manifest(
            document,
            document_format=document_format,
            strategy_registry=strategy_registry,
            provider_registry=provider_registry,
            acquisition_policy_registry=policy_registry,
        )


def test_manifest_loader_rejects_document_format_str_subclass(
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    strategy_registry, provider_registry, policy_registry = registries

    with pytest.raises((TypeError, ValueError)):
        load_operator_manifest(
            json.dumps(_manifest()),
            document_format=TextSubclass("json"),
            strategy_registry=strategy_registry,
            provider_registry=provider_registry,
            acquisition_policy_registry=policy_registry,
        )


def test_unquoted_yaml_timestamps_remain_canonical_source_strings(
    registries: tuple[
        ReviewedRegistry[object], ReviewedRegistry[object], ReviewedRegistry[object]
    ],
) -> None:
    strategy_registry, provider_registry, policy_registry = registries
    document = """
schema_version: nt-v4-validation/v1
strategy:
  adapter_id: fixture_strategy/v2
  binding_ref: validation_targets.fixture_strategy_v2
  config_ref: approved_eur_crosses
data:
  provider_adapter_id: fixture_public/v2
  acquisition_policy_ref: fixture_archive_rest/v1
window:
  start: 2025-01-01T00:00:00Z
  end_exclusive: 2025-02-01T00:00:00Z
  lookback: null
  timezone: UTC
  end_policy: last_fully_closed_bar
  settle_buffer_seconds: 9
storage:
  generation_root: /tmp/nt-v4-validation
  minimum_free_after_bytes: 25000000000
"""

    manifest = load_operator_manifest(
        document,
        document_format="yaml",
        strategy_registry=strategy_registry,
        provider_registry=provider_registry,
        acquisition_policy_registry=policy_registry,
    )

    assert manifest.window.start == "2025-01-01T00:00:00Z"
    assert manifest.window.end_exclusive == "2025-02-01T00:00:00Z"
    assert isinstance(yaml.safe_load("when: 2025-01-01T00:00:00Z")["when"], datetime)


def test_operator_manifest_rejects_malicious_nested_dataclass_subclasses() -> None:
    class EvilStrategyManifest(StrategyManifest):
        pass

    with pytest.raises(TypeError, match="StrategyManifest"):
        OperatorManifest(
            schema_version=OPERATOR_MANIFEST_SCHEMA_VERSION,
            strategy=EvilStrategyManifest(
                adapter_id="fixture_strategy/v2",
                binding_ref="validation_targets.fixture_strategy_v2",
                config_ref="approved_eur_crosses",
            ),
            data=DataManifest(
                provider_adapter_id="fixture_public/v2",
                acquisition_policy_ref="fixture_archive_rest/v1",
            ),
            window=WindowManifest(
                start="2025-01-01T00:00:00Z",
                end_exclusive="2025-02-01T00:00:00Z",
                lookback=None,
                timezone="UTC",
                end_policy="last_fully_closed_bar",
                settle_buffer_seconds=9,
            ),
            storage=StorageManifest(
                generation_root="/tmp/nt-v4-validation",
                minimum_free_after_bytes=25_000_000_000,
            ),
        )

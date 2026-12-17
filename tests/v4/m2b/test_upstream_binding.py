from __future__ import annotations

from copy import deepcopy
import importlib
from pathlib import Path
from types import ModuleType

import pytest

from ntv4.validation.canonical import canonical_json_bytes, load_json_strict


ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = ROOT / "config/v4/validation/upstream/binance-public.lock.json"


def _module() -> ModuleType:
    try:
        return importlib.import_module("ntv4.validation.providers.binance_spot_public")
    except ModuleNotFoundError as exc:
        pytest.fail(f"Binance provider adapter is not implemented: {exc}")


def _document() -> dict[str, object]:
    raw = LOCK_PATH.read_bytes()
    parsed = load_json_strict(raw)
    assert type(parsed) is dict
    return parsed


def test_upstream_lock_binds_one_exact_repo_tree_blob_and_document_response_set() -> (
    None
):
    provider = _module()
    document = _document()
    binding = provider.validate_upstream_binding(document)

    assert canonical_json_bytes(document) == LOCK_PATH.read_bytes()
    assert document["schema_version"] == "nt-v4-binance-public-upstream-lock/v1"
    assert document["qualified_at_utc"] == "2026-12-04T16:04:32Z"
    public_data = document["public_data"]
    assert public_data == {
        "repository": "binance/binance-public-data",
        "commit": "d571690eb66760763b0bd6e27e8cd35603c7e244",
        "commit_time_utc": "2026-10-16T14:18:28Z",
        "tree": "0fd7e7e08f015e649de0f866b5e84c3e5bde90cf",
        "document": {
            "path": "README.md",
            "git_blob": "e01e34a0b0cd91d62386a5a237190a3167138bae",
            "immutable_url": (
                "https://raw.githubusercontent.com/binance/binance-public-data/"
                "d571690eb66760763b0bd6e27e8cd35603c7e244/README.md"
            ),
            "retrieved_at_utc": "2026-12-04T16:04:31Z",
            "http_status": 200,
            "media_type": "text/plain; charset=utf-8",
            "response_size_bytes": "5282",
            "response_sha256": (
                "2e133d9945a9263a02781369078e72805eff074680f305cd5460016471c6caad"
            ),
        },
    }
    spot_api = document["spot_api"]
    assert spot_api == {
        "repository": "binance/binance-spot-api-docs",
        "commit": "95ee7ad7cb206007aa11ff0326258ae2c2315cd8",
        "commit_time_utc": "2026-12-03T00:47:44Z",
        "tree": "f5c6954ed03c8fde72f50563d53efe013f37aef8",
        "document": {
            "path": "rest-api.md",
            "git_blob": "d5b6f12700648889535c0908d1239244ea5b7a9a",
            "immutable_url": (
                "https://raw.githubusercontent.com/binance/binance-spot-api-docs/"
                "95ee7ad7cb206007aa11ff0326258ae2c2315cd8/rest-api.md"
            ),
            "retrieved_at_utc": "2026-12-04T16:04:32Z",
            "http_status": 200,
            "media_type": "text/plain; charset=utf-8",
            "response_size_bytes": "211890",
            "response_sha256": (
                "4929c0b0b48f59f636997304364a22a974da331223b7f7ab43fc2989669a5740"
            ),
        },
    }
    assert binding.document_sha256 == provider.EXPECTED_UPSTREAM_BINDING_SHA256


@pytest.mark.parametrize(
    ("section", "field", "replacement"),
    (
        ("public_data", "commit", "0" * 40),
        ("public_data", "tree", "1" * 40),
        ("spot_api", "commit", "2" * 40),
        ("spot_api", "tree", "3" * 40),
    ),
)
def test_changed_repo_identity_fails_binding(
    section: str,
    field: str,
    replacement: str,
) -> None:
    provider = _module()
    changed = deepcopy(_document())
    changed[section][field] = replacement
    with pytest.raises(ValueError, match="upstream|binding|mismatch"):
        provider.validate_upstream_binding(changed)


@pytest.mark.parametrize("section", ("public_data", "spot_api"))
@pytest.mark.parametrize("field", ("immutable_url", "response_sha256", "git_blob"))
def test_changed_document_evidence_fails_binding(section: str, field: str) -> None:
    provider = _module()
    changed = deepcopy(_document())
    changed[section]["document"][field] = "f" * 64
    with pytest.raises(ValueError, match="upstream|binding|mismatch"):
        provider.validate_upstream_binding(changed)


def test_changed_qualified_convention_fails_binding() -> None:
    provider = _module()
    changed = deepcopy(_document())
    changed["conventions"]["archive_timestamp_from_utc"] = "2024-01-01T00:00:00Z"
    with pytest.raises(ValueError, match="upstream|binding|mismatch"):
        provider.validate_upstream_binding(changed)

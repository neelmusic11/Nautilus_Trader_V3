from __future__ import annotations

import copy
import importlib.util
import io
import json
from pathlib import Path
import socket
import sys

import pytest
import yaml


REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts/v4-m2b-validate.py"
MANIFEST = REPO / "config/v4/validation/s11.yaml"
FLEET_LOCK = REPO / "config/v4/fleet.lock.yaml"


def _load_script():
    name = "ntv4_test_v4_m2b_validate"
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    if spec is None or spec.loader is None:
        pytest.fail("unable to load the M2B validation CLI")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _checked_manifest() -> dict[str, object]:
    loaded = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    assert type(loaded) is dict
    return loaded


def _write_manifest(tmp_path: Path, raw: dict[str, object]) -> Path:
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return path


def _fleet_with_tampered_overlay_hash(tmp_path: Path, target_path: str) -> Path:
    raw = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    files = raw["sources"]["platform"]["development_overlay"]["files"]
    entry = next(item for item in files if item["path"] == target_path)
    entry["sha256"] = "0" * 64
    path = tmp_path / "fleet.lock.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return path


def test_checked_s11_manifest_is_the_exact_reviewed_operator_shape() -> None:
    assert _checked_manifest() == {
        "schema_version": "nt-v4-validation/v1",
        "strategy": {
            "adapter_id": "s11_ns4dca/v1",
            "binding_ref": "validation_targets.s11_ns4dca",
            "config_ref": "approved_default",
        },
        "data": {
            "provider_adapter_id": "binance_spot_public/v1",
            "acquisition_policy_ref": "binance_archive_daily_rest/v1",
        },
        "window": {
            "start": None,
            "end_exclusive": None,
            "lookback": "P1Y",
            "timezone": "UTC",
            "end_policy": "last_fully_closed_bar",
            "settle_buffer_seconds": 5,
        },
        "storage": {
            "generation_root": None,
            "minimum_free_after_bytes": 25_000_000_000,
        },
    }


def test_checked_manifest_resolves_only_reviewed_source_locked_ids() -> None:
    module = _load_script()

    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=FLEET_LOCK)

    assert bound.manifest.strategy.adapter_id == "s11_ns4dca/v1"
    assert bound.manifest.data.provider_adapter_id == "binance_spot_public/v1"
    assert bound.manifest.data.acquisition_policy_ref == "binance_archive_daily_rest/v1"
    assert set(bound.source_locks) == {"strategy", "provider", "acquisition_policy"}
    assert all(
        set(value) == {"source_id", "source_sha256"}
        for value in bound.source_locks.values()
    )
    assert len(bound.binding_sha256) == 64


@pytest.mark.parametrize(
    "target_path",
    [
        "ntv4/validation/providers/binance_spot_public.py",
        "config/v4/validation/upstream/binance-public.lock.json",
    ],
)
def test_cli_fails_closed_on_provider_or_policy_source_lock_mismatch(
    tmp_path: Path, target_path: str
) -> None:
    module = _load_script()
    fleet = _fleet_with_tampered_overlay_hash(tmp_path, target_path)

    with pytest.raises(module.SourceBindingMismatch, match="source-lock mismatch"):
        module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)

    error = io.StringIO()
    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(tmp_path / "generation"),
            "preflight",
        ],
        stdout=io.StringIO(),
        stderr=error,
    )
    assert code == 3
    assert "source binding mismatch" in error.getvalue()


@pytest.mark.parametrize(
    ("section", "forbidden"),
    [
        ("strategy", {"symbols": ["BTC/USDT"]}),
        ("strategy", {"symbol_count": 156}),
        ("strategy", {"btc_reference": True}),
        ("strategy", {"thresholds": {"g1": "1"}}),
        ("strategy", {"module_path": "strategies.S11.actor:Strategy"}),
        ("data", {"symbols": ["BTCUSDT"]}),
        ("data", {"intervals": ["5m", "1h"]}),
        ("window", {"seed": 7}),
        ("storage", {"engine": "custom"}),
    ],
)
def test_operator_manifest_rejects_strategy_and_engine_restatements(
    tmp_path: Path,
    section: str,
    forbidden: dict[str, object],
) -> None:
    module = _load_script()
    raw = _checked_manifest()
    raw[section] = {**raw[section], **forbidden}  # type: ignore[dict-item]

    with pytest.raises(ValueError, match="unknown fields"):
        module.load_bound_manifest(
            _write_manifest(tmp_path, raw), fleet_lock_path=FLEET_LOCK
        )


def test_manifest_supports_default_p1y_or_explicit_dates_but_not_both(
    tmp_path: Path,
) -> None:
    module = _load_script()
    default = module.load_bound_manifest(MANIFEST, fleet_lock_path=FLEET_LOCK)
    assert default.manifest.window.lookback == "P1Y"

    explicit_raw = _checked_manifest()
    explicit_raw["window"] = {
        **explicit_raw["window"],  # type: ignore[dict-item]
        "start": "2025-01-01T00:00:00Z",
        "end_exclusive": "2026-01-01T00:00:00Z",
        "lookback": None,
    }
    explicit = module.load_bound_manifest(
        _write_manifest(tmp_path, explicit_raw), fleet_lock_path=FLEET_LOCK
    )
    assert explicit.manifest.window.lookback is None

    ambiguous = copy.deepcopy(explicit_raw)
    ambiguous["window"]["lookback"] = "P1Y"  # type: ignore[index]
    with pytest.raises(ValueError, match="mutually exclusive|window mode"):
        module.load_bound_manifest(
            _write_manifest(tmp_path, ambiguous), fleet_lock_path=FLEET_LOCK
        )


def test_manifest_requires_the_inherited_disk_floor(tmp_path: Path) -> None:
    module = _load_script()
    raw = _checked_manifest()
    raw["storage"] = {
        **raw["storage"],  # type: ignore[dict-item]
        "minimum_free_after_bytes": 24_999_999_999,
    }

    with pytest.raises(ValueError, match="25,000,000,000|inherited.*floor"):
        module.load_bound_manifest(
            _write_manifest(tmp_path, raw), fleet_lock_path=FLEET_LOCK
        )


def test_generation_root_has_one_authority_and_must_be_absolute(
    tmp_path: Path,
) -> None:
    module = _load_script()
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=FLEET_LOCK)
    root = (tmp_path / "external-generation").resolve()

    assert module.resolve_generation_root(bound.manifest, root) == root
    with pytest.raises(ValueError, match="absolute"):
        module.resolve_generation_root(bound.manifest, Path("relative"))

    raw = _checked_manifest()
    raw["storage"] = {**raw["storage"], "generation_root": str(root)}  # type: ignore[dict-item]
    configured = module.load_bound_manifest(
        _write_manifest(tmp_path, raw), fleet_lock_path=FLEET_LOCK
    )
    assert module.resolve_generation_root(configured.manifest, None) == root
    with pytest.raises(ValueError, match="one generation root|duplicate"):
        module.resolve_generation_root(configured.manifest, root)


def test_cli_exposes_exact_stage_commands_and_network_policy() -> None:
    module = _load_script()
    parser = module.build_parser()
    subcommands = next(
        action
        for action in parser._actions
        if action.__class__.__name__ == "_SubParsersAction"
    )

    assert set(subcommands.choices) == {
        "preflight",
        "acquire",
        "verify",
        "catalog",
        "simulate",
        "qualify",
    }
    assert module.COMMAND_NETWORK_POLICY == {
        "preflight": "disabled",
        "acquire": "allowlisted_public_only",
        "verify": "disabled",
        "catalog": "disabled",
        "simulate": "disabled",
        "qualify": "disabled",
    }
    assert module.PUBLIC_EGRESS_POLICY == {
        "hosts": ("api.binance.com", "data.binance.vision"),
        "https_only": True,
        "redirects": False,
        "credentials": False,
    }


def test_preflight_is_local_only_and_emits_canonical_receipt(tmp_path: Path) -> None:
    module = _load_script()
    output = io.StringIO()
    error = io.StringIO()
    generation_root = tmp_path / "external-generation"

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(FLEET_LOCK),
            "--generation-root",
            str(generation_root),
            "preflight",
        ],
        stdout=output,
        stderr=error,
    )

    assert code == 0, error.getvalue()
    raw = output.getvalue().encode("utf-8")
    assert raw.endswith(b"\n")
    receipt = json.loads(raw)
    assert receipt["schema_version"] == "nt-v4-m2b-preflight/v1"
    assert receipt["command"] == "preflight"
    assert receipt["network_policy"] == "disabled"
    assert receipt["generation_root"] == str(generation_root.resolve())
    assert receipt["minimum_free_after_bytes"] == 25_000_000_000
    assert receipt["external_p1y_qualified"] is False
    assert raw[:-1] == module.canonical_json_bytes(receipt)


def test_acquire_requires_separate_manual_egress_authority_and_is_not_run(
    tmp_path: Path,
) -> None:
    module = _load_script()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(FLEET_LOCK),
            "--generation-root",
            str(tmp_path / "external-generation"),
            "acquire",
        ],
        stdout=output,
        stderr=error,
    )

    assert code == 4
    assert output.getvalue() == ""
    assert "separate manual acquisition authority" in error.getvalue()


def test_post_acquisition_network_guard_blocks_socket_creation() -> None:
    module = _load_script()

    def attempt_socket() -> None:
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    with pytest.raises(module.NetworkAccessDisabled):
        module.run_network_disabled(attempt_socket)


def test_duplicate_yaml_key_fails_before_any_command(tmp_path: Path) -> None:
    module = _load_script()
    duplicate = tmp_path / "duplicate.yaml"
    duplicate.write_text(
        MANIFEST.read_text(encoding="utf-8")
        + "\nschema_version: nt-v4-validation/v1\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate YAML key"):
        module.load_bound_manifest(duplicate, fleet_lock_path=FLEET_LOCK)

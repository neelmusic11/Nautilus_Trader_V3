from __future__ import annotations

import copy
from dataclasses import dataclass, field
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import socket
import sys
from types import SimpleNamespace
from urllib.error import URLError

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


def _fleet_with_current_provider_hash(tmp_path: Path) -> Path:
    raw = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    files = raw["sources"]["platform"]["development_overlay"]["files"]
    entry = next(
        item
        for item in files
        if item["path"] == "ntv4/validation/providers/binance_spot_public.py"
    )
    entry["sha256"] = hashlib.sha256((REPO / entry["path"]).read_bytes()).hexdigest()
    path = tmp_path / "fleet-current-provider.lock.yaml"
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return path


def _stage_request(
    module: object,
    *,
    command: str,
    generation_root: Path,
    payload: dict[str, object],
    prerequisite_sha256: str | None = None,
    manifest_path: Path = MANIFEST,
    fleet_lock_path: Path = FLEET_LOCK,
) -> dict[str, object]:
    bound = module.load_bound_manifest(
        manifest_path,
        fleet_lock_path=fleet_lock_path,
    )
    prerequisite_fields = {
        "acquire": "preflight_result_sha256",
        "verify": "acquisition_result_sha256",
        "catalog": "verification_result_sha256",
        "simulate": "catalog_result_sha256",
        "qualify": "simulation_result_sha256",
    }
    if prerequisite_sha256 is None:
        field_name = prerequisite_fields.get(command)
        prerequisite_sha256 = (
            bound.binding_sha256 if field_name is None else str(payload[field_name])
        )
    return {
        "schema_version": f"nt-v4-m2b-{command}-request/v1",
        "command": command,
        "manifest_binding_sha256": bound.binding_sha256,
        "generation_root": str(generation_root.resolve()),
        "prerequisite_sha256": prerequisite_sha256,
        "payload": payload,
    }


def _write_request(
    module: object,
    tmp_path: Path,
    *,
    command: str,
    generation_root: Path,
    payload: dict[str, object],
    prerequisite_sha256: str | None = None,
    manifest_path: Path = MANIFEST,
    fleet_lock_path: Path = FLEET_LOCK,
) -> Path:
    path = tmp_path / f"{command}-request.json"
    path.write_bytes(
        module.canonical_json_bytes(
            _stage_request(
                module,
                command=command,
                generation_root=generation_root,
                payload=payload,
                prerequisite_sha256=prerequisite_sha256,
                manifest_path=manifest_path,
                fleet_lock_path=fleet_lock_path,
            )
        )
    )
    return path


def _storage_phase_fixture(module: object) -> tuple[dict[str, object], str, object]:
    from ntv4.validation.coverage import (
        ExactSourceArtifact,
        run_evidence_based_disk_preflight,
    )
    from ntv4.validation.storage import ExactRatio, StorageObservationProfile

    profile = StorageObservationProfile(
        schema_version="nt-v4-storage-observation-profile/v1",
        profile_id="fixture-cli-storage-v1",
        canonical_sha256="1" * 64,
        evidence=(),
        retained_bytes_per_row=ExactRatio(211, 1),
        retained_materialization_count=3,
        canonical_trace_bytes_per_evaluation=ExactRatio(12, 1),
        compression_ratio=ExactRatio(1, 2),
        planning_margin=ExactRatio(13, 10),
        fixed_evidence_bytes=100,
    )
    preflight = run_evidence_based_disk_preflight(
        selected_sources=(
            ExactSourceArtifact(
                artifact_id="fixture:source",
                canonical_url="https://fixture.invalid/source.zip",
                content_length=400,
            ),
        ),
        expected_normalized_rows=10,
        expected_actor_evaluations=20,
        data_requirements_id="2" * 64,
        simulation_requirements_id="3" * 64,
        profile=profile,
        current_free_bytes=80_000_000_000,
        minimum_free_after_bytes=25_000_000_000,
    ).to_dict()
    digest = hashlib.sha256(module.canonical_json_bytes(preflight)).hexdigest()
    ledger = module.StoragePhaseLedger.from_preflight(
        preflight,
        result_sha256=digest,
        source_identity_sha256=digest,
        data_identity_sha256=preflight["data_requirements_id"],
    )
    return preflight, digest, ledger


def _storage_phase_ledger(module: object, phase_count: int = 0) -> object:
    _preflight, _digest, ledger = _storage_phase_fixture(module)
    phases = (
        ("after_acquisition", {"source": 450}),
        ("after_catalog", {"retained_market": 6_000}),
        ("during_trace", {"trace": 130}),
    )
    for phase, actual in phases[:phase_count]:
        ledger = ledger.advance(
            phase=phase,
            actual_component_bytes=actual,
            source_identity_sha256=ledger.source_identity_sha256,
            data_identity_sha256=ledger.data_identity_sha256,
            current_free_bytes=79_000_000_000,
        )
    return ledger


def _write_expected_preflight_receipt(
    module: object,
    tmp_path: Path,
    *,
    generation_root: Path,
    fleet_lock_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    monthly_not_found: bool = False,
    resolution_time_utc: str = "2026-12-07T00:00:00Z",
) -> tuple[Path, Path]:
    requirements = _fixture_binance_requirements(module)

    class FixtureAdapter:
        def data_requirements(self) -> object:
            return requirements

        def contract_digests(self) -> dict[str, str]:
            return {"simulation_requirements_sha256": "f" * 64}

        def input_total_order_contract(self) -> dict[str, object]:
            return {
                "stream_order": [
                    {"stream_id": "reference-bars-1h", "interval_priority": 0},
                    {"stream_id": "reference-bars-5m", "interval_priority": 1},
                ]
            }

    monkeypatch.setattr(
        module,
        "_reviewed_strategy_adapter",
        lambda *_args: FixtureAdapter(),
    )
    generation_root.mkdir(parents=True, exist_ok=True)
    bound = module.load_bound_manifest(
        MANIFEST,
        fleet_lock_path=fleet_lock_path,
    )
    strategy_source_root = (tmp_path / "strategy-overlay").resolve()
    strategy_source_root.mkdir(exist_ok=True)
    resolution = module.datetime.fromisoformat(
        resolution_time_utc.replace("Z", "+00:00")
    )
    window = module.resolve_window(
        bound.manifest.window,
        requirements,
        utc_now=lambda: resolution,
    )
    exchange_info = json.loads(
        (REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json").read_text(
            encoding="utf-8"
        )
    )
    provider = module.BinanceSpotPublicAdapter(
        exchange_info_response=module.RawHttpResponse(
            final_url=module.BINANCE_SPOT_INFO,
            status=200,
            headers={"Content-Type": "application/json"},
            body=module.canonical_json_bytes(exchange_info),
        ),
        archive_request=lambda _url: pytest.fail("fixture attempted archive GET"),
        rest_request=lambda _url, _query: pytest.fail("fixture attempted REST GET"),
        sleep=lambda _seconds: None,
    )
    plan = provider.plan(module._provider_planning_request(requirements, window))
    from ntv4.validation.providers import binance_spot_public as provider_module

    measured: dict[str, tuple[int, int | None]] = {}

    def fixture_probe(url: str) -> object:
        if monthly_not_found and "/monthly/" in url:
            status = 404
            length = None
        else:
            status = 200
            length = 85 if url.endswith(".CHECKSUM") else 1_000 + len(measured)
        measured[url] = (status, length)
        return module.ArchivePreflightProbe(status=status, content_length=length)

    provider_module._select_archive_preflight_sources(
        plan,
        probe=fixture_probe,
        limits=module.DEFAULT_ARCHIVE_RESOURCE_LIMITS,
    )
    probes = [
        {
            "canonical_url": url,
            "status": status,
            "content_length_bytes": length,
        }
        for url, (status, length) in measured.items()
    ]
    payload = {
        "strategy_source_root": str(strategy_source_root),
        "resolution_time_utc": resolution_time_utc,
        "exchange_info": {
            "body": exchange_info,
            "sha256": module._sha256(module.canonical_json_bytes(exchange_info)),
        },
        "archive_probe_evidence": probes,
    }
    preflight_input = _write_request(
        module,
        tmp_path,
        command="preflight",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet_lock_path,
    )
    context = module.StageContext(
        command="preflight",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet_lock_path,
        input_sha256=module._sha256(preflight_input.read_bytes()),
    )
    receipt = module._execute_preflight(
        context,
        module._validate_preflight_payload(payload),
        module.DEFAULT_STAGE_SERVICES,
    )
    path = tmp_path / "expected-preflight-receipt.json"
    path.write_bytes(module.canonical_json_bytes(receipt))
    return path, preflight_input


def _acquire_payload_from_preflight(
    module: object,
    receipt_path: Path,
    preflight_input_path: Path,
) -> dict[str, object]:
    receipt = json.loads(receipt_path.read_bytes())
    preflight_input = json.loads(preflight_input_path.read_bytes())
    return {
        "preflight_result_sha256": receipt["result_sha256"],
        "resolution_time_utc": preflight_input["payload"]["resolution_time_utc"],
        "strategy_source_root": preflight_input["payload"]["strategy_source_root"],
        "storage_phase_ledger": receipt["storage_phase_ledger"],
        "storage_phase_ledger_sha256": receipt["storage_phase_ledger_sha256"],
    }


def _substituted_zero_work_ledger(module: object) -> object:
    ledger = _storage_phase_ledger(module)
    document = ledger.to_dict()
    substituted_digest = "9" * 64
    document["preflight_result_sha256"] = substituted_digest
    document["source_identity_sha256"] = substituted_digest
    for component_field in (
        "initial_component_bytes",
        "projected_component_bytes",
    ):
        document[component_field] = {name: "0" for name in document[component_field]}
    document["initial_working_bytes"] = "0"
    document["projected_working_bytes"] = "0"
    headroom = ledger.initial_free_bytes - ledger.minimum_free_after_bytes
    document["projected_headroom_bytes"] = str(headroom)
    document["measured_headroom_bytes"] = str(headroom)
    document["effective_headroom_bytes"] = str(headroom)
    return module.StoragePhaseLedger.from_dict(document)


def _ledger_payload_fields(ledger: object) -> dict[str, object]:
    document = ledger.to_dict()
    return {
        "storage_phase_ledger": document,
        "storage_phase_ledger_sha256": hashlib.sha256(
            json.dumps(
                document,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest(),
    }


def _write_prior_stage_receipt(
    module: object,
    tmp_path: Path,
    *,
    command: str,
    generation_root: Path,
    fleet_lock_path: Path,
    ledger: object,
    prior_receipt_sha256: str = "a" * 64,
) -> Path:
    bound = module.load_bound_manifest(
        MANIFEST,
        fleet_lock_path=fleet_lock_path,
    )
    ledger_document = ledger.to_dict()
    receipt: dict[str, object] = {
        "schema_version": "nt-v4-m2b-stage-receipt/v1",
        "command": command,
        "network_policy": module.COMMAND_NETWORK_POLICY[command],
        "manifest_binding_sha256": bound.binding_sha256,
        "generation_root": str(generation_root),
        "input_sha256": "b" * 64,
        "result": {
            "schema_version": f"nt-v4-m2b-{command}-result/v1",
            "command": command,
            "evidence": {"issued": True},
        },
        "outcome_code": 0,
        "external_p1y_qualified": False,
        "external_qualification_complete": False,
        "release_eligible": False,
        "storage_phase_ledger": ledger_document,
        "storage_phase_ledger_sha256": module._sha256(
            module.canonical_json_bytes(ledger_document)
        ),
    }
    receipt["result_sha256"] = module._sha256(
        module.canonical_json_bytes(receipt["result"])
    )
    if command == "acquire":
        receipt["preflight_receipt_sha256"] = prior_receipt_sha256
    else:
        receipt["prior_receipt_sha256"] = prior_receipt_sha256
    path = tmp_path / f"{command}-prior-stage-receipt.json"
    path.write_bytes(module.canonical_json_bytes(receipt))
    return path


def _bind_payload_to_prior_stage_receipt(
    module: object,
    tmp_path: Path,
    *,
    command: str,
    generation_root: Path,
    fleet_lock_path: Path,
    payload: dict[str, object],
) -> Path:
    prior_command, result_field = {
        "verify": ("acquire", "acquisition_result_sha256"),
        "catalog": ("verify", "verification_result_sha256"),
        "simulate": ("catalog", "catalog_result_sha256"),
    }[command]
    ledger = module.StoragePhaseLedger.from_dict(payload["storage_phase_ledger"])
    receipt = _write_prior_stage_receipt(
        module,
        tmp_path,
        command=prior_command,
        generation_root=generation_root,
        fleet_lock_path=fleet_lock_path,
        ledger=ledger,
    )
    receipt_document = json.loads(receipt.read_bytes())
    payload[result_field] = receipt_document["result_sha256"]
    return receipt


def _continuity_ledger_pair(
    module: object, *, include_catalog: bool
) -> tuple[object, object]:
    base = _storage_phase_ledger(module)
    actual = base.advance(
        phase="after_acquisition",
        actual_component_bytes={"source": 9_000},
        source_identity_sha256=base.source_identity_sha256,
        data_identity_sha256=base.data_identity_sha256,
        current_free_bytes=79_000_000_000,
    )
    substituted = base.advance(
        phase="after_acquisition",
        actual_component_bytes={"source": 0},
        source_identity_sha256=base.source_identity_sha256,
        data_identity_sha256=base.data_identity_sha256,
        current_free_bytes=79_000_000_000,
    )
    if include_catalog:
        actual = actual.advance(
            phase="after_catalog",
            actual_component_bytes={"retained_market": 6_000},
            source_identity_sha256=actual.source_identity_sha256,
            data_identity_sha256=actual.data_identity_sha256,
            current_free_bytes=79_000_000_000,
        )
        substituted = substituted.advance(
            phase="after_catalog",
            actual_component_bytes={"retained_market": 6_000},
            source_identity_sha256=substituted.source_identity_sha256,
            data_identity_sha256=substituted.data_identity_sha256,
            current_free_bytes=79_000_000_000,
        )
    return actual, substituted


def _write_phase_storage_files(
    generation_root: Path,
    command: str,
) -> dict[str, str]:
    components = {
        "acquire": {"raw/source.bin": ("source", 450)},
        "catalog": {
            "raw/source.bin": ("source", 450),
            "working/candidates.spool": ("spool", 1_000),
            "catalog/bars.sqlite3": ("sqlite", 4_000),
            "catalog/inventory.json": ("catalog", 400),
            "receipt/receipt.json": ("receipt", 300),
            "receipt/artifact-inventory.json": ("inventory", 300),
        },
        "simulate": {
            "raw/source.bin": ("source", 450),
            "working/candidates.spool": ("spool", 1_000),
            "catalog/bars.sqlite3": ("sqlite", 4_000),
            "catalog/inventory.json": ("catalog", 400),
            "receipt/receipt.json": ("receipt", 300),
            "receipt/artifact-inventory.json": ("inventory", 300),
        },
    }
    selected = components[command]
    result: dict[str, str] = {}
    for index, (relative_path, (component, size)) in enumerate(selected.items()):
        path = generation_root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bytes((65 + index,)) * size)
        result[relative_path] = component
    return result


def _storage_inventory(
    generation_root: Path,
    components: dict[str, str],
) -> dict[str, object]:
    files = []
    for path in generation_root.rglob("*"):
        if path.is_file():
            relative_path = path.relative_to(generation_root).as_posix()
            body = path.read_bytes()
            files.append(
                {
                    "component": components[relative_path],
                    "relative_path": relative_path,
                    "size_bytes": len(body),
                    "sha256": hashlib.sha256(body).hexdigest(),
                }
            )
    files.sort(key=lambda item: str(item["relative_path"]).encode("utf-8"))
    return {
        "schema_version": "nt-v4-storage-component-inventory/v1",
        "files": files,
    }


def _service_result(
    command: str,
    payload: dict[str, object] | None = None,
    *,
    context: object | None = None,
) -> dict[str, object]:
    evidence: dict[str, object] = {"executed": True, "stage": command}
    if command in {"acquire", "catalog", "simulate"}:
        assert payload is not None
        ledger = payload["storage_phase_ledger"]
        assert type(ledger) is dict
        components = {
            "acquire": ("after_acquisition", {"source": 450}),
            "catalog": ("after_catalog", {"retained_market": 6_000}),
            "simulate": ("during_trace", {"trace": 130}),
        }
        phase, actual = components[command]
        evidence["storage_measurement"] = {
            "phase": phase,
            "actual_component_bytes": actual,
            "current_free_bytes": 79_000_000_000,
            "source_identity_sha256": ledger["source_identity_sha256"],
            "data_identity_sha256": ledger["data_identity_sha256"],
        }
        if context is not None:
            generation_root = context.generation_root
            components = _write_phase_storage_files(generation_root, command)
            if command == "simulate":
                import ntv4.validation.trace as trace_module
                from tests.v4.m2b.test_trace import _append_fixture_trace, _binding

                binding = _binding()
                trace_directory = generation_root / "trace/stream"
                trace_directory.parent.mkdir(parents=True, exist_ok=True)
                writer = trace_module.StreamingTraceWriter(
                    binding,
                    trace_module.trace_schemas_for_binding(binding),
                    output_directory=trace_directory,
                    segment_record_limit=1,
                    segment_floor_gate=context.trace_segment_floor_gate,
                )
                _append_fixture_trace(writer)
                writer.finalize()
                for path in trace_directory.iterdir():
                    components[path.relative_to(generation_root).as_posix()] = "trace"
                evidence["trace_segment_floor_gate"] = (
                    context.trace_segment_floor_gate.to_dict()
                )
                evidence["streaming_trace_directory"] = "trace/stream"
            inventory = _storage_inventory(generation_root, components)
            evidence["storage_inventory"] = inventory
            totals: dict[str, int] = {}
            for item in inventory["files"]:
                component = item["component"]
                totals[component] = totals.get(component, 0) + item["size_bytes"]
            if command == "acquire":
                actual = {"source": totals["source"]}
            elif command == "catalog":
                actual = {
                    "retained_market": sum(
                        totals[name]
                        for name in (
                            "spool",
                            "sqlite",
                            "catalog",
                            "receipt",
                            "inventory",
                        )
                    )
                }
            else:
                actual = {"trace": totals["trace"]}
            evidence["storage_measurement"]["actual_component_bytes"] = actual
    return {
        "schema_version": f"nt-v4-m2b-{command}-result/v1",
        "command": command,
        "evidence": evidence,
    }


@dataclass
class _RecordingServices:
    calls: list[tuple[str, dict[str, object]]] = field(default_factory=list)
    results: list[dict[str, object]] = field(default_factory=list)
    failure: tuple[str, int] | None = None

    def _run(
        self,
        command: str,
        context: object,
        payload: dict[str, object],
    ) -> dict[str, object]:
        self.calls.append((command, payload))
        if self.failure is not None and self.failure[0] == command:
            raise RuntimeError(f"unexpected recording failure for {command}")
        result = _service_result(command, payload, context=context)
        self.results.append(result)
        return result

    def acquire(self, context: object, payload: dict[str, object]) -> dict[str, object]:
        return self._run("acquire", context, payload)

    def verify(self, context: object, payload: dict[str, object]) -> dict[str, object]:
        return self._run("verify", context, payload)

    def catalog(self, context: object, payload: dict[str, object]) -> dict[str, object]:
        return self._run("catalog", context, payload)

    def simulate(
        self, context: object, payload: dict[str, object]
    ) -> dict[str, object]:
        return self._run("simulate", context, payload)

    def qualify(self, context: object, payload: dict[str, object]) -> dict[str, object]:
        return self._run("qualify", context, payload)


def _services(module: object, recording: _RecordingServices) -> object:
    return module.StageServices(
        acquire=recording.acquire,
        verify=recording.verify,
        catalog=recording.catalog,
        simulate=recording.simulate,
        qualify=recording.qualify,
    )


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


def test_checked_manifest_resolves_only_reviewed_source_locked_ids(
    tmp_path: Path,
) -> None:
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

    fleet = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    assert type(fleet) is dict
    serial = 0

    def write_fleet(raw: dict[str, object]) -> Path:
        nonlocal serial
        serial += 1
        path = tmp_path / f"fleet-{serial}.lock.yaml"
        path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        return path

    def load_profile(raw: dict[str, object]) -> object:
        path = write_fleet(raw)
        return module._load_bound_storage_profile(SimpleNamespace(fleet_lock_path=path))

    def assert_rejected(raw: dict[str, object], pattern: str) -> None:
        path = write_fleet(raw)
        with pytest.raises((TypeError, ValueError), match=pattern):
            module.load_bound_manifest(MANIFEST, fleet_lock_path=path)

    profile = load_profile(fleet)
    assert profile.profile_id == "ntv3-observed-v1"
    assert profile.canonical_sha256 == (
        "01abc7c4c92135bb85635f6cfaffc4223511f1d97f04b391cab6e2cdfda9f892"
    )

    alternate_ci_identity = copy.deepcopy(fleet)
    alternate_ci_identity["sources"]["ci_dependencies"][  # type: ignore[index]
        "strategy_test_requirements"
    ].update(
        {
            "commit": "1" * 40,
            "path": ".github/alternate-requirements-ci.txt",
            "tree": "2" * 40,
        }
    )
    alternate_profile = load_profile(alternate_ci_identity)
    assert alternate_profile == profile

    missing_section = copy.deepcopy(fleet)
    del missing_section["sources"]["ci_dependencies"]  # type: ignore[index]
    assert_rejected(missing_section, r"sources field shape mismatch.*ci_dependencies")

    unknown_section = copy.deepcopy(fleet)
    unknown_section["sources"]["runtime"] = {}  # type: ignore[index]
    assert_rejected(unknown_section, r"sources field shape mismatch.*runtime")

    missing_record = copy.deepcopy(fleet)
    missing_record["sources"]["ci_dependencies"] = {}  # type: ignore[index]
    assert_rejected(
        missing_record,
        r"fleet CI dependencies field shape mismatch.*strategy_test_requirements",
    )

    unknown_record = copy.deepcopy(fleet)
    unknown_record["sources"]["ci_dependencies"]["other"] = {}  # type: ignore[index]
    assert_rejected(
        unknown_record,
        r"fleet CI dependencies field shape mismatch.*other",
    )

    for field_name in (
        "commit",
        "path",
        "remote",
        "role",
        "runtime_eligible",
        "tree",
    ):
        missing_field = copy.deepcopy(fleet)
        del missing_field["sources"]["ci_dependencies"][  # type: ignore[index]
            "strategy_test_requirements"
        ][field_name]
        assert_rejected(
            missing_field,
            rf"strategy test requirements field shape mismatch.*{field_name}",
        )

    unknown_field = copy.deepcopy(fleet)
    unknown_field["sources"]["ci_dependencies"][  # type: ignore[index]
        "strategy_test_requirements"
    ]["runtime_source"] = "strategy"
    assert_rejected(
        unknown_field,
        r"strategy test requirements field shape mismatch.*runtime_source",
    )

    malformed_values = (
        ("commit", "f" * 39, r"CI dependency commit.*40-character"),
        ("tree", "not-a-tree", r"CI dependency tree.*40-character"),
        ("path", "/tmp/requirements.txt", r"CI dependency path.*relative"),
        ("path", "../requirements.txt", r"CI dependency path.*relative"),
    )
    for field_name, value, pattern in malformed_values:
        malformed = copy.deepcopy(fleet)
        malformed["sources"]["ci_dependencies"][  # type: ignore[index]
            "strategy_test_requirements"
        ][field_name] = value
        assert_rejected(malformed, pattern)

    for noncanonical_remote in (
        "http://github.com/neelmusic11/Nautilus_Strategies",
        "https://GitHub.com/neelmusic11/Nautilus_Strategies",
        "https://github.com/neelmusic11/Nautilus_Strategies.git",
        "https://github.com/neelmusic11/Nautilus_Strategies/",
    ):
        malformed_remote = copy.deepcopy(fleet)
        malformed_remote["sources"]["strategy"]["remote"] = (  # type: ignore[index]
            noncanonical_remote
        )
        malformed_remote["sources"]["ci_dependencies"][  # type: ignore[index]
            "strategy_test_requirements"
        ]["remote"] = noncanonical_remote
        assert_rejected(malformed_remote, r"CI dependency remote.*canonical")

    non_ci_role = copy.deepcopy(fleet)
    non_ci_role["sources"]["ci_dependencies"][  # type: ignore[index]
        "strategy_test_requirements"
    ]["role"] = "runtime_strategy"
    assert_rejected(non_ci_role, r"CI dependency.*role.*ci_only_test_dependency")

    runtime_eligible = copy.deepcopy(fleet)
    runtime_eligible["sources"]["ci_dependencies"][  # type: ignore[index]
        "strategy_test_requirements"
    ]["runtime_eligible"] = True
    assert_rejected(runtime_eligible, r"CI dependency.*runtime_eligible.*false")

    runtime = fleet["sources"]["strategy"]  # type: ignore[index]
    escalation_values = (
        ("commit", runtime["commit"]),
        ("tree", runtime["tree"]),
        ("path", "strategies/shared/requirements-ci.txt"),
        ("remote", "https://github.com/example/runtime-escalation"),
    )
    for field_name, value in escalation_values:
        escalation = copy.deepcopy(fleet)
        escalation["sources"]["ci_dependencies"][  # type: ignore[index]
            "strategy_test_requirements"
        ][field_name] = value
        assert_rejected(escalation, r"CI dependency.*runtime source")


@pytest.mark.parametrize(
    ("mutation", "expected_error"),
    [
        ("empty", r"runtime strategy paths.*nonempty"),
        ("duplicate", r"runtime strategy paths.*unique"),
        ("unsorted", r"runtime strategy paths.*sorted"),
    ],
)
def test_bound_manifest_rejects_noncanonical_runtime_path_inventory(
    tmp_path: Path,
    mutation: str,
    expected_error: str,
) -> None:
    module = _load_script()
    fleet = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    assert type(fleet) is dict
    strategy = fleet["sources"]["strategy"]  # type: ignore[index]
    runtime_paths = list(strategy["runtime_paths"])

    if mutation == "empty":
        strategy["runtime_paths"] = []
        fleet["sources"]["ci_dependencies"][  # type: ignore[index]
            "strategy_test_requirements"
        ]["path"] = "strategies/shared"
    elif mutation == "duplicate":
        strategy["runtime_paths"] = [*runtime_paths, runtime_paths[-1]]
    else:
        strategy["runtime_paths"] = list(reversed(runtime_paths))

    fleet_path = tmp_path / f"fleet-{mutation}-runtime-paths.lock.yaml"
    fleet_path.write_text(yaml.safe_dump(fleet, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match=expected_error):
        module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet_path)


@pytest.mark.parametrize(
    "ci_path",
    [
        "strategies/shared",
        "strategies/shared/requirements-ci.txt",
        "strategies",
    ],
)
def test_bound_manifest_rejects_ci_runtime_path_overlap_in_either_direction(
    tmp_path: Path,
    ci_path: str,
) -> None:
    module = _load_script()
    fleet = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    assert type(fleet) is dict
    fleet["sources"]["ci_dependencies"][  # type: ignore[index]
        "strategy_test_requirements"
    ]["path"] = ci_path
    fleet_path = tmp_path / "fleet-overlapping-ci-path.lock.yaml"
    fleet_path.write_text(yaml.safe_dump(fleet, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match=r"CI dependency.*runtime source"):
        module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet_path)


@pytest.mark.parametrize(
    "remote",
    [
        "https://github.com/neelmusic11/..",
        "https://github.com/./Nautilus_Strategies",
        "https://github.com/%2e/Nautilus_Strategies",
        "https://github.com/neelmusic11/Nautilus%2FStrategies",
        "https://github.com/neelmusic11/Nautilus_Strategies\x01",
        "https://github.com/n\N{LATIN SMALL LETTER E WITH ACUTE}elmusic11/Nautilus_Strategies",
    ],
)
def test_bound_manifest_rejects_ambiguous_repository_remote_segments(
    tmp_path: Path,
    remote: str,
) -> None:
    module = _load_script()
    fleet = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    assert type(fleet) is dict
    fleet["sources"]["strategy"]["remote"] = remote  # type: ignore[index]
    fleet["sources"]["ci_dependencies"][  # type: ignore[index]
        "strategy_test_requirements"
    ]["remote"] = remote
    fleet_path = tmp_path / "fleet-ambiguous-remote.lock.yaml"
    fleet_path.write_text(yaml.safe_dump(fleet, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match=r"canonical HTTPS repository remote"):
        module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet_path)


@pytest.mark.parametrize(
    "remote",
    [
        "https://github%2ecom/neelmusic11/Nautilus_Strategies",
        "https://./neelmusic11/Nautilus_Strategies",
        "https://../neelmusic11/Nautilus_Strategies",
        "https://.github.com/neelmusic11/Nautilus_Strategies",
        "https://github.com./neelmusic11/Nautilus_Strategies",
        "https://github..com/neelmusic11/Nautilus_Strategies",
        "https://-github.com/neelmusic11/Nautilus_Strategies",
        "https://github-.com/neelmusic11/Nautilus_Strategies",
        "https://github.-com/neelmusic11/Nautilus_Strategies",
        "https://github.com-/neelmusic11/Nautilus_Strategies",
        "https://git_hub.com/neelmusic11/Nautilus_Strategies",
        "https://git\x01hub.com/neelmusic11/Nautilus_Strategies",
        "https://g\N{LATIN SMALL LETTER I WITH ACUTE}thub.com/neelmusic11/Nautilus_Strategies",
    ],
)
def test_bound_manifest_rejects_ambiguous_repository_remote_hostnames(
    tmp_path: Path,
    remote: str,
) -> None:
    module = _load_script()
    fleet = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    assert type(fleet) is dict
    fleet["sources"]["strategy"]["remote"] = remote  # type: ignore[index]
    fleet["sources"]["ci_dependencies"][  # type: ignore[index]
        "strategy_test_requirements"
    ]["remote"] = remote
    fleet_path = tmp_path / "fleet-ambiguous-remote-hostname.lock.yaml"
    fleet_path.write_text(yaml.safe_dump(fleet, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match=r"canonical HTTPS repository remote"):
        module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet_path)


def test_qualify_rejects_runtime_eligible_ci_dependency_before_service_dispatch(
    tmp_path: Path,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    payload = _valid_service_payload(module, "qualify", tmp_path)
    request = _write_request(
        module,
        tmp_path,
        command="qualify",
        generation_root=generation_root,
        payload=payload,
    )
    fleet = yaml.safe_load(FLEET_LOCK.read_text(encoding="utf-8"))
    assert type(fleet) is dict
    fleet["sources"]["ci_dependencies"][  # type: ignore[index]
        "strategy_test_requirements"
    ]["runtime_eligible"] = True
    fleet_path = tmp_path / "fleet-runtime-eligible.lock.yaml"
    fleet_path.write_text(yaml.safe_dump(fleet, sort_keys=False), encoding="utf-8")
    recording = _RecordingServices()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet_path),
            "--generation-root",
            str(generation_root),
            "qualify",
            "--input",
            str(request),
        ],
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == int(module.OutcomeCode.INVALID_CONFIGURATION)
    assert output.getvalue() == ""
    assert "runtime_eligible must remain false" in error.getvalue()
    assert recording.calls == []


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


def test_legacy_target_only_preflight_is_rejected_before_execution(
    tmp_path: Path,
) -> None:
    module = _load_script()
    output = io.StringIO()
    error = io.StringIO()
    generation_root = tmp_path / "external-generation"
    fleet = _fleet_with_current_provider_hash(tmp_path)
    request = _write_request(
        module,
        tmp_path,
        command="preflight",
        generation_root=generation_root,
        prerequisite_sha256=module.load_bound_manifest(
            MANIFEST,
            fleet_lock_path=fleet,
        ).binding_sha256,
        fleet_lock_path=fleet,
        payload={
            "targets": [
                {
                    "artifact_id": "fixture-estimate-01",
                    "canonical_url": (
                        "https://data.binance.vision/data/spot/daily/klines/"
                        "BTCUSDT/5m/BTCUSDT-5m-2026-01-01.zip"
                    ),
                    "content_length_bytes": 1,
                }
            ]
        },
    )

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "preflight",
            "--input",
            str(request),
        ],
        stdout=output,
        stderr=error,
    )

    assert code == 2
    assert output.getvalue() == ""
    assert "preflight payload" in error.getvalue()


def _fixture_binance_requirements(module: object) -> object:
    from ntv4.validation.contracts import (
        DATA_REQUIREMENTS_SCHEMA_VERSION,
        DataRequirements,
        DataStreamWarmup,
        InstrumentRole,
        InstrumentSelector,
        MarketType,
        StrategyExtensionPayload,
        StreamKind,
        StreamRequirement,
    )
    from ntv4.validation.providers import binance_spot_public as provider

    selector = InstrumentSelector.create(
        instrument_key="reference",
        roles=(InstrumentRole.REFERENCE,),
        selector_schema_version=provider.BINANCE_SELECTOR_SCHEMA,
        selector_payload={"base_asset": "BTC", "quote_asset": "USDT"},
    )
    streams = (
        StreamRequirement(
            stream_id="reference-bars-1h",
            instrument_key="reference",
            data_kind=StreamKind.BAR,
            duration_ns="3600000000000",
            price_type="last",
            aggregation_type="external",
            required_provider_capability_id=(provider.BINANCE_ONE_HOUR_CAPABILITY_ID),
        ),
        StreamRequirement(
            stream_id="reference-bars-5m",
            instrument_key="reference",
            data_kind=StreamKind.BAR,
            duration_ns="300000000000",
            price_type="last",
            aggregation_type="external",
            required_provider_capability_id=(
                provider.BINANCE_FIVE_MINUTE_CAPABILITY_ID
            ),
        ),
    )
    return DataRequirements(
        schema_version=DATA_REQUIREMENTS_SCHEMA_VERSION,
        strategy_adapter_id="fixture_strategy/v1",
        source_binding_id="fixture-source/v1",
        provider_adapter_id=provider.BINANCE_ADAPTER_ID,
        provider_capability_id=provider.BINANCE_CAPABILITY_ID,
        venue="BINANCE",
        market_type=MarketType.SPOT,
        instrument_selectors=(selector,),
        streams=streams,
        warmup=tuple(
            DataStreamWarmup(
                stream_id=stream.stream_id,
                minimum_observations=1,
                max_staleness_ns=stream.duration_ns,
            )
            for stream in streams
        ),
        cutoff_alignment_ns="300000000000",
        required_metadata_field_ids=("price_precision",),
        strategy_extension=StrategyExtensionPayload.create(
            schema_version="fixture-storage-extension/v1",
            payload={"fixture": "storage-preflight"},
        ),
    )


def _real_candidate_acquisition_result(
    module: object,
    *,
    store: object,
    requirements: object,
    window: object,
    retained_streams: list[object],
    retained_artifacts: list[object],
    nested_provider_artifact: bool = False,
) -> object:
    from ntv4.validation.acquisition import (
        AcquisitionResult,
        ProviderCandidateStream,
    )
    from ntv4.validation.normalization import ProviderBarCandidate
    from ntv4.validation.outcomes import ChildOutcome

    reference = store.put_stream(
        capability="raw",
        chunks=(b"stored-source-001",),
    )
    duration = requirements.streams[0].duration_ns
    opened = int(window.start_ns)
    candidate = ProviderBarCandidate(
        data_requirements_id=requirements.requirements_id,
        provider_adapter_id=module.BINANCE_ADAPTER_ID,
        instrument_id="BTC-USDT.BINANCE",
        venue=requirements.venue,
        market_type=requirements.market_type.value,
        bar_interval_ns=duration,
        source_open_ns=str(opened),
        source_close_inclusive_ns=str(opened + int(duration) - 1),
        source_unit_ns="1",
        open="100",
        high="102",
        low="99",
        close="101",
        volume="3",
        source_artifact_id=f"sha256:{reference.sha256}",
        source_row_number=1,
    )
    stream = ProviderCandidateStream.create(store, (candidate,))
    retained_streams.append(stream)
    retained_artifacts.append(reference)
    artifact: object = reference
    if nested_provider_artifact:
        from ntv4.validation.providers.binance_spot_public import (
            BINANCE_SPOT_INFO,
            ExchangeInfoArtifact,
            StoredHttpResponse,
        )

        response = StoredHttpResponse(
            request_url=BINANCE_SPOT_INFO,
            query_parameters=(),
            request_sequence=1,
            final_url=BINANCE_SPOT_INFO,
            status=200,
            content_type="application/json",
            date=None,
            etag=None,
            body_reference=reference,
            body_sha256=reference.sha256,
            retrieved_at_utc="2026-12-07T00:00:00Z",
        )
        artifact = ExchangeInfoArtifact(
            request_url=BINANCE_SPOT_INFO,
            response=response,
            upstream_binding_sha256="f" * 64,
        )
    return AcquisitionResult(
        outcome=module.OutcomeCode.SUCCESS,
        provider_plan=SimpleNamespace(plan_id="fixture-real-candidate-stream"),
        candidates=stream,
        artifacts=(artifact,),
        child_outcomes=tuple(
            ChildOutcome(item.stream_id, module.OutcomeCode.SUCCESS)
            for item in requirements.streams
        ),
    )


def _real_provider_artifact_graph(
    module: object,
    *,
    store: object,
) -> tuple[tuple[object, ...], dict[str, object]]:
    from ntv4.validation.coverage import (
        DiskPreflightStatus,
        ExactSourceArtifact,
        run_evidence_based_disk_preflight,
    )
    from ntv4.validation.outcomes import OutcomeCode
    from ntv4.validation.providers import binance_spot_public as provider
    from ntv4.validation.storage import ExactRatio, StorageObservationProfile

    def response(
        reference: object,
        *,
        url: str,
        sequence: int,
        status: int = 200,
    ) -> object:
        return provider.StoredHttpResponse(
            request_url=url,
            query_parameters=(),
            request_sequence=sequence,
            final_url=url,
            status=status,
            content_type="application/octet-stream",
            date=None,
            etag=None,
            body_reference=reference,
            body_sha256=reference.sha256,
            retrieved_at_utc="2026-12-07T00:00:00.123456789Z",
        )

    exchange_ref = store.put_stream(capability="raw", chunks=(b"exchange",))
    zip_ref = store.put_stream(capability="raw", chunks=(b"zip",))
    checksum_ref = store.put_stream(capability="raw", chunks=(b"checksum",))
    member_ref = store.put_stream(capability="raw", chunks=(b"member",))
    rest_ref = store.put_stream(capability="rest", chunks=(b"rest",))
    exchange_response = response(
        exchange_ref,
        url=provider.BINANCE_SPOT_INFO,
        sequence=1,
    )
    zip_url = provider.build_archive_url(
        "BTCUSDT",
        "5m",
        provider.ArchiveCadence.MONTHLY,
        "2026-01",
    )
    zip_response = response(zip_ref, url=zip_url, sequence=2)
    checksum_response = response(
        checksum_ref,
        url=provider.checksum_url(zip_url),
        sequence=3,
    )
    rest_response = response(
        rest_ref,
        url=provider.BINANCE_SPOT_KLINES,
        sequence=4,
    )
    archive = provider.ArchiveArtifact(
        cadence=provider.ArchiveCadence.MONTHLY,
        period="2026-01",
        zip_url=zip_url,
        responses=(zip_response, checksum_response),
        verified=provider.StoredVerifiedArchive(
            zip_reference=zip_ref,
            checksum_reference=checksum_ref,
            member_reference=member_ref,
            zip_sha256=zip_ref.sha256,
            member_sha256=member_ref.sha256,
            row_count=1,
        ),
        status=provider.SourceStatus.VERIFIED,
    )
    page = provider.StoredRestPageEvidence(
        request_sequence=4,
        row_count=1,
        first_open_ms="1",
        last_open_ms="1",
        response=rest_response,
    )
    rest = provider.StoredRestRepairArtifact(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time_ms="1",
        end_time_ms="2",
        status=provider.RestPageStatus.SUCCESS,
        outcome=OutcomeCode.SUCCESS,
        errors=(),
        responses=(rest_response,),
        pages=(page,),
    )
    first_public = provider.FirstPublicBarArtifact(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        evidence=provider.FirstPublicBarEvidence(
            first_public_open_ns="1000000",
            response_sha256=rest_ref.sha256,
        ),
        responses=(rest_response,),
    )
    overlap = provider.IdenticalArchiveOverlap(
        instrument_id="BTC-USDT.BINANCE",
        bar_interval_ns="300000000000",
        source_open_ns="1000000",
        source_artifact_ids=(f"sha256:{zip_ref.sha256}",),
    )
    components = {
        "archive_zip": 1,
        "archive_checksum": 1,
        "archive_member": 1,
        "rest_responses": 1,
        "candidate_spool": 1,
        "sqlite_state": 1,
        "catalog": 1,
        "receipt_inventory": 1,
    }
    legacy_preflight = provider.BinanceDiskPreflightResult(
        schema_version="nt-v4-validation-disk-preflight/v1",
        artifact_count=1,
        remote_source_bytes=3,
        expanded_working_bytes=3,
        catalog_bytes=3,
        receipt_and_inventory_bytes=1,
        staging_overhead_bytes=1,
        final_overhead_bytes=1,
        staging_bytes=11,
        final_generation_bytes=8,
        simultaneous_peak_bytes=19,
        current_free_bytes=25_000_000_019,
        minimum_free_after_bytes=25_000_000_000,
        projected_free_after_bytes=25_000_000_000,
        status=DiskPreflightStatus.PASS,
        component_bytes=components,
    )
    profile = StorageObservationProfile(
        schema_version="nt-v4-storage-observation-profile/v1",
        profile_id="fixture-provider-graph-v1",
        canonical_sha256="1" * 64,
        evidence=(),
        retained_bytes_per_row=ExactRatio(1, 1),
        retained_materialization_count=1,
        canonical_trace_bytes_per_evaluation=ExactRatio(1, 1),
        compression_ratio=ExactRatio(1, 1),
        planning_margin=ExactRatio(1, 1),
        fixed_evidence_bytes=1,
    )
    sources = (
        ExactSourceArtifact("monthly:zip", zip_url, 3),
        ExactSourceArtifact(
            "monthly:checksum",
            provider.checksum_url(zip_url),
            8,
        ),
    )
    evidence_preflight = provider._bind_archive_selection_trace(
        run_evidence_based_disk_preflight(
            selected_sources=sources,
            expected_normalized_rows=1,
            expected_actor_evaluations=1,
            data_requirements_id="2" * 64,
            simulation_requirements_id="3" * 64,
            profile=profile,
            current_free_bytes=80_000_000_000,
            minimum_free_after_bytes=25_000_000_000,
        ),
        tuple(
            provider.ArchiveSelectionTraceEntry(
                logical_period_id="BTCUSDT:5m:2026-01",
                artifact_id=source.artifact_id,
                cadence=provider.ArchiveCadence.MONTHLY,
                period="2026-01",
                resource_kind=(
                    "checksum" if source.canonical_url.endswith(".CHECKSUM") else "zip"
                ),
                canonical_url=source.canonical_url,
                status=200,
                content_length=source.content_length,
                disposition=provider.ArchiveProbeDisposition.SELECTED,
                reason=provider.ArchiveProbeReason.MONTHLY_PAIR_SELECTED,
            )
            for source in sources
        ),
    )
    artifacts = (
        provider.ExchangeInfoArtifact(
            request_url=provider.BINANCE_SPOT_INFO,
            response=exchange_response,
            upstream_binding_sha256="f" * 64,
        ),
        archive,
        rest,
        first_public,
        overlap,
        legacy_preflight,
        evidence_preflight,
    )
    references = {
        item.relative_path: item
        for item in (exchange_ref, zip_ref, checksum_ref, member_ref, rest_ref)
    }
    return artifacts, references


def test_provider_artifact_projector_covers_exact_real_graph_and_dag(
    tmp_path: Path,
) -> None:
    module = _load_script()
    store = module.StagingArtifactStore(tmp_path)
    artifacts, references = _real_provider_artifact_graph(module, store=store)

    artifact_types, provenance, snapshots = module._snapshot_acquisition_artifacts(
        store,
        artifacts,
    )

    assert artifact_types == [type(item).__name__ for item in artifacts]
    assert [item["artifact_type"] for item in provenance] == artifact_types
    assert set(snapshots) == set(references)
    assert len(snapshots) == 5
    assert snapshots[next(iter(references))]["sha256"] == (
        references[next(iter(references))].sha256
    )


def test_provider_artifact_projector_rejects_unknown_cycle_foreign_and_conflict(
    tmp_path: Path,
) -> None:
    from ntv4.validation.acquisition import StoredArtifactReference
    from ntv4.validation.providers import binance_spot_public as provider

    module = _load_script()

    @dataclass(frozen=True)
    class UnknownArtifact:
        value: str

    with module.StagingArtifactStore(tmp_path / "unknown") as store:
        with pytest.raises(TypeError, match="unknown|unsupported"):
            module._snapshot_acquisition_artifacts(
                store,
                (UnknownArtifact("unreviewed"),),
            )

    with module.StagingArtifactStore(tmp_path / "cycle") as store:
        reference = store.put_stream(capability="raw", chunks=(b"cycle",))
        response = provider.StoredHttpResponse(
            request_url=provider.BINANCE_SPOT_INFO,
            query_parameters=(),
            request_sequence=1,
            final_url=provider.BINANCE_SPOT_INFO,
            status=200,
            content_type=None,
            date=None,
            etag=None,
            body_reference=reference,
            body_sha256=reference.sha256,
            retrieved_at_utc="2026-12-07T00:00:00Z",
        )
        exchange = provider.ExchangeInfoArtifact(
            request_url=provider.BINANCE_SPOT_INFO,
            response=response,
            upstream_binding_sha256="f" * 64,
        )
        object.__setattr__(exchange, "response", exchange)
        with pytest.raises(ValueError, match="cycle"):
            module._snapshot_acquisition_artifacts(store, (exchange,))

    with module.StagingArtifactStore(tmp_path / "foreign") as store:
        owned = store.put_stream(capability="raw", chunks=(b"same",))
        foreign = StoredArtifactReference(
            capability=owned.capability,
            relative_path=owned.relative_path,
            sha256=owned.sha256,
            size_bytes=owned.size_bytes,
        )
        with pytest.raises(ValueError, match="owned|capability|store"):
            module._snapshot_acquisition_artifacts(store, (owned, foreign))

    with module.StagingArtifactStore(tmp_path / "duplicate") as store:
        first = store.put_stream(capability="raw", chunks=(b"same",))
        second = store.put_stream(capability="raw", chunks=(b"same",))
        _, _, snapshots = module._snapshot_acquisition_artifacts(
            store,
            (first, second),
        )
        assert list(snapshots) == [first.relative_path]
        object.__setattr__(second, "size_bytes", second.size_bytes + 1)
        with pytest.raises(ValueError, match="conflict|inconsistent"):
            module._snapshot_acquisition_artifacts(store, (first, second))


def test_preflight_uses_only_injected_probe_evidence_and_binds_complete_v2_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    from ntv4.validation.providers import binance_spot_public as provider

    requirements = _fixture_binance_requirements(module)

    class FixtureAdapter:
        def data_requirements(self) -> object:
            return requirements

        def contract_digests(self) -> dict[str, str]:
            return {"simulation_requirements_sha256": "f" * 64}

        def input_total_order_contract(self) -> dict[str, object]:
            return {
                "stream_order": [
                    {"stream_id": "reference-bars-1h", "interval_priority": 0},
                    {"stream_id": "reference-bars-5m", "interval_priority": 1},
                ]
            }

    raw_manifest = _checked_manifest()
    raw_manifest["window"] = {
        **raw_manifest["window"],  # type: ignore[dict-item]
        "start": "2026-01-01T00:00:00Z",
        "end_exclusive": "2026-02-01T00:00:00Z",
        "lookback": None,
    }
    manifest = _write_manifest(tmp_path, raw_manifest)
    fleet = _fleet_with_current_provider_hash(tmp_path)
    bound = module.load_bound_manifest(manifest, fleet_lock_path=fleet)
    generation_root = (tmp_path / "generation").resolve()
    generation_root.mkdir()
    context = module.StageContext(
        command="preflight",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
    )
    exchange_info = json.loads(
        (REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json").read_text(
            encoding="utf-8"
        )
    )
    probes: list[dict[str, object]] = []
    for interval, zip_bytes in (("1h", 1_000), ("5m", 2_000)):
        archive = provider.build_archive_url(
            "BTCUSDT",
            interval,
            provider.ArchiveCadence.MONTHLY,
            "2026-01",
        )
        probes.extend(
            (
                {
                    "canonical_url": archive,
                    "status": 200,
                    "content_length_bytes": zip_bytes,
                },
                {
                    "canonical_url": provider.checksum_url(archive),
                    "status": 200,
                    "content_length_bytes": 85,
                },
            )
        )
    payload = {
        "strategy_source_root": str(
            Path("/home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-observer")
        ),
        "resolution_time_utc": "2026-02-02T00:00:00Z",
        "exchange_info": {
            "body": exchange_info,
            "sha256": module._sha256(module.canonical_json_bytes(exchange_info)),
        },
        "archive_probe_evidence": probes,
    }
    monkeypatch.setattr(
        module,
        "_reviewed_strategy_adapter",
        lambda *_args: FixtureAdapter(),
    )
    monkeypatch.setattr(
        module,
        "_public_http_request",
        lambda *_args, **_kwargs: pytest.fail("preflight attempted public GET"),
    )

    validated = module._validate_preflight_payload(payload)
    receipt = module._execute_preflight(
        context,
        validated,
        module.DEFAULT_STAGE_SERVICES,
    )

    assert receipt["schema_version"] == "nt-v4-m2b-preflight/v2"
    assert receipt["network_policy"] == "disabled"
    assert receipt["result_sha256"] == module._sha256(
        module.canonical_json_bytes(receipt["disk_preflight"])
    )
    disk = receipt["disk_preflight"]
    assert disk["schema_version"] == "nt-v4-validation-disk-preflight/v2"
    assert disk["formula_id"] == "nt-v4-evidence-storage-formula/v1"
    assert disk["profile_id"] == "ntv3-observed-v1"
    assert disk["profile_canonical_sha256"] == (
        "01abc7c4c92135bb85635f6cfaffc4223511f1d97f04b391cab6e2cdfda9f892"
    )
    assert [item["content_length"] for item in disk["selected_sources"]] == [
        "1000",
        "85",
        "2000",
        "85",
    ]
    assert {item["disposition"] for item in disk["archive_selection_trace"]} == {
        "selected",
        "excluded",
    }
    assert disk["current_free_bytes"]
    assert disk["minimum_free_after_bytes"] == "25000000000"
    ledger = receipt["storage_phase_ledger"]
    assert ledger["schema_version"] == "nt-v4-storage-phase-ledger/v1"
    assert ledger["preflight_result_sha256"] == receipt["result_sha256"]
    assert ledger["source_identity_sha256"] == receipt["result_sha256"]
    assert ledger["data_identity_sha256"] == disk["data_requirements_id"]
    assert ledger["measurements"] == []
    assert ledger["complete"] is False
    assert receipt["storage_phase_ledger_sha256"] == module._sha256(
        module.canonical_json_bytes(ledger)
    )
    assert receipt["external_p1y_qualified"] is False
    assert receipt["external_qualification_complete"] is False
    assert receipt["release_eligible"] is False


def test_preflight_cannot_succeed_without_a_complete_estimate_request(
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
            "preflight",
        ],
        stdout=output,
        stderr=error,
    )

    assert code == 2
    assert output.getvalue() == ""
    assert "input" in error.getvalue().lower()


def test_acquire_requires_separate_manual_egress_authority_and_is_not_run(
    tmp_path: Path,
) -> None:
    module = _load_script()
    fleet_lock = _fleet_with_current_provider_hash(tmp_path)
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet_lock),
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


def _valid_service_payload(
    module: object,
    command: str,
    tmp_path: Path,
) -> dict[str, object]:
    if command == "acquire":
        ledger = _storage_phase_ledger(module)
        return {
            "preflight_result_sha256": ledger.preflight_result_sha256,
            "resolution_time_utc": "2026-12-07T00:00:00Z",
            "strategy_source_root": str((tmp_path / "strategy-overlay").resolve()),
            **_ledger_payload_fields(ledger),
        }
    if command == "verify":
        ledger = _storage_phase_ledger(module, 1)
        return {
            "acquisition_result_sha256": "b" * 64,
            "data_requirements": {},
            "resolved_window": {},
            "series": [],
            **_ledger_payload_fields(ledger),
        }
    if command == "catalog":
        ledger = _storage_phase_ledger(module, 1)
        return {
            "verification_result_sha256": "b" * 64,
            "materialization_input_sha256": "c" * 64,
            **_ledger_payload_fields(ledger),
        }
    if command == "simulate":
        ledger = _storage_phase_ledger(module, 2)
        return {
            "catalog_result_sha256": "b" * 64,
            "generation_id": "c" * 64,
            "simulation_input_sha256": "d" * 64,
            **_ledger_payload_fields(ledger),
        }
    if command == "qualify":
        return {
            "simulation_result_sha256": "b" * 64,
            "run_input": _qualification_run_input(
                (tmp_path / "external-generation").resolve()
            ),
        }
    raise AssertionError(f"unknown fixture command: {command}")


def test_stage_dispatch_is_static_distinct_and_has_no_generic_fallback() -> None:
    module = _load_script()

    assert set(module.STAGE_EXECUTORS) == {
        "preflight",
        "acquire",
        "verify",
        "catalog",
        "simulate",
        "qualify",
    }
    assert len({id(executor) for executor in module.STAGE_EXECUTORS.values()}) == 6
    assert "fallback" not in module.STAGE_EXECUTORS


@pytest.mark.parametrize(
    "command",
    ["acquire", "verify", "catalog", "simulate", "qualify"],
)
def test_exact_stage_request_invokes_only_its_named_executor_once(
    tmp_path: Path,
    command: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    coordinator_free = 1_000_000_000_000
    monkeypatch.setattr(
        module.os,
        "fstatvfs",
        lambda _descriptor: SimpleNamespace(
            f_bavail=coordinator_free,
            f_frsize=1,
        ),
    )
    generation_root = (tmp_path / "external-generation").resolve()
    generation_root.mkdir()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight = None
    preflight_input = None
    prior_receipt = None
    if command == "acquire":
        expected_preflight, preflight_input = _write_expected_preflight_receipt(
            module,
            tmp_path,
            generation_root=generation_root,
            fleet_lock_path=fleet,
            monkeypatch=monkeypatch,
        )
        payload = _acquire_payload_from_preflight(
            module,
            expected_preflight,
            preflight_input,
        )
    else:
        payload = _valid_service_payload(module, command, tmp_path)
        if command in {"verify", "catalog", "simulate"}:
            prior_receipt = _bind_payload_to_prior_stage_receipt(
                module,
                tmp_path,
                command=command,
                generation_root=generation_root,
                fleet_lock_path=fleet,
                payload=payload,
            )
    request = _write_request(
        module,
        tmp_path,
        command=command,
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    arguments = [
        "--manifest",
        str(MANIFEST),
        "--fleet-lock",
        str(fleet),
        "--generation-root",
        str(generation_root),
        command,
        "--input",
        str(request),
    ]
    if command == "acquire":
        assert expected_preflight is not None
        assert preflight_input is not None
        arguments.extend(
            (
                "--preflight-input",
                str(preflight_input),
                "--preflight-receipt",
                str(expected_preflight),
                "--authorize-public-egress",
            )
        )
    elif prior_receipt is not None:
        arguments.extend(("--prior-receipt", str(prior_receipt)))
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        arguments,
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 0, error.getvalue()
    assert recording.calls == [(command, payload)]
    receipt = json.loads(output.getvalue())
    assert receipt["command"] == command
    assert receipt["input_sha256"] == module._sha256(request.read_bytes())
    assert receipt["result_sha256"] == module._sha256(
        module.canonical_json_bytes(receipt["result"])
    )
    if expected_preflight is not None:
        assert receipt["preflight_receipt_sha256"] == module._sha256(
            expected_preflight.read_bytes()
        )
    if prior_receipt is not None:
        assert receipt["prior_receipt_sha256"] == module._sha256(
            prior_receipt.read_bytes()
        )
    expected_result = copy.deepcopy(recording.results[0])
    if command in {"acquire", "catalog", "simulate"}:
        measured_free = receipt["result"]["evidence"]["storage_measurement"][
            "current_free_bytes"
        ]
        expected_result["evidence"]["storage_measurement"]["current_free_bytes"] = (
            measured_free
        )
        assert measured_free == coordinator_free
    assert receipt["result"] == expected_result
    assert receipt["outcome_code"] == 0
    assert receipt["external_p1y_qualified"] is False
    assert receipt["external_qualification_complete"] is False
    assert receipt["release_eligible"] is False
    expected_phase_count = {
        "acquire": 1,
        "verify": 1,
        "catalog": 2,
        "simulate": 3,
    }.get(command)
    if expected_phase_count is not None:
        ledger = module.StoragePhaseLedger.from_dict(receipt["storage_phase_ledger"])
        assert len(ledger.measurements) == expected_phase_count
        assert receipt["storage_phase_ledger_sha256"] == module._sha256(
            module.canonical_json_bytes(ledger.to_dict())
        )
        input_ledger = module.StoragePhaseLedger.from_dict(
            payload["storage_phase_ledger"]
        )
        if command == "acquire":
            assert (
                ledger.projected_headroom_bytes
                == input_ledger.projected_headroom_bytes
                + dict(input_ledger.projected_components)["source"]
                - 450
            )
        elif command == "catalog":
            assert (
                ledger.projected_headroom_bytes
                == input_ledger.projected_headroom_bytes + 330
            )


def test_cli_storage_gate_rejects_changed_identity_without_success_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    request = _write_request(
        module,
        tmp_path,
        command="acquire",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )

    def changed_identity(
        _context: object,
        service_payload: dict[str, object],
    ) -> dict[str, object]:
        result = _service_result("acquire", service_payload, context=_context)
        result["evidence"]["storage_measurement"]["source_identity_sha256"] = "f" * 64
        return result

    recording = _RecordingServices()
    services = module.StageServices(
        acquire=changed_identity,
        verify=recording.verify,
        catalog=recording.catalog,
        simulate=recording.simulate,
        qualify=recording.qualify,
    )
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "acquire",
            "--input",
            str(request),
            "--preflight-input",
            str(preflight_input),
            "--preflight-receipt",
            str(expected_preflight),
            "--authorize-public-egress",
        ],
        stdout=output,
        stderr=error,
        stage_services=services,
    )

    assert code == 4
    assert output.getvalue() == ""
    assert "identity changed" in error.getvalue()


@pytest.mark.parametrize(
    ("command", "prior_command", "result_field"),
    (
        ("verify", "acquire", "acquisition_result_sha256"),
        ("catalog", "verify", "verification_result_sha256"),
        ("simulate", "catalog", "catalog_result_sha256"),
    ),
)
def test_stage_rejects_substituted_ledger_without_exact_prior_receipt_capability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    prior_command: str,
    result_field: str,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    generation_root.mkdir()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    monkeypatch.setattr(
        module.os,
        "fstatvfs",
        lambda _descriptor: SimpleNamespace(
            f_bavail=1_000_000_000_000,
            f_frsize=1,
        ),
    )
    actual_ledger, substituted_ledger = _continuity_ledger_pair(
        module,
        include_catalog=command == "simulate",
    )
    prior_receipt = _write_prior_stage_receipt(
        module,
        tmp_path,
        command=prior_command,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        ledger=actual_ledger,
    )
    prior_receipt_sha256 = module._sha256(prior_receipt.read_bytes())
    payload = _valid_service_payload(module, command, tmp_path)
    payload[result_field] = prior_receipt_sha256
    payload.update(_ledger_payload_fields(substituted_ledger))
    request = _write_request(
        module,
        tmp_path,
        command=command,
        generation_root=generation_root,
        payload=payload,
        prerequisite_sha256=prior_receipt_sha256,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            command,
            "--input",
            str(request),
        ],
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 3
    assert output.getvalue() == ""
    assert recording.calls == []
    assert "prior receipt" in error.getvalue()


@pytest.mark.parametrize(
    ("command", "prior_command", "result_field"),
    (
        ("verify", "acquire", "acquisition_result_sha256"),
        ("catalog", "verify", "verification_result_sha256"),
        ("simulate", "catalog", "catalog_result_sha256"),
    ),
)
def test_stage_rejects_ledger_substituted_from_supplied_prior_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    prior_command: str,
    result_field: str,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    generation_root.mkdir()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    monkeypatch.setattr(
        module.os,
        "fstatvfs",
        lambda _descriptor: SimpleNamespace(
            f_bavail=1_000_000_000_000,
            f_frsize=1,
        ),
    )
    actual_ledger, substituted_ledger = _continuity_ledger_pair(
        module,
        include_catalog=command == "simulate",
    )
    prior_receipt = _write_prior_stage_receipt(
        module,
        tmp_path,
        command=prior_command,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        ledger=actual_ledger,
    )
    prior_document = json.loads(prior_receipt.read_bytes())
    result_sha256 = module._sha256(
        module.canonical_json_bytes(prior_document["result"])
    )
    payload = _valid_service_payload(module, command, tmp_path)
    payload[result_field] = result_sha256
    payload.update(_ledger_payload_fields(substituted_ledger))
    request = _write_request(
        module,
        tmp_path,
        command=command,
        generation_root=generation_root,
        payload=payload,
        prerequisite_sha256=result_sha256,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            command,
            "--input",
            str(request),
            "--prior-receipt",
            str(prior_receipt),
        ],
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 3
    assert output.getvalue() == ""
    assert recording.calls == []
    assert "prior receipt" in error.getvalue()


@pytest.mark.parametrize(
    ("command", "prior_command", "result_field"),
    (
        ("verify", "acquire", "acquisition_result_sha256"),
        ("catalog", "verify", "verification_result_sha256"),
        ("simulate", "catalog", "catalog_result_sha256"),
    ),
)
def test_stage_rejects_result_digest_substituted_from_supplied_prior_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    prior_command: str,
    result_field: str,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    generation_root.mkdir()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    monkeypatch.setattr(
        module.os,
        "fstatvfs",
        lambda _descriptor: SimpleNamespace(
            f_bavail=1_000_000_000_000,
            f_frsize=1,
        ),
    )
    payload = _valid_service_payload(module, command, tmp_path)
    ledger = module.StoragePhaseLedger.from_dict(payload["storage_phase_ledger"])
    prior_receipt = _write_prior_stage_receipt(
        module,
        tmp_path,
        command=prior_command,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        ledger=ledger,
    )
    substituted_result_sha256 = "f" * 64
    payload[result_field] = substituted_result_sha256
    request = _write_request(
        module,
        tmp_path,
        command=command,
        generation_root=generation_root,
        payload=payload,
        prerequisite_sha256=substituted_result_sha256,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            command,
            "--input",
            str(request),
            "--prior-receipt",
            str(prior_receipt),
        ],
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 3
    assert output.getvalue() == ""
    assert recording.calls == []
    assert "prior receipt" in error.getvalue()


@pytest.mark.parametrize(
    ("command", "prior_command", "result_field"),
    (
        ("verify", "acquire", "acquisition_result_sha256"),
        ("catalog", "verify", "verification_result_sha256"),
        ("simulate", "catalog", "catalog_result_sha256"),
    ),
)
def test_stage_rejects_boolean_success_code_in_supplied_prior_receipt(
    tmp_path: Path,
    command: str,
    prior_command: str,
    result_field: str,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    generation_root.mkdir()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    payload = _valid_service_payload(module, command, tmp_path)
    ledger = module.StoragePhaseLedger.from_dict(payload["storage_phase_ledger"])
    prior_receipt = _write_prior_stage_receipt(
        module,
        tmp_path,
        command=prior_command,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        ledger=ledger,
    )
    prior_document = json.loads(prior_receipt.read_bytes())
    prior_document["outcome_code"] = False
    prior_receipt.write_bytes(module.canonical_json_bytes(prior_document))
    result_sha256 = str(prior_document["result_sha256"])
    payload[result_field] = result_sha256
    request = _write_request(
        module,
        tmp_path,
        command=command,
        generation_root=generation_root,
        payload=payload,
        prerequisite_sha256=result_sha256,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            command,
            "--input",
            str(request),
            "--prior-receipt",
            str(prior_receipt),
        ],
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 3
    assert output.getvalue() == ""
    assert recording.calls == []
    assert "outcome" in error.getvalue()


def test_acquire_rejects_self_consistent_substituted_preflight_before_service(
    tmp_path: Path,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    substituted = _substituted_zero_work_ledger(module)
    payload = _valid_service_payload(module, "acquire", tmp_path)
    payload["preflight_result_sha256"] = substituted.preflight_result_sha256
    payload.update(_ledger_payload_fields(substituted))
    request = _write_request(
        module,
        tmp_path,
        command="acquire",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "acquire",
            "--input",
            str(request),
            "--authorize-public-egress",
        ],
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 3
    assert output.getvalue() == ""
    assert recording.calls == []
    assert "preflight receipt" in error.getvalue()


def test_acquire_rejects_substituted_ledger_against_expected_preflight_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    substituted = _substituted_zero_work_ledger(module)
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    payload["preflight_result_sha256"] = substituted.preflight_result_sha256
    payload.update(_ledger_payload_fields(substituted))
    request = _write_request(
        module,
        tmp_path,
        command="acquire",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "acquire",
            "--input",
            str(request),
            "--preflight-input",
            str(preflight_input),
            "--preflight-receipt",
            str(expected_preflight),
            "--authorize-public-egress",
        ],
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 3
    assert output.getvalue() == ""
    assert recording.calls == []
    assert "preflight" in error.getvalue()


def test_acquire_rejects_forged_expected_preflight_receipt_before_service(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    receipt = json.loads(expected_preflight.read_bytes())
    disk_preflight = receipt["disk_preflight"]
    disk_preflight["profile_id"] = "forged-profile/v1"
    disk_preflight["profile_canonical_sha256"] = "8" * 64
    disk_preflight["selected_sources"][0]["content_length"] = "999999999999"
    for field_name in (
        "exact_source_bytes",
        "retained_market_state_bytes",
        "market_bytes",
        "trace_bytes",
        "fixed_metadata_and_comparison_bytes",
        "variable_bytes",
        "margin_adjusted_variable_bytes",
        "working_bytes",
    ):
        disk_preflight[field_name] = "0"
    disk_preflight["required_free_bytes"] = disk_preflight["minimum_free_after_bytes"]
    disk_preflight["projected_free_after_bytes"] = disk_preflight["current_free_bytes"]
    forged_result_sha256 = module._sha256(module.canonical_json_bytes(disk_preflight))
    forged_ledger = module.StoragePhaseLedger.from_preflight(
        disk_preflight,
        result_sha256=forged_result_sha256,
        source_identity_sha256=forged_result_sha256,
        data_identity_sha256=disk_preflight["data_requirements_id"],
    )
    receipt["result_sha256"] = forged_result_sha256
    receipt["storage_phase_ledger"] = forged_ledger.to_dict()
    receipt["storage_phase_ledger_sha256"] = module._sha256(
        module.canonical_json_bytes(forged_ledger.to_dict())
    )
    expected_preflight.write_bytes(module.canonical_json_bytes(receipt))

    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    payload["preflight_result_sha256"] = forged_result_sha256
    payload.update(_ledger_payload_fields(forged_ledger))
    request = _write_request(
        module,
        tmp_path,
        command="acquire",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "acquire",
            "--input",
            str(request),
            "--preflight-input",
            str(preflight_input),
            "--preflight-receipt",
            str(expected_preflight),
            "--authorize-public-egress",
        ],
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 3
    assert output.getvalue() == ""
    assert recording.calls == []
    assert "preflight" in error.getvalue()


def test_preflight_replay_preserves_exact_nanosecond_resolution_time(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    exact_resolution = "2026-12-07T00:00:00.123456789Z"
    filesystem = SimpleNamespace(
        f_bavail=1_000_000_000_000,
        f_frsize=1,
    )
    monkeypatch.setattr(module.os, "statvfs", lambda _path: filesystem)
    monkeypatch.setattr(module.os, "fstatvfs", lambda _descriptor: filesystem)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
        resolution_time_utc=exact_resolution,
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)

    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )

    assert expected.resolved_window.resolution_time_utc == exact_resolution
    assert expected.resolved_window.resolution_time_ns == str(
        module.rfc3339_utc_to_ns(exact_resolution)
    )


def test_acquire_rechecks_live_free_space_before_service(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    ledger = module.StoragePhaseLedger.from_dict(payload["storage_phase_ledger"])
    insufficient_free = (
        ledger.initial_working_bytes + ledger.minimum_free_after_bytes - 1
    )
    monkeypatch.setattr(
        module.os,
        "fstatvfs",
        lambda _descriptor: SimpleNamespace(
            f_bavail=insufficient_free,
            f_frsize=1,
        ),
    )
    request = _write_request(
        module,
        tmp_path,
        command="acquire",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "acquire",
            "--input",
            str(request),
            "--preflight-input",
            str(preflight_input),
            "--preflight-receipt",
            str(expected_preflight),
            "--authorize-public-egress",
        ],
        stdout=io.StringIO(),
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 3
    assert recording.calls == []
    assert "free" in error.getvalue()


def test_acquire_rechecks_free_on_same_pinned_root_before_service(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    ledger = module.StoragePhaseLedger.from_dict(payload["storage_phase_ledger"])
    insufficient_free = (
        ledger.initial_working_bytes + ledger.minimum_free_after_bytes - 1
    )
    measurements = iter((1_000_000_000_000, insufficient_free))
    monkeypatch.setattr(
        module.os,
        "fstatvfs",
        lambda _descriptor: SimpleNamespace(
            f_bavail=next(measurements, insufficient_free),
            f_frsize=1,
        ),
    )
    request = _write_request(
        module,
        tmp_path,
        command="acquire",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "acquire",
            "--input",
            str(request),
            "--preflight-input",
            str(preflight_input),
            "--preflight-receipt",
            str(expected_preflight),
            "--authorize-public-egress",
        ],
        stdout=io.StringIO(),
        stderr=io.StringIO(),
        stage_services=_services(module, recording),
    )

    assert code == 3
    assert recording.calls == []


def test_default_acquire_allows_reviewed_monthly_404_daily_fallback_trace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
        monthly_not_found=True,
    )
    receipt = json.loads(expected_preflight.read_bytes())
    trace = receipt["disk_preflight"]["archive_selection_trace"]
    monthly = next(item for item in trace if item["cadence"] == "monthly")
    logical_period_id = monthly["logical_period_id"]
    reviewed_trace = [
        item
        for item in trace
        if item["logical_period_id"] == logical_period_id and item["status"] is not None
    ]
    assert {item["cadence"] for item in reviewed_trace} == {"monthly", "daily"}
    assert {
        item["disposition"] for item in reviewed_trace if item["cadence"] == "daily"
    } == {"selected"}
    trace_by_url = {item["canonical_url"]: item for item in reviewed_trace}
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    exchange_info = json.loads(
        (REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json").read_text(
            encoding="utf-8"
        )
    )
    transport_calls: list[str] = []

    def transport(url: str, _query: object = None) -> object:
        transport_calls.append(url)
        if url == module.BINANCE_SPOT_INFO:
            body = module.canonical_json_bytes(exchange_info)
            status = 200
        else:
            item = trace_by_url[url]
            status = item["status"]
            body = (
                b""
                if item["content_length"] is None
                else b"x" * int(item["content_length"])
            )
        return module.RawHttpResponse(
            final_url=url,
            status=status,
            headers={"Content-Type": "application/octet-stream"},
            body=body,
        )

    def coordinate(*args: object, **_kwargs: object) -> object:
        provider = args[4].create(module.BINANCE_ADAPTER_ID)
        monthly_rows = [item for item in reviewed_trace if item["cadence"] == "monthly"]
        daily_rows = [item for item in reviewed_trace if item["cadence"] == "daily"]
        for rows in (monthly_rows, daily_rows):
            for item in sorted(
                rows,
                key=lambda row: not row["canonical_url"].endswith(".CHECKSUM"),
            ):
                provider._archive_request(item["canonical_url"])
        raise RuntimeError("reviewed fallback trace reached acquisition")

    monkeypatch.setattr(module, "_public_http_request", transport)
    monkeypatch.setattr(module, "coordinate_acquisition", coordinate)
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    with pytest.raises(RuntimeError, match="reviewed fallback trace"):
        module._default_acquire_service(context, payload)
    assert transport_calls[0] == module.BINANCE_SPOT_INFO


def test_default_acquire_rejects_changed_preflight_exchange_before_acquisition(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    exchange_info = json.loads(
        (REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json").read_text(
            encoding="utf-8"
        )
    )
    exchange_info["serverTime"] += 1
    monkeypatch.setattr(
        module,
        "_public_http_request",
        lambda url, _query=None: module.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/json"},
            body=module.canonical_json_bytes(exchange_info),
        ),
    )
    monkeypatch.setattr(
        module,
        "coordinate_acquisition",
        lambda *_args, **_kwargs: pytest.fail(
            "changed exchange metadata reached acquisition"
        ),
    )
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    with pytest.raises(module.SourceBindingMismatch, match="exchange"):
        module._default_acquire_service(context, payload)


def test_default_acquire_rejects_reviewed_adapter_identity_drift_before_transport(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    from ntv4.validation.adapters.synthetic import SyntheticValidationAdapter

    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    monkeypatch.setattr(
        module,
        "_reviewed_strategy_adapter",
        lambda *_args: SyntheticValidationAdapter(),
    )
    monkeypatch.setattr(
        module,
        "_public_http_request",
        lambda *_args, **_kwargs: pytest.fail(
            "adapter identity drift reached public transport"
        ),
    )
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    with pytest.raises(module.SourceBindingMismatch, match="data identity"):
        module._default_acquire_service(context, payload)


def test_default_acquire_rejects_excluded_preflight_source_before_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    receipt = json.loads(expected_preflight.read_bytes())
    excluded_url = next(
        item["canonical_url"]
        for item in receipt["disk_preflight"]["archive_selection_trace"]
        if item["disposition"] == "excluded"
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    exchange_info = json.loads(
        (REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json").read_text(
            encoding="utf-8"
        )
    )

    def transport(url: str, _query: object = None) -> object:
        return module.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/json"},
            body=(
                module.canonical_json_bytes(exchange_info)
                if url == module.BINANCE_SPOT_INFO
                else b"fixture"
            ),
        )

    def coordinate(*args: object, **_kwargs: object) -> object:
        provider = args[4].create(module.BINANCE_ADAPTER_ID)
        provider._archive_request(excluded_url)
        pytest.fail("excluded preflight source reached public transport")

    monkeypatch.setattr(module, "_public_http_request", transport)
    monkeypatch.setattr(module, "coordinate_acquisition", coordinate)
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    with pytest.raises(module.SourceBindingMismatch, match="source"):
        module._default_acquire_service(context, payload)


@pytest.mark.parametrize("tamper", ["underreported_size", "escaping_path"])
def test_catalog_gate_rejects_nonexact_filesystem_component_inventory(
    tmp_path: Path,
    tamper: str,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    generation_root.mkdir()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    payload = _valid_service_payload(module, "catalog", tmp_path)
    prior_receipt = _bind_payload_to_prior_stage_receipt(
        module,
        tmp_path,
        command="catalog",
        generation_root=generation_root,
        fleet_lock_path=fleet,
        payload=payload,
    )
    files = {
        "raw/source.bin": ("source", b"s" * 450),
        "working/candidates.spool": ("spool", b"p" * 100),
        "catalog/bars.sqlite3": ("sqlite", b"d" * 1_000_000),
        "catalog/inventory.json": ("catalog", b"c" * 10),
        "receipt/receipt.json": ("receipt", b"r" * 10),
        "receipt/artifact-inventory.json": ("inventory", b"i" * 10),
    }
    inventory: list[dict[str, object]] = []
    for relative_path, (component, body) in files.items():
        path = generation_root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        inventory.append(
            {
                "component": component,
                "relative_path": relative_path,
                "size_bytes": len(body),
                "sha256": hashlib.sha256(body).hexdigest(),
            }
        )
    inventory.sort(key=lambda item: str(item["relative_path"]).encode("utf-8"))
    if tamper == "underreported_size":
        catalog_entry = next(
            item
            for item in inventory
            if item["relative_path"] == "catalog/bars.sqlite3"
        )
        catalog_entry["size_bytes"] = 0
    else:
        inventory[0]["relative_path"] = "../outside-generation.bin"

    request = _write_request(
        module,
        tmp_path,
        command="catalog",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )

    def catalog_with_tampered_inventory(
        _context: object,
        service_payload: dict[str, object],
    ) -> dict[str, object]:
        result = _service_result("catalog", service_payload)
        result["evidence"]["storage_measurement"]["actual_component_bytes"] = {
            "retained_market": 0
        }
        result["evidence"]["storage_inventory"] = {
            "schema_version": "nt-v4-storage-component-inventory/v1",
            "files": inventory,
        }
        return result

    recording = _RecordingServices()
    services = module.StageServices(
        acquire=recording.acquire,
        verify=recording.verify,
        catalog=catalog_with_tampered_inventory,
        simulate=recording.simulate,
        qualify=recording.qualify,
    )
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "catalog",
            "--input",
            str(request),
            "--prior-receipt",
            str(prior_receipt),
        ],
        stdout=output,
        stderr=error,
        stage_services=services,
    )

    assert code == 7
    assert output.getvalue() == ""
    assert "inventory" in error.getvalue().lower()


def test_catalog_gate_rejects_generation_root_inode_swap(
    tmp_path: Path,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    generation_root.mkdir()
    _write_phase_storage_files(generation_root, "catalog")
    fleet = _fleet_with_current_provider_hash(tmp_path)
    payload = _valid_service_payload(module, "catalog", tmp_path)
    prior_receipt = _bind_payload_to_prior_stage_receipt(
        module,
        tmp_path,
        command="catalog",
        generation_root=generation_root,
        fleet_lock_path=fleet,
        payload=payload,
    )
    request = _write_request(
        module,
        tmp_path,
        command="catalog",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )

    def swap_root_and_underreport(
        context: object,
        service_payload: dict[str, object],
    ) -> dict[str, object]:
        swapped_aside = generation_root.with_name("generation-swapped-aside")
        generation_root.rename(swapped_aside)
        generation_root.mkdir()
        components: dict[str, str] = {}
        files = {
            "raw/source.bin": ("source", 450),
            "working/candidates.spool": ("spool", 1),
            "catalog/bars.sqlite3": ("sqlite", 1),
            "catalog/inventory.json": ("catalog", 1),
            "receipt/receipt.json": ("receipt", 1),
            "receipt/artifact-inventory.json": ("inventory", 1),
        }
        for index, (relative_path, (component, size)) in enumerate(files.items()):
            path = generation_root / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(bytes((70 + index,)) * size)
            components[relative_path] = component
        result = _service_result("catalog", service_payload)
        result["evidence"]["storage_measurement"]["actual_component_bytes"] = {
            "retained_market": 5
        }
        result["evidence"]["storage_inventory"] = _storage_inventory(
            context.generation_root,
            components,
        )
        return result

    recording = _RecordingServices()
    services = module.StageServices(
        acquire=recording.acquire,
        verify=recording.verify,
        catalog=swap_root_and_underreport,
        simulate=recording.simulate,
        qualify=recording.qualify,
    )
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "catalog",
            "--input",
            str(request),
            "--prior-receipt",
            str(prior_receipt),
        ],
        stdout=output,
        stderr=error,
        stage_services=services,
    )

    assert code == 7
    assert output.getvalue() == ""
    assert "identity" in error.getvalue().lower()


def test_simulate_wires_identity_bound_gate_to_every_trace_segment(
    tmp_path: Path,
) -> None:
    import ntv4.validation.trace as trace_module
    from tests.v4.m2b.test_trace import _append_fixture_trace, _binding

    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    generation_root.mkdir()
    components = _write_phase_storage_files(generation_root, "simulate")
    fleet = _fleet_with_current_provider_hash(tmp_path)
    payload = _valid_service_payload(module, "simulate", tmp_path)
    prior_receipt = _bind_payload_to_prior_stage_receipt(
        module,
        tmp_path,
        command="simulate",
        generation_root=generation_root,
        fleet_lock_path=fleet,
        payload=payload,
    )
    request = _write_request(
        module,
        tmp_path,
        command="simulate",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )

    def simulate_with_streaming_trace(
        context: object,
        service_payload: dict[str, object],
    ) -> dict[str, object]:
        gate = context.trace_segment_floor_gate
        assert type(gate) is trace_module.TraceSegmentFloorGate
        binding = _binding()
        trace_directory = generation_root / "trace/stream"
        trace_directory.parent.mkdir(parents=True)
        writer = trace_module.StreamingTraceWriter(
            binding,
            trace_module.trace_schemas_for_binding(binding),
            output_directory=trace_directory,
            segment_record_limit=1,
            segment_floor_gate=gate,
        )
        _append_fixture_trace(writer)
        writer.finalize()
        for path in trace_directory.iterdir():
            components[path.relative_to(generation_root).as_posix()] = "trace"
        trace_bytes = sum(path.stat().st_size for path in trace_directory.iterdir())
        result = _service_result("simulate", service_payload)
        result["evidence"]["storage_measurement"]["actual_component_bytes"] = {
            "trace": trace_bytes
        }
        result["evidence"]["storage_inventory"] = _storage_inventory(
            generation_root,
            components,
        )
        result["evidence"]["trace_segment_floor_gate"] = gate.to_dict()
        result["evidence"]["streaming_trace_directory"] = "trace/stream"
        return result

    recording = _RecordingServices()
    services = module.StageServices(
        acquire=recording.acquire,
        verify=recording.verify,
        catalog=recording.catalog,
        simulate=simulate_with_streaming_trace,
        qualify=recording.qualify,
    )
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "simulate",
            "--input",
            str(request),
            "--prior-receipt",
            str(prior_receipt),
        ],
        stdout=output,
        stderr=error,
        stage_services=services,
    )

    assert code == 0, error.getvalue()
    receipt = json.loads(output.getvalue())
    gate_receipt = receipt["result"]["evidence"]["trace_segment_floor_gate"]
    assert gate_receipt["sealed"] is True
    assert len(gate_receipt["measurements"]) == 3


@pytest.mark.parametrize(
    "command",
    ["acquire", "verify", "catalog", "simulate", "qualify"],
)
def test_unrelated_canonical_json_is_rejected_before_any_stage_executor(
    tmp_path: Path,
    command: str,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    unrelated = tmp_path / f"{command}-unrelated.json"
    unrelated.write_bytes(module.canonical_json_bytes({"unrelated": True}))
    recording = _RecordingServices()
    arguments = [
        "--manifest",
        str(MANIFEST),
        "--fleet-lock",
        str(FLEET_LOCK),
        "--generation-root",
        str(generation_root),
        command,
        "--input",
        str(unrelated),
    ]
    if command == "acquire":
        arguments.append("--authorize-public-egress")

    code = module.main(
        arguments,
        stdout=io.StringIO(),
        stderr=io.StringIO(),
        stage_services=_services(module, recording),
    )

    assert code == 2
    assert recording.calls == []


def test_named_stage_failure_propagates_shared_outcome_without_success_receipt(
    tmp_path: Path,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    payload = _valid_service_payload(module, "catalog", tmp_path)
    prior_receipt = _bind_payload_to_prior_stage_receipt(
        module,
        tmp_path,
        command="catalog",
        generation_root=generation_root,
        fleet_lock_path=fleet,
        payload=payload,
    )
    request = _write_request(
        module,
        tmp_path,
        command="catalog",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )

    def fail_catalog(_context: object, _payload: object) -> object:
        raise module.StageExecutionFailure(
            module.OutcomeCode.CATALOG_INVENTORY_MISMATCH,
            "catalog evidence mismatch",
        )

    recording = _RecordingServices()
    services = module.StageServices(
        acquire=recording.acquire,
        verify=recording.verify,
        catalog=fail_catalog,
        simulate=recording.simulate,
        qualify=recording.qualify,
    )
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "catalog",
            "--input",
            str(request),
            "--prior-receipt",
            str(prior_receipt),
        ],
        stdout=output,
        stderr=error,
        stage_services=services,
    )

    assert code == 7
    assert output.getvalue() == ""
    assert "catalog evidence mismatch" in error.getvalue()


def test_default_verify_service_runs_exact_coverage_core(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    from ntv4.validation.adapters.synthetic import SyntheticValidationAdapter

    adapter = SyntheticValidationAdapter()
    requirements = adapter.data_requirements()
    digests = adapter.contract_digests()
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=FLEET_LOCK)
    monkeypatch.setattr(
        module,
        "_validated_target",
        lambda _fleet: {"contract_digests": digests},
    )
    start_ns = "1767225600000000000"
    end_ns = "1767226500000000000"
    window = {
        "schema_version": "nt-v4-validation-resolved-window/v1",
        "mode": "explicit",
        "start_utc": "2026-01-01T00:00:00Z",
        "end_exclusive_utc": "2026-01-01T00:15:00Z",
        "start_ns": start_ns,
        "end_exclusive_ns": end_ns,
        "resolution_time_utc": "2026-01-02T00:00:00Z",
        "resolution_time_ns": "1767312000000000000",
        "settle_buffer_seconds": 0,
        "settled_through_ns": "1767312000000000000",
        "cutoff_alignment_ns": "900000000000",
        "lookback": None,
    }
    context = module.StageContext(
        command="verify",
        bound=bound,
        generation_root=(tmp_path / "external-generation").resolve(),
        fleet_lock_path=FLEET_LOCK,
        input_sha256="a" * 64,
    )

    result = module._default_verify_service(
        context,
        {
            "acquisition_result_sha256": "b" * 64,
            "data_requirements": requirements.to_dict(),
            "resolved_window": window,
            "series": [
                {
                    "stream_id": "alpha_eur_15m",
                    "instrument_id": "ALPHA-EUR.XEUR",
                    "duration_ns": "900000000000",
                    "observations": [
                        {
                            "source_open_ns": start_ns,
                            "logical_payload_sha256": "c" * 64,
                            "source_artifact_id": "fixture:archive:01",
                            "repaired": False,
                        }
                    ],
                    "resource_budget": {
                        "maximum_expected_slots": 2,
                        "maximum_source_observations": 2,
                        "maximum_materialized_slots": 2,
                    },
                    "first_public_bar_evidence": None,
                }
            ],
        },
    )

    assert result["command"] == "verify"
    assert result["evidence"]["data_requirements_id"] == requirements.requirements_id
    assert result["evidence"]["coverage"][0]["status"] == "qualified"


def test_authorized_default_acquire_reaches_allowlisted_transport_and_coordinator(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    exchange_info = (
        REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json"
    ).read_bytes()
    transport_calls: list[str] = []
    coordinator_calls: list[tuple[object, ...]] = []

    def transport(url: str, _query: object = None) -> object:
        transport_calls.append(url)
        return module.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/json"},
            body=exchange_info,
        )

    def coordinate(*args: object, **kwargs: object) -> object:
        coordinator_calls.append(args)
        store = kwargs["artifact_store"]
        reference = store.put_stream(
            capability="raw",
            chunks=(b"stored-source-001",),
        )
        return SimpleNamespace(
            outcome=module.OutcomeCode.SUCCESS,
            candidates=SimpleNamespace(count=1, sha256="c" * 64),
            artifacts=(reference,),
            child_outcomes=(
                SimpleNamespace(
                    name="alpha_eur_15m",
                    outcome=module.OutcomeCode.SUCCESS,
                    succeeded=True,
                ),
            ),
        )

    monkeypatch.setattr(module, "_public_http_request", transport)
    monkeypatch.setattr(module, "coordinate_acquisition", coordinate)
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    result = module._default_acquire_service(
        context,
        payload,
    )

    assert transport_calls == [module.BINANCE_SPOT_INFO]
    assert len(coordinator_calls) == 1
    assert coordinator_calls[0][0] == _fixture_binance_requirements(module)
    assert result["command"] == "acquire"
    assert result["evidence"]["candidate_stream_sha256"] == "c" * 64
    assert result["evidence"]["storage_measurement"]["actual_component_bytes"] == {
        "source": 17
    }


def test_default_acquire_real_coordinator_replays_exact_v2_preflight_capability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ntv4.validation.acquisition import (
        ProviderCandidateStream,
        ProviderFetchResult,
    )
    from ntv4.validation.outcomes import ChildOutcome
    from ntv4.validation.providers import binance_spot_public as provider_module

    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    receipt = json.loads(expected_preflight.read_bytes())
    raw_exchange_info = (
        REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json"
    ).read_bytes()
    monkeypatch.setattr(
        module,
        "_public_http_request",
        lambda url, _query=None: module.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/json"},
            body=raw_exchange_info,
        ),
    )
    observed_preflights: list[object] = []

    def fetch(
        self: object,
        plan: object,
        policy: object,
        store: object,
    ) -> object:
        result = self.preflight(plan, policy, artifact_store=store)
        observed_preflights.append(result)
        marker = store.put_stream(capability="raw", chunks=(b"v2-preflight",))
        return ProviderFetchResult(
            candidates=ProviderCandidateStream.create(store, ()),
            artifacts=(result, marker),
            child_outcomes=tuple(
                ChildOutcome(item.stream_id, module.OutcomeCode.SUCCESS)
                for item in plan.items
            ),
        )

    monkeypatch.setattr(provider_module.BinanceSpotPublicAdapter, "fetch", fetch)
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    module._default_acquire_service(context, payload)

    assert len(observed_preflights) == 1
    observed = observed_preflights[0]
    reviewed = receipt["disk_preflight"]
    assert type(observed) is provider_module.BinanceEvidenceBasedDiskPreflightResult
    assert observed.schema_version == "nt-v4-validation-disk-preflight/v2"
    assert observed.profile_id == reviewed["profile_id"]
    assert observed.profile_canonical_sha256 == reviewed["profile_canonical_sha256"]
    assert observed.simulation_requirements_id == reviewed["simulation_requirements_id"]
    assert observed.expected_actor_evaluations == reviewed["expected_actor_evaluations"]
    requirements = _fixture_binance_requirements(module)
    assert observed.data_requirements_id == requirements.requirements_id
    assert observed.data_requirements_id == reviewed["data_requirements_id"]
    assert observed.data_requirements_id == expected.data_identity_sha256
    assert observed.selected_sources == tuple(
        provider_module.ExactSourceArtifact(
            item["artifact_id"],
            item["canonical_url"],
            int(item["content_length"]),
        )
        for item in reviewed["selected_sources"]
    )


def test_default_acquire_retains_exact_raw_exchange_metadata_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ntv4.validation.acquisition import (
        ProviderCandidateStream,
        ProviderFetchResult,
    )
    from ntv4.validation.outcomes import ChildOutcome
    from ntv4.validation.providers import binance_spot_public as provider_module

    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    raw_exchange_info = (
        REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json"
    ).read_bytes()
    canonical_exchange_info = module.canonical_json_bytes(
        module.load_json_strict(raw_exchange_info)
    )
    assert len(raw_exchange_info) == 280
    assert len(canonical_exchange_info) == 279
    assert raw_exchange_info != canonical_exchange_info

    # Exercise the provider's real fetch path independently of the default-service
    # coordinator stub below.  An unlisted selector keeps archive and REST egress
    # denied while fetch still retains the exact exchangeInfo response.
    from dataclasses import replace

    from ntv4.validation.acquisition import (
        AcquisitionStoragePolicy,
        StagingArtifactStore,
    )

    requirements = _fixture_binance_requirements(module)
    provider_request = module._provider_planning_request(
        requirements,
        expected.resolved_window,
    )
    unavailable_selector = replace(
        provider_request.instrument_selectors[0],
        selector_payload={"base_asset": "UNLISTED", "quote_asset": "USDT"},
    )
    provider_request = replace(
        provider_request,
        instrument_selectors=(unavailable_selector,),
    )
    real_root = (tmp_path / "real-provider-fetch").resolve()
    real_root.mkdir()
    real_provider = provider_module.BinanceSpotPublicAdapter(
        exchange_info_response=module.RawHttpResponse(
            final_url=module.BINANCE_SPOT_INFO,
            status=200,
            headers={"Content-Type": "application/json"},
            body=raw_exchange_info,
        ),
        archive_request=lambda _url: pytest.fail("provider attempted archive GET"),
        rest_request=lambda _url, _query: pytest.fail("provider attempted REST GET"),
        sleep=lambda _seconds: None,
    )
    real_plan = real_provider.plan(provider_request)
    assert all(item.resolution_error is not None for item in real_plan.items)
    real_store = StagingArtifactStore(real_root)
    try:
        real_result = real_provider.fetch(
            real_plan,
            AcquisitionStoragePolicy(
                generation_root=real_root,
                acquisition_policy_ref=module.PROVIDER_POLICY_ID,
                minimum_free_after_bytes=25_000_000_000,
            ),
            real_store,
        )
        exchange_artifact = next(
            artifact
            for artifact in real_result.artifacts
            if type(artifact) is provider_module.ExchangeInfoArtifact
        )
        real_reference = exchange_artifact.response.body_reference
        assert real_reference.size_bytes == len(raw_exchange_info)
        assert real_reference.sha256 == hashlib.sha256(raw_exchange_info).hexdigest()
        assert (real_root / real_reference.relative_path).read_bytes() == (
            raw_exchange_info
        )
    finally:
        real_store.revoke()

    monkeypatch.setattr(
        module,
        "_public_http_request",
        lambda url, _query=None: module.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/json"},
            body=raw_exchange_info,
        ),
    )

    def fetch(
        self: object,
        plan: object,
        _policy: object,
        store: object,
    ) -> object:
        response = self._exchange_info_response
        reference = store.put_stream(
            capability="raw",
            chunks=(response.body,),
        )
        stored = provider_module.StoredHttpResponse(
            request_url=module.BINANCE_SPOT_INFO,
            query_parameters=(),
            request_sequence=1,
            final_url=response.final_url,
            status=response.status,
            content_type=response.headers["Content-Type"],
            date=None,
            etag=None,
            body_reference=reference,
            body_sha256=reference.sha256,
            retrieved_at_utc="2026-12-07T00:00:00.123456789Z",
        )
        return ProviderFetchResult(
            candidates=ProviderCandidateStream.create(store, ()),
            artifacts=(
                provider_module.ExchangeInfoArtifact(
                    request_url=module.BINANCE_SPOT_INFO,
                    response=stored,
                    upstream_binding_sha256=self._binding.document_sha256,
                ),
            ),
            child_outcomes=tuple(
                ChildOutcome(item.stream_id, module.OutcomeCode.SUCCESS)
                for item in plan.items
            ),
        )

    monkeypatch.setattr(provider_module.BinanceSpotPublicAdapter, "fetch", fetch)
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    result = module._default_acquire_service(context, payload)

    reference = result["evidence"]["artifact_provenance"][0]["response"][
        "body_reference"
    ]
    assert reference["size_bytes"] == len(raw_exchange_info)
    assert reference["sha256"] == hashlib.sha256(raw_exchange_info).hexdigest()
    assert result["evidence"]["storage_measurement"]["actual_component_bytes"] == {
        "source": len(raw_exchange_info)
    }
    assert (generation_root / reference["relative_path"]).read_bytes() == (
        raw_exchange_info
    )


def test_default_acquire_releases_real_candidate_spool_before_inventory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    exchange_info = (
        REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json"
    ).read_bytes()
    retained_streams: list[object] = []
    retained_artifacts: list[object] = []

    monkeypatch.setattr(
        module,
        "_public_http_request",
        lambda url, _query=None: module.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/json"},
            body=exchange_info,
        ),
    )

    def coordinate(*args: object, **kwargs: object) -> object:
        return _real_candidate_acquisition_result(
            module,
            store=kwargs["artifact_store"],
            requirements=args[0],
            window=args[1],
            retained_streams=retained_streams,
            retained_artifacts=retained_artifacts,
        )

    monkeypatch.setattr(module, "coordinate_acquisition", coordinate)
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    result = module._default_acquire_service(context, payload)

    stream = retained_streams[0]
    artifact = retained_artifacts[0]
    assert result["evidence"]["candidate_count"] == 1
    assert result["evidence"]["candidate_stream_sha256"] == stream.sha256
    assert result["evidence"]["children"] == [
        {
            "name": item.stream_id,
            "outcome_code": 0,
            "succeeded": True,
        }
        for item in _fixture_binance_requirements(module).streams
    ]
    assert not stream.spool_path.exists()
    with pytest.raises(RuntimeError, match="closed|clean"):
        tuple(stream)
    retained_path = generation_root / artifact.relative_path
    assert retained_path.read_bytes() == b"stored-source-001"
    assert result["evidence"]["storage_inventory"]["files"] == [
        {
            "component": "source",
            "relative_path": artifact.relative_path,
            "size_bytes": 17,
            "sha256": artifact.sha256,
        }
    ]


def test_default_acquire_measures_nested_real_provider_artifact_provenance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    exchange_info = (
        REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json"
    ).read_bytes()
    retained_streams: list[object] = []
    retained_artifacts: list[object] = []
    monkeypatch.setattr(
        module,
        "_public_http_request",
        lambda url, _query=None: module.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/json"},
            body=exchange_info,
        ),
    )

    def coordinate(*args: object, **kwargs: object) -> object:
        return _real_candidate_acquisition_result(
            module,
            store=kwargs["artifact_store"],
            requirements=args[0],
            window=args[1],
            retained_streams=retained_streams,
            retained_artifacts=retained_artifacts,
            nested_provider_artifact=True,
        )

    monkeypatch.setattr(module, "coordinate_acquisition", coordinate)
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    result = module._default_acquire_service(context, payload)

    reference = retained_artifacts[0]
    response_document = {
        "artifact_type": "StoredHttpResponse",
        "request_url": module.BINANCE_SPOT_INFO,
        "query_parameters": [],
        "request_sequence": 1,
        "final_url": module.BINANCE_SPOT_INFO,
        "status": 200,
        "content_type": "application/json",
        "date": None,
        "etag": None,
        "body_reference": {
            "capability": reference.capability,
            "relative_path": reference.relative_path,
            "sha256": reference.sha256,
            "size_bytes": reference.size_bytes,
        },
        "body_sha256": reference.sha256,
        "retrieved_at_utc": "2026-12-07T00:00:00Z",
    }
    provenance = [
        {
            "artifact_type": "ExchangeInfoArtifact",
            "request_url": module.BINANCE_SPOT_INFO,
            "response": response_document,
            "upstream_binding_sha256": "f" * 64,
        }
    ]
    assert result["evidence"]["artifact_types"] == ["ExchangeInfoArtifact"]
    assert result["evidence"]["artifact_provenance"] == provenance
    assert (
        result["evidence"]["artifact_provenance_sha256"]
        == hashlib.sha256(module.canonical_json_bytes(provenance)).hexdigest()
    )
    assert result["evidence"]["storage_measurement"]["actual_component_bytes"] == {
        "source": 17
    }
    assert result["evidence"]["storage_inventory"]["files"] == [
        {
            "component": "source",
            "relative_path": reference.relative_path,
            "size_bytes": 17,
            "sha256": reference.sha256,
        }
    ]
    assert not retained_streams[0].spool_path.exists()


def test_default_acquire_releases_only_candidate_spool_when_inventory_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    exchange_info = (
        REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json"
    ).read_bytes()
    retained_streams: list[object] = []
    retained_artifacts: list[object] = []
    unrelated = generation_root / "ignored-cache.keep"

    monkeypatch.setattr(
        module,
        "_public_http_request",
        lambda url, _query=None: module.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/json"},
            body=exchange_info,
        ),
    )

    def coordinate(*args: object, **kwargs: object) -> object:
        result = _real_candidate_acquisition_result(
            module,
            store=kwargs["artifact_store"],
            requirements=args[0],
            window=args[1],
            retained_streams=retained_streams,
            retained_artifacts=retained_artifacts,
        )
        unrelated.write_bytes(b"preserve-unrelated-cache")
        return result

    monkeypatch.setattr(module, "coordinate_acquisition", coordinate)
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    with pytest.raises(
        ValueError,
        match="component labels do not cover the exact inventory",
    ):
        module._default_acquire_service(context, payload)

    stream = retained_streams[0]
    artifact = retained_artifacts[0]
    assert not stream.spool_path.exists()
    with pytest.raises(RuntimeError, match="closed|clean"):
        tuple(stream)
    assert (generation_root / artifact.relative_path).read_bytes() == (
        b"stored-source-001"
    )
    assert unrelated.read_bytes() == b"preserve-unrelated-cache"


def test_default_acquire_revokes_candidate_spool_when_coordinator_raises(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=fleet)
    expected = module._load_expected_preflight_receipt(
        expected_preflight,
        preflight_input_path=preflight_input,
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
    )
    exchange_info = (
        REPO / "tests/v4/m2b/fixtures/binance/exchange-info.json"
    ).read_bytes()
    retained_streams: list[object] = []
    retained_artifacts: list[object] = []
    unrelated = generation_root / "ignored-cache.keep"

    monkeypatch.setattr(
        module,
        "_public_http_request",
        lambda url, _query=None: module.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/json"},
            body=exchange_info,
        ),
    )

    def coordinate(*args: object, **kwargs: object) -> object:
        _real_candidate_acquisition_result(
            module,
            store=kwargs["artifact_store"],
            requirements=args[0],
            window=args[1],
            retained_streams=retained_streams,
            retained_artifacts=retained_artifacts,
        )
        unrelated.write_bytes(b"preserve-unrelated-cache")
        raise RuntimeError("coordinator failed after issuing candidate stream")

    monkeypatch.setattr(module, "coordinate_acquisition", coordinate)
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        input_sha256="a" * 64,
        expected_preflight_receipt=expected,
    )

    with pytest.raises(RuntimeError, match="coordinator failed"):
        module._default_acquire_service(context, payload)

    stream = retained_streams[0]
    artifact = retained_artifacts[0]
    assert not stream.spool_path.exists()
    with pytest.raises(RuntimeError, match="closed|clean"):
        tuple(stream)
    assert (generation_root / artifact.relative_path).read_bytes() == (
        b"stored-source-001"
    )
    assert unrelated.read_bytes() == b"preserve-unrelated-cache"


def test_authorized_acquire_maps_offline_transport_to_shared_unavailable_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()

    def unavailable_transport(_url: str, _query: object = None) -> object:
        raise URLError("deterministic offline transport")

    generation_root = (tmp_path / "external-generation").resolve()
    fleet_lock = _fleet_with_current_provider_hash(tmp_path)
    expected_preflight, preflight_input = _write_expected_preflight_receipt(
        module,
        tmp_path,
        generation_root=generation_root,
        fleet_lock_path=fleet_lock,
        monkeypatch=monkeypatch,
    )
    payload = _acquire_payload_from_preflight(
        module,
        expected_preflight,
        preflight_input,
    )
    monkeypatch.setattr(module, "_public_http_request", unavailable_transport)
    request = _write_request(
        module,
        tmp_path,
        command="acquire",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet_lock,
    )
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet_lock),
            "--generation-root",
            str(generation_root),
            "acquire",
            "--input",
            str(request),
            "--preflight-input",
            str(preflight_input),
            "--preflight-receipt",
            str(expected_preflight),
            "--authorize-public-egress",
        ],
        stdout=output,
        stderr=error,
    )

    assert code == 4
    assert output.getvalue() == ""
    assert "deterministic offline transport" in error.getvalue()
    assert "internal error" not in error.getvalue()


def _qualification_run_input(generation_root: Path) -> dict[str, object]:
    def source(value: str) -> dict[str, str]:
        return {"commit": value, "tree": value[::-1]}

    return {
        "schema_version": "nt-v4-m2b-p1y-run-input/v1",
        "gate_name": "m2b-p1y-qualification",
        "operator_identity": "manual-operator-01",
        "run_completed_at_utc": "2026-12-07T00:00:00Z",
        "data_classification": "external_public_p1y",
        "fixture_only": False,
        "generation_root": str(generation_root),
        "manifest": {
            "path": "config/v4/validation/s11.yaml",
            "sha256": "a" * 64,
        },
        "sources": {
            "platform": source("1" * 40),
            "golden_overlay": source("2" * 40),
            "deployed_overlay": source("3" * 40),
        },
        "upstream_convention_lock_sha256": "b" * 64,
        "identities": {
            "request_sha256": "c" * 64,
            "data_sha256": "d" * 64,
            "instrument_sha256": "e" * 64,
            "generation_sha256": "f" * 64,
            "catalog_sha256": "0" * 64,
            "trace_sha256": "1" * 64,
            "comparison_sha256": "2" * 64,
        },
        "resolved_window": {
            "schema_version": "nt-v4-validation-resolved-window/v1",
            "start_utc": "2025-12-07T00:00:00Z",
            "end_exclusive_utc": "2026-12-07T00:00:00Z",
            "sha256": "3" * 64,
        },
        "universe": {"sha256": "4" * 64, "count": 156},
        "disk": {
            "current_free_bytes": 80_000_000_000,
            "projected_free_after_bytes": 50_000_000_000,
            "minimum_free_after_bytes": 25_000_000_000,
        },
        "children": [
            {"name": name, "outcome_code": 0, "succeeded": True}
            for name in (
                "preflight",
                "acquire",
                "verify",
                "catalog",
                "simulate",
                "compare",
                "qualify",
            )
        ],
    }


def test_default_qualify_service_invokes_candidate_builder_and_stays_unreviewed(
    tmp_path: Path,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    payload = {
        "simulation_result_sha256": "1" * 64,
        "run_input": _qualification_run_input(generation_root),
    }
    request = _write_request(
        module,
        tmp_path,
        command="qualify",
        generation_root=generation_root,
        payload=payload,
    )
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(FLEET_LOCK),
            "--generation-root",
            str(generation_root),
            "qualify",
            "--input",
            str(request),
        ],
        stdout=output,
        stderr=error,
    )

    assert code == 0, error.getvalue()
    receipt = json.loads(output.getvalue())
    candidate = receipt["result"]["evidence"]
    assert candidate["status"] == "candidate_unreviewed"
    assert candidate["gate_name"] == "m2b-p1y-qualification"
    assert "release_eligible" not in candidate
    assert receipt["release_eligible"] is False
    assert receipt["external_p1y_qualified"] is False


def test_qualify_rejects_pilot_receipt_before_service_or_evidence_write(
    tmp_path: Path,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    payload = {
        "simulation_result_sha256": "1" * 64,
        "run_input": {
            "schema_version": "nt-v4-m2b-pilot-only-receipt/v1",
            "status": "pilot_only",
            "data_classification": "external_public_six_month_pilot",
            "window": {
                "start_utc": "2025-01-01T00:00:00Z",
                "end_exclusive_utc": "2025-07-01T00:00:00Z",
            },
        },
    }
    request = _write_request(
        module,
        tmp_path,
        command="qualify",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "qualify",
            "--input",
            str(request),
        ],
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 2
    assert output.getvalue() == ""
    assert recording.calls == []
    assert "pilot" in error.getvalue().lower()


def test_qualify_rejects_eom_clamped_six_month_window_before_service(
    tmp_path: Path,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    run_input = _qualification_run_input(generation_root)
    run_input["resolved_window"] = {
        "schema_version": "nt-v4-validation-resolved-window/v1",
        "start_utc": "2024-02-29T00:00:00.123456789Z",
        "end_exclusive_utc": "2024-08-31T00:00:00.123456789Z",
        "sha256": "3" * 64,
    }
    payload = {
        "simulation_result_sha256": "1" * 64,
        "run_input": run_input,
    }
    request = _write_request(
        module,
        tmp_path,
        command="qualify",
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )
    recording = _RecordingServices()
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            "qualify",
            "--input",
            str(request),
        ],
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 2
    assert output.getvalue() == ""
    assert recording.calls == []
    assert "six-calendar-month pilot" in error.getvalue()


@pytest.mark.parametrize(
    ("command", "expected_code"),
    [("catalog", 7), ("simulate", 8)],
)
def test_deferred_external_bundle_never_becomes_hash_only_success(
    tmp_path: Path,
    command: str,
    expected_code: int,
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    fleet = _fleet_with_current_provider_hash(tmp_path)
    payload = _valid_service_payload(module, command, tmp_path)
    prior_receipt = _bind_payload_to_prior_stage_receipt(
        module,
        tmp_path,
        command=command,
        generation_root=generation_root,
        fleet_lock_path=fleet,
        payload=payload,
    )
    request = _write_request(
        module,
        tmp_path,
        command=command,
        generation_root=generation_root,
        payload=payload,
        fleet_lock_path=fleet,
    )
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        [
            "--manifest",
            str(MANIFEST),
            "--fleet-lock",
            str(fleet),
            "--generation-root",
            str(generation_root),
            command,
            "--input",
            str(request),
            "--prior-receipt",
            str(prior_receipt),
        ],
        stdout=output,
        stderr=error,
    )

    assert code == expected_code
    assert output.getvalue() == ""
    assert "requires the reviewed Task 13" in error.getvalue()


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

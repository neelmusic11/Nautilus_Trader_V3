from __future__ import annotations

import copy
from dataclasses import dataclass, field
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


def _stage_request(
    module: object,
    *,
    command: str,
    generation_root: Path,
    payload: dict[str, object],
    prerequisite_sha256: str | None = None,
) -> dict[str, object]:
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=FLEET_LOCK)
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
            )
        )
    )
    return path


def _service_result(command: str) -> dict[str, object]:
    return {
        "schema_version": f"nt-v4-m2b-{command}-result/v1",
        "command": command,
        "evidence": {"executed": True, "stage": command},
    }


@dataclass
class _RecordingServices:
    calls: list[tuple[str, dict[str, object]]] = field(default_factory=list)
    failure: tuple[str, int] | None = None

    def _run(self, command: str, payload: dict[str, object]) -> dict[str, object]:
        self.calls.append((command, payload))
        if self.failure is not None and self.failure[0] == command:
            raise RuntimeError(f"unexpected recording failure for {command}")
        return _service_result(command)

    def acquire(
        self, _context: object, payload: dict[str, object]
    ) -> dict[str, object]:
        return self._run("acquire", payload)

    def verify(self, _context: object, payload: dict[str, object]) -> dict[str, object]:
        return self._run("verify", payload)

    def catalog(
        self, _context: object, payload: dict[str, object]
    ) -> dict[str, object]:
        return self._run("catalog", payload)

    def simulate(
        self, _context: object, payload: dict[str, object]
    ) -> dict[str, object]:
        return self._run("simulate", payload)

    def qualify(
        self, _context: object, payload: dict[str, object]
    ) -> dict[str, object]:
        return self._run("qualify", payload)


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


def test_preflight_runs_complete_local_disk_estimate_and_emits_canonical_receipt(
    tmp_path: Path,
) -> None:
    module = _load_script()
    output = io.StringIO()
    error = io.StringIO()
    generation_root = tmp_path / "external-generation"
    request = _write_request(
        module,
        tmp_path,
        command="preflight",
        generation_root=generation_root,
        prerequisite_sha256=module.load_bound_manifest(
            MANIFEST,
            fleet_lock_path=FLEET_LOCK,
        ).binding_sha256,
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
            str(FLEET_LOCK),
            "--generation-root",
            str(generation_root),
            "preflight",
            "--input",
            str(request),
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
    assert receipt["projected_free_after_bytes"] is not None
    assert receipt["acquisition_preflight_complete"] is True
    assert receipt["disk_preflight"]["status"] == "pass"
    assert receipt["external_p1y_qualified"] is False
    assert receipt["release_eligible"] is False
    assert raw[:-1] == module.canonical_json_bytes(receipt)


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


def _valid_service_payload(command: str, tmp_path: Path) -> dict[str, object]:
    if command == "acquire":
        return {
            "preflight_result_sha256": "b" * 64,
            "resolution_time_utc": "2026-12-07T00:00:00Z",
            "strategy_source_root": str((tmp_path / "strategy-overlay").resolve()),
        }
    if command == "verify":
        return {
            "acquisition_result_sha256": "b" * 64,
            "data_requirements": {},
            "resolved_window": {},
            "series": [],
        }
    if command == "catalog":
        return {
            "verification_result_sha256": "b" * 64,
            "materialization_input_sha256": "c" * 64,
        }
    if command == "simulate":
        return {
            "catalog_result_sha256": "b" * 64,
            "generation_id": "c" * 64,
            "simulation_input_sha256": "d" * 64,
        }
    if command == "qualify":
        return {
            "simulation_result_sha256": "b" * 64,
            "run_input": {},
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
) -> None:
    module = _load_script()
    generation_root = (tmp_path / "external-generation").resolve()
    request = _write_request(
        module,
        tmp_path,
        command=command,
        generation_root=generation_root,
        payload=_valid_service_payload(command, tmp_path),
    )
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
        str(request),
    ]
    if command == "acquire":
        arguments.append("--authorize-public-egress")
    output = io.StringIO()
    error = io.StringIO()

    code = module.main(
        arguments,
        stdout=output,
        stderr=error,
        stage_services=_services(module, recording),
    )

    assert code == 0, error.getvalue()
    assert recording.calls == [(command, _valid_service_payload(command, tmp_path))]
    receipt = json.loads(output.getvalue())
    assert receipt["command"] == command
    assert receipt["input_sha256"] == module._sha256(request.read_bytes())
    assert receipt["result"] == _service_result(command)
    assert receipt["outcome_code"] == 0
    assert receipt["external_p1y_qualified"] is False
    assert receipt["release_eligible"] is False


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
    request = _write_request(
        module,
        tmp_path,
        command="catalog",
        generation_root=generation_root,
        payload=_valid_service_payload("catalog", tmp_path),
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
            str(FLEET_LOCK),
            "--generation-root",
            str(generation_root),
            "catalog",
            "--input",
            str(request),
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
    from ntv4.validation.adapters.synthetic import SyntheticValidationAdapter

    adapter = SyntheticValidationAdapter()
    transport_calls: list[str] = []
    coordinator_calls: list[tuple[object, ...]] = []

    def transport(url: str, _query: object = None) -> object:
        transport_calls.append(url)
        return module.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/json"},
            body=b'{"symbols":[]}',
        )

    def coordinate(*args: object, **_kwargs: object) -> object:
        coordinator_calls.append(args)
        return SimpleNamespace(
            outcome=module.OutcomeCode.SUCCESS,
            candidates=SimpleNamespace(count=1, sha256="c" * 64),
            artifacts=(SimpleNamespace(),),
            child_outcomes=(
                SimpleNamespace(
                    name="alpha_eur_15m",
                    outcome=module.OutcomeCode.SUCCESS,
                    succeeded=True,
                ),
            ),
        )

    monkeypatch.setattr(module, "_reviewed_strategy_adapter", lambda *_args: adapter)
    monkeypatch.setattr(module, "_public_http_request", transport)
    monkeypatch.setattr(module, "BinanceSpotPublicAdapter", lambda **_kwargs: object())
    monkeypatch.setattr(module, "coordinate_acquisition", coordinate)
    bound = module.load_bound_manifest(MANIFEST, fleet_lock_path=FLEET_LOCK)
    context = module.StageContext(
        command="acquire",
        bound=bound,
        generation_root=(tmp_path / "external-generation").resolve(),
        fleet_lock_path=FLEET_LOCK,
        input_sha256="a" * 64,
    )

    result = module._default_acquire_service(
        context,
        {
            "preflight_result_sha256": "b" * 64,
            "resolution_time_utc": "2026-12-07T00:00:00Z",
            "strategy_source_root": str((tmp_path / "strategy-overlay").resolve()),
        },
    )

    assert transport_calls == [module.BINANCE_SPOT_INFO]
    assert len(coordinator_calls) == 1
    assert coordinator_calls[0][0] == adapter.data_requirements()
    assert result["command"] == "acquire"
    assert result["evidence"]["candidate_stream_sha256"] == "c" * 64


def test_authorized_acquire_maps_offline_transport_to_shared_unavailable_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script()
    from ntv4.validation.adapters.synthetic import SyntheticValidationAdapter

    monkeypatch.setattr(
        module,
        "_reviewed_strategy_adapter",
        lambda *_args: SyntheticValidationAdapter(),
    )

    def unavailable_transport(_url: str, _query: object = None) -> object:
        raise URLError("deterministic offline transport")

    monkeypatch.setattr(module, "_public_http_request", unavailable_transport)
    generation_root = (tmp_path / "external-generation").resolve()
    payload = _valid_service_payload("acquire", tmp_path)
    request = _write_request(
        module,
        tmp_path,
        command="acquire",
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
            "acquire",
            "--input",
            str(request),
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
    request = _write_request(
        module,
        tmp_path,
        command=command,
        generation_root=generation_root,
        payload=_valid_service_payload(command, tmp_path),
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
            command,
            "--input",
            str(request),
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

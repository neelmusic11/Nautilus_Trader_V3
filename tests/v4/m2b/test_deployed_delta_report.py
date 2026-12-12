from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import inspect
import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from ntv4.validation.adapters import ObservationBinding
from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
from ntv4.validation.comparison import (
    ComparisonSourceIdentity,
    build_exact_delta_report,
)
from ntv4.validation.trace import trace_schemas_for_binding


BASELINE = ComparisonSourceIdentity(
    repository="strategy",
    commit="1" * 40,
    tree="2" * 40,
    source_binding_id="baseline/v1",
)
DEPLOYED = ComparisonSourceIdentity(
    repository="strategy",
    commit="3" * 40,
    tree="4" * 40,
    source_binding_id="deployed-comparison/v1",
)
REPO = Path(__file__).resolve().parents[3]
BASELINE_ROOT = Path("/home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-observer")
DEPLOYED_ROOT = Path(
    "/home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-deployed-observer"
)
BASELINE_COMMIT = "058c7b49087f0b298b75127c1fba7e462153206e"
BASELINE_TREE = "16721f4d11ad7e1a335728f2d1a1e40920cf0778"
DEPLOYED_COMMIT = "de68aaa86f624798980e9e42e5e6a6764b582ca2"
DEPLOYED_TREE = "653b92f924fe4be83b07d51599348c62ed0f6500"


def _by_path(report) -> dict[str, dict[str, object]]:
    return {field["path"]: field for field in report.to_dict()["fields"]}


def test_exact_report_classifies_every_leaf_without_a_parity_score() -> None:
    report = build_exact_delta_report(
        baseline={
            "configuration": {"capital": "400", "slots": 15},
            "outcome": {"fills": ["fill-1"], "fee": "0.1"},
            "baseline_only": True,
        },
        deployed={
            "configuration": {"capital": "400", "slots": 10},
            "outcome": {"fills": ["fill-1"], "fee": "0.1"},
            "deployed_only": True,
        },
        baseline_source=BASELINE,
        deployed_source=DEPLOYED,
        not_comparable={
            "/baseline_only": "field is not emitted by deployed source",
            "/deployed_only": "field is not emitted by baseline source",
        },
    )

    fields = _by_path(report)
    assert set(fields) == {
        "/baseline_only",
        "/configuration/capital",
        "/configuration/slots",
        "/deployed_only",
        "/outcome/fee",
        "/outcome/fills/0",
    }
    assert fields["/configuration/capital"]["classification"] == "equal"
    assert fields["/configuration/slots"]["classification"] == "changed"
    assert fields["/baseline_only"]["classification"] == "not_comparable"
    assert fields["/deployed_only"]["classification"] == "not_comparable"
    for field in fields.values():
        assert field["classification"] in {"equal", "changed", "not_comparable"}
        assert field["reason"]
        assert field["baseline_source"] == BASELINE.to_dict()
        assert field["deployed_source"] == DEPLOYED.to_dict()
        assert set(field) == {
            "baseline_present",
            "baseline_source",
            "baseline_value",
            "baseline_value_sha256",
            "classification",
            "deployed_present",
            "deployed_source",
            "deployed_value",
            "deployed_value_sha256",
            "path",
            "reason",
        }

    document = report.to_dict()
    assert document["field_count"] == len(fields)
    assert document["schema_version"] == "nt-v4-deployed-delta-report/v1"
    assert json.loads(report.canonical_bytes) == document
    assert len(report.sha256) == 64
    forbidden = {"score", "tolerance", "parity", "threshold"}
    assert forbidden.isdisjoint(document)
    assert all(forbidden.isdisjoint(field) for field in document["fields"])


def test_exact_comparison_distinguishes_type_and_value_without_tolerance() -> None:
    report = build_exact_delta_report(
        baseline={"value": 1, "text": "1.0"},
        deployed={"value": "1", "text": "1.00"},
        baseline_source=BASELINE,
        deployed_source=DEPLOYED,
    )

    fields = _by_path(report)
    assert fields["/value"]["classification"] == "changed"
    assert fields["/text"]["classification"] == "changed"
    assert (
        fields["/value"]["baseline_value_sha256"]
        != (fields["/value"]["deployed_value_sha256"])
    )
    assert "tolerance" not in inspect.signature(build_exact_delta_report).parameters


@pytest.mark.parametrize(
    "not_comparable",
    [
        {"value": "missing JSON pointer"},
        {"/value": ""},
        {"/unknown": "not present on either side"},
        {"/value/child": "cannot descend through a scalar"},
    ],
)
def test_not_comparable_declarations_fail_closed(
    not_comparable: dict[str, str],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        build_exact_delta_report(
            baseline={"value": 1},
            deployed={"value": 2},
            baseline_source=BASELINE,
            deployed_source=DEPLOYED,
            not_comparable=not_comparable,
        )


def test_source_identities_are_exact_and_distinct() -> None:
    with pytest.raises(ValueError):
        ComparisonSourceIdentity(
            repository="strategy",
            commit="not-a-commit",
            tree="2" * 40,
            source_binding_id="baseline/v1",
        )
    with pytest.raises(ValueError):
        build_exact_delta_report(
            baseline={"value": 1},
            deployed={"value": 1},
            baseline_source=BASELINE,
            deployed_source=BASELINE,
        )


def test_missing_nested_sequence_is_classified_at_each_leaf() -> None:
    report = build_exact_delta_report(
        baseline={"rows": [{"identity": "a"}, {"identity": "b"}]},
        deployed={},
        baseline_source=BASELINE,
        deployed_source=DEPLOYED,
    )

    fields = _by_path(report)
    assert set(fields) == {"/rows/0/identity", "/rows/1/identity"}
    assert {field["classification"] for field in fields.values()} == {"not_comparable"}


class _ComparisonAdapterView:
    def __init__(self, baseline_adapter, observation_binding: ObservationBinding):
        self._baseline_adapter = baseline_adapter
        self._observation_binding = observation_binding

    def simulation_requirements(self):
        return self._baseline_adapter.simulation_requirements()

    def data_requirements(self):
        return self._baseline_adapter.data_requirements()

    def observation_contract(self) -> ObservationBinding:
        return self._observation_binding


def _load_task9_fixture_module():
    path = REPO / "tests/v4/m2b/test_simulation_s11.py"
    spec = importlib.util.spec_from_file_location("_task10_task9_fixture", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _git_identity(root: Path) -> tuple[str, str]:
    commit = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD^{commit}"],
        text=True,
    ).strip()
    tree = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD^{tree}"],
        text=True,
    ).strip()
    return commit, tree


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _provenance_digest(
    binding_kind: str,
    components: tuple[tuple[str, str], ...],
) -> str:
    return hashlib.sha256(
        canonical_json_bytes(
            {
                "binding_kind": binding_kind,
                "components": [
                    {"role": role, "sha256": sha256} for role, sha256 in components
                ],
                "schema_version": "s11-descriptor-provenance/v1",
            }
        )
    ).hexdigest()


def _deployed_observation_binding(
    baseline_binding: ObservationBinding,
    comparison_binding: dict[str, object],
) -> ObservationBinding:
    records = comparison_binding["component_files"]
    assert isinstance(records, dict)
    component_hashes: dict[str, str] = {}
    for role, raw_record in records.items():
        assert isinstance(role, str) and isinstance(raw_record, dict)
        path = raw_record["path"]
        sha256 = raw_record["sha256"]
        assert isinstance(path, str) and isinstance(sha256, str)
        assert _sha256(DEPLOYED_ROOT / path) == sha256
        component_hashes[role] = sha256
    return ObservationBinding(
        schema_version=baseline_binding.schema_version,
        strategy_adapter_id=baseline_binding.strategy_adapter_id,
        configuration_digest=_provenance_digest(
            "observation-configuration",
            tuple(
                (role, component_hashes[role])
                for role in ("core_config", "strategy_config")
            ),
        ),
        observer_source_sha256=_provenance_digest(
            "observation-implementation",
            tuple(
                (role, component_hashes[role])
                for role in (
                    "strategy_actor",
                    "order_sizing",
                    "validation_observer",
                )
            ),
        ),
        stages=baseline_binding.stages,
    )


def _clear_strategy_modules() -> None:
    for name in tuple(sys.modules):
        if (
            name == "strategies"
            or name.startswith("strategies.")
            or name == "core"
            or name.startswith("core.")
        ):
            sys.modules.pop(name, None)


def _run_candidate(
    task9,
    *,
    root: Path,
    adapter,
    target: dict[str, object],
    inputs,
    observed_key,
    enabled: bool,
):
    _clear_strategy_modules()
    task9.STRATEGY_ROOT = root
    task9.S11_ROOT = root / "strategies/S11/S11_ns4dca_Binance"
    task9._adapter_and_target = lambda: (adapter, target)
    patch = pytest.MonkeyPatch()
    try:
        return task9._run_real_actor(
            patch,
            inputs=inputs,
            observed_key=observed_key if enabled else None,
        )
    finally:
        patch.undo()
        _clear_strategy_modules()


def _fixture_contract(task9, adapter, binding, instrument, inputs) -> dict[str, object]:
    return {
        "data_requirements": adapter.data_requirements().to_dict(),
        "input_manifest_sha256": hashlib.sha256(
            canonical_json_bytes([task9._input_digest(item) for item in inputs])
        ).hexdigest(),
        "instrument": {
            "id": str(instrument.id),
            "maker_fee": str(instrument.maker_fee),
            "price_increment": str(instrument.price_increment),
            "size_increment": str(instrument.size_increment),
            "taker_fee": str(instrument.taker_fee),
        },
        "simulation_requirements": adapter.simulation_requirements().to_dict(),
        "trace_schemas": [
            schema.to_dict() for schema in trace_schemas_for_binding(binding)
        ],
    }


def test_deployed_source_real_engine_observer_is_neutral_and_reported_exactly() -> None:
    assert _git_identity(BASELINE_ROOT) == (BASELINE_COMMIT, BASELINE_TREE)
    assert _git_identity(DEPLOYED_ROOT) == (DEPLOYED_COMMIT, DEPLOYED_TREE)

    task9 = _load_task9_fixture_module()
    baseline_adapter, baseline_target = task9._adapter_and_target()
    lock = yaml.safe_load((REPO / "config/v4/fleet.lock.yaml").read_text())
    comparison_binding = lock["validation_comparisons"]["s11_ns4dca"]
    assert comparison_binding["behavior_base"] == {
        "commit": "0aa85dae7a3764c57eda2b80b9249b105c8dabec",
        "tree": "2a350f7351397bdc22f96a7e935d3c5fdb703f2a",
    }
    assert comparison_binding["observation_overlay"] == {
        "commit": DEPLOYED_COMMIT,
        "tree": DEPLOYED_TREE,
    }
    assert (
        comparison_binding["deterministic_engine_contract_sha256"]
        == (baseline_target["contract_digests"]["simulation_requirements_sha256"])
    )
    baseline_binding = baseline_adapter.observation_contract()
    deployed_binding = _deployed_observation_binding(
        baseline_binding,
        comparison_binding,
    )
    assert comparison_binding["contract_schema"]["trace_schemas"] == [
        schema.to_dict() for schema in trace_schemas_for_binding(deployed_binding)
    ]
    deployed_adapter = _ComparisonAdapterView(
        baseline_adapter,
        deployed_binding,
    )
    instrument = task9._instrument()
    inputs, observed_key = task9._positive_inputs(instrument)
    deployed_target = deepcopy(baseline_target)
    deployed_target["config_binding"] = deepcopy(comparison_binding["config_binding"])

    _, baseline_runtime, baseline_result = _run_candidate(
        task9,
        root=BASELINE_ROOT,
        adapter=baseline_adapter,
        target=deepcopy(baseline_target),
        inputs=inputs,
        observed_key=observed_key,
        enabled=True,
    )
    _, deployed_runtime, deployed_result = _run_candidate(
        task9,
        root=DEPLOYED_ROOT,
        adapter=deployed_adapter,
        target=deepcopy(deployed_target),
        inputs=inputs,
        observed_key=observed_key,
        enabled=True,
    )
    _, _, deployed_disabled = _run_candidate(
        task9,
        root=DEPLOYED_ROOT,
        adapter=deployed_adapter,
        target=deepcopy(deployed_target),
        inputs=inputs,
        observed_key=observed_key,
        enabled=False,
    )

    assert deployed_result.summary_bytes == deployed_disabled.summary_bytes
    assert deployed_result.orders == deployed_disabled.orders
    assert deployed_result.fills == deployed_disabled.fills
    assert deployed_result.positions == deployed_disabled.positions
    assert deployed_result.actor_projection == deployed_disabled.actor_projection
    assert deployed_result.native_accounting == deployed_disabled.native_accounting
    assert deployed_result.orders == baseline_result.orders
    assert deployed_result.fills == baseline_result.fills
    assert deployed_result.positions == baseline_result.positions
    assert deployed_result.native_accounting == baseline_result.native_accounting
    assert len(deployed_runtime.collector.records) == 22

    baseline_trace = task9._trace_artifact(
        baseline_adapter,
        baseline_runtime,
        baseline_result,
    )
    deployed_trace = task9._trace_artifact(
        deployed_adapter,
        deployed_runtime,
        deployed_result,
    )
    baseline_document = {
        "configuration": dict(baseline_target["config_binding"]),
        "fixture_contract": _fixture_contract(
            task9,
            baseline_adapter,
            baseline_binding,
            instrument,
            inputs,
        ),
        "outcome": {
            "summary": load_json_strict(baseline_result.summary_bytes),
            "trace": load_json_strict(baseline_trace.canonical_bytes),
        },
    }
    deployed_document = {
        "configuration": dict(deployed_target["config_binding"]),
        "fixture_contract": _fixture_contract(
            task9,
            deployed_adapter,
            deployed_binding,
            instrument,
            inputs,
        ),
        "outcome": {
            "summary": load_json_strict(deployed_result.summary_bytes),
            "trace": load_json_strict(deployed_trace.canonical_bytes),
        },
    }
    baseline_source = ComparisonSourceIdentity(
        repository="strategy",
        commit=BASELINE_COMMIT,
        tree=BASELINE_TREE,
        source_binding_id=baseline_target["source_binding_id"],
    )
    deployed_source = ComparisonSourceIdentity(
        repository="strategy",
        commit=DEPLOYED_COMMIT,
        tree=DEPLOYED_TREE,
        source_binding_id=comparison_binding["source_binding_id"],
    )
    not_comparable = {
        "/outcome/trace/records/18/payload/size_precision": (
            "deployed source uniquely emits the sizing precision field"
        ),
    }
    report = build_exact_delta_report(
        baseline=baseline_document,
        deployed=deployed_document,
        baseline_source=baseline_source,
        deployed_source=deployed_source,
        not_comparable=not_comparable,
    )
    repeated = build_exact_delta_report(
        baseline=baseline_document,
        deployed=deployed_document,
        baseline_source=baseline_source,
        deployed_source=deployed_source,
        not_comparable=not_comparable,
    )

    assert report.canonical_bytes == repeated.canonical_bytes
    assert report.sha256 == repeated.sha256
    assert report.sha256 == (
        "18bdd22894758eea2a75a6907c9bb8d23e69efba9977935c0aaf05c56041f74c"
    )
    fields = _by_path(report)
    assert fields["/configuration/max_open_trades"]["classification"] == "changed"
    assert fields["/configuration/initial_equity"]["classification"] == "equal"
    assert fields["/fixture_contract/input_manifest_sha256"]["classification"] == (
        "equal"
    )
    assert (
        fields["/outcome/summary/orders/0/client_order_id"]["classification"] == "equal"
    )
    assert any(
        field["classification"] == "changed"
        and field["path"].endswith("/implementation_digest")
        for field in fields.values()
    )
    not_comparable_fields = {
        path: field
        for path, field in fields.items()
        if field["classification"] == "not_comparable"
    }
    assert set(not_comparable_fields) == set(not_comparable)
    assert (
        not_comparable_fields["/outcome/trace/records/18/payload/size_precision"][
            "reason"
        ]
        == not_comparable["/outcome/trace/records/18/payload/size_precision"]
    )
    assert {field["classification"] for field in fields.values()} == {
        "equal",
        "changed",
        "not_comparable",
    }

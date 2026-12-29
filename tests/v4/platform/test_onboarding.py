"""PF8.1 static/non-live onboarding contract tests."""

from __future__ import annotations

import importlib.util
import json
import re
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "nui/sdk/supervisor_onboarding_contract.py"
SPEC = (
    REPO
    / "docs/superpowers/specs/2026-12-22-v4-pf8-supervisor-onboarding-cli-contract.md"
)
FIXTURE = REPO / "tests/v4/fixtures/pf8_supervisor_onboarding_cases.json"
MARKER = "NT_V4_PF81_SUPERVISOR_ONBOARDING_CLI_CONTRACT_V1"


def _fixture() -> dict:
    assert FIXTURE.is_file(), f"missing PF8.1 fixture: {FIXTURE}"

    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    payload = json.loads(
        FIXTURE.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys
    )
    assert set(payload) == {
        "schema_version",
        "task",
        "status",
        "contract",
        "base_manifest",
        "base_evidence",
        "manager_install_config",
        "onboarding_cases",
        "onboarding_command_cases",
        "lifecycle_cases",
        "cli_cases",
    }
    assert payload["task"] == "V4-PF8.1"
    assert payload["contract"] == "V4-PF8.1"
    assert payload["status"] == "offline_fixture_only"
    return payload


def _contract_from_spec() -> dict:
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, f"expected one {MARKER} JSON block"

    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(matches[0], object_pairs_hook=reject_duplicate_keys)


def _contract_module():
    assert SOURCE.is_file(), f"missing PF8.1 evaluator: {SOURCE}"
    spec = importlib.util.spec_from_file_location("pf81_onboarding", SOURCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pf81_machine_readable_spec_and_fixture_exist() -> None:
    assert SPEC.is_file()
    assert FIXTURE.is_file()
    contract = _contract_from_spec()
    assert contract["contract"] == "V4-PF8.1"
    assert (
        contract["schema_version"] == "nt-v4-pf8-supervisor-onboarding-cli-contract/v1"
    )
    assert contract["authority"]["runtime_effect"] is False
    assert contract["authority"]["venue_mutation"] is False
    assert contract["fixture_case_families"] == [
        "onboarding_cases",
        "onboarding_command_cases",
        "lifecycle_cases",
        "cli_cases",
    ]
    assert _fixture()["schema_version"] == "nt-v4-pf8-supervisor-onboarding-cases/v1"


def test_pf81_spec_declares_static_boundary_and_disabled_deployment() -> None:
    contract = _contract_from_spec()
    assert contract["status"] == "implementation_candidate_non_live"
    assert contract["manager"]["file_self_attestation_allowed"] is False
    assert contract["lifecycle"]["entry_admission"] == "DENY"
    assert contract["onboarding"]["deployment_mode"] == "DISABLED_SYNTHETIC_ONLY"
    assert contract["manager"]["hard_coded_default_url"] is False
    assert contract["manager"]["localhost_port_fallback"] is False


@pytest.mark.parametrize(
    "case_index",
    range(len(_fixture()["onboarding_cases"])),
    ids=lambda index: f"onboarding-case-{index}",
)
def test_pf81_onboarding_cases_fail_closed(case_index: int) -> None:
    payload = _fixture()
    case = payload["onboarding_cases"][case_index]
    manifest = deepcopy(payload["base_manifest"])
    evidence = deepcopy(payload["base_evidence"])
    evidence.update(case["evidence"])
    module = _contract_module()
    result = module.evaluate_onboarding(manifest, evidence)
    for key, expected in case["expected"].items():
        assert result[key] == expected
    assert result["venue_mutation"] is False


def test_pf81_onboarding_rejects_unknown_or_missing_evidence() -> None:
    payload = _fixture()
    module = _contract_module()
    evidence = deepcopy(payload["base_evidence"])
    evidence.pop("warmup_complete")
    result = module.evaluate_onboarding(payload["base_manifest"], evidence)
    assert result["outcome"] == "DENY"
    assert result["reason"] == "EVIDENCE_MISSING"
    assert result["entry_admission"] == "DENY"
    assert result["venue_mutation"] is False


def test_pf81_manifest_requires_declared_risk_and_deployment_identity() -> None:
    payload = _fixture()
    module = _contract_module()
    manifest = deepcopy(payload["base_manifest"])
    manifest["risk"]["declared"] = False
    result = module.evaluate_onboarding(manifest, payload["base_evidence"])
    assert result["reason"] == "MANIFEST_INVALID"

    manifest = deepcopy(payload["base_manifest"])
    manifest["deployment"].pop("deployment_id")
    result = module.evaluate_onboarding(manifest, payload["base_evidence"])
    assert result["reason"] == "MANIFEST_INVALID"


@pytest.mark.parametrize(
    "path,value",
    [
        ("data", {}),
        ("data.warmup_bars", True),
        ("data.instrument", ""),
        ("data.bar_type", ""),
        ("native.account_mode", "HEDGING"),
        ("native.oms_type", "UNKNOWN"),
        ("native.adapter", "OTHER"),
        ("risk.authority", "manager"),
        ("deployment.digest", "bad"),
        ("config_path", "../config"),
        ("executable_path", "/outside"),
        ("dependencies", ["nautilus_trader==1.0.0"]),
    ],
)
def test_invalid_manifest_cannot_be_overridden_by_positive_flags(path, value):
    payload = _fixture()
    manifest = payload["base_manifest"]
    parent, _, key = path.rpartition(".")
    (manifest[parent] if parent else manifest)[key] = value
    assert (
        _contract_module().evaluate_onboarding(manifest, payload["base_evidence"])[
            "outcome"
        ]
        == "DENY"
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("config_sha256", "c" * 64),
        ("source_commit", "d" * 40),
        ("strategy_id", "another"),
        ("executable_path", "another/strategy.py"),
    ],
)
def test_evidence_must_match_the_exact_manifest(field, value):
    payload = _fixture()
    payload["base_manifest"][field] = value
    result = _contract_module().evaluate_onboarding(
        payload["base_manifest"], payload["base_evidence"]
    )
    assert result["outcome"] == "DENY"


@pytest.mark.parametrize("action", ["register", "validate", "deploy"])
def test_onboarding_command_needs_identity(action):
    payload = _fixture()
    result = _contract_module().evaluate_onboarding_command(
        action, payload["base_manifest"], payload["base_evidence"]
    )
    assert result["outcome"] == "DENY"


@pytest.mark.parametrize(
    "key,value",
    [
        ("data", {}),
        ("data", {"instrument": "BTC", "bar_type": "1m", "warmup_bars": -1}),
        ("risk", {"declared": True, "authority": "other"}),
        (
            "native",
            {
                "adapter": "SYNTHETIC_NATIVE",
                "account_mode": "HEDGING",
                "oms_type": "NETTING",
            },
        ),
    ],
)
def test_invalid_manifest_is_rejected_before_evidence_checks(key, value):
    manifest = dict(_fixture()["base_manifest"], **{key: value})
    assert (
        _contract_module().evaluate_onboarding(manifest, {})["reason"]
        == "MANIFEST_INVALID"
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("dependencies", ["nautilus_trader==1.224.0", "nautilus-trader==1.100.0"]),
        ("dependencies", ["nautilus_trader==1.224.0", "  "]),
        ("source_commit", "0" * 40),
    ],
)
def test_invalid_source_declarations_are_denied_before_binding(field, value):
    manifest = dict(_fixture()["base_manifest"], **{field: value})
    assert (
        _contract_module().evaluate_onboarding(manifest, {})["reason"]
        == "MANIFEST_INVALID"
    )


def test_spec_requires_all_observed_evidence():
    expected = set(_contract_from_spec()["onboarding"]["required_evidence"])
    assert expected == set(_fixture()["base_evidence"])
    for key in expected:
        payload = _fixture()
        del payload["base_evidence"][key]
        assert (
            _contract_module().evaluate_onboarding(
                payload["base_manifest"], payload["base_evidence"]
            )["reason"]
            == "EVIDENCE_MISSING"
        )


@pytest.mark.parametrize(
    "case_index",
    range(len(_fixture()["onboarding_command_cases"])),
    ids=lambda index: f"command-case-{index}",
)
def test_pf81_register_validate_deploy_are_truthful_static_commands(
    case_index: int,
) -> None:
    payload = _fixture()
    case = payload["onboarding_command_cases"][case_index]
    module = _contract_module()
    result = module.evaluate_onboarding_command(
        case["action"],
        payload["base_manifest"],
        payload["base_evidence"],
        command_id=case["command_id"],
    )
    for key, expected in case["expected"].items():
        assert result[key] == expected


def _bind_onboarding(manifest, evidence):
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return dict(evidence, manifest_sha256=sha256(encoded.encode("ascii")).hexdigest())


@pytest.mark.parametrize("field,extra", [
    ("manifest", {"live": True}), ("risk", {"bypass": True}), ("native", {"enable_live": True}),
    ("deployment", {"production": True}), ("data", {"gap": True}),
    ("data", {"unknown": False}), ("evidence", {"risk_stop": True}),
    ("evidence", {"entry_admission": "ALLOW"}), ("evidence", {"extra": False}),
])
def test_strict_onboarding_closed_schema_even_with_fresh_binding(field, extra):
    payload = _fixture()
    manifest, evidence = payload["base_manifest"], payload["base_evidence"]
    target = {"manifest": manifest, "evidence": evidence, **manifest}[field]
    target.update(extra)
    evidence = _bind_onboarding(manifest, evidence)
    original = deepcopy((manifest, evidence))
    api = _contract_module()
    reason = "EVIDENCE_INVALID" if field == "evidence" else "MANIFEST_INVALID"
    for result in [
        api.evaluate_onboarding(manifest, evidence),
        *(api.evaluate_onboarding_command(action, manifest, evidence, command_id="test")
          for action in ("validate", "register", "deploy")),
    ]:
        assert result["outcome"] == "DENY" and result["reason"] == reason
        assert result["entry_admission"] == "DENY" and result["venue_mutation"] is False
    assert (manifest, evidence) == original


@pytest.mark.parametrize("field,bad", [
    ("strategy_id", "x\u200by"), ("config_id", "id\x7f"), ("strategy_version", "a\u202eb"),
    ("executable_path", "test/\u200bstrategy.py"), ("config_path", "config\x7f.yaml"),
    ("deployment.livenode_id", "a\u200bb"), ("deployment.deployment_id", "a\x7fb"),
    ("data.bar_type", "x\u200by"), ("data.instrument", "BTC\x7f"),
    ("dependencies", ["nautilus_trader==1.224.0", " other==1"]),
    ("dependencies", ["nautilus_trader==1.224.0", "other==1\nother==2"]),
])
def test_strict_onboarding_identity_tokens(field, bad):
    payload = _fixture()
    manifest = payload["base_manifest"]
    group, _, key = field.rpartition(".")
    (manifest[group] if group else manifest)[key] = bad
    result = _contract_module().evaluate_onboarding(
        manifest, _bind_onboarding(manifest, payload["base_evidence"])
    )
    assert result["outcome"] == "DENY" and result["reason"] == "MANIFEST_INVALID"


@pytest.mark.parametrize("action,command", [
    (" validate ", "cmd"), ("validate\n", "cmd"), ("validate", "cmd\u200b1"),
    ("deploy", "cmd\x7f"), ("register", "cmd\u202e"),
])
def test_strict_onboarding_command_tokens(action, command):
    payload = _fixture()
    result = _contract_module().evaluate_onboarding_command(
        action, payload["base_manifest"], payload["base_evidence"], command_id=command
    )
    assert result["outcome"] == "DENY" and "command_id" not in result


@pytest.mark.parametrize("mode", ["HEDGING", "NETTING"])
def test_strict_onboarding_valid_bindings(mode):
    payload = _fixture()
    manifest = payload["base_manifest"]
    manifest["native"].update(oms_type=mode, account_mode=mode)
    manifest["dependencies"].append("synthetic-helper==1.0")
    evidence = _bind_onboarding(manifest, payload["base_evidence"])
    for action in ("VaLiDaTe", "REGISTER", "Deploy"):
        result = _contract_module().evaluate_onboarding_command(
            action, manifest, evidence, command_id="cmd"
        )
        assert result["outcome"] == ("ALLOW" if action.lower() == "validate" else "DISABLED")
        assert result["entry_admission"] == "DENY" and result["venue_mutation"] is False


@pytest.mark.parametrize("field", ["config_sha256", "digest", "source_commit"])
@pytest.mark.parametrize("action", [None, "validate", "register", "deploy"])
@pytest.mark.parametrize("placeholder", [True, False])
def test_onboarding_reference_rejects_null_not_leading_zeros(field, action, placeholder):
    payload = _fixture()
    manifest = payload["base_manifest"]
    target = manifest["deployment"] if field == "digest" else manifest
    width = 40 if field == "source_commit" else 64
    prefix = "sha256:" if field == "digest" else ""
    target[field] = prefix + "0" * (width - 1) + ("0" if placeholder else "1")
    evidence = _bind_onboarding(manifest, payload["base_evidence"])
    before = deepcopy((manifest, evidence))
    api = _contract_module()
    if action is None:
        result = api.evaluate_onboarding(manifest, evidence)
    else:
        result = api.evaluate_onboarding_command(action, manifest, evidence, command_id="test")
    if placeholder:
        assert result["outcome"] == "DENY"
        assert result["reason"] == "MANIFEST_INVALID"
    else:
        assert result["outcome"] == ("ALLOW" if action in (None, "validate") else "DISABLED")
    assert result["entry_admission"] == "DENY" and result["venue_mutation"] is False
    assert (manifest, evidence) == before


def _pf8_pin(document):
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(encoded.encode("ascii")).hexdigest()


def _minute_data(*, resumed=False):
    fixture = _fixture()
    manifest = fixture["base_manifest"]
    evidence = fixture["base_evidence"]
    data = manifest["data"]
    minute = 60_000_000_000
    end = minute * 100
    generation = 2 if resumed else 1
    bar = data["bar_type"]
    subscription = data["instrument"] + ":" + bar
    common = {
        "schema_version": "nt-v4-data-readiness/v1",
        "fixture_id": "pf8.synthetic.minute",
        "data_requirements_id": "pf8:" + evidence["manifest_sha256"],
        "source_binding_id": manifest["source_commit"],
        "provider_adapter_id": "synthetic",
        "provider_capability_id": "synthetic.minute",
        "instrument_set_id": data["instrument"],
        "catalog_id": "synthetic.closed",
        "dependency_ids": list(manifest["dependencies"]),
    }
    request = dict(
        deepcopy(common), subscription_ids=[subscription],
        window_start_ns=0, window_end_exclusive_ns=end,
        streams=[dict(stream_id=bar, duration_ns=minute, warmup_observations=100,
                      max_staleness_ns=minute)],
        finality_policy="last_fully_closed_bar", retention_start_ns=0,
        retention_end_ns=end, minimum_free_bytes=100,
        expected_catalog_sha256="c" * 64, expected_metadata_sha256="d" * 64,
    )
    resume = 50 * minute if resumed else None
    observation = dict(
        common, subscriptions=[dict(subscription_id=subscription, stream_id=bar, active=True)],
        streams=[dict(
            stream_id=bar, observed_open_ns=list(range(0, end, minute)),
            warmup_observations=100, settled_through_ns=end,
            cursor_previous_next_open_ns=resume, cursor_next_open_ns=end,
            cursor_generation=generation, available=True, age_ns=minute,
            retained_from_ns=0, retained_through_ns=end,
            backfill_requested_open_ns=[], backfill_completed_open_ns=[],
            resumed_from_open_ns=resume,
        )],
        catalog_sha256="c" * 64, metadata_sha256="d" * 64,
        acquisition_state="resumed" if resumed else "complete",
        checkpoint_generation=generation, storage_available=True, storage_free_bytes=100,
    )
    return dict(manifest=manifest, evidence=evidence, command_id="command-1",
                request=request, observation=observation,
                expected_request_sha256=_pf8_pin(request),
                expected_evidence_sha256=_pf8_pin(observation))


@pytest.mark.parametrize("action", ["validate", "register", "deploy"])
@pytest.mark.parametrize("resumed", [False, True])
def test_data_bound_onboarding_static_only(action, resumed):
    api = _contract_module()
    values = _minute_data(resumed=resumed)
    original = deepcopy(values)
    result = api.evaluate_data_bound_onboarding_command(action, **values)
    assert values == original
    assert result["outcome"] == ("ALLOW" if action == "validate" else "DISABLED")
    assert result["deployment"] == "DISABLED_SYNTHETIC_ONLY"
    assert result["command_id"] == "command-1"
    assert result["entry_admission"] == "DENY"
    assert result["venue_mutation"] is result["runtime_effect"] is False
    assert "activation_allowed" not in result
    assert result["request_sha256"] == values["expected_request_sha256"]
    assert result["evidence_sha256"] == values["expected_evidence_sha256"]
    assert result["checkpoint_generation"] == (2 if resumed else 1)
    assert result["manifest_sha256"] == values["evidence"]["manifest_sha256"]


@pytest.mark.parametrize("action", ["register", "validate", "deploy"])
@pytest.mark.parametrize("case", [
    "gap", "stale", "warmup", "cursor", "inactive", "partial", "nonfinal",
    "interrupted", "storage", "missing", "malformed", "zero", "claimed",
])
def test_data_bound_onboarding_rechecks_pf2_despite_flags(action, case):
    api = _contract_module()
    values = _minute_data()
    obs = values["observation"]
    row = obs["streams"][0]
    if case == "gap":
        row["observed_open_ns"].pop(5)
    elif case == "stale":
        row["age_ns"] += 1
    elif case == "warmup":
        row["warmup_observations"] -= 1
    elif case == "cursor":
        row["cursor_generation"] += 1
    elif case == "inactive":
        obs["subscriptions"][0]["active"] = False
    elif case == "partial":
        row["backfill_requested_open_ns"] = [0]
    elif case == "nonfinal":
        row["settled_through_ns"] -= 1
    elif case == "interrupted":
        obs["acquisition_state"] = "interrupted"
    elif case == "storage":
        obs["storage_available"] = False
    elif case == "missing":
        del obs["catalog_id"]
    elif case == "malformed":
        row["age_ns"] = True
    elif case == "zero":
        obs["catalog_sha256"] = "0" * 64
    else:
        values["observation"] = {"status": "READY", "activation_allowed": True}
    values["expected_evidence_sha256"] = _pf8_pin(values["observation"])
    assert api.evaluate_onboarding(values["manifest"], values["evidence"])["outcome"] == "ALLOW"
    result = api.evaluate_data_bound_onboarding_command(action, **values)
    assert result["outcome"] == "DENY"
    assert result["command_id"] == "command-1"
    assert result["entry_admission"] == "DENY"
    assert result["runtime_effect"] is result["venue_mutation"] is False


@pytest.mark.parametrize("case", [
    "manifest", "source", "instrument", "bar", "duration", "warmup",
    "dependency", "subscription", "provider", "request", "observation", "replay",
])
def test_data_bound_onboarding_rejects_other_ready_cut(case):
    args = _minute_data()
    req, obs = args["request"], args["observation"]
    manifest = args["manifest"]
    if case == "manifest":
        manifest["config_id"] = "other"
        args["evidence"]["manifest_sha256"] = _pf8_pin(manifest)
    elif case == "source":
        req["source_binding_id"] = obs["source_binding_id"] = "c" * 40
    elif case == "instrument":
        req["instrument_set_id"] = obs["instrument_set_id"] = "ETHUSDT"
    elif case == "bar":
        req["streams"][0]["stream_id"] = obs["streams"][0]["stream_id"] = "other"
        obs["subscriptions"][0]["stream_id"] = "other"
    elif case == "duration":
        req["streams"][0]["duration_ns"] //= 2
        obs["streams"][0]["observed_open_ns"] = list(
            range(0, req["window_end_exclusive_ns"], req["streams"][0]["duration_ns"])
        )
    elif case == "warmup":
        req["streams"][0]["warmup_observations"] = 1
    elif case == "dependency":
        req["dependency_ids"] = obs["dependency_ids"] = ["alternate"]
    elif case == "subscription":
        req["subscription_ids"] = ["alternate"]
        obs["subscriptions"][0]["subscription_id"] = "alternate"
    elif case == "provider":
        req["provider_adapter_id"] = obs["provider_adapter_id"] = "other"
    if case == "request":
        req["minimum_free_bytes"] -= 1
    elif case == "observation":
        obs["storage_free_bytes"] += 1
    elif case == "replay":
        obs = args["observation"] = _minute_data(resumed=True)["observation"]
    else:
        args.update(expected_request_sha256=_pf8_pin(req), expected_evidence_sha256=_pf8_pin(obs))

    from ntv4.marketdata import readiness as pf2

    control = pf2.evaluate_data_readiness(
        pf2.DataReadinessRequest.from_dict(req), pf2.DataReadinessEvidence.from_dict(obs)
    )
    assert control.status is pf2.ReadinessStatus.READY
    result = _contract_module().evaluate_data_bound_onboarding_command("validate", **args)
    assert result["outcome"] == "DENY"
    assert result["entry_admission"] == "DENY"


@pytest.mark.parametrize("case", ["action", "command_id", "risk_declared", "data_ready"])
def test_data_bound_onboarding_preserves_prior_denial(case):
    api = _contract_module()
    args = _minute_data()
    action = "remove" if case == "action" else "validate"
    if case == "command_id":
        args["command_id"] = ""
    elif case != "action":
        args["evidence"][case] = False
    prior = api.evaluate_onboarding_command(
        action, args["manifest"], args["evidence"], command_id=args["command_id"]
    )
    args["observation"] = None
    result = api.evaluate_data_bound_onboarding_command(action, **args)
    assert result == prior
    assert result["outcome"] == "DENY"


@pytest.mark.parametrize("action", ["validate", "register", "deploy"])
@pytest.mark.parametrize("reversed_record", ["neither", "request", "observation", "both"])
def test_data_bound_onboarding_exact_dependency_order(action, reversed_record):
    api = _contract_module()
    args = _minute_data()
    manifest = args["manifest"]
    manifest["dependencies"].append("synthetic_support==1.0")
    args["evidence"]["manifest_sha256"] = _pf8_pin(manifest)
    for kind in ("request", "observation"):
        record = args[kind]
        record["data_requirements_id"] = "pf8:" + args["evidence"]["manifest_sha256"]
        record["dependency_ids"] = list(manifest["dependencies"])
        if reversed_record in (kind, "both"):
            record["dependency_ids"].reverse()
    args["expected_request_sha256"] = _pf8_pin(args["request"])
    args["expected_evidence_sha256"] = _pf8_pin(args["observation"])
    result = api.evaluate_data_bound_onboarding_command(action, **args)
    if reversed_record == "neither":
        assert result["outcome"] == ("ALLOW" if action == "validate" else "DISABLED")
    else:
        assert result["outcome"] == "DENY"
        assert result["reason"] == "READINESS_MANIFEST_MISMATCH"
    assert result["entry_admission"] == "DENY"
    assert result["venue_mutation"] is result["runtime_effect"] is False


@pytest.mark.parametrize("action", ["validate", "register", "deploy"])
def test_data_bound_onboarding_rejects_coherent_bid_profile(action):
    args = _minute_data()
    manifest = args["manifest"]
    bar = "1-MINUTE-BID-EXTERNAL"
    manifest["data"]["bar_type"] = bar
    args["evidence"]["manifest_sha256"] = _pf8_pin(manifest)
    subscription = manifest["data"]["instrument"] + ":" + bar
    for record in (args["request"], args["observation"]):
        record["data_requirements_id"] = "pf8:" + args["evidence"]["manifest_sha256"]
        record["streams"][0]["stream_id"] = bar
    args["request"]["subscription_ids"] = [subscription]
    args["observation"]["subscriptions"] = [
        dict(subscription_id=subscription, stream_id=bar, active=True)
    ]
    args["expected_request_sha256"] = _pf8_pin(args["request"])
    args["expected_evidence_sha256"] = _pf8_pin(args["observation"])
    result = _contract_module().evaluate_data_bound_onboarding_command(action, **args)
    assert result["outcome"] == "DENY"
    assert result["reason"] == "READINESS_MANIFEST_MISMATCH"


@pytest.mark.parametrize("entry", ["structural", "validate", "register", "deploy"])
@pytest.mark.parametrize("field", sorted(set(_fixture()["base_evidence"]) - {"manifest_sha256"}))
def test_onboarding_capture_cannot_repair_false_evidence(field, entry):
    from collections import UserDict

    class ChangingEvidence(UserDict):
        reads = 0

        def __getitem__(self, name):
            if name == field:
                self.reads += 1
                return self.reads > 1
            return super().__getitem__(name)

    api = _contract_module()
    args = _minute_data()
    evidence = args["evidence"] = ChangingEvidence(args["evidence"])
    expected = api.evaluate_onboarding(args["manifest"], {**evidence.data, field: False})
    if entry == "structural":
        result = api.evaluate_onboarding(args["manifest"], evidence)
    else:
        result = api.evaluate_data_bound_onboarding_command(entry, **args)
    assert result["outcome"] == "DENY" and result["reason"] == expected["reason"]
    assert result["entry_admission"] == "DENY" and not result["venue_mutation"]
    assert evidence.reads == 1


@pytest.mark.parametrize("where,field", [
    ("manifest", "source_commit"), ("evidence", "manifest_sha256"),
    ("risk", "declared"), ("native", "adapter"), ("data", "warmup_bars"),
    ("deployment", "digest"),
])
@pytest.mark.parametrize("conflict", [False, True])
def test_onboarding_capture_rejects_repeated_pairs(where, field, conflict):
    class Repeated(dict):
        def items(self):
            yield field, "other" if conflict else self[field]
            yield from super().items()

    args = _minute_data()
    parent = args if where in args else args["manifest"]
    parent[where] = Repeated(parent[where])
    api = _contract_module()
    assert api.evaluate_onboarding(args["manifest"], args["evidence"])["outcome"] == "DENY"
    assert api.evaluate_data_bound_onboarding_command("validate", **args)["outcome"] == "DENY"


@pytest.mark.parametrize("action", ["validate", "register", "deploy"])
def test_onboarding_capture_does_not_rebind_readiness_to_second_manifest(action):
    from collections import UserDict

    class Rebound(UserDict):
        reads = 0

        def __getitem__(self, key):
            if key == "manifest_sha256":
                self.reads += 1
                if self.reads > 1:
                    return "e" * 64
            return super().__getitem__(key)

    args = _minute_data()
    evidence = args["evidence"] = Rebound(args["evidence"])
    for name in ("request", "observation"):
        args[name]["data_requirements_id"] = "pf8:" + "e" * 64
    args["expected_request_sha256"] = _pf8_pin(args["request"])
    args["expected_evidence_sha256"] = _pf8_pin(args["observation"])
    result = _contract_module().evaluate_data_bound_onboarding_command(action, **args)
    assert result["outcome"] == "DENY" and evidence.reads == 1


@pytest.mark.parametrize("field", ["data", "native", "risk", "deployment"])
def test_onboarding_capture_does_not_promote_non_json_records(field):
    from collections import UserDict

    args = _minute_data()
    args["manifest"][field] = UserDict(args["manifest"][field])
    api = _contract_module()
    assert api.evaluate_onboarding(args["manifest"], args["evidence"])["outcome"] == "DENY"
    assert api.evaluate_data_bound_onboarding_command("validate", **args)["outcome"] == "DENY"


@pytest.mark.parametrize("entry,action", [
    ("structural", None),
    *((entry, action) for entry in ("command", "bound")
      for action in ("validate", "register", "deploy")),
])
def test_onboarding_capture_denies_iterator_invalidation(entry, action):
    from collections import UserDict

    class Invalidated(UserDict):
        def __getitem__(self, key):
            if key == "data_ready":
                self.data["late"] = True
                return False
            return super().__getitem__(key)

    args = _minute_data()
    evidence = args["evidence"] = Invalidated(args["evidence"])
    api = _contract_module()
    if entry == "structural":
        result = api.evaluate_onboarding(args["manifest"], evidence)
    elif entry == "command":
        result = api.evaluate_onboarding_command(
            action, args["manifest"], evidence, command_id=args["command_id"]
        )
    else:
        result = api.evaluate_data_bound_onboarding_command(action, **args)
    assert result["outcome"] == "DENY"
    assert result["reason"] == "MANIFEST_OR_EVIDENCE_INVALID"
    assert result["entry_admission"] == "DENY" and result["venue_mutation"] is False
    assert result["deployment"] == "DISABLED_SYNTHETIC_ONLY"
    if entry == "bound":
        assert result["runtime_effect"] is False


@pytest.mark.parametrize("action", ["register", "validate", "deploy"])
@pytest.mark.parametrize("resumed", [False, True])
@pytest.mark.parametrize("field", ["catalog_sha256", "metadata_sha256"])
@pytest.mark.parametrize("last_digit", ["0", "1"])
def test_data_bound_onboarding_matching_material_pins(action, resumed, field, last_digit):
    values = _minute_data(resumed=resumed)
    digest = "0" * 63 + last_digit
    values["request"]["expected_" + field] = values["observation"][field] = digest
    values["expected_request_sha256"] = _pf8_pin(values["request"])
    values["expected_evidence_sha256"] = _pf8_pin(values["observation"])

    result = _contract_module().evaluate_data_bound_onboarding_command(action, **values)
    expected = "ALLOW" if action == "validate" else "DISABLED"
    assert result["outcome"] == ("DENY" if last_digit == "0" else expected)
    assert result["entry_admission"] == "DENY"
    assert result["runtime_effect"] is result["venue_mutation"] is False

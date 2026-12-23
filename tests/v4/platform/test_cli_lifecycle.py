"""PF8.1 static/non-live CLI and manager-target contract tests."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from ntv3.strategy import _manager_client


REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "nui/sdk/supervisor_onboarding_contract.py"
FIXTURE = REPO / "tests/v4/fixtures/pf8_supervisor_onboarding_cases.json"


def _fixture() -> dict:
    assert FIXTURE.is_file(), f"missing PF8.1 fixture: {FIXTURE}"
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _contract_module():
    assert SOURCE.is_file(), f"missing PF8.1 evaluator: {SOURCE}"
    spec = importlib.util.spec_from_file_location("pf81_cli", SOURCE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pf81_cli_fixture_has_exact_target_and_rbac_cases() -> None:
    cases = _fixture()["cli_cases"]
    ids = {case["id"] for case in cases}
    assert ids == {
        "cli.valid_target_returns_disabled_outcome",
        "cli.arbitrary_name_target_denied",
        "cli.rbac_denied",
    }


@pytest.mark.parametrize(
    "case_index",
    range(len(_fixture()["cli_cases"])),
    ids=lambda index: f"cli-case-{index}",
)
def test_pf81_cli_cases_return_truthful_outcomes(case_index: int) -> None:
    case = _fixture()["cli_cases"][case_index]
    module = _contract_module()
    result = module.evaluate_cli_command(**case["inputs"])
    for key, expected in case["expected"].items():
        assert result[key] == expected
    assert result["venue_mutation"] is False


def test_manager_url_requires_a_real_source_instead_of_localhost_fallback(
    monkeypatch,
) -> None:
    monkeypatch.delenv("NTV3_MANAGER_URL", raising=False)
    monkeypatch.delenv("NTV4_SIGNED_INSTALL_CONFIG", raising=False)
    with pytest.raises(
        _manager_client.ManagerClientError, match="signed install config"
    ):
        _manager_client.resolve_manager_url(None)


def test_signed_install_config_is_the_implicit_manager_url_source() -> None:
    module = _contract_module()
    install_config = _fixture()["manager_install_config"]
    assert module.resolve_signed_manager_url(install_config) == (
        "https://manager.synthetic.invalid"
    )


def test_file_cannot_attest_its_own_signature(tmp_path, monkeypatch) -> None:
    install_config = _fixture()["manager_install_config"]
    config_path = tmp_path / "signed-install.json"
    config_path.write_text(json.dumps(install_config), encoding="utf-8")
    monkeypatch.setenv("NTV4_SIGNED_INSTALL_CONFIG", str(config_path))
    monkeypatch.delenv("NTV3_MANAGER_URL", raising=False)
    with pytest.raises(
        _manager_client.ManagerClientError, match="signed install config"
    ):
        _manager_client.resolve_manager_url(None)


def test_invalid_explicit_source_never_selects_a_different_manager(monkeypatch):
    monkeypatch.delenv("NTV4_SIGNED_INSTALL_CONFIG", raising=False)
    monkeypatch.setenv("NTV3_MANAGER_URL", "https://legacy.invalid")
    with pytest.raises(_manager_client.ManagerClientError):
        _manager_client.resolve_manager_url(" ")
    monkeypatch.setenv("NTV4_SIGNED_INSTALL_CONFIG", " ")
    with pytest.raises(_manager_client.ManagerClientError):
        _manager_client.resolve_manager_url(None)
    assert (
        _manager_client.resolve_manager_url("https://override.invalid")
        == "https://override.invalid"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://:443",
        "https://bad host/",
        "https://manager.invalid:99999",
        "https://manager.invalid:bad",
        "https://manager.invalid:",
        "https://[bad",
        "https://manager.invalid/\npath",
        "https://manager.invalid\\other",
        "https://bad|host.invalid",
        "https://bad<host>.invalid",
        "https://manager.invalid/\x7f",
        "https://manager.invalid/%zz",
        "https://manager.invalid/%0a",
        "https://bad..host.invalid",
        "https://-bad.invalid",
        "https://999.0.0.1",
    ],
)
def test_manager_boundaries_reject_malformed_urls(url):
    config = dict(_fixture()["manager_install_config"], manager_url=url)
    with pytest.raises(ValueError):
        _contract_module().resolve_signed_manager_url(config)
    with pytest.raises(_manager_client.ManagerClientError):
        _manager_client.resolve_manager_url(url)


@pytest.mark.parametrize(
    "url",
    ["https://[::1]:8443", "https://127.0.0.1/path%20one", "https://test-host.invalid"],
)
def test_manager_valid_targets(url):
    config = dict(_fixture()["manager_install_config"], manager_url=url)
    assert _contract_module().resolve_signed_manager_url(config) == url
    assert _manager_client.resolve_manager_url(url) == url


@pytest.mark.parametrize(
    "key,value",
    [
        ("labels", {}),
        ("container_id", ""),
        ("project_id", None),
        ("image_digest", "missing"),
        ("name", "arbitrary"),
    ],
)
def test_equal_but_invalid_targets_are_denied(key, value):
    inputs = _fixture()["cli_cases"][0]["inputs"]
    for field in ("target", "expected_target"):
        inputs[field][key] = value
    assert _contract_module().evaluate_cli_command(**inputs)["outcome"] == "DENY"


def test_malformed_rbac_preserves_the_receipt_id():
    inputs = dict(_fixture()["cli_cases"][0]["inputs"], rbac_allowed=1)
    result = _contract_module().evaluate_cli_command(**inputs)
    assert result["outcome"] == "DENY"
    assert result["command_id"] == inputs["command_id"]


def test_target_mismatch_and_attempted_enablement_remain_denied():
    inputs = _fixture()["cli_cases"][0]["inputs"]
    evaluate = _contract_module().evaluate_cli_command
    assert evaluate(**dict(inputs, mutating_controls_enabled=True))["outcome"] == "DENY"
    inputs["target"]["container_id"] = "f" * 64
    assert evaluate(**inputs)["reason"] == "EXACT_TARGET_MISMATCH"


def test_invalid_signed_install_config_does_not_fall_back_to_environment(
    tmp_path, monkeypatch
) -> None:
    install_config = dict(_fixture()["manager_install_config"])
    install_config["signature_verified"] = False
    config_path = tmp_path / "unsigned-install.json"
    config_path.write_text(json.dumps(install_config), encoding="utf-8")
    monkeypatch.setenv("NTV4_SIGNED_INSTALL_CONFIG", str(config_path))
    monkeypatch.setenv("NTV3_MANAGER_URL", "http://legacy.example.invalid")
    with pytest.raises(
        _manager_client.ManagerClientError, match="signed install config"
    ):
        _manager_client.resolve_manager_url(None)

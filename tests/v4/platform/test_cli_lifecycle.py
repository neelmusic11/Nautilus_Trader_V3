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


@pytest.mark.parametrize("case_index", range(3), ids=lambda index: f"cli-case-{index}")
def test_pf81_cli_cases_return_truthful_outcomes(case_index: int) -> None:
    case = _fixture()["cli_cases"][case_index]
    module = _contract_module()
    result = module.evaluate_cli_command(**case["inputs"])
    for key, expected in case["expected"].items():
        assert result[key] == expected
    assert result["venue_mutation"] is False


def test_manager_url_requires_a_real_source_instead_of_localhost_fallback(monkeypatch) -> None:
    monkeypatch.delenv("NTV3_MANAGER_URL", raising=False)
    monkeypatch.delenv("NTV4_SIGNED_INSTALL_CONFIG", raising=False)
    with pytest.raises(_manager_client.ManagerClientError, match="signed install config"):
        _manager_client.resolve_manager_url(None)


def test_signed_install_config_is_the_implicit_manager_url_source() -> None:
    module = _contract_module()
    install_config = _fixture()["manager_install_config"]
    assert module.resolve_signed_manager_url(install_config) == (
        "https://manager.synthetic.invalid"
    )


def test_manager_reads_only_a_verified_signed_install_config_file(tmp_path, monkeypatch) -> None:
    install_config = _fixture()["manager_install_config"]
    config_path = tmp_path / "signed-install.json"
    config_path.write_text(json.dumps(install_config), encoding="utf-8")
    monkeypatch.setenv("NTV4_SIGNED_INSTALL_CONFIG", str(config_path))
    monkeypatch.delenv("NTV3_MANAGER_URL", raising=False)
    assert _manager_client.resolve_manager_url(None) == (
        "https://manager.synthetic.invalid"
    )


def test_invalid_signed_install_config_does_not_fall_back_to_environment(
    tmp_path, monkeypatch
) -> None:
    install_config = dict(_fixture()["manager_install_config"])
    install_config["signature_verified"] = False
    config_path = tmp_path / "unsigned-install.json"
    config_path.write_text(json.dumps(install_config), encoding="utf-8")
    monkeypatch.setenv("NTV4_SIGNED_INSTALL_CONFIG", str(config_path))
    monkeypatch.setenv("NTV3_MANAGER_URL", "http://legacy.example.invalid")
    with pytest.raises(_manager_client.ManagerClientError, match="signed install config"):
        _manager_client.resolve_manager_url(None)

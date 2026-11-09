import json
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import capture_binance_income_identity_evidence as capture
from nui.sdk import venue_binance


def _row(*, info: str) -> dict:
    return {
        "symbol": "BTCUSDT",
        "incomeType": "REALIZED_PNL",
        "income": "1.25000000",
        "asset": "USDT",
        "info": info,
        "time": 1_793_242_560_000,
        "tranId": 123456789,
        "tradeId": "987654321",
        "futureResponseField": {"preserved": True},
    }


def test_sanitized_conflicting_pair_preserves_all_fields_and_raw_hashes():
    first = _row(info="first representation")
    second = _row(info="second representation")

    pair = capture.sanitized_conflicting_pair([first, second])

    assert pair is not None
    assert pair["identity"] == {
        "account_namespace": capture.ACCOUNT_NAMESPACE,
        "incomeType": "REALIZED_PNL",
        "tranId": "123456789",
    }
    assert pair["differing_fields"] == ["info"]
    assert pair["rows"][0]["payload"] == first
    assert pair["rows"][1]["payload"] == second
    assert pair["rows"][0]["raw_payload_hash"] == capture.canonical_raw_hash(first)
    assert pair["rows"][1]["raw_payload_hash"] == capture.canonical_raw_hash(second)


@pytest.mark.parametrize(
    ("first_change", "second_change", "expected_fields"),
    [
        ({"info": {"kind": 1}}, {"info": {"kind": 1.0}}, ["info"]),
        ({}, {"newResponseField": False}, ["newResponseField"]),
    ],
)
def test_sanitizer_compares_canonical_json_fields(
    first_change, second_change, expected_fields
):
    first = _row(info="same") | first_change
    second = _row(info="same") | second_change

    pair = capture.sanitized_conflicting_pair([first, second])

    assert pair is not None
    assert pair["differing_fields"] == expected_fields


@pytest.mark.parametrize(
    ("forbidden_key", "secret_value"),
    [
        ("apiKey", "SENTINEL_API_KEY"),
        ("secret", "SENTINEL_SECRET"),
        ("signature", "SENTINEL_SIGNATURE"),
        ("signedQueryString", "SENTINEL_QUERY"),
        ("headers", {"X-MBX-APIKEY": "SENTINEL_HEADER"}),
        ("requestUrl", "https://demo.invalid?signature=SENTINEL_URL"),
    ],
)
def test_sanitizer_rejects_request_or_credential_metadata_without_output(
    forbidden_key, secret_value, capsys
):
    row = _row(info="safe")
    row[forbidden_key] = secret_value

    with pytest.raises(ValueError, match="forbidden metadata"):
        capture.sanitized_conflicting_pair([row])

    output = capsys.readouterr()
    assert output.out == ""
    assert output.err == ""


def test_default_cli_is_dry_run_and_does_not_load_credentials_or_write_state(
    monkeypatch, tmp_path, capsys
):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("dry-run must not touch credentials or transport")

    monkeypatch.setattr(capture, "load_credentials", forbidden)
    monkeypatch.setattr(capture, "_source_signed_get", forbidden)
    state_dir = tmp_path / "state"
    evidence_dir = tmp_path / "evidence"

    assert (
        capture.main(
            [
                "--state-dir",
                str(state_dir),
                "--evidence-dir",
                str(evidence_dir),
            ]
        )
        == 0
    )

    metadata = json.loads(capsys.readouterr().out)
    assert metadata["mode"] == "dry-run"
    assert metadata["signed_calls_made"] == 0
    assert metadata["scope"] == {
        "account_namespace": "ntv3-demo-primary",
        "base_url": "https://demo-fapi.binance.com",
        "end_time_ms": 1_793_242_638_863,
        "endpoint": "/fapi/v1/income",
        "limit": 1000,
        "start_time_ms": 1_793_242_328_248,
    }
    assert not state_dir.exists()
    assert not evidence_dir.exists()


def test_documented_direct_script_command_runs_as_a_dry_run():
    script = Path(capture.__file__).resolve()

    completed = subprocess.run(
        [sys.executable, str(script)],
        cwd=script.parents[1],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["mode"] == "dry-run"


def _authorized_files(monkeypatch, tmp_path: Path) -> tuple[Path, Path, Path]:
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    evidence_dir.chmod(0o775)
    authorization = evidence_dir / "ACQUISITION_RECORD.md"
    authorization.write_text("approved fixture\n")
    authorization.chmod(0o664)
    api_key = tmp_path / "api-key"
    api_secret = tmp_path / "api-secret"
    api_key.write_text("fixture-key")
    api_secret.write_text("fixture-secret")
    api_key.chmod(0o600)
    api_secret.chmod(0o600)
    lock_dir = tmp_path / "stable-lock"
    lock_dir.mkdir()
    lock_dir.chmod(0o700)
    monkeypatch.setattr(capture, "DEFAULT_STATE_DIR", tmp_path / "local-state")
    monkeypatch.setattr(capture, "DEFAULT_LOCK_DIR", lock_dir)
    monkeypatch.setattr(capture, "DEFAULT_EVIDENCE_DIR", evidence_dir)
    monkeypatch.setattr(capture, "DEFAULT_AUTHORIZATION_RECORD", authorization)
    monkeypatch.setattr(capture, "APPROVED_API_KEY_PATH", api_key)
    monkeypatch.setattr(capture, "APPROVED_API_SECRET_PATH", api_secret)
    return authorization, api_key, api_secret


def _execute(
    tmp_path: Path,
    *,
    authorization: Path,
    api_key: Path,
    api_secret: Path,
) -> dict:
    return capture.run_capture(
        execute_signed_read=True,
        state_dir=tmp_path / "local-state",
        evidence_dir=tmp_path / "evidence",
        authorization_record=authorization,
        api_key_path=api_key,
        api_secret_path=api_secret,
    )


def test_one_conflicting_response_uses_existing_signer_and_stops_after_one_call(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    calls = []
    credential_calls = []

    def fake_credentials(**kwargs):
        credential_calls.append(kwargs)
        return ("fixture-key", "fixture-secret")

    def fake_signer(secret):
        assert secret == "fixture-secret"
        return ("fixture", lambda _payload: "fixture-signature")

    def fake_signed_get(base_url, key, sign, path, params, timeout):
        calls.append((base_url, key, sign, path, params, timeout))
        return [_row(info="first"), _row(info="second")]

    monkeypatch.setattr(capture, "load_credentials", fake_credentials)
    monkeypatch.setattr(capture, "_make_signer", fake_signer)
    monkeypatch.setattr(capture, "_source_signed_get", fake_signed_get)

    metadata = _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )

    assert len(calls) == 1
    assert calls[0][0] == capture.BASE_URL
    assert calls[0][3:] == (
        capture.ENDPOINT,
        {
            "startTime": capture.START_TIME_MS,
            "endTime": capture.END_TIME_MS,
            "limit": capture.LIMIT,
        },
        capture.TIMEOUT_SECONDS,
    )
    assert credential_calls == [
        {
            "api_key_path": str(api_key),
            "api_secret_path": str(api_secret),
            "api_key_env": capture.DISABLED_API_KEY_ENV,
            "api_secret_env": capture.DISABLED_API_SECRET_ENV,
        }
    ]
    assert metadata["status"] == "stopped"
    assert metadata["stop_reason"] == "conflicting_pair_reproduced"
    assert metadata["signed_calls_made"] == 1
    assert metadata["call_2_eligible"] is False
    assert metadata["differing_fields"] == ["info"]

    raw_path = tmp_path / "local-state" / "raw-response-call-01.json"
    state_path = tmp_path / "local-state" / "capture-state.json"
    pair_path = tmp_path / "evidence" / "sanitized-conflicting-pair.json"
    assert stat.S_IMODE(raw_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(state_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(pair_path.stat().st_mode) == 0o600
    assert json.loads(raw_path.read_text()) == [
        _row(info="first"),
        _row(info="second"),
    ]
    pair = json.loads(pair_path.read_text())
    assert pair["differing_fields"] == ["info"]
    serialized_pair = pair_path.read_text()
    assert "fixture-key" not in serialized_pair
    assert "fixture-secret" not in serialized_pair
    assert "fixture-signature" not in serialized_pair

    with pytest.raises(RuntimeError, match="acquisition is stopped"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )
    assert len(calls) == 1


def test_persisted_state_allows_exactly_two_no_conflict_calls(monkeypatch, tmp_path):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: ("fixture-key", "fixture-secret"),
    )
    monkeypatch.setattr(
        capture,
        "_make_signer",
        lambda _secret: ("fixture", lambda _payload: "fixture-signature"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("called") or [_row(info="same")],
    )

    first = _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )
    assert first["status"] == "awaiting_optional_second_call"
    assert first["signed_calls_made"] == 1
    assert first["call_2_eligible"] is True

    second = _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )
    assert second["status"] == "stopped"
    assert second["stop_reason"] == "conflict_not_reproduced_in_two_calls"
    assert second["signed_calls_made"] == 2
    assert second["call_2_eligible"] is False

    with pytest.raises(RuntimeError, match="acquisition is stopped"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )
    assert calls == ["called", "called"]


def test_live_or_changed_scope_is_rejected_before_credentials_or_transport(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(capture, "BASE_URL", "https://fapi.binance.com")
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("transport") or [],
    )

    with pytest.raises(RuntimeError, match="fixed Binance Demo scope"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )
    assert calls == []


def test_full_limit_response_stops_without_second_call(monkeypatch, tmp_path):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    row = _row(info="same")
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: ("fixture-key", "fixture-secret"),
    )
    monkeypatch.setattr(
        capture,
        "_make_signer",
        lambda _secret: ("fixture", lambda _payload: "fixture-signature"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("called") or [row] * capture.LIMIT,
    )

    metadata = _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )
    assert metadata["stop_reason"] == "response_at_limit_completeness_unproven"
    assert metadata["call_2_eligible"] is False
    with pytest.raises(RuntimeError, match="acquisition is stopped"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )
    assert calls == ["called"]


def test_concurrent_acquisition_is_rejected_before_credentials_or_transport(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("transport") or [],
    )

    with capture._acquisition_lock(capture.DEFAULT_LOCK_DIR):
        with pytest.raises(RuntimeError, match="acquisition is already running"):
            _execute(
                tmp_path,
                authorization=authorization,
                api_key=api_key,
                api_secret=api_secret,
            )

    assert calls == []


def _valid_state(**changes) -> dict:
    state = {
        "calls_made": 0,
        "calls_reserved": 0,
        "call_2_eligible": False,
        "scope": capture._scope(),
        "status": "authorized",
        "stop_reason": None,
    }
    state.update(changes)
    return state


@pytest.mark.parametrize(
    "state",
    [
        _valid_state(calls_made=2, calls_reserved=1),
        _valid_state(calls_reserved=3),
        _valid_state(call_2_eligible="yes"),
        _valid_state(status="unknown"),
        _valid_state(call_2_eligible=True),
        _valid_state(stop_reason="unexpected"),
        _valid_state(
            status="awaiting_optional_second_call",
            calls_made=0,
            calls_reserved=0,
            call_2_eligible=True,
        ),
        _valid_state(
            status="awaiting_optional_second_call",
            calls_made=1,
            calls_reserved=1,
            call_2_eligible=False,
        ),
        _valid_state(
            status="awaiting_optional_second_call",
            calls_made=1,
            calls_reserved=1,
            call_2_eligible=True,
            stop_reason="unexpected",
        ),
        _valid_state(
            status="call_reserved",
            calls_made=0,
            calls_reserved=1,
        ),
        _valid_state(
            status="stopped",
            calls_made=1,
            calls_reserved=1,
            call_2_eligible=True,
            stop_reason="stopped",
        ),
        _valid_state(
            status="stopped",
            calls_made=1,
            calls_reserved=1,
            stop_reason=None,
        ),
        _valid_state(status="stopped", stop_reason="stopped"),
    ],
)
def test_load_state_rejects_incoherent_persisted_state(tmp_path, state):
    state_path = tmp_path / "capture-state.json"
    state_path.write_text(json.dumps(state))
    state_path.chmod(0o600)

    with pytest.raises(
        RuntimeError, match="persisted capture state|prior signed-call reservation"
    ):
        capture._load_state(state_path)


def test_load_state_rejects_invalid_json(tmp_path):
    state_path = tmp_path / "capture-state.json"
    state_path.write_text("not-json")
    state_path.chmod(0o600)

    with pytest.raises(RuntimeError, match="persisted capture state"):
        capture._load_state(state_path)


def test_incoherent_state_is_rejected_before_credentials_or_transport(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    state_dir = tmp_path / "local-state"
    state_dir.mkdir()
    state_dir.chmod(0o700)
    state_path = state_dir / "capture-state.json"
    state_path.write_text(json.dumps(_valid_state(call_2_eligible=True)))
    state_path.chmod(0o600)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("transport") or [],
    )

    with pytest.raises(RuntimeError, match="persisted capture state"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )
    assert calls == []


def test_at_limit_conflict_is_sanitized_before_completeness_stop(monkeypatch, tmp_path):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    first = _row(info="first")
    second = _row(info="second")
    response = [first, second, *([first] * (capture.LIMIT - 2))]
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: ("fixture-key", "fixture-secret"),
    )
    monkeypatch.setattr(
        capture,
        "_make_signer",
        lambda _secret: ("fixture", lambda _payload: "fixture-signature"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: response,
    )

    metadata = _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )

    pair_path = tmp_path / "evidence" / "sanitized-conflicting-pair.json"
    assert pair_path.is_file()
    assert json.loads(pair_path.read_text())["differing_fields"] == ["info"]
    assert metadata["stop_reason"] == ("conflicting_pair_reproduced_response_at_limit")
    assert metadata["call_2_eligible"] is False


def test_call2_compares_call1_raw_and_captures_cross_response_conflict(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    responses = iter([[_row(info="first")], [_row(info="second")]])
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: ("fixture-key", "fixture-secret"),
    )
    monkeypatch.setattr(
        capture,
        "_make_signer",
        lambda _secret: ("fixture", lambda _payload: "fixture-signature"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: next(responses),
    )

    first = _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )
    assert first["call_2_eligible"] is True
    second = _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )

    assert second["stop_reason"] == "conflicting_pair_reproduced"
    pair = json.loads(
        (tmp_path / "evidence" / "sanitized-conflicting-pair.json").read_text()
    )
    assert [row["payload"]["info"] for row in pair["rows"]] == [
        "first",
        "second",
    ]


@pytest.mark.parametrize("damage", ["missing", "invalid", "symlink"])
def test_call2_rejects_missing_or_tampered_call1_raw_before_credentials(
    monkeypatch, tmp_path, damage
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    credential_calls = []
    transport_calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: (
            credential_calls.append("credentials") or ("fixture-key", "fixture-secret")
        ),
    )
    monkeypatch.setattr(
        capture,
        "_make_signer",
        lambda _secret: ("fixture", lambda _payload: "fixture-signature"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: (
            transport_calls.append("transport") or [_row(info="first")]
        ),
    )
    _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )
    raw_path = tmp_path / "local-state" / "raw-response-call-01.json"
    if damage == "missing":
        raw_path.unlink()
    elif damage == "invalid":
        raw_path.write_text("not-json")
        raw_path.chmod(0o600)
    else:
        target = tmp_path / "outside-raw.json"
        target.write_text(json.dumps([_row(info="first")]))
        raw_path.unlink()
        raw_path.symlink_to(target)

    with pytest.raises(RuntimeError, match="prior raw capture"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert credential_calls == ["credentials"]
    assert transport_calls == ["transport"]


def test_alternate_authorization_record_is_rejected_before_credentials(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    alternate = tmp_path / "alternate-authorization.md"
    alternate.write_text(authorization.read_text())
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )

    with pytest.raises(RuntimeError, match="exact acquisition authorization"):
        capture.run_capture(
            execute_signed_read=True,
            state_dir=tmp_path / "local-state",
            evidence_dir=tmp_path / "evidence",
            authorization_record=alternate,
            api_key_path=api_key,
            api_secret_path=api_secret,
        )
    assert calls == []


@pytest.mark.parametrize("changed", ["key", "secret"])
def test_alternate_credential_path_is_rejected_before_load(
    monkeypatch, tmp_path, changed
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    alternate = tmp_path / f"alternate-{changed}"
    alternate.write_text("fixture")
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )

    with pytest.raises(RuntimeError, match="approved credential source"):
        capture.run_capture(
            execute_signed_read=True,
            state_dir=tmp_path / "local-state",
            evidence_dir=tmp_path / "evidence",
            authorization_record=authorization,
            api_key_path=alternate if changed == "key" else api_key,
            api_secret_path=alternate if changed == "secret" else api_secret,
        )
    assert calls == []


@pytest.mark.parametrize("changed", ["state", "evidence"])
def test_alternate_capture_directory_is_rejected_before_credentials(
    monkeypatch, tmp_path, changed
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )

    with pytest.raises(RuntimeError, match="exact approved .* directory"):
        capture.run_capture(
            execute_signed_read=True,
            state_dir=(
                tmp_path / "alternate-state"
                if changed == "state"
                else tmp_path / "local-state"
            ),
            evidence_dir=(
                tmp_path / "alternate-evidence"
                if changed == "evidence"
                else tmp_path / "evidence"
            ),
            authorization_record=authorization,
            api_key_path=api_key,
            api_secret_path=api_secret,
        )

    assert calls == []


@pytest.mark.parametrize(
    ("orphan_name", "in_state_dir"),
    [
        ("raw-response-call-01.json", True),
        ("raw-response-call-02.json", True),
        ("sanitized-conflicting-pair.json", False),
    ],
)
def test_orphan_acquisition_evidence_stops_before_credentials(
    monkeypatch, tmp_path, orphan_name, in_state_dir
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    orphan_dir = tmp_path / "local-state" if in_state_dir else tmp_path / "evidence"
    orphan_dir.mkdir(parents=True, exist_ok=True)
    if in_state_dir:
        orphan_dir.chmod(0o700)
    orphan = orphan_dir / orphan_name
    orphan.write_text("orphan evidence")
    orphan.chmod(0o600)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("transport") or [],
    )

    with pytest.raises(RuntimeError, match="orphan acquisition evidence"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert calls == []


@pytest.mark.parametrize("damage", ["mode", "symlink", "directory"])
def test_capture_state_security_drift_stops_before_credentials(
    monkeypatch, tmp_path, damage
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    state_dir = tmp_path / "local-state"
    state_dir.mkdir()
    state_dir.chmod(0o700)
    state_path = state_dir / "capture-state.json"
    if damage == "directory":
        state_path.mkdir()
    elif damage == "symlink":
        target = tmp_path / "outside-state.json"
        target.write_text(json.dumps(_valid_state()))
        target.chmod(0o600)
        state_path.symlink_to(target)
    else:
        state_path.write_text(json.dumps(_valid_state()))
        state_path.chmod(0o644)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("transport") or [],
    )

    with pytest.raises(RuntimeError, match="persisted capture state"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert calls == []


@pytest.mark.parametrize("per_call_rows", [600, 999])
def test_call2_compares_two_valid_responses_even_when_combined_exceeds_limit(
    monkeypatch, tmp_path, per_call_rows
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    row = _row(info="same")
    responses = iter([[row] * per_call_rows, [row] * per_call_rows])
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: ("fixture-key", "fixture-secret"),
    )
    monkeypatch.setattr(
        capture,
        "_make_signer",
        lambda _secret: ("fixture", lambda _payload: "fixture-signature"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: next(responses),
    )

    first = _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )
    assert first["call_2_eligible"] is True
    second = _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )

    assert second["stop_reason"] == "conflict_not_reproduced_in_two_calls"
    raw2 = json.loads(
        (tmp_path / "local-state" / "raw-response-call-02.json").read_text()
    )
    assert len(raw2) == per_call_rows


@pytest.mark.parametrize("conflict", [False, True])
def test_call2_exact_limit_preserves_raw_and_uses_correct_stop_reason(
    monkeypatch, tmp_path, conflict
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    first = _row(info="first")
    call2 = _row(info="second") if conflict else first
    responses = iter([[first], [call2] * capture.LIMIT])
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: ("fixture-key", "fixture-secret"),
    )
    monkeypatch.setattr(
        capture,
        "_make_signer",
        lambda _secret: ("fixture", lambda _payload: "fixture-signature"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: next(responses),
    )

    _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )
    second = _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )

    assert second["stop_reason"] == (
        "conflicting_pair_reproduced_response_at_limit"
        if conflict
        else "response_at_limit_completeness_unproven"
    )
    raw2_path = tmp_path / "local-state" / "raw-response-call-02.json"
    assert len(json.loads(raw2_path.read_text())) == capture.LIMIT
    pair_path = tmp_path / "evidence" / "sanitized-conflicting-pair.json"
    assert pair_path.exists() is conflict


@pytest.mark.parametrize(
    ("directory", "damage"),
    [
        ("state", "symlink"),
        ("state", "mode"),
        ("state", "file"),
        ("evidence", "symlink"),
        ("evidence", "mode"),
    ],
)
def test_capture_directory_leaf_drift_is_rejected_before_credentials(
    monkeypatch, tmp_path, directory, damage
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    selected = tmp_path / ("local-state" if directory == "state" else "evidence")
    if directory == "evidence":
        authorization.unlink()
        selected.rmdir()
    if damage == "symlink":
        target = tmp_path / f"{directory}-target"
        target.mkdir()
        target.chmod(0o700 if directory == "state" else 0o775)
        selected.symlink_to(target, target_is_directory=True)
        if directory == "evidence":
            authorization = target / "ACQUISITION_RECORD.md"
            authorization.write_text("approved fixture\n")
            authorization.chmod(0o664)
            supplied_authorization = selected / "ACQUISITION_RECORD.md"
            monkeypatch.setattr(
                capture, "DEFAULT_AUTHORIZATION_RECORD", supplied_authorization
            )
            authorization = supplied_authorization
    elif damage == "file":
        selected.write_text("not a directory")
    else:
        selected.mkdir()
        selected.chmod(0o755)
        if directory == "evidence":
            authorization = selected / "ACQUISITION_RECORD.md"
            authorization.write_text("approved fixture\n")
            authorization.chmod(0o664)
            monkeypatch.setattr(capture, "DEFAULT_AUTHORIZATION_RECORD", authorization)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )

    with pytest.raises(RuntimeError, match="approved .* directory"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert calls == []


def test_state_path_component_symlink_is_rejected_before_credentials(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    target = tmp_path / "state-parent-target"
    target.mkdir()
    component = tmp_path / "state-parent-link"
    component.symlink_to(target, target_is_directory=True)
    approved_state = component / "local-state"
    monkeypatch.setattr(capture, "DEFAULT_STATE_DIR", approved_state)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )

    with pytest.raises(RuntimeError, match="approved state directory"):
        capture.run_capture(
            execute_signed_read=True,
            state_dir=approved_state,
            evidence_dir=tmp_path / "evidence",
            authorization_record=authorization,
            api_key_path=api_key,
            api_secret_path=api_secret,
        )

    assert calls == []


@pytest.mark.parametrize(
    ("leaf", "damage"),
    [
        ("authorization", "symlink"),
        ("authorization", "directory"),
        ("key", "symlink"),
        ("key", "mode"),
        ("secret", "symlink"),
        ("secret", "mode"),
    ],
)
def test_authorization_and_credential_leaf_drift_stops_before_loader(
    monkeypatch, tmp_path, leaf, damage
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    selected = {"authorization": authorization, "key": api_key, "secret": api_secret}[
        leaf
    ]
    if damage == "symlink":
        target = tmp_path / f"outside-{leaf}"
        target.write_text("fixture\n")
        target.chmod(0o664 if leaf == "authorization" else 0o600)
        selected.unlink()
        selected.symlink_to(target)
    elif damage == "directory":
        selected.unlink()
        selected.mkdir()
    else:
        selected.chmod(0o644)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )
    expected = (
        "acquisition authorization" if leaf == "authorization" else "credential source"
    )

    with pytest.raises(RuntimeError, match=expected):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert calls == []


def test_credential_inode_swap_during_loader_stops_before_transport(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    calls = []

    def swapping_loader(**_kwargs):
        calls.append("credentials")
        api_key.unlink()
        api_key.write_text("replacement-fixture-key")
        api_key.chmod(0o600)
        return ("fixture-key", "fixture-secret")

    monkeypatch.setattr(capture, "load_credentials", swapping_loader)
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("transport") or [],
    )

    with pytest.raises(RuntimeError, match="credential source.*changed"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert calls == ["credentials"]


@pytest.mark.parametrize(
    ("artifact_name", "in_state_dir"),
    [
        ("raw-response-call-01.json", True),
        ("raw-response-call-02.json", True),
        ("sanitized-conflicting-pair.json", False),
    ],
)
def test_authorized_state_rejects_any_existing_artifact_before_credentials(
    monkeypatch, tmp_path, artifact_name, in_state_dir
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    state_dir = tmp_path / "local-state"
    state_dir.mkdir()
    state_dir.chmod(0o700)
    state_path = state_dir / "capture-state.json"
    state_path.write_text(json.dumps(_valid_state()))
    state_path.chmod(0o600)
    artifact_dir = state_dir if in_state_dir else tmp_path / "evidence"
    artifact = artifact_dir / artifact_name
    artifact.write_text("unexpected artifact")
    artifact.chmod(0o600)
    calls = []
    credential_leaf_opens = []
    real_secure_open = capture._open_exact_secure_leaf

    def recording_secure_open(*args, **kwargs):
        if "credential source" in kwargs["label"]:
            credential_leaf_opens.append(kwargs["label"])
        return real_secure_open(*args, **kwargs)

    monkeypatch.setattr(capture, "_open_exact_secure_leaf", recording_secure_open)
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )

    with pytest.raises(RuntimeError, match="artifact.*state|state.*artifact"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert calls == []
    assert credential_leaf_opens == []


@pytest.mark.parametrize(
    ("artifact_name", "in_state_dir"),
    [
        ("raw-response-call-02.json", True),
        ("sanitized-conflicting-pair.json", False),
    ],
)
def test_awaiting_call2_rejects_unexpected_artifacts_before_credentials(
    monkeypatch, tmp_path, artifact_name, in_state_dir
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    credential_calls = []
    transport_calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: (
            credential_calls.append("credentials") or ("fixture-key", "fixture-secret")
        ),
    )
    monkeypatch.setattr(
        capture,
        "_make_signer",
        lambda _secret: ("fixture", lambda _payload: "fixture-signature"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: (
            transport_calls.append("transport") or [_row(info="first")]
        ),
    )
    _execute(
        tmp_path,
        authorization=authorization,
        api_key=api_key,
        api_secret=api_secret,
    )
    artifact_dir = tmp_path / "local-state" if in_state_dir else tmp_path / "evidence"
    artifact = artifact_dir / artifact_name
    artifact.write_text("unexpected artifact")
    artifact.chmod(0o600)

    with pytest.raises(RuntimeError, match="artifact.*state|state.*artifact"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert credential_calls == ["credentials"]
    assert transport_calls == ["transport"]


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("incomeType", "realized_pnl"),
        ("income", "NaN"),
        ("income", 1),
        ("asset", ""),
        ("symbol", None),
        ("time", 1_793_242_328_247),
        ("time", 1_793_242_638_864),
        ("time", True),
        ("tradeId", "not-digits"),
    ],
)
def test_malformed_income_response_stops_without_raw_pair_or_call2(
    monkeypatch, tmp_path, field, bad_value
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    row = _row(info="safe")
    row[field] = bad_value
    credential_calls = []
    transport_calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: (
            credential_calls.append("credentials") or ("fixture-key", "fixture-secret")
        ),
    )
    monkeypatch.setattr(
        capture,
        "_make_signer",
        lambda _secret: ("fixture", lambda _payload: "fixture-signature"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: transport_calls.append("transport") or [row],
    )

    with pytest.raises(RuntimeError, match="response failed safe validation"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    state = json.loads((tmp_path / "local-state" / "capture-state.json").read_text())
    assert state["status"] == "stopped"
    assert state["stop_reason"].startswith("response_validation_failed:")
    assert not (tmp_path / "local-state" / "raw-response-call-01.json").exists()
    assert not (tmp_path / "evidence" / "sanitized-conflicting-pair.json").exists()
    with pytest.raises(RuntimeError, match="acquisition is stopped"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )
    assert credential_calls == ["credentials"]
    assert transport_calls == ["transport"]


def test_capture_validation_preserves_production_parser_semantics_and_raw_hash():
    row = _row(info="")
    row["symbol"] = ""
    row["tradeId"] = ""
    row["income"] = "1E-8"
    row["info"] = {"futureVenueMetadata": ["preserved", 7]}

    validated = capture._validate_rows([row])
    event = venue_binance._parse_futures_income_event(
        row, fetched_at_ms=0, account_namespace=capture.ACCOUNT_NAMESPACE
    )

    assert validated == [row]
    assert event.symbol is None
    assert event.venue_trade_id is None
    assert validated[0]["info"] == {"futureVenueMetadata": ["preserved", 7]}
    assert event.raw_payload_hash == capture.canonical_raw_hash(row)


def test_capture_requires_info_for_raw_evidence_without_interpreting_its_value():
    row = _row(info="present")
    del row["info"]

    with pytest.raises(ValueError, match="missing required fields.*info"):
        capture._validate_rows([row])


def test_atomic_state_replacement_fsyncs_parent_directory(monkeypatch, tmp_path):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    state_dir.chmod(0o700)
    fsynced_modes = []
    real_fsync = capture.os.fsync

    def recording_fsync(descriptor):
        fsynced_modes.append(capture.os.fstat(descriptor).st_mode)
        real_fsync(descriptor)

    monkeypatch.setattr(capture.os, "fsync", recording_fsync)
    capture._write_state(state_dir / "capture-state.json", _valid_state())

    assert any(stat.S_ISDIR(mode) for mode in fsynced_modes)


def test_each_created_directory_entry_fsyncs_its_containing_parent(
    monkeypatch, tmp_path
):
    root = tmp_path / "existing"
    root.mkdir()
    root.chmod(0o700)
    created_under = []
    fsynced = []
    real_mkdir = capture.os.mkdir
    real_fsync = capture.os.fsync

    def directory_identity(descriptor):
        metadata = capture.os.fstat(descriptor)
        return (metadata.st_dev, metadata.st_ino)

    def recording_mkdir(name, mode, *, dir_fd):
        real_mkdir(name, mode, dir_fd=dir_fd)
        created_under.append(directory_identity(dir_fd))

    def recording_fsync(descriptor):
        fsynced.append(directory_identity(descriptor))
        real_fsync(descriptor)

    monkeypatch.setattr(capture.os, "mkdir", recording_mkdir)
    monkeypatch.setattr(capture.os, "fsync", recording_fsync)

    descriptor = capture._open_secure_directory(
        root / "one" / "two" / "three",
        label="fixture hierarchy",
        leaf_mode=0o700,
        create=True,
    )
    assert descriptor is not None
    capture.os.close(descriptor)

    assert len(created_under) == 3
    assert fsynced == created_under


def test_mkdir_eexist_race_is_reopened_without_claiming_creation(monkeypatch, tmp_path):
    root = tmp_path / "existing"
    root.mkdir()
    root.chmod(0o700)
    real_mkdir = capture.os.mkdir
    fsynced = []

    def raced_mkdir(name, mode, *, dir_fd):
        real_mkdir(name, mode, dir_fd=dir_fd)
        raise FileExistsError(name)

    monkeypatch.setattr(capture.os, "mkdir", raced_mkdir)
    monkeypatch.setattr(
        capture.os, "fsync", lambda descriptor: fsynced.append(descriptor)
    )

    descriptor = capture._open_secure_directory(
        root / "raced",
        label="raced hierarchy",
        leaf_mode=0o700,
        create=True,
    )
    assert descriptor is not None
    capture.os.close(descriptor)

    assert fsynced == []


@pytest.mark.parametrize("changed", ["key", "secret"])
def test_in_place_credential_rewrite_stops_before_signer_and_transport(
    monkeypatch, tmp_path, changed
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    calls = []

    def rewriting_loader(**_kwargs):
        calls.append("credentials")
        selected = api_key if changed == "key" else api_secret
        selected.write_text(f"rewritten-{changed}-fixture-with-different-size")
        selected.chmod(0o600)
        return ("fixture-key", "fixture-secret")

    monkeypatch.setattr(capture, "load_credentials", rewriting_loader)
    monkeypatch.setattr(
        capture,
        "_make_signer",
        lambda _secret: calls.append("signer") or ("fixture", lambda _payload: "sig"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("transport") or [],
    )

    with pytest.raises(RuntimeError, match="credential source.*changed"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert calls == ["credentials"]


def test_stable_lock_blocks_second_acquisition_after_state_leaf_replacement(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    state_dir = tmp_path / "local-state"
    state_dir.mkdir()
    state_dir.chmod(0o700)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("transport") or [],
    )

    with capture._acquisition_lock(capture.DEFAULT_LOCK_DIR):
        state_dir.rename(tmp_path / "renamed-state")
        state_dir.mkdir()
        state_dir.chmod(0o700)
        with pytest.raises(RuntimeError, match="acquisition is already running"):
            _execute(
                tmp_path,
                authorization=authorization,
                api_key=api_key,
                api_secret=api_secret,
            )

    assert calls == []


def test_state_leaf_swap_after_state_read_stops_before_credentials(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    calls = []
    real_load_state = capture._load_state

    def swapping_state_loader(path):
        state = real_load_state(path)
        state_dir = path.parent
        state_dir.rename(tmp_path / "state-read-original")
        state_dir.mkdir()
        state_dir.chmod(0o700)
        return state

    monkeypatch.setattr(capture, "_load_state", swapping_state_loader)
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: calls.append("credentials") or ("key", "secret"),
    )

    with pytest.raises(RuntimeError, match="state directory changed"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert calls == []


def test_state_leaf_swap_after_credentials_stops_before_transport(
    monkeypatch, tmp_path
):
    authorization, api_key, api_secret = _authorized_files(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(
        capture,
        "load_credentials",
        lambda **_kwargs: (
            calls.append("credentials") or ("fixture-key", "fixture-secret")
        ),
    )

    def swapping_signer(_secret):
        calls.append("signer")
        state_dir = tmp_path / "local-state"
        state_dir.rename(tmp_path / "state-signer-original")
        state_dir.mkdir()
        state_dir.chmod(0o700)
        return ("fixture", lambda _payload: "fixture-signature")

    monkeypatch.setattr(capture, "_make_signer", swapping_signer)
    monkeypatch.setattr(
        capture,
        "_source_signed_get",
        lambda *_args, **_kwargs: calls.append("transport") or [],
    )

    with pytest.raises(RuntimeError, match="state directory changed"):
        _execute(
            tmp_path,
            authorization=authorization,
            api_key=api_key,
            api_secret=api_secret,
        )

    assert calls == ["credentials", "signer"]

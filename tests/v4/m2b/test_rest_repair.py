from __future__ import annotations

import importlib
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import ModuleType

import pytest

from ntv4.marketdata import binance_public
from ntv4.validation.outcomes import OutcomeCode


FIXTURES = Path(__file__).with_name("fixtures") / "binance"


def _module() -> ModuleType:
    try:
        return importlib.import_module("ntv4.validation.providers.binance_spot_public")
    except ModuleNotFoundError as exc:
        pytest.fail(f"Binance provider adapter is not implemented: {exc}")


class _ScriptedTransport:
    def __init__(self, *steps: object) -> None:
        self.steps = list(steps)
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, params: dict[str, str]) -> object:
        self.calls.append((url, dict(params)))
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step


def _response(status: int, body: bytes, *, final_url: str | None = None) -> object:
    provider = _module()
    return provider.RawHttpResponse(
        final_url=final_url or "https://api.binance.com/api/v3/klines",
        status=status,
        headers={
            "Content-Type": "application/json",
            "Date": "Thu, 01 Jan 2026 00:00:00 GMT",
            "ETag": '"fixture"',
        },
        body=body,
    )


def _single_page_repair() -> object:
    provider = _module()
    start = 1_735_689_600_000
    duration = 300_000
    result = provider.fetch_rest_range(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time=str(start),
        end_time=str(start + duration),
        duration_ms=duration,
        request=_ScriptedTransport(
            _response(200, (FIXTURES / "rest-klines-page.json").read_bytes())
        ),
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )
    assert result.outcome is OutcomeCode.SUCCESS
    return provider.RestRepairArtifact(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time_ms=str(start),
        end_time_ms=str(start + duration),
        result=result,
    )


def _repair_with_final_response(
    artifact: object,
    *,
    body: bytes,
    query_parameters: tuple[tuple[str, str], ...] | None = None,
) -> object:
    response = artifact.result.responses[-1]
    replacement = replace(
        response,
        body=body,
        body_sha256=hashlib.sha256(body).hexdigest(),
        query_parameters=(
            response.query_parameters if query_parameters is None else query_parameters
        ),
    )
    page = replace(artifact.result.pages[-1], response=replacement)
    result = replace(
        artifact.result,
        responses=artifact.result.responses[:-1] + (replacement,),
        pages=artifact.result.pages[:-1] + (page,),
    )
    return replace(artifact, result=result)


def test_rest_retry_classification_is_bounded_and_retains_every_response_body() -> None:
    provider = _module()
    good_body = (FIXTURES / "rest-klines-page.json").read_bytes()
    transport = _ScriptedTransport(
        _response(429, b'{"code":-1003,"msg":"rate limited"}'),
        _response(503, b'{"msg":"unavailable"}'),
        _response(200, good_body),
    )
    sleeps: list[float] = []

    result = provider.fetch_rest_page(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time="1735689600000",
        end_time="1735689900000",
        request=transport,
        retry_policy=provider.RetryPolicy(
            maximum_attempts=3,
            initial_backoff_seconds=1,
            multiplier=2,
        ),
        sleep=sleeps.append,
    )

    assert result.outcome is OutcomeCode.SUCCESS
    assert result.status is provider.RestPageStatus.SUCCESS
    assert result.rows[0][0] == 1735689600000
    assert [item.status for item in result.responses] == [429, 503, 200]
    assert [item.body for item in result.responses] == [
        b'{"code":-1003,"msg":"rate limited"}',
        b'{"msg":"unavailable"}',
        good_body,
    ]
    assert (
        result.responses[-1].body_sha256
        == __import__("hashlib").sha256(good_body).hexdigest()
    )
    assert [item.request_sequence for item in result.responses] == [1, 2, 3]
    assert sleeps == [1, 2]


def test_transport_boundary_captures_canonical_retrieval_time_for_every_attempt(
    tmp_path: Path,
) -> None:
    provider = _module()
    acquisition = importlib.import_module("ntv4.validation.acquisition")
    good_body = (FIXTURES / "rest-klines-page.json").read_bytes()
    transport = _ScriptedTransport(
        _response(429, b'{"code":-1003}'),
        _response(200, good_body),
    )
    timestamps = iter(
        (
            "2026-01-02T00:00:00.000000001Z",
            "2026-01-02T00:00:00.000000002Z",
        )
    )

    result = provider.fetch_rest_page(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time="1735689600000",
        end_time="1735689900000",
        request=transport,
        retry_policy=provider.RetryPolicy(2, 0, 1),
        sleep=lambda _seconds: None,
        retrieval_clock=lambda: next(timestamps),
    )

    assert [response.retrieved_at_utc for response in result.responses] == [
        "2026-01-02T00:00:00.000000001Z",
        "2026-01-02T00:00:00.000000002Z",
    ]
    stored = provider._store_retained_response(
        acquisition.StagingArtifactStore(tmp_path),
        result.responses[-1],
        capability="rest",
    )
    assert stored.retrieved_at_utc == result.responses[-1].retrieved_at_utc


@pytest.mark.parametrize(
    ("case", "outcome"),
    (
        ("timeout", OutcomeCode.ACQUISITION_UNAVAILABLE),
        ("malformed", OutcomeCode.DATA_VALIDATION_FAILURE),
        ("client", OutcomeCode.ACQUISITION_UNAVAILABLE),
    ),
)
def test_terminal_timeout_malformed_and_client_errors_are_explicit_failures(
    case: str,
    outcome: OutcomeCode,
) -> None:
    provider = _module()
    if case == "timeout":
        steps: tuple[object, ...] = (TimeoutError("timeout"),) * 3
    elif case == "malformed":
        steps = (_response(200, b"not-json"),) * 3
    else:
        steps = (_response(400, b'{"code":-1}'),)
    transport = _ScriptedTransport(*steps)
    result = provider.fetch_rest_page(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time="1735689600000",
        end_time="1735689900000",
        request=transport,
        retry_policy=provider.RetryPolicy(3, 0, 1),
        sleep=lambda _seconds: None,
    )
    assert result.status is provider.RestPageStatus.FAILURE
    assert result.outcome is outcome
    assert result.rows == ()


def test_empty_success_is_no_data_with_exact_request_and_header_evidence() -> None:
    provider = _module()
    transport = _ScriptedTransport(_response(200, b"[]"))
    result = provider.fetch_rest_page(
        provider_symbol="BTCUSDT",
        provider_interval="1h",
        start_time="1735689600000",
        end_time="1735693200000",
        request=transport,
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )

    assert result.status is provider.RestPageStatus.NO_DATA_WITH_EVIDENCE
    assert result.outcome is OutcomeCode.SUCCESS
    evidence = result.responses[0]
    assert evidence.request_url == "https://api.binance.com/api/v3/klines"
    assert evidence.query_parameters == (
        ("endTime", "1735693199999"),
        ("interval", "1h"),
        ("limit", "1000"),
        ("startTime", "1735689600000"),
        ("symbol", "BTCUSDT"),
    )
    assert evidence.content_type == "application/json"
    assert evidence.date == "Thu, 01 Jan 2026 00:00:00 GMT"
    assert evidence.etag == '"fixture"'


def test_redirected_rest_response_is_never_accepted() -> None:
    provider = _module()
    result = provider.fetch_rest_page(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time="1735689600000",
        end_time="1735689900000",
        request=_ScriptedTransport(
            _response(
                200,
                b"[]",
                final_url="https://example.invalid/api/v3/klines",
            )
        ),
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )
    assert result.status is provider.RestPageStatus.FAILURE
    assert result.outcome is OutcomeCode.SOURCE_ARTIFACT_MISMATCH


def test_rest_range_paginates_1001_slots_with_progress_and_page_provenance() -> None:
    provider = _module()
    start_ms = 1_735_689_600_000
    duration_ms = 300_000
    all_rows = [
        [
            start_ms + (index * duration_ms),
            "100",
            "102",
            "99",
            "101",
            "3",
            start_ms + ((index + 1) * duration_ms) - 1,
            "0",
            1,
            "0",
            "0",
            "0",
        ]
        for index in range(1001)
    ]

    class PagingTransport:
        def __init__(self) -> None:
            self.calls: list[dict[str, str]] = []

        def __call__(self, url: str, params: dict[str, str]) -> object:
            self.calls.append(dict(params))
            cursor = int(params["startTime"])
            offset = (cursor - start_ms) // duration_ms
            page = all_rows[offset : offset + 1000]
            return provider.RawHttpResponse(
                final_url=url,
                status=200,
                headers={"Content-Type": "application/json"},
                body=json.dumps(page, separators=(",", ":")).encode(),
            )

    transport = PagingTransport()
    result = provider.fetch_rest_range(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time=str(start_ms),
        end_time=str(start_ms + (1001 * duration_ms)),
        duration_ms=duration_ms,
        request=transport,
        retry_policy=provider.RetryPolicy(2, 0, 1),
        sleep=lambda _seconds: None,
    )

    assert result.outcome is OutcomeCode.SUCCESS
    assert len(result.rows) == 1001
    assert [call["startTime"] for call in transport.calls] == [
        str(start_ms),
        str(start_ms + (1000 * duration_ms)),
    ]
    assert [page.request_sequence for page in result.pages] == [1, 2]
    assert result.pages[0].row_count == 1000
    assert result.pages[0].first_open_ms == str(start_ms)
    assert result.pages[0].last_open_ms == str(start_ms + (999 * duration_ms))
    assert result.pages[1].row_count == 1
    assert result.pages[1].response.body == result.responses[1].body


def test_rest_range_rejects_nonprogressing_page_cursor() -> None:
    provider = _module()
    row = (FIXTURES / "rest-klines-page.json").read_bytes()
    transport = _ScriptedTransport(
        _response(200, row),
        _response(200, row),
    )
    result = provider.fetch_rest_range(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time="1735689600000",
        end_time="1736289900000",
        duration_ms=300_000,
        request=transport,
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )
    assert result.outcome is OutcomeCode.DATA_VALIDATION_FAILURE
    assert any("progress" in error or "cursor" in error for error in result.errors)


def test_first_public_bar_query_retains_prelisting_evidence() -> None:
    provider = _module()
    body = (FIXTURES / "rest-klines-page.json").read_bytes()
    transport = _ScriptedTransport(_response(200, body))
    result = provider.fetch_first_public_bar(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        request=transport,
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )

    assert result.outcome is OutcomeCode.SUCCESS
    assert result.evidence.first_public_open_ns == "1735689600000000000"
    assert (
        result.evidence.response_sha256
        == __import__("hashlib").sha256(body).hexdigest()
    )
    assert result.response.body == body
    assert transport.calls[0][1] == {
        "symbol": "BTCUSDT",
        "interval": "5m",
        "startTime": "0",
        "limit": "1",
    }


def test_first_public_bar_retry_retains_every_raw_response() -> None:
    provider = _module()
    body = (FIXTURES / "rest-klines-page.json").read_bytes()
    transport = _ScriptedTransport(
        _response(429, b'{"code":-1003}'),
        _response(200, body),
    )
    result = provider.fetch_first_public_bar(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        request=transport,
        retry_policy=provider.RetryPolicy(2, 0, 1),
        sleep=lambda _seconds: None,
    )

    assert [response.body for response in result.responses] == [
        b'{"code":-1003}',
        body,
    ]
    assert result.response is result.responses[-1]


def test_first_public_result_rejects_evidence_not_bound_to_retained_response() -> None:
    provider = _module()
    body = b"[]"
    retained = provider.RetainedHttpResponse(
        request_url=provider.BINANCE_SPOT_KLINES,
        query_parameters=(),
        request_sequence=1,
        final_url=provider.BINANCE_SPOT_KLINES,
        status=200,
        content_type="application/json",
        date=None,
        etag=None,
        body=body,
        body_sha256=__import__("hashlib").sha256(body).hexdigest(),
    )

    with pytest.raises(ValueError, match="evidence|response|hash|binding"):
        provider.FirstPublicBarResult(
            OutcomeCode.SUCCESS,
            provider.FirstPublicBarEvidence(
                "1735689600000000000",
                "a" * 64,
            ),
            (retained,),
            (),
        )


def test_rest_range_uses_inclusive_endpoint_end_and_filters_boundary_row() -> None:
    provider = _module()
    start = 1_735_689_600_000
    duration = 300_000
    end = start + duration
    rows = [
        [
            start,
            "100",
            "102",
            "99",
            "101",
            "3",
            end - 1,
            "0",
            1,
            "0",
            "0",
            "0",
        ],
        [
            end,
            "101",
            "103",
            "100",
            "102",
            "4",
            end + duration - 1,
            "0",
            1,
            "0",
            "0",
            "0",
        ],
    ]
    body = json.dumps(rows, separators=(",", ":")).encode()
    transport = _ScriptedTransport(_response(200, body))

    result = provider.fetch_rest_range(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time=str(start),
        end_time=str(end),
        duration_ms=duration,
        request=transport,
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )

    assert result.outcome is OutcomeCode.SUCCESS
    assert [row[0] for row in result.rows] == [start]
    assert transport.calls == [
        (
            provider.BINANCE_SPOT_KLINES,
            {
                "symbol": "BTCUSDT",
                "interval": "5m",
                "startTime": str(start),
                "endTime": str(end - 1),
                "limit": "1000",
            },
        )
    ]
    assert result.responses[0].body == body
    assert result.pages[0].row_count == 1


@pytest.mark.parametrize(
    "row",
    (
        [
            1_735_689_600_001,
            "100",
            "102",
            "99",
            "101",
            "3",
            1_735_689_900_000,
            "0",
            1,
            "0",
            "0",
            "0",
        ],
        [
            1_735_689_600_000,
            "100",
            "102",
            "99",
            "101",
            "3",
            1_735_689_900_000,
            "0",
            1,
            "0",
            "0",
            "0",
        ],
        [
            1_735_689_600_000,
            100,
            "102",
            "99",
            "101",
            "3",
            1_735_689_899_999,
            "0",
            1,
            "0",
            "0",
            "0",
        ],
        [
            1_735_689_600_000,
            "100",
            "99",
            "98",
            "101",
            "3",
            1_735_689_899_999,
            "0",
            1,
            "0",
            "0",
            "0",
        ],
        [
            1_735_689_600_000,
            "100",
            "102",
            "99",
            "101",
            "3",
            1_735_689_899_999,
            "0",
            1,
            "0",
            "0",
        ],
    ),
)
def test_first_public_bar_requires_exact_aligned_valid_kline(row: list[object]) -> None:
    provider = _module()
    transport = _ScriptedTransport(
        _response(200, json.dumps([row], separators=(",", ":")).encode())
    )

    result = provider.fetch_first_public_bar(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        request=transport,
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )

    assert result.outcome is OutcomeCode.DATA_VALIDATION_FAILURE
    assert result.evidence is None


def test_rest_response_is_snapshotted_once_before_retention_and_parsing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _module()
    original_body = (FIXTURES / "rest-klines-page.json").read_bytes()
    original_retain = provider._retain_response

    def retain_then_mutate(
        request_url: str,
        query_parameters: tuple[tuple[str, str], ...],
        sequence: int,
        response: object,
    ) -> object:
        retained = original_retain(
            request_url,
            query_parameters,
            sequence,
            response,
        )
        object.__setattr__(response, "body", b"not-json")
        object.__setattr__(response, "status", 503)
        return retained

    monkeypatch.setattr(provider, "_retain_response", retain_then_mutate)
    result = provider.fetch_rest_page(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time="1735689600000",
        end_time="1735689900000",
        request=_ScriptedTransport(_response(200, original_body)),
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )

    assert result.outcome is OutcomeCode.SUCCESS
    assert result.rows[0][0] == 1_735_689_600_000
    assert result.responses[0].body == original_body
    assert result.responses[0].status == 200


def test_strict_rest_retry_uses_shared_backoff_primitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _module()
    calls: list[tuple[int, int, int, int]] = []
    original = binance_public.retry_backoff_seconds

    def recording(
        attempt: int,
        *,
        maximum_attempts: int,
        initial_backoff_seconds: int,
        multiplier: int,
    ) -> int | None:
        calls.append(
            (
                attempt,
                maximum_attempts,
                initial_backoff_seconds,
                multiplier,
            )
        )
        return original(
            attempt,
            maximum_attempts=maximum_attempts,
            initial_backoff_seconds=initial_backoff_seconds,
            multiplier=multiplier,
        )

    monkeypatch.setattr(binance_public, "retry_backoff_seconds", recording)
    transport = _ScriptedTransport(
        _response(429, b'{"code":-1003}'),
        _response(200, (FIXTURES / "rest-klines-page.json").read_bytes()),
    )
    result = provider.fetch_rest_page(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time="1735689600000",
        end_time="1735689900000",
        request=transport,
        retry_policy=provider.RetryPolicy(2, 1, 2),
        sleep=lambda _seconds: None,
    )

    assert result.outcome is OutcomeCode.SUCCESS
    assert calls == [(1, 2, 1, 2)]


def test_strict_rest_range_uses_shared_fixed_duration_cursor_primitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _module()
    start = 1_735_689_600_000
    duration = 300_000
    calls: list[tuple[int, int, int]] = []
    original = binance_public.advance_kline_cursor

    def recording(
        current_cursor_ms: int,
        last_open_ms: int,
        *,
        step_ms: int,
    ) -> int | None:
        calls.append((current_cursor_ms, last_open_ms, step_ms))
        return original(current_cursor_ms, last_open_ms, step_ms=step_ms)

    monkeypatch.setattr(binance_public, "advance_kline_cursor", recording)

    def request(url: str, params: dict[str, str]) -> object:
        opened = int(params["startTime"])
        row = [
            opened,
            "100",
            "102",
            "99",
            "101",
            "3",
            opened + duration - 1,
            "0",
            1,
            "0",
            "0",
            "0",
        ]
        return provider.RawHttpResponse(
            url,
            200,
            {"Content-Type": "application/json"},
            json.dumps([row], separators=(",", ":")).encode(),
        )

    result = provider.fetch_rest_range(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time=str(start),
        end_time=str(start + (2 * duration)),
        duration_ms=duration,
        request=request,
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )

    assert result.outcome is OutcomeCode.SUCCESS
    assert calls == [
        (start, start, duration),
        (start + duration, start + duration, duration),
    ]


@pytest.mark.parametrize(
    "mutation",
    ("empty-body", "unrelated-body", "wrong-query", "same-count-wrong-range"),
)
def test_rest_repair_reviewed_proof_rederives_query_pages_and_exact_slots(
    mutation: str,
) -> None:
    provider = _module()
    artifact = _single_page_repair()
    proof = provider.build_rest_repair_proof(artifact)
    provider.validate_rest_repair_proof(proof, artifact)

    if mutation == "empty-body":
        substituted = _repair_with_final_response(artifact, body=b"[]")
    elif mutation == "unrelated-body":
        substituted = _repair_with_final_response(
            artifact,
            body=b'[{"not":"a kline"}]',
        )
    elif mutation == "wrong-query":
        response = artifact.result.responses[-1]
        wrong_query = tuple(
            (key, "ETHUSDT" if key == "symbol" else value)
            for key, value in response.query_parameters
        )
        substituted = _repair_with_final_response(
            artifact,
            body=response.body,
            query_parameters=wrong_query,
        )
    else:
        row = json.loads(artifact.result.responses[-1].body)[0]
        row[0] += 300_000
        row[6] += 300_000
        substituted = _repair_with_final_response(
            artifact,
            body=json.dumps([row], separators=(",", ":")).encode(),
        )

    with pytest.raises(ValueError, match="proof|query|response|slot|range|row"):
        provider.validate_rest_repair_proof(proof, substituted)


@pytest.mark.parametrize(
    "mutation",
    ("empty-body", "unrelated-body", "wrong-query", "wrong-first-open"),
)
def test_first_public_reviewed_proof_rederives_semantics_from_retained_body(
    mutation: str,
) -> None:
    provider = _module()
    body = (FIXTURES / "rest-klines-page.json").read_bytes()
    result = provider.fetch_first_public_bar(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        request=_ScriptedTransport(_response(200, body)),
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )
    proof = provider.build_first_public_bar_proof(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        result=result,
    )
    provider.validate_first_public_bar_proof(
        proof,
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        result=result,
    )

    response = result.responses[-1]
    if mutation == "empty-body":
        replacement_body = b"[]"
        replacement_query = response.query_parameters
    elif mutation == "unrelated-body":
        replacement_body = b'[{"not":"a kline"}]'
        replacement_query = response.query_parameters
    elif mutation == "wrong-query":
        replacement_body = response.body
        replacement_query = tuple(
            (key, "ETHUSDT" if key == "symbol" else value)
            for key, value in response.query_parameters
        )
    else:
        row = json.loads(response.body)[0]
        row[0] += 300_000
        row[6] += 300_000
        replacement_body = json.dumps([row], separators=(",", ":")).encode()
        replacement_query = response.query_parameters
    replacement = replace(
        response,
        body=replacement_body,
        body_sha256=hashlib.sha256(replacement_body).hexdigest(),
        query_parameters=replacement_query,
    )
    replacement_evidence = replace(
        result.evidence,
        response_sha256=replacement.body_sha256,
    )
    substituted = replace(
        result,
        evidence=replacement_evidence,
        responses=result.responses[:-1] + (replacement,),
    )

    with pytest.raises(ValueError, match="proof|query|response|first|row"):
        provider.validate_first_public_bar_proof(
            proof,
            provider_symbol="BTCUSDT",
            provider_interval="5m",
            result=substituted,
        )


def test_rest_response_body_cap_rejects_before_retention_or_parse() -> None:
    provider = _module()
    oversized = b"[" + (b" " * provider.MAX_REST_RESPONSE_BYTES) + b"]"
    result = provider.fetch_rest_page(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time="1735689600000",
        end_time="1735689900000",
        request=_ScriptedTransport(_response(200, oversized)),
        retry_policy=provider.RetryPolicy(1, 0, 1),
        sleep=lambda _seconds: None,
    )

    assert result.status is provider.RestPageStatus.FAILURE
    assert result.outcome is OutcomeCode.DATA_VALIDATION_FAILURE
    assert result.responses == ()
    assert any("resource" in error or "size" in error for error in result.errors)

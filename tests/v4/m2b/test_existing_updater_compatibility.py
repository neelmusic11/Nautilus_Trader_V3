from __future__ import annotations

import importlib.util
import inspect
import json
import os
import shutil
import subprocess
import sys
import urllib.error
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from ntv4.marketdata import binance_public


REPO_ROOT = Path(__file__).resolve().parents[3]
UPDATER_PATH = (
    REPO_ROOT / "ops" / "binance-data-updater" / "scripts" / "binance_fetcher.py"
)


def _load_updater() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "m2b_existing_binance_fetcher",
        UPDATER_PATH,
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _kline(
    ts_ms: int,
    open_px: str,
    high_px: str,
    low_px: str,
    close_px: str,
    volume: str,
) -> list[Any]:
    return [
        ts_ms,
        open_px,
        high_px,
        low_px,
        close_px,
        volume,
        ts_ms + 899_999,
        "123.45",
        7,
        "4.5",
        "67.89",
        "0",
    ]


def _exact_bytes(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


class _ScriptedJson:
    def __init__(self, *values: Any) -> None:
        self._values = list(values)
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, params: dict[str, str] | None = None) -> Any:
        self.calls.append((url, dict(params or {})))
        return self._values.pop(0)


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_exc: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._body


class _RecordingLogger:
    def __init__(self, label: str, events: list[str]) -> None:
        self._label = label
        self._events = events

    def debug(self, *_args: object) -> None:
        self._events.append(f"log:{self._label}")


def _scrubbed_python_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    return env


@pytest.mark.parametrize(
    "command",
    (
        [
            sys.executable,
            "-S",
            "-c",
            (
                "from pathlib import Path; import binance_fetcher; "
                "expected = Path.cwd().parents[2] / 'ntv4' / 'marketdata' "
                "/ 'binance_public.py'; "
                "actual = Path(binance_fetcher._binance_public.__file__); "
                "assert actual.resolve() == expected.resolve(), (actual, expected)"
            ),
        ],
        [sys.executable, "-S", UPDATER_PATH.name],
    ),
)
def test_updater_imports_and_runs_from_scripts_with_pythonpath_scrubbed(
    command: list[str],
) -> None:
    result = subprocess.run(
        command,
        cwd=UPDATER_PATH.parent,
        env=_scrubbed_python_env(),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_updater_bootstrap_supports_the_container_app_layout(tmp_path: Path) -> None:
    app = tmp_path / "app"
    scripts = app / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(UPDATER_PATH, scripts / UPDATER_PATH.name)
    shutil.copytree(REPO_ROOT / "ntv4", app / "ntv4")

    result = subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            (
                "from pathlib import Path; import binance_fetcher; "
                "actual = Path(binance_fetcher._binance_public.__file__); "
                "expected = Path.cwd().parent / 'ntv4' / 'marketdata' "
                "/ 'binance_public.py'; "
                "assert actual.resolve() == expected.resolve(), (actual, expected)"
            ),
        ],
        cwd=scripts,
        env=_scrubbed_python_env(),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_existing_callable_signatures_and_defaults_are_unchanged() -> None:
    updater = _load_updater()

    assert str(inspect.signature(updater._bar_is_final)) == (
        "(ts_ms: 'int', tf_ms: 'int', now_ms: 'int') -> 'bool'"
    )
    assert str(inspect.signature(updater._get_json)) == (
        "(url: 'str', params: 'dict | None' = None, timeout: 'int' = 15, "
        "retries: 'int' = 3) -> 'Any'"
    )
    assert str(inspect.signature(updater.discover_binance_spot)) == (
        "() -> 'list[tuple[str, str]]'"
    )
    assert str(inspect.signature(updater.resolve_binance_symbol)) == (
        "(db_sym: 'str', known_pairs: 'list[tuple[str, str]]') -> 'str | None'"
    )
    assert str(inspect.signature(updater.fetch_binance_candles)) == (
        "(binance_symbol: 'str', timeframe: 'str', since_ms: 'int', *, "
        "futures: 'bool' = True, limit: 'int' = 1000, sleep_s: 'float' = 0.12) "
        "-> 'list[tuple[int, float, float, float, float, float]]'"
    )


def test_existing_spot_discovery_and_resolution_are_byte_equivalent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()
    exchange_info = {
        "symbols": [
            {
                "symbol": "ZETAUSDT",
                "status": "TRADING",
                "baseAsset": "ZETA",
                "quoteAsset": "USDT",
                "isSpotTradingAllowed": True,
            },
            {
                "symbol": "1000ALPHAUSDT",
                "status": "TRADING",
                "baseAsset": "1000ALPHA",
                "quoteAsset": "USDT",
                "isSpotTradingAllowed": True,
            },
            {
                "symbol": "ALPHAUSDT",
                "status": "TRADING",
                "baseAsset": "ALPHA",
                "quoteAsset": "USDT",
                "isSpotTradingAllowed": True,
            },
        ]
    }
    scripted = _ScriptedJson(exchange_info)
    monkeypatch.setattr(updater, "_get_json", scripted)

    pairs = updater.discover_binance_spot()

    assert _exact_bytes(pairs) == (
        b'[["ALPHA","1000ALPHAUSDT"],["ZETA","ZETAUSDT"]]'
    )
    assert scripted.calls == [(updater._BINANCE_SPOT_INFO, {})]
    assert updater.resolve_binance_symbol("ALPHA", pairs) == "1000ALPHAUSDT"
    assert updater.resolve_binance_symbol("alpha", pairs) is None
    assert updater.resolve_binance_symbol("MISSING", pairs) is None


def test_existing_candle_wrapper_preserves_requests_timing_and_output_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()
    page_one = [
        _kline(0, "9", "10", "8", "9.5", "1"),
        _kline(900_000, "1", "2", "0.5", "1.5", "10"),
        _kline(1_700_000, "3", "0", "2", "2.5", "11"),
    ]
    page_two = [
        _kline(1_800_000, "2", "3", "1", "2.5", "20"),
        _kline(2_700_000, "4", "5", "3", "4.5", "30"),
        _kline(3_600_000, "6", "7", "5", "6.5", "40"),
    ]
    scripted = _ScriptedJson(page_one, page_two)
    sleeps: list[float] = []
    monkeypatch.setattr(updater, "_get_json", scripted)
    monkeypatch.setattr(updater.time, "time", lambda: 2_705.0)
    monkeypatch.setattr(updater.time, "sleep", sleeps.append)

    result = updater.fetch_binance_candles(
        "ALPHAUSDT",
        "15m",
        900_000,
        futures=False,
        limit=3,
        sleep_s=0.25,
    )

    expected = (
        b"[[900000,1.0,2.0,0.5,1.5,10.0],"
        b"[1800000,2.0,3.0,1.0,2.5,20.0]]"
    )
    assert _exact_bytes(result) == expected
    assert scripted.calls == [
        (
            updater._BINANCE_SPOT_KLINES,
            {
                "symbol": "ALPHAUSDT",
                "interval": "15m",
                "startTime": "900000",
                "limit": "3",
            },
        ),
        (
            updater._BINANCE_SPOT_KLINES,
            {
                "symbol": "ALPHAUSDT",
                "interval": "15m",
                "startTime": "1700001",
                "limit": "3",
            },
        ),
    ]
    assert sleeps == [0.25, 0.25]


def test_existing_progress_guard_remains_nonadvancing_and_nonsleeping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()
    scripted = _ScriptedJson(
        [_kline(900_000, "1", "2", "0.5", "1.5", "10")]
    )
    sleeps: list[float] = []
    monkeypatch.setattr(updater, "_get_json", scripted)
    monkeypatch.setattr(updater.time, "time", lambda: 10_000.0)
    monkeypatch.setattr(updater.time, "sleep", sleeps.append)

    result = updater.fetch_binance_candles(
        "ALPHAUSDT",
        "15m",
        900_000,
        futures=False,
        limit=1,
    )

    assert _exact_bytes(result) == b"[[900000,1.0,2.0,0.5,1.5,10.0]]"
    assert len(scripted.calls) == 1
    assert sleeps == []


def test_existing_get_json_keeps_retry_injection_and_terminal_error_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()
    first = urllib.error.URLError("first")
    terminal = OSError("terminal")
    steps: list[bytes | BaseException] = [first, terminal]
    calls: list[tuple[str, str | None, int]] = []
    sleeps: list[int] = []

    def scripted_urlopen(request, *, timeout):
        calls.append(
            (request.full_url, request.get_header("User-agent"), timeout)
        )
        step = steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return _FakeResponse(step)

    monkeypatch.setattr(updater.urllib.request, "urlopen", scripted_urlopen)
    monkeypatch.setattr(updater.time, "sleep", sleeps.append)

    with pytest.raises(OSError) as raised:
        updater._get_json(
            "https://public.example.test/data",
            {"symbol": "ALPHA/BETA", "omit": None},
            timeout=7,
            retries=2,
        )

    assert raised.value is terminal
    assert calls == [
        (
            "https://public.example.test/data?symbol=ALPHA%2FBETA",
            "NautilusDataFetcher/1.0",
            7,
        ),
        (
            "https://public.example.test/data?symbol=ALPHA%2FBETA",
            "NautilusDataFetcher/1.0",
            7,
        ),
    ]
    assert sleeps == [3]


def test_existing_get_json_resolves_transport_log_and_sleep_each_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()
    events: list[str] = []
    first_logger = _RecordingLogger("first", events)
    second_logger = _RecordingLogger("second", events)

    def first_urlopen(_request, *, timeout):
        assert timeout == 7
        events.append("open:first")
        raise urllib.error.URLError("first")

    def second_urlopen(_request, *, timeout):
        assert timeout == 7
        events.append("open:second")
        raise TimeoutError("second")

    def final_urlopen(_request, *, timeout):
        assert timeout == 7
        events.append("open:final")
        return _FakeResponse(b'{"ok":true}')

    def first_sleep(delay: float) -> None:
        events.append(f"sleep:first:{delay:g}")
        monkeypatch.setattr(updater.urllib.request, "urlopen", second_urlopen)
        monkeypatch.setattr(updater, "log", second_logger)
        monkeypatch.setattr(updater.time, "sleep", second_sleep)

    def second_sleep(delay: float) -> None:
        events.append(f"sleep:second:{delay:g}")
        monkeypatch.setattr(updater.urllib.request, "urlopen", final_urlopen)

    monkeypatch.setattr(updater.urllib.request, "urlopen", first_urlopen)
    monkeypatch.setattr(updater, "log", first_logger)
    monkeypatch.setattr(updater.time, "sleep", first_sleep)

    assert updater._get_json(
        "https://public.example.test/data",
        timeout=7,
        retries=3,
    ) == {"ok": True}
    assert events == [
        "open:first",
        "log:first",
        "sleep:first:3",
        "open:second",
        "log:second",
        "sleep:second:9",
        "open:final",
    ]


def test_existing_candle_fetch_resolves_getter_after_each_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()
    calls: list[str] = []
    first_page = [_kline(300_000, "1", "2", "0.5", "1.5", "10")]

    def second_getter(_url: str, params: dict | None = None) -> list[Any]:
        calls.append("second")
        return []

    def first_getter(_url: str, params: dict | None = None) -> list[Any]:
        calls.append("first")
        monkeypatch.setattr(updater, "_get_json", second_getter)
        return first_page

    monkeypatch.setattr(updater, "_get_json", first_getter)
    monkeypatch.setattr(updater.time, "time", lambda: 1_000.0)
    monkeypatch.setattr(updater.time, "sleep", lambda _delay: None)

    result = updater.fetch_binance_candles(
        "ALPHAUSDT",
        "5m",
        1,
        futures=False,
        limit=1,
    )

    assert result == [(300_000, 1.0, 2.0, 0.5, 1.5, 10.0)]
    assert calls == ["first", "second"]


def test_existing_candle_fetch_resolves_sleep_after_each_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()
    transport = _ScriptedJson(
        [_kline(300_000, "1", "2", "0.5", "1.5", "10")],
        [_kline(600_000, "2", "3", "1.5", "2.5", "20")],
        [],
    )
    sleeps: list[str] = []

    def second_sleep(delay: float) -> None:
        sleeps.append(f"second:{delay:g}")

    def first_sleep(delay: float) -> None:
        sleeps.append(f"first:{delay:g}")
        monkeypatch.setattr(updater.time, "sleep", second_sleep)

    monkeypatch.setattr(updater, "_get_json", transport)
    monkeypatch.setattr(updater.time, "time", lambda: 1_000.0)
    monkeypatch.setattr(updater.time, "sleep", first_sleep)

    result = updater.fetch_binance_candles(
        "ALPHAUSDT",
        "5m",
        1,
        futures=False,
        limit=1,
        sleep_s=0.25,
    )

    assert result == [
        (300_000, 1.0, 2.0, 0.5, 1.5, 10.0),
        (600_000, 2.0, 3.0, 1.5, 2.5, 20.0),
    ]
    assert sleeps == ["first:0.25", "second:0.25"]


def test_existing_candle_fetch_resolves_finality_for_each_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()
    calls: list[str] = []
    transport = _ScriptedJson(
        [
            _kline(300_000, "1", "2", "0.5", "1.5", "10"),
            _kline(600_000, "2", "3", "1.5", "2.5", "20"),
        ]
    )

    def second_finality(_ts_ms: int, _tf_ms: int, _now_ms: int) -> bool:
        calls.append("second")
        return False

    def first_finality(_ts_ms: int, _tf_ms: int, _now_ms: int) -> bool:
        calls.append("first")
        monkeypatch.setattr(updater, "_bar_is_final", second_finality)
        return True

    monkeypatch.setattr(updater, "_get_json", transport)
    monkeypatch.setattr(updater, "_bar_is_final", first_finality)
    monkeypatch.setattr(updater.time, "time", lambda: 1_000.0)

    result = updater.fetch_binance_candles(
        "ALPHAUSDT",
        "5m",
        1,
        futures=False,
        limit=10,
    )

    assert result == [(300_000, 1.0, 2.0, 0.5, 1.5, 10.0)]
    assert calls == ["first", "second"]


def test_updater_contains_no_duplicated_normalization_fallback() -> None:
    source = UPDATER_PATH.read_text()

    assert "def normalize_binance_base" not in source


def test_spot_wrapper_passes_a_deferred_normalizer_for_pre_call_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()
    calls: list[dict[str, Any]] = []

    def discover_spy(**kwargs: Any) -> list[tuple[str, str]]:
        calls.append(kwargs)
        return []

    monkeypatch.setattr(
        updater._binance_public,
        "discover_binance_spot",
        discover_spy,
    )

    assert updater.discover_binance_spot() == []
    default_normalizer = calls[-1]["normalize_base"]
    assert callable(default_normalizer)
    assert default_normalizer("1000ALPHA") == "ALPHA"

    def override(base: str) -> str:
        return f"OVERRIDE-{base}"

    monkeypatch.setattr(updater, "normalize_binance_base", override)

    assert updater.discover_binance_spot() == []
    deferred_normalizer = calls[-1]["normalize_base"]
    assert deferred_normalizer is not override
    assert deferred_normalizer("ALPHA") == "OVERRIDE-ALPHA"

    def rebound(base: str) -> str:
        return f"REBOUND-{base}"

    monkeypatch.setattr(updater, "normalize_binance_base", rebound)
    assert deferred_normalizer("BETA") == "REBOUND-BETA"


def test_spot_wrapper_resolves_normalizer_rebound_by_getter_per_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()

    class NormalizedSymbol(str):
        pass

    normalized = NormalizedSymbol("LATE-ALPHA")
    normalization_calls: list[str] = []

    def rebound(base: str) -> str:
        normalization_calls.append(base)
        return normalized

    def get_json(_url: str, params: dict | None = None) -> dict[str, Any]:
        monkeypatch.setattr(updater, "normalize_binance_base", rebound)
        return {
            "symbols": [
                {
                    "symbol": "ALPHAUSDT",
                    "status": "TRADING",
                    "baseAsset": "ALPHA",
                    "quoteAsset": "USDT",
                    "isSpotTradingAllowed": True,
                }
            ]
        }

    monkeypatch.setattr(updater, "_get_json", get_json)

    pairs = updater.discover_binance_spot()

    assert pairs == [("LATE-ALPHA", "ALPHAUSDT")]
    assert pairs[0][0] is normalized
    assert normalization_calls == ["ALPHA"]


def test_spot_wrapper_preserves_rebound_normalizer_exception_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updater = _load_updater()
    terminal = RuntimeError("normalization failed")

    def rebound(_base: str) -> str:
        raise terminal

    def get_json(_url: str, params: dict | None = None) -> dict[str, Any]:
        monkeypatch.setattr(updater, "normalize_binance_base", rebound)
        return {
            "symbols": [
                {
                    "symbol": "ALPHAUSDT",
                    "status": "TRADING",
                    "baseAsset": "ALPHA",
                    "quoteAsset": "USDT",
                    "isSpotTradingAllowed": True,
                }
            ]
        }

    monkeypatch.setattr(updater, "_get_json", get_json)

    with pytest.raises(RuntimeError) as raised:
        updater.discover_binance_spot()

    assert raised.value is terminal


def test_existing_unknown_timeframe_error_is_unchanged() -> None:
    updater = _load_updater()

    with pytest.raises(ValueError, match=r"^Unknown timeframe: unknown$"):
        updater.fetch_binance_candles(
            "ALPHAUSDT",
            "unknown",
            0,
            futures=False,
        )


def test_existing_settle_buffer_and_constants_equal_the_shared_client() -> None:
    updater = _load_updater()

    assert updater.TF_MS == binance_public.TIMEFRAME_MS
    assert updater.SETTLE_BUFFER_MS == binance_public.SETTLE_BUFFER_MS
    for now_ms in (1_804_999, 1_805_000, 2_700_001):
        assert updater._bar_is_final(900_000, 900_000, now_ms) is (
            binance_public.bar_is_final(900_000, 900_000, now_ms)
        )

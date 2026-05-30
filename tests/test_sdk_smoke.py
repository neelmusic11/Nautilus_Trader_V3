"""
test_sdk_smoke.py — smoke tests for the Python SDK client.

OBSOLETE — see module-level skip below.

These tests were written against an operator-facing dashboard SDK class
named ``NTClient`` (with methods like ``ping``, ``list_strategies``,
``get_portfolio``). That class does not exist in the current codebase:
``nui/sdk/client.py`` exports ``NautilusUIClient``, which is the
strategy-runtime client (``register``, ``poll``, ``heartbeat``, …) with
a completely different surface area.

The 14 tests in this file therefore cannot run against the current API.
Until either the operator SDK class is re-introduced or the tests are
rewritten against ``NautilusUIClient``'s actual methods, the whole
module is skipped at import time so the pytest baseline stays clean.

If you came here because the test suite no longer needs to be skipped:
remove the ``pytest.skip(..., allow_module_level=True)`` call below AND
the ``NTClient`` imports below it — and run the suite against a live
stack started with ``./scripts/start.sh``.
"""

import os
import sys
import pytest

# Allow importing sdk from nui/sdk/
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nui", "sdk"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Module-level skip: the operator SDK class these tests target does not
# exist in the current codebase. See module docstring above.
pytest.skip(
    "obsolete API: nui/sdk/client.py exports NautilusUIClient (strategy "
    "runtime client) with different methods than the NTClient operator "
    "SDK these tests target. Rewrite required before re-enabling.",
    allow_module_level=True,
)

BASE_URL = os.environ.get("NT_V3_URL", "http://localhost:8095")
PASSWORD = os.environ.get("NT_V3_PASSWORD", "")

if not PASSWORD:
    secret_path = os.path.join(os.path.dirname(__file__), "..", "secrets",
                               "nautilus_ui_password.secret")
    if os.path.exists(secret_path):
        with open(secret_path) as f:
            PASSWORD = f.read().strip()


def make_client():
    try:
        from nui.sdk.client import NTClient
    except ImportError:
        from client import NTClient
    return NTClient(base_url=BASE_URL, password=PASSWORD)


@pytest.fixture(scope="module")
def client():
    if not PASSWORD:
        pytest.skip("NT_V3_PASSWORD not set and secrets/nautilus_ui_password.secret not found")
    return make_client()


class TestSDKBasic:
    def test_ping(self, client):
        result = client.ping()
        assert result["status"] == "ok"

    def test_list_strategies(self, client):
        strategies = client.list_strategies()
        assert isinstance(strategies, list)

    def test_get_portfolio(self, client):
        portfolio = client.get_portfolio()
        assert isinstance(portfolio, dict)

    def test_get_health(self, client):
        health = client.get_health()
        assert health["manager"] == "healthy"

    def test_get_system_stats(self, client):
        stats = client.get_system_stats()
        assert "cpu_pct" in stats
        assert "mem_pct" in stats

    def test_get_comparison(self, client):
        result = client.get_comparison()
        assert isinstance(result, (list, dict))

    def test_list_orphans(self, client):
        orphans = client.list_orphans()
        assert isinstance(orphans, list)


class TestSDKStrategyOps:
    """Tests that require at least one registered strategy."""

    @pytest.fixture(scope="class")
    def first_sid(self, client):
        strategies = client.list_strategies()
        if not strategies:
            pytest.skip("No strategies registered — start a strategy first")
        return strategies[0]["sid"]

    def test_get_strategy(self, client, first_sid):
        detail = client.get_strategy(first_sid)
        assert detail is not None
        assert "sid" in detail or "state" in detail

    def test_get_trades(self, client, first_sid):
        trades = client.get_trades(first_sid)
        assert isinstance(trades, list)

    def test_get_health_strategy(self, client, first_sid):
        health = client.get_health_strategy(first_sid)
        assert isinstance(health, dict)

    def test_get_daily_pnl(self, client, first_sid):
        daily = client.get_daily_pnl(first_sid)
        assert isinstance(daily, list)

    def test_get_performance(self, client, first_sid):
        perf = client.get_performance(first_sid)
        assert isinstance(perf, dict)


class TestSDKAuth:
    def test_wrong_password_raises(self):
        if not PASSWORD:
            pytest.skip("password not available")
        try:
            from nui.sdk.client import NTClient, NTAuthError
        except ImportError:
            from client import NTClient, NTAuthError

        bad_client = NTClient(base_url=BASE_URL, password="wrong_password_xyz")
        with pytest.raises((NTAuthError, Exception)):
            bad_client.list_strategies()

    def test_token_auto_refresh(self, client):
        # Call something that requires auth — if token expired, SDK should refresh
        result = client.ping()
        assert result["status"] == "ok"

"""T-P1-03 — JTI session-revocation must fail CLOSED (with bounded grace) under a
revocation-store (Redis) outage.

Behavioural, not source-grep: each test drives the real ``_require_authed``
dependency with a fake revocation client and asserts the ACCEPT/REJECT/503
decision. ``require_auth`` (JWT verification) is monkeypatched to a fixed
payload so these tests isolate the revocation-gate behaviour, which is the
surface T-P1-03 changes.

Threat closed (from the FINAL plan amendment): a token revoked while Redis is
UP, then Redis goes DOWN, must NOT be silently honoured for its full JWT
lifetime. Old code fell open (warning log + accept) on both a Redis error and
``_redis_revoke is None``; new code allows only within a monotonic-elapsed grace
window, then raises HTTP 503.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from nui.manager import manager


# ── fakes ──────────────────────────────────────────────────────────────── #

class _FakeRevokeUp:
    """Reachable revocation store. ``revoked`` is the set of revoked JTIs."""

    def __init__(self, revoked=()):
        self._revoked = set(revoked)

    def exists(self, key: str) -> int:
        return 1 if key.split(manager._REVOKE_PREFIX, 1)[-1] in self._revoked else 0


class _FakeRevokeDown:
    """Unreachable store — every call raises, like redis-py on a dead socket."""

    def exists(self, key: str):
        raise ConnectionError("revocation store unreachable")


@pytest.fixture(autouse=True)
def _reset_revocation_state(monkeypatch):
    """Isolate every test: fixed auth payload + clean degraded state."""
    monkeypatch.setattr(manager, "require_auth", lambda **kw: {"jti": "JTI-A", "sub": "op"})
    manager._revoke_degraded_since = None
    manager._revoke_healthy_since = None
    manager._revoke_degraded_alerted = False
    # Silence the operator-alert side effects (audit + SSE) so tests stay hermetic.
    monkeypatch.setattr(manager, "_write_audit_log_standalone", lambda *a, **k: None)
    monkeypatch.setattr(manager, "_broadcast_sse", lambda *a, **k: None)
    yield
    manager._revoke_degraded_since = None
    manager._revoke_healthy_since = None
    manager._revoke_degraded_alerted = False


def _call():
    return manager._require_authed(credentials=None, session_token=None)


# ── tests ──────────────────────────────────────────────────────────────── #

def test_revoked_jti_rejected_when_redis_up():
    """Store reachable + JTI revoked → 401, no fail-open."""
    manager._redis_revoke = _FakeRevokeUp(revoked={"JTI-A"})
    with pytest.raises(HTTPException) as ei:
        _call()
    assert ei.value.status_code == 401


def test_valid_jti_accepted_when_redis_up():
    manager._redis_revoke = _FakeRevokeUp(revoked=set())
    assert _call()["jti"] == "JTI-A"
    assert manager._revoke_degraded_since is None  # healthy path never arms grace


def test_grace_window_allows_and_arms_degraded():
    """First failure inside the grace window → request allowed but degraded armed."""
    manager._redis_revoke = _FakeRevokeDown()
    assert _call()["jti"] == "JTI-A"          # allowed within grace
    assert manager._revoke_degraded_since is not None
    assert manager._revoke_degraded_alerted is True


def test_redis_outage_beyond_grace_returns_503():
    """Sustained outage past the monotonic-elapsed grace window → fail closed (503)."""
    manager._redis_revoke = _FakeRevokeDown()
    _call()  # arm the window
    # Simulate the grace window having elapsed by back-dating the first-failure ts.
    manager._revoke_degraded_since -= (manager._REVOKE_GRACE_SECONDS + 5)
    with pytest.raises(HTTPException) as ei:
        _call()
    assert ei.value.status_code == 503


def test_redis_none_at_boot_not_permanent_bypass():
    """``_redis_revoke is None`` (Redis down at boot) must NOT be a silent forever
    bypass — it degrades and fails closed past the grace window."""
    manager._redis_revoke = None
    assert _call()["jti"] == "JTI-A"          # within grace
    assert manager._revoke_degraded_since is not None
    manager._revoke_degraded_since -= (manager._REVOKE_GRACE_SECONDS + 5)
    with pytest.raises(HTTPException) as ei:
        _call()
    assert ei.value.status_code == 503


def test_reachable_store_reenforces_revocation_during_grace():
    """A reachable store re-enforces revocation IMMEDIATELY (401), even while the
    fail-closed window is still armed (recovery not yet declared)."""
    manager._redis_revoke = _FakeRevokeDown()
    _call()  # arm degraded
    assert manager._revoke_degraded_since is not None
    manager._redis_revoke = _FakeRevokeUp(revoked={"JTI-A"})
    with pytest.raises(HTTPException) as ei:
        _call()
    assert ei.value.status_code == 401        # re-enforced on a reachable store, not fail-open


def test_flapping_success_does_not_reset_outage_clock():
    """R1 audit F1 regression: a single success during a FLAPPING outage must NOT
    reset the outage clock — otherwise a revoked token is honoured indefinitely."""
    manager._redis_revoke = _FakeRevokeDown()
    _call()  # arm; degraded_since = now
    # Push the outage start well past the grace window (long flapping outage).
    manager._revoke_degraded_since -= (manager._REVOKE_GRACE_SECONDS + 100)
    # An intervening SUCCESS must not clear or reset the window (streak << recovery).
    manager._redis_revoke = _FakeRevokeUp(revoked=set())
    _call()
    assert manager._revoke_degraded_since is not None, "success wrongly reset the outage clock"
    # The next failure must STILL fail closed — the window was not reset by the success.
    manager._redis_revoke = _FakeRevokeDown()
    with pytest.raises(HTTPException) as ei:
        _call()
    assert ei.value.status_code == 503


def test_sustained_recovery_clears_window():
    """The window clears only after a SUSTAINED healthy streak (>= recovery secs),
    not on the first success."""
    manager._redis_revoke = _FakeRevokeDown()
    _call()  # arm
    manager._redis_revoke = _FakeRevokeUp(revoked=set())
    _call()  # first success — starts the healthy streak, must NOT clear yet
    assert manager._revoke_degraded_since is not None
    assert manager._revoke_healthy_since is not None
    # Simulate the healthy streak lasting >= _REVOKE_RECOVERY_SECONDS.
    manager._revoke_healthy_since -= (manager._REVOKE_RECOVERY_SECONDS + 1)
    _call()  # sustained → clears
    assert manager._revoke_degraded_since is None
    assert manager._revoke_degraded_alerted is False


def test_redis_library_absent_fails_open_loud(monkeypatch):
    """R1 audit F3: redis LIBRARY absent (broken image) = fail-OPEN (distinct from
    store-down) — a missing wheel must not brick the dashboard. Not treated as an
    outage; no grace window armed."""
    monkeypatch.setattr(manager, "_REDIS_AVAILABLE", False)
    manager._redis_revoke = None
    assert _call()["jti"] == "JTI-A"          # fail-open, allowed
    assert manager._revoke_degraded_since is None  # NOT an outage — no fail-closed window


def test_no_jti_payload_skips_store():
    """A token with no jti never touches the revocation store (no false 503)."""
    manager._redis_revoke = _FakeRevokeDown()
    import nui.manager.manager as m
    m.require_auth = lambda **kw: {"sub": "op"}  # no jti
    try:
        assert _call() == {"sub": "op"}
        assert manager._revoke_degraded_since is None
    finally:
        m.require_auth = lambda **kw: {"jti": "JTI-A", "sub": "op"}

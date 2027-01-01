"""T-P1-06 — malformed SAFETY-class relay events are REJECTED (quarantined), not
warned-and-forwarded.

A control-integrity event on the fund-touching path (kill-switch, margin-critical)
that arrives missing a required key must NOT be handed to the formatter/sender —
a corrupted kill/margin alert could format or route wrongly. Instead the relay
writes a durable quarantine row (survives relay restart) and emits ONE operator
alert rendered from the event_type + missing keys ALONE (never from the absent
fields). Non-safety events keep the existing warn-and-continue behaviour.

Behavioural: drives the real ``Relay.on_event`` with the forward sentinel
(``formatter.format_event``) and the durable-write seam
(``commands_writer.write_quarantined_event``) stubbed, and asserts the
accept/quarantine decision — not source strings.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

_RELAY_DIR = Path(__file__).resolve().parents[1] / "ops" / "telegram-relay"
if str(_RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(_RELAY_DIR))

import relay as relay_mod                       # noqa: E402
import event_schema                             # noqa: E402
import formatter as formatter_mod               # noqa: E402
import commands_writer                          # noqa: E402


@pytest.fixture()
def router(monkeypatch):
    import dsn

    # Resolve neither host credentials nor a durable PG offset during construction.
    monkeypatch.setattr(relay_mod, "_read_secret", lambda *args: "")
    monkeypatch.setattr(dsn, "resolve_dsn_or_none", lambda role: None)
    monkeypatch.setattr(commands_writer, "read_update_offset", lambda: 0)
    r = relay_mod.Relay()
    # Forward sentinel: real forwarding runs format_event → send. If it is
    # called, the event was NOT quarantined.
    calls = {"format": [], "quarantine": [], "sent": [], "delivery": [], "evaluate": []}
    monkeypatch.setattr(commands_writer, "write_notification_log",
                        lambda **kw: calls["delivery"].append(kw))
    monkeypatch.setattr(relay_mod.auto_remediation, "evaluate_event",
                        lambda event, data, send: calls["evaluate"].append(event))
    monkeypatch.setattr(formatter_mod, "format_event",
                        lambda et, data: calls["format"].append((et, dict(data))) or "MSG")
    monkeypatch.setattr(commands_writer, "write_quarantined_event",
                        lambda **kw: calls["quarantine"].append(kw))
    # Give it a chat so the forward path would actually reach send if reached.
    monkeypatch.setattr(r._store, "load", lambda: 123456)
    monkeypatch.setattr(relay_mod.sender, "send_message",
                        lambda tok, cid, msg: calls["sent"].append(msg) or True)
    try:
        yield r, calls
    finally:
        r._executor.shutdown(wait=True)


def _run(coro):
    return asyncio.run(coro)


# ── SAFETY_EVENT_TYPES must be a real, enforceable set ─────────────────────── #

def test_safety_types_are_all_schema_backed():
    """A safety type with no _EVENT_REQUIRED_KEYS entry would make
    check_required_keys() return [] forever → reject-mode silently never fires."""
    assert event_schema.SAFETY_EVENT_TYPES
    for et in event_schema.SAFETY_EVENT_TYPES:
        assert et in event_schema._EVENT_REQUIRED_KEYS, (
            f"SAFETY type {et!r} has no required-keys entry — reject-mode would no-op"
        )


def test_circuit_breaker_excluded():
    """CIRCUIT_BREAKER legitimately ships without a top-level drawdown_pct (its
    risk_state trigger nests it under `data`); enforcing it would quarantine every
    real breaker alert. It must NOT be in the enforced set."""
    assert "CIRCUIT_BREAKER" not in event_schema.SAFETY_EVENT_TYPES


# ── behaviour ──────────────────────────────────────────────────────────────── #

def test_kill_event_missing_key_quarantined_not_forwarded(router):
    r, calls = router
    # KILL_SWITCH_TRIGGERED requires {strategy_id, reason, cooldown_s}; omit two.
    _run(r.on_event("KILL_SWITCH_TRIGGERED", {"strategy_id": "system"}))
    assert calls["quarantine"], "malformed kill event must be quarantined"
    q = calls["quarantine"][0]
    assert q["event_type"] == "KILL_SWITCH_TRIGGERED"
    assert set(q["missing_keys"]) == {"reason", "cooldown_s"}
    # format_event is the TRUE forward sentinel — it must not run.
    assert not calls["format"], "quarantined event must NOT be formatted/forwarded"
    assert not calls["delivery"] and not calls["evaluate"]
    # The operator IS alerted (a distinct quarantine alert, not the normal fmt).
    assert len(calls["sent"]) == 1
    alert = calls["sent"][0]
    assert "KILL_SWITCH_TRIGGERED" in alert
    assert "reason" in alert and "cooldown_s" in alert


def test_well_formed_kill_event_is_forwarded(router):
    r, calls = router
    _run(r.on_event("KILL_SWITCH_TRIGGERED",
                    {"strategy_id": "system", "reason": "dd", "cooldown_s": 600}))
    assert not calls["quarantine"], "well-formed safety event must not be quarantined"
    assert calls["format"], "well-formed event must be formatted/forwarded"
    assert [entry["state"] for entry in calls["delivery"]] == ["sent"]
    assert calls["evaluate"] == ["KILL_SWITCH_TRIGGERED"]


def test_margin_critical_missing_key_quarantined(router):
    r, calls = router
    # MARGIN_CRITICAL requires {strategy_id, margin_pct}; omit margin_pct.
    _run(r.on_event("MARGIN_CRITICAL", {"strategy_id": "s6"}))
    assert calls["quarantine"], "malformed MARGIN_CRITICAL must be quarantined"
    assert "margin_pct" in calls["quarantine"][0]["missing_keys"]
    assert not calls["format"]


def test_missing_only_strategy_id_still_quarantined(router):
    """R1 audit F3: a safety event missing ONLY strategy_id must still be
    quarantined — the on_event setdefault('strategy_id','system') must not mask
    the integrity check (it runs against the raw payload)."""
    r, calls = router
    # KILL with reason+cooldown_s present but strategy_id omitted entirely.
    _run(r.on_event("KILL_SWITCH_TRIGGERED", {"reason": "dd", "cooldown_s": 600}))
    assert calls["quarantine"], "strategy_id omission must not be masked by setdefault"
    assert "strategy_id" in calls["quarantine"][0]["missing_keys"]
    assert not calls["format"]


def test_quarantine_side_effects_are_throttled(router):
    """R1 audit F2: a broken producer looping malformed safety events must not
    flood — the durable row + alert are throttled per event_type, but EVERY event
    is still blocked from forwarding."""
    r, calls = router
    for _ in range(5):
        _run(r.on_event("KILL_SWITCH_TRIGGERED", {"strategy_id": "system"}))
    # Forward blocked every time...
    assert not calls["format"]
    # ...but the durable row + alert fired only once (throttled).
    assert len(calls["quarantine"]) == 1
    assert len(calls["sent"]) == 1


def test_distinct_defect_shape_still_surfaces(router):
    """R2 audit N1: the cooldown is keyed by (event_type, missing-shape), so a
    genuinely DISTINCT malformed shape still surfaces once within the window."""
    r, calls = router
    _run(r.on_event("KILL_SWITCH_TRIGGERED", {"strategy_id": "s", "reason": "x"}))       # missing cooldown_s
    _run(r.on_event("KILL_SWITCH_TRIGGERED", {"strategy_id": "s", "cooldown_s": 1}))     # missing reason (distinct)
    _run(r.on_event("KILL_SWITCH_TRIGGERED", {"strategy_id": "s", "reason": "y"}))       # dup of shape #1 → throttled
    shapes = {tuple(sorted(q["missing_keys"])) for q in calls["quarantine"]}
    assert shapes == {("cooldown_s",), ("reason",)}
    assert not calls["format"]


def test_info_event_missing_key_warns_and_passes(router):
    r, calls = router
    # RESTART requires {strategy_id, container}; omit container. Non-safety →
    # warn-and-continue: it must still be formatted/forwarded, never quarantined.
    _run(r.on_event("RESTART", {"strategy_id": "s6"}))
    assert not calls["quarantine"], "non-safety malformed event must not be quarantined"
    assert calls["format"], "non-safety event keeps warn-and-forward behaviour"


def test_quarantine_alert_rendered_from_type_and_missing_only(router, monkeypatch):
    """The operator alert must be derivable from event_type + missing keys alone —
    it must not depend on the absent fields (else a genuine kill alert is swallowed)."""
    r, calls = router
    sent_alerts = []
    monkeypatch.setattr(r, "_send_quarantine_alert",
                        lambda et, missing: sent_alerts.append((et, tuple(sorted(missing)))))
    _run(r.on_event("KILL_SWITCH_TRIGGERED", {"strategy_id": "system"}))
    assert sent_alerts == [("KILL_SWITCH_TRIGGERED", ("cooldown_s", "reason"))]


# ── durability (PG events table, not in-memory) ────────────────────────────── #

class _FakeCursor:
    def __init__(self, sink):
        self._sink = sink

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params):
        self._sink.append((sql, params))


class _FakeConn:
    def __init__(self, sink):
        self._sink = sink

    def cursor(self):
        return _FakeCursor(self._sink)


def test_quarantine_row_targets_durable_events_table(monkeypatch):
    """Durability-by-construction: the writer INSERTs into the unified PG `events`
    table under category 'quarantined_event' (survives a relay restart), not an
    in-memory buffer. Verified via a fake connection capturing the SQL + params."""
    import contextlib
    import json

    sink = []

    @contextlib.contextmanager
    def _fake_pg_conn():
        yield _FakeConn(sink)

    monkeypatch.setattr(commands_writer, "_pg_conn", _fake_pg_conn)
    commands_writer.write_quarantined_event(
        event_type="KILL_SWITCH_TRIGGERED",
        strategy_id="system",
        payload={"strategy_id": "system", "ts": 1.0},
        missing_keys=["reason", "cooldown_s"],
    )
    assert len(sink) == 1
    sql, params = sink[0]
    assert "INSERT INTO events" in sql
    assert "quarantined_event" in sql
    assert params[0] == "KILL_SWITCH_TRIGGERED"        # type
    assert params[1] == "system"                       # strategy_id
    body = json.loads(params[2])                        # payload JSONB
    assert body["missing_keys"] == ["cooldown_s", "reason"]


def test_quarantine_write_never_raises_on_pg_failure(monkeypatch):
    """A PG outage must NOT propagate — the forward-block + alert stand regardless."""
    import contextlib

    @contextlib.contextmanager
    def _boom():
        raise RuntimeError("pg down")
        yield  # pragma: no cover

    monkeypatch.setattr(commands_writer, "_pg_conn", _boom)
    # Must not raise.
    commands_writer.write_quarantined_event(
        event_type="MARGIN_CRITICAL", strategy_id="s6",
        payload={"strategy_id": "s6"}, missing_keys=["margin_pct"],
    )

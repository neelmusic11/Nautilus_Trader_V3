"""Behavioural tests for `ntv3 strategy validate` (B.1.T2.b).

These drive the real CLI entry point (`ntv3.cli.main`) and assert on exit
codes + operator-facing output — not on AST structure. A real production alias
(`s2-zvwap-strategy`) is used for the happy path so the full alias→overlay→
YAML→class resolution is exercised end-to-end; failure paths monkeypatch a
single check so the failure wiring is tested without fabricating a broken
strategy on disk.

Requires the NS strategies repo present at /home/neelesh/Nautilus_Strategies
(same assumption as the CI gates these tests share logic with).
"""
from __future__ import annotations

import pytest

from ntv3.cli import main
from ntv3.strategy import validate as validate_mod
from nui.sdk.strategy_checks import CheckResult

# A real production alias with all 6 checks currently green.
_GOOD_ALIAS = "s2-zvwap-strategy"


def test_validate_passing_alias_exits_zero(capsys):
    rc = main(["strategy", "validate", _GOOD_ALIAS])
    out = capsys.readouterr().out
    assert rc == 0
    # All six checks are named in the output.
    for name in (
        "gate uniformity",
        "strategy_id derivation",
        "MRO snapshot",
        "forbid_unknown_fields",
        "mixin signature snapshot",
        "DSN-loader uniqueness",
    ):
        assert name in out, f"check '{name}' missing from output"
    assert "All 6 checks passed" in out


def test_validate_fleet_checks_are_labeled(capsys):
    main(["strategy", "validate", _GOOD_ALIAS])
    out = capsys.readouterr().out
    # The two fleet-wide invariants are labelled so the operator understands a
    # failure there is not specific to the strategy.
    assert out.count("(fleet-wide)") == 2
    # L1: the fleet checks actually ran against real fleet data (not no-ops) —
    # assert their real result summaries, not just the scope label.
    assert "shared mixins match the snapshot" in out
    assert "PG services provision the DSN" in out


def test_validate_unknown_alias_exits_two(capsys):
    rc = main(["strategy", "validate", "s99-does-not-exist"])
    err = capsys.readouterr().err
    assert rc == 2
    assert "Cannot validate" in err
    assert "Known aliases" in err


def test_validate_failed_check_exits_one(capsys, monkeypatch):
    """A failing check yields exit 1 (not 2) and prints the failure detail."""
    def _failing(_yaml_path):
        return CheckResult(
            "gate uniformity", "alias", False,
            "missing 1 canonical gate toggle(s)",
            ("missing: ['g1_enabled']",),
        )

    monkeypatch.setattr(validate_mod, "check_gate_uniformity", _failing)
    rc = main(["strategy", "validate", _GOOD_ALIAS])
    out = capsys.readouterr().out
    assert rc == 1
    assert "FAIL  gate uniformity" in out
    assert "missing: ['g1_enabled']" in out
    assert "1 of 6 checks failed" in out
    # M2: a single failure must not short-circuit — the remaining checks still
    # run and render their PASS lines.
    assert "PASS  strategy_id derivation" in out


def test_validate_multiple_failures_counts_correctly(capsys, monkeypatch):
    """Two failing checks → exit 1 and an accurate '2 of 6' count. Guards the
    failure counter against an off-by-one a single-failure test cannot see."""
    def _fail_gate(_yaml_path):
        return CheckResult("gate uniformity", "alias", False, "gate boom", ("g-detail",))

    def _fail_mro(_cls):
        return CheckResult("MRO snapshot", "alias", False, "mro boom", ("m-detail",))

    monkeypatch.setattr(validate_mod, "check_gate_uniformity", _fail_gate)
    monkeypatch.setattr(validate_mod, "check_canonical_mro", _fail_mro)
    rc = main(["strategy", "validate", _GOOD_ALIAS])
    out = capsys.readouterr().out
    assert rc == 1
    assert "FAIL  gate uniformity" in out
    assert "FAIL  MRO snapshot" in out
    assert "2 of 6 checks failed" in out


def test_validate_check_raising_is_reported_not_crash(capsys, monkeypatch):
    """A check that raises is caught and reported as a failure, not a crash."""
    def _boom(_cls):
        raise RuntimeError("strategy module failed to import")

    monkeypatch.setattr(validate_mod, "check_canonical_mro", _boom)
    rc = main(["strategy", "validate", _GOOD_ALIAS])
    out = capsys.readouterr().out
    assert rc == 1
    assert "check could not run" in out
    assert "RuntimeError" in out


def test_validate_all_checks_passing_returns_zero_even_if_patched(capsys, monkeypatch):
    """Sanity guard on the success-path arithmetic: if every check passes,
    exit is 0 regardless of how many checks there are."""
    ok = CheckResult("x", "alias", True, "ok")
    for fn in (
        "check_gate_uniformity",
        "check_strategy_id_agreement",
        "check_canonical_mro",
        "check_forbid_unknown_fields",
    ):
        monkeypatch.setattr(validate_mod, fn, lambda *a, **k: ok)
    monkeypatch.setattr(validate_mod, "check_mixin_signatures",
                        lambda *a, **k: CheckResult("m", "fleet", True, "ok"))
    monkeypatch.setattr(validate_mod, "check_dsn_provisioning",
                        lambda *a, **k: CheckResult("d", "fleet", True, "ok"))
    rc = main(["strategy", "validate", _GOOD_ALIAS])
    assert rc == 0
    assert "All 6 checks passed" in capsys.readouterr().out

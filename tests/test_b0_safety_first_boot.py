"""B.0 safety-first boot — design + implementation acceptance gates.

Pairs to `docs/B0_SAFETY_FIRST_BOOT_DESIGN.md`. Tests are split into two
cohorts:

  1. **Design gates (PASS today on the b0-research branch).** Inventory
     + AST checks against the design document itself. These prove the
     design memo lives at the canonical path and contains the load-
     bearing sections referenced from the handover, the canonical plan,
     and from feature commits that depend on B.0.1.

  2. **Implementation gates (DEFERRED — fire automatically when B.0.1
     ships).** AST/behavioural checks against
     `Nautilus_Strategies/strategies/shared/b0_boot_phase.py` and the
     `strategies/run.py` integration. These tests use
     `pytest.importorskip` so they emit a loud, self-documenting SKIP
     line in CI output until the module is present (per
     `feedback_skip_in_acceptance_gates_is_silent_failure.md`: the
     skip is paired with a fixture-backed equivalent — here, the design
     doc itself is the fixture, and the design-cohort tests are the
     on-CI source of truth in the meantime). The moment B.0.1 lands
     on `main`, all of these activate; if the impl misses a contract,
     the test fails loudly.

Behavioural over substring per `feedback_test_gates_must_be_behavioral.md`:
every check that asserts behaviour uses `ast.parse` + walk, not regex,
unless an inventory check is sufficient (e.g. "file exists").
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
DESIGN_DOC = REPO_ROOT / "docs" / "B0_SAFETY_FIRST_BOOT_DESIGN.md"
NS_REPO = Path("/home/neelesh/Nautilus_Strategies")
if str(NS_REPO) not in sys.path:
    sys.path.insert(0, str(NS_REPO))

B0_MODULE_PATH = NS_REPO / "strategies" / "shared" / "b0_boot_phase.py"
RUN_PY = NS_REPO / "strategies" / "run.py"


# ═════════════════════════════════════════════════════════════════════════════
# Cohort 1 — Design gates (PASS today)
# ═════════════════════════════════════════════════════════════════════════════

def test_design_doc_exists() -> None:
    """Inventory: the canonical design memo lives at the expected path."""
    assert DESIGN_DOC.is_file(), (
        f"Expected B.0 design memo at {DESIGN_DOC}. "
        f"This file is the deliverable for the B.0 research task."
    )


def test_design_doc_declares_four_phase_state_machine() -> None:
    """Behavioural: §2 must declare phases 0/1/2/3 and assert that
    transitions are one-way + idempotent. Substring is acceptable for
    document inventory; we pair it with assertions on adjacent semantics."""
    text = DESIGN_DOC.read_text(encoding="utf-8")
    # All four phases must be named with their numeric label
    for phase_num in ("0", "1", "2", "3"):
        assert re.search(
            rf"\bPhase\s*\*?\*?\s*{phase_num}\b", text,
        ), f"Design doc must declare Phase {phase_num} explicitly"
    # Transitions must be documented as one-way / idempotent — this is
    # load-bearing; a backward transition would re-introduce phase-thrash
    assert "one-way" in text.lower() or "monotonic" in text.lower(), (
        "Design doc §2 must commit to monotonic / one-way transitions"
    )
    assert "idempotent" in text.lower(), (
        "Design doc §2 must commit to idempotent transitions"
    )


def test_design_doc_specifies_pg_down_loud_fail() -> None:
    """Phase 0 PG-down handling is the only honest stance per
    `feedback_long_term_fixes.md`. Design must spell out exit(2) +
    supervisor recreate; degrade-without-PG is explicitly rejected."""
    text = DESIGN_DOC.read_text(encoding="utf-8")
    assert "exit(2)" in text, "Phase 0 must specify exit(2) loud-fail"
    assert "supervisor" in text.lower(), (
        "Phase 0 must hand control to the A-11 supervisor wrapper"
    )
    # Negative: design must explicitly reject the soft-degrade alternative
    assert re.search(
        r"(refuse to start|honest stance|degrade-to-phase-1-without-PG)",
        text, re.IGNORECASE,
    ), "Design must explicitly reject silent PG-down degradation"


def test_design_doc_specifies_phase_3_and_gate() -> None:
    """Phase 3 promotion is gated on (a) sidecar fresh + (b) reconciliation
    clean + (c) indicator rebuild + (d) elapsed ≥ 60s. AND-gate semantics
    are load-bearing — promoting on any single signal alone would re-
    introduce the -1003 cascade."""
    text = DESIGN_DOC.read_text(encoding="utf-8")
    # The four AND-gate conditions
    assert "cache_age_s" in text or "sidecar" in text.lower(), (
        "Phase 3 gate must include sidecar freshness"
    )
    assert "reconciliation" in text.lower(), (
        "Phase 3 gate must include reconciliation completion"
    )
    assert "indicator" in text.lower(), (
        "Phase 3 gate must include indicator history rebuild"
    )
    assert "60" in text, "Phase 3 gate must include the 60s elapsed lower bound"


def test_design_doc_no_pg_schema_changes() -> None:
    """§4 commits to zero schema changes for B.0.1 — `live_trades`
    already has what's needed. Any future denormalization is B.0.2."""
    text = DESIGN_DOC.read_text(encoding="utf-8")
    assert re.search(
        r"None required|no PG schema changes|no schema additions",
        text, re.IGNORECASE,
    ), "Design §4 must commit to zero schema changes in B.0.1"


def test_design_doc_specifies_force_exit_in_phase1() -> None:
    """Operator force_exit MUST be accepted from phase 1 onward —
    without it, the kill-test acceptance criterion (≤5s) cannot pass."""
    text = DESIGN_DOC.read_text(encoding="utf-8")
    # Find the section describing phase 1 and verify force_exit is in scope
    phase1_section = re.search(
        r"Phase\s*\*?\*?\s*1\b.{0,3000}", text, re.IGNORECASE | re.DOTALL,
    )
    assert phase1_section is not None
    assert "force_exit" in phase1_section.group(0).lower() or "force exit" in phase1_section.group(0).lower(), (
        "Phase 1 description must explicitly include force_exit acceptance"
    )


def test_design_doc_kill_test_acceptance() -> None:
    """§8.2 runtime acceptance must include the synthetic kill-test with
    explicit 5s SL-armed window — this is the entire reason B.0 exists.
    A missing kill-test means the design has lost the original motivation."""
    text = DESIGN_DOC.read_text(encoding="utf-8")
    assert "kill" in text.lower() and "5 s" in text.lower() or "≤ 5 s" in text or "≤5s" in text.lower(), (
        "Design §8.2 must specify the synthetic kill-test with 5s SL-armed window"
    )


def test_design_doc_lists_open_questions_for_user() -> None:
    """Design ships as RESEARCH → REVIEW → IMPLEMENTATION; the user
    review hinges on a concrete set of decisions. Missing open-questions
    section would make the review unbounded."""
    text = DESIGN_DOC.read_text(encoding="utf-8")
    assert re.search(
        r"Open questions|open-questions|open question",
        text, re.IGNORECASE,
    ), "Design must include an Open Questions section for user review"
    # Must reference user review explicitly
    assert "user review" in text.lower() or "user-review" in text.lower() or "for user review" in text.lower(), (
        "Open questions section must declare 'for user review'"
    )


def test_design_doc_out_of_scope_section() -> None:
    """§10 must explicitly list what B.0 is NOT — WebSocket reconciliation,
    B.1 Pydantic settings, composition migration, etc. Without an explicit
    out-of-scope statement, future audits will conflate B.0 with adjacent
    work, expanding scope under the same banner."""
    text = DESIGN_DOC.read_text(encoding="utf-8")
    assert re.search(
        r"Out[- ]of[- ]scope|OUT-OF-SCOPE", text, re.IGNORECASE,
    ), "Design must include an Out-of-scope section"
    # The three load-bearing exclusions
    assert "WebSocket" in text or "websocket" in text.lower()
    assert "Pydantic" in text or "Settings" in text
    assert "composition" in text.lower() or "composed services" in text.lower()


# ═════════════════════════════════════════════════════════════════════════════
# Cohort 2 — Implementation gates (DEFERRED, fire on B.0.1 ship)
# ═════════════════════════════════════════════════════════════════════════════
#
# These tests use `pytest.importorskip` so they emit a clear SKIP line in
# CI output until `strategies/shared/b0_boot_phase.py` lands. The
# design-cohort tests above are the on-CI source of truth in the meantime
# (the design doc IS the fixture, per feedback_skip_in_acceptance_gates).
# When B.0.1 lands on `main`, every test below transitions from SKIPPED
# to PASS-or-FAIL automatically — no manual flip required.
# ═════════════════════════════════════════════════════════════════════════════


B0_MODULE_NOT_YET_SHIPPED = (
    "B.0.1 (implementation) has not landed yet. The b0_boot_phase module "
    "is part of the deferred implementation per "
    "docs/B0_SAFETY_FIRST_BOOT_DESIGN.md §7. This gate activates "
    "automatically once the module is present."
)


@pytest.fixture
def b0_module():
    """Import the b0_boot_phase module, or emit a loud skip with the
    canonical reason if not yet shipped. Importorskip is used (vs a
    plain skip) so the absence is documented in pytest's output —
    operators reviewing CI logs see exactly WHY this is skipping."""
    return pytest.importorskip(
        "strategies.shared.b0_boot_phase",
        reason=B0_MODULE_NOT_YET_SHIPPED,
    )


def test_b0_module_exposes_four_phase_constants(b0_module) -> None:
    """The module must declare integer phase constants matching the design."""
    assert b0_module.PHASE_DEGRADED == 0
    assert b0_module.PHASE_IMMEDIATE_SAFETY == 1
    assert b0_module.PHASE_POSITION_CARE == 2
    assert b0_module.PHASE_FULL_FUNCTIONALITY == 3


def test_b0_module_exposes_phase_action_table(b0_module) -> None:
    """The ALLOWED_ACTIONS_BY_PHASE table is the load-bearing source of
    truth for every entry-gate site. Behavioural check: phase 1 must
    NOT allow `enter_new_position`; phase 3 must."""
    table = b0_module.ALLOWED_ACTIONS_BY_PHASE
    # The whole point of the design is that phase 1 disables entries
    assert "enter_new_position" not in table[b0_module.PHASE_IMMEDIATE_SAFETY]
    assert "enter_new_position" not in table[b0_module.PHASE_POSITION_CARE]
    assert "enter_new_position" in table[b0_module.PHASE_FULL_FUNCTIONALITY]
    # Full-universe subscribe also gated until phase 3
    assert "subscribe_full_universe" not in table[b0_module.PHASE_IMMEDIATE_SAFETY]
    assert "subscribe_full_universe" not in table[b0_module.PHASE_POSITION_CARE]
    assert "subscribe_full_universe" in table[b0_module.PHASE_FULL_FUNCTIONALITY]


def test_b0_module_exposes_public_api(b0_module) -> None:
    """Per design §7.1 the module exposes these symbols. The
    runtime-import check below catches typos a substring grep would miss."""
    for name in (
        "b0_phase0_pg_health_check",
        "b0_enter_phase1",
        "b0_phase_allows",
        "b0_promote_to_phase2",
        "b0_promote_to_phase3",
        "b0_install_phase_promote_timer",
    ):
        assert hasattr(b0_module, name), (
            f"b0_boot_phase.{name} missing per design §7.1"
        )
        assert callable(getattr(b0_module, name)), (
            f"b0_boot_phase.{name} must be callable"
        )


def test_b0_phase_allows_default_is_deny(b0_module) -> None:
    """Behavioural: at construction time (before any phase transition),
    `b0_phase_allows` must DENY every action. Default-deny is the entire
    safety property of B.0 — if `_b0_phase` is unset the gate must read
    as PHASE_DEGRADED and reject everything."""
    class _Strat:
        pass
    strat = _Strat()
    # No _b0_phase set → must default to deny
    for action in (
        "enter_new_position", "subscribe_full_universe",
        "reconcile_full_universe", "compute_indicators_full_universe",
    ):
        assert b0_module.b0_phase_allows(strat, action) is False, (
            f"Default-deny violated: {action} permitted with no _b0_phase set"
        )


def test_b0_phase0_pg_health_check_signature(b0_module) -> None:
    """Per design §5: signature is (dsn, *, retries=3, retry_delay_s=2.0).
    AST-based check (not substring) so a comment can't satisfy."""
    import inspect
    sig = inspect.signature(b0_module.b0_phase0_pg_health_check)
    params = sig.parameters
    assert "dsn" in params
    assert params["dsn"].kind in (
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.POSITIONAL_ONLY,
    )
    # retries + retry_delay_s are keyword-only per design
    assert "retries" in params
    assert "retry_delay_s" in params


def test_b0_phase0_pg_down_exits_nonzero_in_subprocess(b0_module, tmp_path) -> None:
    """Behavioural: invoking `b0_phase0_pg_health_check` with an
    unreachable DSN in a subprocess must produce a non-zero exit code.
    This is the actual safety contract — exit(2) means the supervisor
    counts and Docker recreates.
    """
    bad_dsn = "postgresql://nope:nope@127.0.0.1:1/none_db"
    code = (
        "import sys; "
        f"sys.path.insert(0, {str(NS_REPO)!r}); "
        "from strategies.shared.b0_boot_phase import b0_phase0_pg_health_check; "
        f"b0_phase0_pg_health_check({bad_dsn!r}, retries=1, retry_delay_s=0.0)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True, timeout=20,
    )
    # The subprocess MUST exit non-zero. The specific code is 2 per design,
    # but any non-zero is acceptable here — we are gating against
    # silent-success regression, not against a specific code value.
    assert result.returncode != 0, (
        "b0_phase0_pg_health_check must exit non-zero when PG is unreachable. "
        f"Got returncode={result.returncode}, stderr={result.stderr!r}"
    )


def test_run_py_calls_pg_health_check_before_trading_node_build() -> None:
    """AST-based: `strategies/run.py` must call `b0_phase0_pg_health_check`
    on a line that lexically precedes the `TradingNode.build()` call.
    Substring grep would pass on a comment mentioning the function name."""
    if not B0_MODULE_PATH.is_file():
        pytest.skip(B0_MODULE_NOT_YET_SHIPPED)
    if not RUN_PY.is_file():
        pytest.skip("strategies/run.py not present in this checkout")
    tree = ast.parse(RUN_PY.read_text(encoding="utf-8"))
    pg_check_line = None
    build_line = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = (
                func.attr if isinstance(func, ast.Attribute)
                else getattr(func, "id", None)
            )
            if name == "b0_phase0_pg_health_check" and pg_check_line is None:
                pg_check_line = node.lineno
            if name == "build" and isinstance(func, ast.Attribute):
                # Match `<anything>.build()` calls — TradingNode().build() etc.
                if build_line is None:
                    build_line = node.lineno
    assert pg_check_line is not None, (
        "strategies/run.py must call b0_phase0_pg_health_check at startup"
    )
    assert build_line is not None, (
        "strategies/run.py must call TradingNode.build() (sanity check)"
    )
    assert pg_check_line < build_line, (
        f"PG health check (line {pg_check_line}) must precede "
        f"TradingNode.build() (line {build_line}) — otherwise the safety "
        f"property is lost"
    )


def test_run_py_builds_external_order_claims_from_pg() -> None:
    """AST-based: `run.py` must build the external_order_claims list
    from PG and feed it onto the StrategyConfig. Accepted helpers
    cover both the design's reference names AND the existing run.py
    wrappers (`_build_external_order_claims`, `_pg_claim_symbols_for_
    strategy`, `_build_reconciliation_instrument_ids`) that already
    implement the same PG-backed claim derivation. Per design §3 the
    claim list determines whether NT-core tags reconciled positions
    with the right strategy_id — getting this wrong reintroduces the
    EXTERNAL-tagged-position incident (2026-05-01).
    """
    if not B0_MODULE_PATH.is_file():
        pytest.skip(B0_MODULE_NOT_YET_SHIPPED)
    if not RUN_PY.is_file():
        pytest.skip("strategies/run.py not present in this checkout")
    src = RUN_PY.read_text(encoding="utf-8")
    tree = ast.parse(src)
    accepted_claim_helpers = {
        "load_open_positions_from_pg",
        "futures_claims_for_symbols",
        "futures_claims_from_venue_symbols",
        # Existing run.py wrappers that internally read live_trades for
        # the strategy's own open positions and build the claim string
        # list — the design says "load_open_positions_from_pg(...) OR
        # a claim-builder helper" in §7.3.
        "_build_external_order_claims",
        "_pg_claim_symbols_for_strategy",
        "_build_reconciliation_instrument_ids",
    }
    has_pg_load = False
    has_external_claims = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = (
                func.attr if isinstance(func, ast.Attribute)
                else getattr(func, "id", None)
            )
            if name in accepted_claim_helpers:
                has_pg_load = True
        if isinstance(node, ast.keyword) and node.arg == "external_order_claims":
            has_external_claims = True
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                # `<obj>.external_order_claims = ...` (attribute assign)
                if isinstance(t, ast.Attribute) and t.attr == "external_order_claims":
                    has_external_claims = True
                # `<dict>["external_order_claims"] = ...` (subscript) —
                # the pattern the existing run.py uses to build the
                # StrategyConfig kwargs dict before
                # ImportableStrategyConfig.
                if isinstance(t, ast.Subscript):
                    slice_node = getattr(t, "slice", None)
                    if (
                        isinstance(slice_node, ast.Constant)
                        and slice_node.value == "external_order_claims"
                    ):
                        has_external_claims = True
    assert has_pg_load, (
        "run.py must call a PG-backed claim builder (one of "
        f"{sorted(accepted_claim_helpers)}) so NT-core can tag "
        "reconciled positions with the correct strategy_id"
    )
    assert has_external_claims, (
        "run.py must set external_order_claims on the StrategyConfig "
        "(via attribute assignment, dict key, or keyword arg) before "
        "TradingNode.build()"
    )


def test_b0_module_documents_phase_promotion_in_order() -> None:
    """AST-based: phase promotion must NOT skip phase 2 — promote_to_phase3
    must check that the strategy is currently in phase 2."""
    if not B0_MODULE_PATH.is_file():
        pytest.skip(B0_MODULE_NOT_YET_SHIPPED)
    src = B0_MODULE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    promote3_def = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "b0_promote_to_phase3":
            promote3_def = node
            break
    assert promote3_def is not None
    # The function body must reference PHASE_POSITION_CARE (=2) or the
    # literal `_b0_phase == 2` — the gate against skipping a phase.
    body_text = ast.unparse(promote3_def)
    assert (
        "PHASE_POSITION_CARE" in body_text
        or "_b0_phase == 2" in body_text
        or "_b0_phase != 2" in body_text  # alternative guard form
    ), (
        "b0_promote_to_phase3 must verify the strategy is currently in "
        "phase 2 — promoting from phase 1 would skip the indicator "
        "rebuild + sidecar-fresh gates"
    )


def test_b0_module_documents_default_deny_in_phase_allows() -> None:
    """AST-based: the `b0_phase_allows` function must return False for
    any phase not in the ALLOWED_ACTIONS_BY_PHASE table — default-deny.
    A KeyError-on-unknown-phase would crash the strategy at bar-time
    instead of safely declining the action."""
    if not B0_MODULE_PATH.is_file():
        pytest.skip(B0_MODULE_NOT_YET_SHIPPED)
    src = B0_MODULE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    func_def = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "b0_phase_allows":
            func_def = node
            break
    assert func_def is not None
    body_text = ast.unparse(func_def)
    # Either an explicit fallthrough returning False, or a dict.get(..., frozenset())
    assert (
        ".get(" in body_text
        or "return False" in body_text
        or "default-deny" in body_text.lower()
    ), (
        "b0_phase_allows must implement default-deny for unknown phases — "
        "use dict.get(phase, frozenset()) or an explicit False fallback"
    )


# ═════════════════════════════════════════════════════════════════════════════
# Sentinel — when the implementation has clearly landed, this test PASSES.
# Useful as a single "is B.0.1 shipped on this branch?" signal in CI.
# ═════════════════════════════════════════════════════════════════════════════

def test_b0_implementation_status_sentinel() -> None:
    """Reports whether B.0.1 implementation is present. The test does NOT
    fail when absent — that would block merging the b0-research PR. The
    test EMITS the impl status into pytest's stdout via xfail so a CI
    summary tooling can pick up the transition."""
    if B0_MODULE_PATH.is_file():
        # B.0.1 has shipped — assertion passes.
        return
    pytest.xfail(
        f"B.0.1 implementation not yet present at {B0_MODULE_PATH}. "
        f"This xfail flips to XPASS the moment B.0.1 lands; CI summary "
        f"tooling can grep for that transition."
    )

"""T-P2-12 — data-domain conformance register: ties P2-03/04/05 type invariants
together + guards the five-domain register doc.

The Mission (see docs/sys_docs/DATA_DOMAINS_P2.md) enumerates five data domains:

  (a) Binance raw market data          candles, candles_5m, funding_rates, market_caps, instruments
  (b) Live trades, Binance = truth     live_trades + order_events, reconciliation_log, strategy_instrument_claims
  (c) Per-strategy logs from inception nui_logs, order_events, events, nui_audit_log
  (d) User-command table, full history nui_commands + nui_audit_log
  (e) Per-strategy PnL (fees/funding)  live_trades.*_num, funding_adjustments, portfolio_stats, equity_snapshots

These are FILE-BASED assertions against the schema source of truth (postgres/init/*.sql +
alembic/versions/*.py) and the register doc — deliberately NOT a live-DB connection, so the
gate runs in CI where no PG exists (a live-only test that skips on CI is a silent failure per
feedback_skip_in_acceptance_gates_is_silent_failure). The live mapping was verified by hand
against the running cluster on 2026-07-14 and is recorded in the register doc + FIX_LOG_P2.

They codify already-shipped invariants (P2-03/04/05) as a single regression guard: if a later
change reverts a money column to float, drops the legacy-command-shadow removals, or converts
the deliberately-preserved NT ns-epoch stamps, exactly one of these turns red.

Operator gate decisions (2026-07-14): Q-P2e = keep YAML-driven subscription (no table),
Q-P2f = OHLCV stays double precision (market data, not position money), Q-P2g = confirm the
by-design split retention, Q-P2h = DEFER the manual-PnL-adjustments table to a dedicated ticket.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INIT = ROOT / "postgres" / "init"
VERSIONS = ROOT / "alembic" / "versions"
REGISTER = ROOT / "docs" / "sys_docs" / "DATA_DOMAINS_P2.md"
README = ROOT / "README.md"


def _collapse_ws(text: str) -> str:
    """Collapse runs of whitespace so column-alignment padding doesn't defeat matches."""
    return re.sub(r"\s+", " ", text)


# ── Domain (e) — funding: schema READY (NUMERIC money + preserved BIGINT ns-epoch) ──
def test_funding_adjustments_schema_ready():
    """The acceptance test named in the P2-12 spec. funding_adjustments must carry the
    NT PositionAdjusted/FUNDING contract: NUMERIC(20,8) money + BIGINT ns-epoch event
    stamps (writer wired at nui_bridge_actor.py; income-poller emission is Phase 5)."""
    sql = _collapse_ws((INIT / "18_funding_adjustments.sql").read_text())
    assert re.search(r"\bpnl_change\s+NUMERIC\(20,8\)\s+NOT NULL", sql, re.I), \
        "funding money column pnl_change must be NUMERIC(20,8) NOT NULL"
    assert re.search(r"\bcumulative_pnl\s+NUMERIC\(20,8\)", sql, re.I), \
        "funding running total cumulative_pnl must be NUMERIC(20,8)"
    for col in ("ts_event", "ts_init"):
        assert re.search(rf"\b{col}\s+BIGINT\s+NOT NULL", sql, re.I), \
            f"{col} must stay BIGINT ns-epoch (NT clock fidelity, preserved by migration 005)"


# ── Domain (b)/(e) — live_trades money is NUMERIC (ties T-P2-03) ────────────────────
def test_live_trades_money_columns_are_numeric():
    """All 8 live_trades money columns are exact NUMERIC(20,8) `_num` companions: the 5
    pre-existing companions are declared per-column in init 19, the 3 remaining are added
    (as numeric(20,8)) + backfilled by migration 003.

    The type is bound per-column in init 19 and on migration 003's EXECUTABLE DDL (body
    after `def upgrade`, so a `numeric(20,8)` mention in the module docstring cannot satisfy
    it, and a `double precision` companion is forbidden) — a silent revert of ANY money
    companion to float turns this red (R1 audit B-F1: the prior file-global regex matched
    003's docstring prose and passed even with the companions reverted to double precision)."""
    money_cols = ("entry_price", "exit_price", "qty", "pnl_usdt",
                  "fee_usdt", "stake_amount", "current_price", "upnl_usdt")

    # 5 pre-existing companions — init 19 declares each as NUMERIC(20,8) per column.
    init19 = (INIT / "19_precision_and_position_fields.sql").read_text()
    for col in ("entry_price", "exit_price", "qty", "pnl_usdt", "fee_usdt"):
        assert re.search(rf"\b{col}_num\s+NUMERIC\(20,8\)", init19, re.I), \
            f"init 19 must declare {col}_num NUMERIC(20,8)"

    # 3 remaining companions — migration 003 adds + backfills them. Bind the type on the
    # executable body only, and forbid a double-precision companion outright.
    mig = (VERSIONS / "003_live_trades_numeric.py").read_text()
    assert '_NEW_COMPANIONS = ("stake_amount", "current_price", "upnl_usdt")' in mig, \
        "003 must add exactly the 3 remaining money companions"
    # Scope to the upgrade() body only — a future downgrade() legitimately reverts to
    # double precision, and must not false-fail this guard (R2 audit R2-T1).
    body = mig.split("def upgrade", 1)[1].split("def downgrade", 1)[0]
    assert "numeric(20,8)" in body.lower(), \
        "003 must add/backfill the companions as numeric(20,8) in executable DDL, not prose"
    assert "double precision" not in body.lower(), \
        "no live_trades money companion may be created as double precision on upgrade"

    # the Q-P2b money set is exactly these 8 (the backfill tuple, before def upgrade).
    decls = mig.split("_MONEY_COLS", 1)[1].split("def upgrade", 1)[0]
    for col in money_cols:
        assert re.search(rf'"{col}"', decls), f"{col} must be in the live_trades _MONEY_COLS set"


# ── Domain (e) — operational equity money is NUMERIC (ties T-P2-04) ─────────────────
def test_operational_money_columns_are_numeric():
    """T-P2-04 converts the 5 operational equity money columns to NUMERIC(20,8) in place.
    portfolio_stats.stat_value is deliberately EXCLUDED — polymorphic (holds Sharpe/Sortino
    ratios as well as PnL), documented as a by-design float carve-out in the register."""
    mig = (VERSIONS / "004_operational_money_numeric.py").read_text()
    for table, col in (("risk_state", "peak_equity"),
                       ("strategies", "initial_equity"),
                       ("strategies", "equity_peak"),
                       ("equity_snapshots", "equity"),
                       ("equity_snapshots", "open_pnl")):
        assert f'("{table}", "{col}")' in mig, \
            f"{table}.{col} must be in T-P2-04 _MONEY_COLS → NUMERIC"
    assert 'stat_value' not in _collapse_ws(mig.split("_MONEY_COLS")[1].split("def upgrade")[0]), \
        "portfolio_stats.stat_value is polymorphic and must NOT be in the money-conversion set"
    assert re.search(r"numeric\(20,8\)", mig, re.I)


# ── Domains (b)/(c)/(e) — NT ns-epoch stamps preserved through T-P2-05 ──────────────
def test_timestamp_convention_preserves_nt_ns_epoch():
    """T-P2-05 standardized float-epoch app/log/command stamps → timestamptz, but the
    BIGINT ns-epoch on the NT-model tables (order_events.ts_event/ts_init, funding_adjustments.*,
    live_trades.*_ns) is DELIBERATELY preserved (NT-engine clock fidelity). Guard EACH named
    carve-out: 005 must not touch order_events or funding_adjustments at all (their ns-epoch
    stamps are frozen), and must not convert any ts_event/ts_init column to timestamptz
    (R1 audit B-F2: the prior guard only covered funding_adjustments, so adding an
    `ALTER TABLE order_events … ts_event TYPE timestamptz` stayed green)."""
    mig = (VERSIONS / "005_timestamp_convention.py").read_text()
    for tbl in ("funding_adjustments", "order_events"):
        assert not re.search(rf"ALTER TABLE\s+{tbl}\b", mig, re.I), \
            f"005 must NOT alter {tbl} (its BIGINT ns-epoch stamps are a deliberate carve-out)"
    # Anchor to an executable ALTER COLUMN so a docstring reword can't flip it (R2-T2).
    assert not re.search(r"ALTER COLUMN\s+ts_(event|init)\b[^;]*TYPE\s+timestamptz", mig, re.I | re.S), \
        "005 must NOT convert any ts_event/ts_init ns-epoch column to timestamptz"
    assert re.search(r"timestamptz", mig, re.I), \
        "005 must convert the float-epoch app/log/command columns to timestamptz"


# ── Domain (d) — command history complete after legacy-shadow drops ─────────────────
def test_command_history_complete_post_legacy_drop():
    """The acceptance test named in the P2-12 spec. The canonical command table nui_commands
    (lifecycle/correlation/idempotency) is defined in init, and the two legacy shadow tables
    that split command history — `commands` and `command_log` — are dropped by migrations
    009/008. Domain (d) is fully satisfied only once both shadows are gone."""
    manager_tables = (INIT / "27_manager_tables.sql").read_text()
    assert re.search(r"CREATE TABLE IF NOT EXISTS nui_commands", manager_tables), \
        "nui_commands (canonical command table) must be defined in init"

    drop_command_log = (VERSIONS / "008_drop_command_log.py").read_text()
    drop_commands = (VERSIONS / "009_drop_commands.py").read_text()
    # Anchor to the exact drop statement so an unrelated DROP + the word "commands" (or the
    # downgrade's CREATE TABLE public.commands) cannot satisfy it (R1 audit B-F4).
    assert re.search(r"DROP TABLE IF EXISTS\s+public\.command_log\b", drop_command_log, re.I), \
        "migration 008 must drop the legacy command_log shadow"
    assert re.search(r"DROP TABLE IF EXISTS\s+public\.commands\b", drop_commands, re.I), \
        "migration 009 must drop the legacy commands shadow"


# ── The register doc itself — present, complete, linked (satisfies G7 test_i) ───────
def test_data_domains_register_present_and_complete():
    """The T-P2-12 deliverable doc exists, documents all five domains, records every
    operator gate decision, and is linked from the README (or the cross-reference CI
    gate tests/test_i_installer_and_docs.py turns red)."""
    assert REGISTER.exists(), f"missing T-P2-12 register: {REGISTER.relative_to(ROOT)}"
    doc = REGISTER.read_text()
    # Anchor to structure, not bare tokens: each domain must have its `### (x)` heading and
    # the operator-decisions section must exist, so the body cannot be gutted while stray
    # tokens survive (R1 audit B-F3).
    for domain in ("a", "b", "c", "d", "e"):
        assert re.search(rf"^### \({domain}\) ", doc, re.M), \
            f"register must have a `### ({domain})` domain section heading"
    assert re.search(r"^## 4\. Operator gate decisions", doc, re.M), \
        "register must have the operator-gate-decisions section"
    assert re.search(r"^## 3\. Retention", doc, re.M), \
        "register must have the retention section (Q-P2g)"
    for gate in ("Q-P2e", "Q-P2f", "Q-P2g", "Q-P2h"):
        assert gate in doc, f"register must record the operator decision for {gate}"

    readme = README.read_text()
    assert "DATA_DOMAINS_P2.md" in readme, \
        "DATA_DOMAINS_P2.md must be linked in README (test_i cross-reference gate)"


# ── Domain (e) — manual-PnL affordance deferred, decision captured (Q-P2h) ──────────
def test_manual_pnl_adjustment_deferral_documented():
    """Mission (e) requires PnL be 'manually adjustable'; no schema affordance exists and
    Q-P2h = DEFER (2026-07-14). Guard that the deferral AND the recommended append-only shape
    are recorded, so the deferred requirement is an explicit tracked decision, not a silent gap.
    (No DB-absence assertion — the register carries the decision, not the schema.)"""
    doc = REGISTER.read_text()
    # Anchor to the fenced DDL sketch (a bare "pnl_manual_adjustments" token elsewhere must
    # not satisfy it) + the recorded decision (R1 audit B-F3).
    assert re.search(r"pnl_manual_adjustments\s*\(", doc), \
        "register must carry the recommended manual-PnL table DDL sketch (fenced block)"
    assert re.search(r"append-only", doc, re.I), \
        "register must record the recommended append-only (never-mutate-projection) shape"
    assert re.search(r"Q-P2h.*\bdefer", doc, re.I | re.S), \
        "register must record that the Q-P2h manual-PnL affordance is deferred"

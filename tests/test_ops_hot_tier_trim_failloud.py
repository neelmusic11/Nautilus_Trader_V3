"""
U-OPS-alert — hot-tier-trim must be FAIL-LOUD + CONTINUE-AND-AGGREGATE.

Behavioural (not AST) test: drive scripts/hot-tier-trim.sh --real with a
stubbed `docker` (stands in for the psql invocations) and a stubbed `curl`
(captures Telegram alerts), so the real trim/VACUUM control flow executes
without touching the live database.

The regression this guards (memory: U-OPS-alert): a VACUUM failure aborted
the whole block under `set -e` with NO operator alert — it "ran 3+ nights
silently". The fix must instead:
  1. CONTINUE-AND-AGGREGATE — a single table's trim/VACUUM failure does not
     abort the remaining tables; every table is still attempted.
  2. FAIL-LOUD — the run fires ONE aggregate Telegram alert naming every
     failed table (not a per-failure storm, not just a log line).
  3. Still exit non-zero so cron/monitoring sees the failure.

Coverage note (audit F1/F3): both the DELETE (pipe/pipefail idiom in
trim_table) and the VACUUM (plain redirect in vacuum_table) failure paths are
exercised, and a multi-table failure asserts the aggregation, because those
are the two structurally different failure mechanisms and the DB-down case.
"""
import os
import stat
import subprocess
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "hot-tier-trim.sh"

# Every table the --real path trims + vacuums; the fix must attempt all of
# them even when an earlier one fails.
ALL_TABLES = (
    "candles", "candles_5m", "funding_rates",
    "order_events", "live_trades", "reconciliation_log",
)


def _make_stub(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env bash\n" + textwrap.dedent(body))
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def _run_trim(tmp_path: Path, fail_matches=()):
    """Run the trim script with stubbed docker+curl.

    `fail_matches` is an iterable of substrings; the stubbed psql fails
    (exit 1) for any SQL op whose text contains one of them. The §4f
    preflight CTE is never failed (so the run reaches the stage under test).
    Empty => every op succeeds.
    """
    bindir = tmp_path / "bin"
    bindir.mkdir()
    trim_log = tmp_path / "ops.log"      # every stubbed SQL op is appended here
    alert_log = tmp_path / "alerts.log"  # every stubbed Telegram alert payload
    match_file = tmp_path / "fail_matches"
    # Trailing newline per entry so the stub's `while read` does not drop the
    # last (newline-less) line.
    match_file.write_text("".join(m + "\n" for m in fail_matches))

    # Fake `docker`: the script always calls psql via `docker exec ... psql`.
    # We reconstruct the SQL either from a `-c <sql>` arg or from stdin (the
    # §4f preflight heredoc), then fail any op matching a fail-substring.
    _make_stub(
        bindir / "docker",
        f"""
        sql=""
        prev=""
        for a in "$@"; do
            if [ "$prev" = "-c" ]; then sql="$a"; fi
            prev="$a"
        done
        if [ -z "$sql" ]; then sql="$(cat)"; fi   # preflight heredoc on stdin

        echo "OP: $sql" >> "{trim_log}"
        echo "ARGV: $*" >> "{trim_log}"

        # §4f preflight CTE -> 0 under-archived partitions (empty output) so
        # the script proceeds to the DELETE/VACUUM stage under test.
        case "$sql" in
            *eligible_months*) exit 0 ;;
        esac

        # Simulate a server-side failure for any matched op.
        while IFS= read -r m; do
            [ -z "$m" ] && continue
            case "$sql" in
                *"$m"*)
                    echo "ERROR: simulated failure for: $m" >&2
                    exit 1 ;;
            esac
        done < "{match_file}"

        case "$sql" in
            DELETE*)  echo "DELETE 3" ;;
            VACUUM*)  echo "VACUUM" ;;
            *)        echo "0" ;;
        esac
        exit 0
        """,
    )

    # Fake `curl`: capture the JSON payload passed via -d (the alert body).
    _make_stub(
        bindir / "curl",
        f"""
        prev=""
        for a in "$@"; do
            if [ "$prev" = "-d" ]; then echo "$a" >> "{alert_log}"; fi
            prev="$a"
        done
        exit 0
        """,
    )

    env = dict(os.environ)
    env["PATH"] = f"{bindir}:{env['PATH']}"
    env["LOG_FILE"] = str(tmp_path / "hot-tier-trim.log")
    env["TELEGRAM_RELAY"] = "http://stub/alert"

    proc = subprocess.run(
        ["bash", str(SCRIPT), "--real"],
        capture_output=True, text=True, timeout=30, env=env,
    )
    ops = trim_log.read_text() if trim_log.exists() else ""
    alerts = alert_log.read_text() if alert_log.exists() else ""
    return proc, ops, alerts


def _assert_all_vacuums_attempted(ops: str):
    for t in ALL_TABLES:
        assert f"VACUUM (PARALLEL 0, ANALYZE) {t};" in ops, (
            f"VACUUM of {t} was not attempted (set -e abort regression). ops:\n{ops}"
        )


def _assert_all_deletes_attempted(ops: str):
    for t in ALL_TABLES:
        assert f"DELETE FROM {t} " in ops, (
            f"DELETE of {t} was not attempted (set -e abort regression). ops:\n{ops}"
        )


# ── VACUUM failure (plain-redirect path in vacuum_table) ────────────────────
def test_vacuum_failure_does_not_abort_remaining_tables(tmp_path):
    """CONTINUE-AND-AGGREGATE: candles VACUUM fails, the other 5 still run."""
    _, ops, _ = _run_trim(tmp_path, ["VACUUM (PARALLEL 0, ANALYZE) candles;"])
    _assert_all_vacuums_attempted(ops)


def test_vacuum_failure_fires_telegram_alert(tmp_path):
    """FAIL-LOUD: the failure must reach the operator via Telegram, not just a log."""
    _, _, alerts = _run_trim(tmp_path, ["VACUUM (PARALLEL 0, ANALYZE) candles;"])
    assert alerts.strip(), "trim/VACUUM failure fired NO Telegram alert (silent failure)"
    assert "candles" in alerts, f"alert does not name the failed table: {alerts!r}"


def test_vacuum_failure_surfaces_nonzero_exit(tmp_path):
    """A failed run must exit non-zero so cron/monitoring notices."""
    proc, _, _ = _run_trim(tmp_path, ["VACUUM (PARALLEL 0, ANALYZE) candles;"])
    assert proc.returncode != 0, "trim run with a VACUUM failure exited 0 (masked failure)"


# ── DELETE failure (pipefail idiom in trim_table — F1) ──────────────────────
def test_delete_failure_does_not_abort_and_alerts(tmp_path):
    """The trim (DELETE) pipe path is fail-loud + continue-and-aggregate too.

    trim_table detects failure via `psql | tee || rc=$?` under pipefail — a
    structurally different (and more fragile) mechanism than vacuum_table.
    F1: this path was previously untested; a subshell-swallowed FAILURES+=
    or a dropped pipefail would regress here while VACUUM tests stayed green.
    """
    proc, ops, alerts = _run_trim(tmp_path, ["DELETE FROM candles WHERE"])
    # every remaining DELETE and every VACUUM still attempted
    _assert_all_deletes_attempted(ops)
    _assert_all_vacuums_attempted(ops)
    assert proc.returncode != 0, "DELETE failure exited 0 (masked failure)"
    assert alerts.strip() and "candles" in alerts, (
        f"DELETE failure did not fire a fail-loud alert naming candles: {alerts!r}"
    )


# ── Multiple failures aggregate into ONE alert (F2 + F3) ────────────────────
def test_multiple_failures_aggregate_into_single_alert(tmp_path):
    """F3: N>1 failures. F2: exactly ONE aggregate alert naming every failure."""
    proc, ops, alerts = _run_trim(
        tmp_path,
        ["DELETE FROM candles WHERE", "VACUUM (PARALLEL 0, ANALYZE) order_events;"],
    )
    _assert_all_deletes_attempted(ops)
    _assert_all_vacuums_attempted(ops)
    assert proc.returncode != 0
    lines = [ln for ln in alerts.splitlines() if ln.strip()]
    assert len(lines) == 1, (
        f"expected exactly ONE aggregate alert, got {len(lines)} (storm regression):\n{alerts}"
    )
    assert "candles" in alerts and "order_events" in alerts, (
        f"aggregate alert must name every failed table: {alerts!r}"
    )


# ── Clean run: silent + success (no false alarms) ───────────────────────────
def test_clean_run_is_silent_and_succeeds(tmp_path):
    proc, ops, alerts = _run_trim(tmp_path, [])
    assert proc.returncode == 0, f"clean run exited {proc.returncode}: {proc.stderr}"
    assert not alerts.strip(), f"clean run fired a spurious alert: {alerts!r}"
    _assert_all_deletes_attempted(ops)
    _assert_all_vacuums_attempted(ops)


def test_order_event_retention_excludes_phase3_evidence(tmp_path):
    """Legacy lifecycle rows remain trimmable; Phase-3 evidence stays append-only."""
    proc, ops, _ = _run_trim(tmp_path, [])
    assert proc.returncode == 0
    order_delete = next(
        line for line in ops.splitlines()
        if line.startswith("OP: DELETE FROM order_events ")
    )
    for guard in (
        "event_type <> 'ENTRY_INTENT'",
        "request_id IS NULL",
        "pool_id IS NULL",
        "epoch_id IS NULL",
        "venue_trade_id IS NULL",
        "venue_fill_id IS NULL",
        "venue_event_id IS NULL",
        "commission_amount IS NULL",
        "fee_price IS NULL",
    ):
        assert guard in order_delete

    source = SCRIPT.read_text(encoding="utf-8")
    assert source.count("$ORDER_EVENTS_RETENTION_PREDICATE") >= 3


# ── VACUUM runs with the maintenance timeout exemption (U-OPS-vacuum-timeout) ─
def test_vacuum_uses_maintenance_timeout_exemption(tmp_path):
    """The VACUUM session must set statement_timeout=0 (maintenance must not be
    cancelled by nt_trading_ops' app statement_timeout=60s) with lock_timeout
    BOUNDED (30s — an unbounded wait would hang under scheduler-run.sh's
    `flock -n` and silently skip future runs). The DELETE/preflight sessions
    keep the app guards (no PGOPTIONS)."""
    _, ops, _ = _run_trim(tmp_path, [])
    lines = ops.splitlines()
    # Pair each captured op with its argv (emitted as consecutive OP:/ARGV: lines).
    for i, ln in enumerate(lines):
        if ln.startswith("OP: VACUUM (PARALLEL 0, ANALYZE)"):
            argv = lines[i + 1]
            assert argv.startswith("ARGV: ")
            assert "PGOPTIONS=-c statement_timeout=0 -c lock_timeout=30s" in argv, (
                f"VACUUM must carry the maintenance timeout exemption; argv={argv!r}"
            )
        if ln.startswith("OP: DELETE"):
            argv = lines[i + 1]
            assert "statement_timeout=0" not in argv, (
                f"DELETE must keep the app statement_timeout guard (no PGOPTIONS); argv={argv!r}"
            )

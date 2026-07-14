"""
U-OPS-oplog-vacuum — operational-log-trim.sh runs the prune AND reclaims the
pruned tables with an explicit VACUUM, fail-loud + continue-and-aggregate.

Behavioural (not AST) test: drive scripts/operational-log-trim.sh with a
stubbed `docker` (stands in for the psql prune + VACUUM invocations) and a
stubbed `curl` (captures Telegram alerts), so the real control flow executes
without touching the live database.

Contract (mirrors hot-tier-trim.sh / U-OPS-alert):
  1. RECLAIM — after prune_operational_logs(), every pruned table gets a
     VACUUM (PARALLEL 0, ANALYZE) — the reclaim the plpgsql function cannot
     do itself (VACUUM can't run inside a transaction).
  2. CONTINUE-AND-AGGREGATE — a prune or a single VACUUM failure does not
     abort the rest; every step is still attempted.
  3. FAIL-LOUD — failures fire ONE aggregate Telegram alert and the run
     exits non-zero. A clean run is silent (exit 0, no alert).
"""
import os
import stat
import subprocess
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "operational-log-trim.sh"

# The tables the wrapper reclaims (the prune's DELETE targets; the three
# strategy/nui_strategy/component_state categories all hit `events`).
RECLAIM_TABLES = ("equity_snapshots", "notification_events", "events", "nui_commands")


def _make_stub(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env bash\n" + textwrap.dedent(body))
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def _run(tmp_path: Path, fail_matches=()):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    ops_log = tmp_path / "ops.log"
    alert_log = tmp_path / "alerts.log"
    match_file = tmp_path / "fail_matches"
    match_file.write_text("".join(m + "\n" for m in fail_matches))

    _make_stub(
        bindir / "docker",
        f"""
        sql=""
        prev=""
        for a in "$@"; do
            if [ "$prev" = "-c" ]; then sql="$a"; fi
            prev="$a"
        done
        echo "OP: $sql" >> "{ops_log}"
        while IFS= read -r m; do
            [ -z "$m" ] && continue
            case "$sql" in
                *"$m"*) echo "ERROR: simulated failure for: $m" >&2; exit 1 ;;
            esac
        done < "{match_file}"
        case "$sql" in
            *prune_operational_logs*) echo "equity_snapshots|3" ;;
            VACUUM*)                  echo "VACUUM" ;;
            *)                        echo "0" ;;
        esac
        exit 0
        """,
    )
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
    env["LOG_FILE"] = str(tmp_path / "operational-log-trim.log")
    env["TELEGRAM_RELAY"] = "http://stub/alert"

    proc = subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True, text=True, timeout=30, env=env,
    )
    ops = ops_log.read_text() if ops_log.exists() else ""
    alerts = alert_log.read_text() if alert_log.exists() else ""
    return proc, ops, alerts


def _assert_prune_called(ops: str):
    assert "prune_operational_logs()" in ops, f"prune was not called. ops:\n{ops}"


def _assert_all_vacuums_attempted(ops: str):
    for t in RECLAIM_TABLES:
        assert f"VACUUM (PARALLEL 0, ANALYZE) {t};" in ops, (
            f"VACUUM of {t} was not attempted (abort regression). ops:\n{ops}"
        )


def test_clean_run_reclaims_all_tables_silently(tmp_path):
    """Happy path: prune + VACUUM every table, exit 0, no alert."""
    proc, ops, alerts = _run(tmp_path, [])
    assert proc.returncode == 0, f"clean run exited {proc.returncode}: {proc.stderr}"
    _assert_prune_called(ops)
    _assert_all_vacuums_attempted(ops)
    assert not alerts.strip(), f"clean run fired a spurious alert: {alerts!r}"


def test_vacuum_failure_does_not_abort_and_alerts(tmp_path):
    """A single VACUUM failure: remaining tables still vacuumed; fail-loud; exit 1."""
    proc, ops, alerts = _run(tmp_path, ["VACUUM (PARALLEL 0, ANALYZE) events;"])
    _assert_all_vacuums_attempted(ops)  # events failed but the others still ran
    assert proc.returncode != 0, "VACUUM failure exited 0 (masked failure)"
    assert alerts.strip() and "events" in alerts, (
        f"VACUUM failure did not fire a fail-loud alert naming events: {alerts!r}"
    )


def test_prune_failure_is_fail_loud_and_still_reclaims(tmp_path):
    """A prune failure must not silently abort: it's recorded/alerted AND the
    reclaim still runs (DB may be up for VACUUM even if the prune statement
    errored) — the H2/preflight silent-abort lesson applied proactively."""
    proc, ops, alerts = _run(tmp_path, ["prune_operational_logs()"])
    _assert_prune_called(ops)
    _assert_all_vacuums_attempted(ops)
    assert proc.returncode != 0, "prune failure exited 0 (masked failure)"
    assert alerts.strip() and "prune" in alerts.lower(), (
        f"prune failure did not fire a fail-loud alert: {alerts!r}"
    )


def test_multiple_failures_aggregate_into_single_alert(tmp_path):
    """Prune + a VACUUM both fail => exactly ONE aggregate alert naming both."""
    proc, ops, alerts = _run(
        tmp_path,
        ["prune_operational_logs()", "VACUUM (PARALLEL 0, ANALYZE) nui_commands;"],
    )
    assert proc.returncode != 0
    lines = [ln for ln in alerts.splitlines() if ln.strip()]
    assert len(lines) == 1, (
        f"expected exactly ONE aggregate alert, got {len(lines)} (storm regression):\n{alerts}"
    )
    assert "prune" in alerts.lower() and "nui_commands" in alerts, (
        f"aggregate alert must name every failure: {alerts!r}"
    )

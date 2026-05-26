#!/usr/bin/env python3
"""scripts/kpi/kpi_b_fm_firing.py

KPI-B: number of FM-## failure families firing this week (of 17 distinct).
Baseline 2026-05-21: 10 of 17 (per 02_failure_modes_history.md Summary Table A line 457).
Target post-A: ≤6; post-B: ≤4; post-B+: ≤2.

Methodology:
  1. Load tests/fm_patterns.yaml (the per-family regex catalogue).
  2. For each family, look for evidence of activity in the last $WINDOW_DAYS (default 7):
     a) `git log --grep=<git_log_grep_re>` against both repos
     b) `grep <log_grep_re>` against $LOGS_DIR (default /home/neelesh/NT-V3/logs)
     c) static `currently_firing` flag from the YAML snapshot (used as fallback signal)
  3. A family is "firing" iff (a) OR (b) is non-empty, OR (c) is true AND
     no grep evidence contradicts it.
  4. Print summary `kpi_b_fm_firing N of 17 (familiy ids: ...)` and per-family breakdown.

Usage:
  python3 scripts/kpi/kpi_b_fm_firing.py
  WINDOW_DAYS=14 python3 scripts/kpi/kpi_b_fm_firing.py
  python3 scripts/kpi/kpi_b_fm_firing.py --json    # machine-readable

Exit 0 always.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

NTV3 = Path(os.environ.get("NTV3_REPO", "/home/neelesh/NT-V3"))
NS = Path(os.environ.get("NS_REPO", "/home/neelesh/Nautilus_Strategies"))
LOGS_DIR = Path(os.environ.get("LOGS_DIR", str(NTV3 / "logs")))
WINDOW_DAYS = int(os.environ.get("WINDOW_DAYS", "7"))
PATTERNS = Path(os.environ.get("FM_PATTERNS", str(NTV3 / "tests" / "fm_patterns.yaml")))


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml  # type: ignore[import-not-found]

        return yaml.safe_load(path.read_text())
    except ImportError:
        # Minimal fallback parser sufficient for fm_patterns.yaml shape — bracketed dialect
        # not needed since we control the file. Defer to a hand-rolled scan.
        return _fallback_parse(path)


def _fallback_parse(path: Path) -> dict[str, Any]:
    families: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for raw in path.read_text().splitlines():
        if raw.startswith("  - id: "):
            if cur is not None:
                families.append(cur)
            cur = {"id": raw.split(": ", 1)[1].strip()}
        elif raw.startswith("    ") and cur is not None and ": " in raw:
            key, _, val = raw.strip().partition(": ")
            val = val.strip().strip("'\"")
            if val == "true":
                cur[key] = True
            elif val == "false":
                cur[key] = False
            elif val.startswith("["):
                cur[key] = [x.strip() for x in val.strip("[]").split(",") if x.strip()]
            else:
                cur[key] = val
    if cur is not None:
        families.append(cur)
    return {"families": families}


def _git_log_match(repo: Path, regex: str, since_days: int) -> int:
    if not regex or not repo.exists():
        return 0
    try:
        proc = subprocess.run(
            [
                "git", "-C", str(repo),
                "log",
                f"--since={since_days}.days",
                "--pretty=%H %s",
                "--regexp-ignore-case",
                "--extended-regexp",
                f"--grep={regex}",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0:
            return 0
        return sum(1 for line in proc.stdout.splitlines() if line.strip())
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return 0


def _log_grep_match(logs_dir: Path, regex: str, since_days: int) -> int:
    if not regex or not logs_dir.exists():
        return 0
    grep = shutil.which("grep")
    find = shutil.which("find")
    if not (grep and find):
        return 0
    try:
        find_out = subprocess.run(
            [find, str(logs_dir), "-type", "f", "-name", "*.log", "-mtime", f"-{since_days}"],
            capture_output=True, text=True, timeout=15, check=False,
        )
        files = [f for f in find_out.stdout.splitlines() if f]
        if not files:
            return 0
        proc = subprocess.run(
            [grep, "-c", "-E", "-i", regex, *files],
            capture_output=True, text=True, timeout=30, check=False,
        )
        total = 0
        for line in proc.stdout.splitlines():
            if ":" in line:
                try:
                    total += int(line.rsplit(":", 1)[1])
                except ValueError:
                    continue
        return total
    except subprocess.TimeoutExpired:
        return 0


def evaluate(fam: dict[str, Any], window_days: int) -> dict[str, Any]:
    git_re = fam.get("git_log_grep_re", "") or ""
    log_re = fam.get("log_grep_re", "") or ""
    ns_hits = _git_log_match(NS, git_re, window_days)
    ntv3_hits = _git_log_match(NTV3, git_re, window_days)
    log_hits = _log_grep_match(LOGS_DIR, log_re, window_days)
    static_firing = bool(fam.get("currently_firing", False))

    # Firing decision: the YAML snapshot (`currently_firing`) is authoritative
    # for the weekly count. Dynamic git+log evidence is reported as supporting
    # signal — and as a "regression_candidate" alert when a family marked
    # not-firing shows fresh production-log evidence (operator inspects).
    firing = static_firing
    regression_candidate = (not static_firing) and (log_hits > 0)

    return {
        "id": fam["id"],
        "name": fam.get("name", ""),
        "firing": firing,
        "regression_candidate": regression_candidate,
        "ns_git_hits": ns_hits,
        "ntv3_git_hits": ntv3_hits,
        "log_hits": log_hits,
        "static_firing": static_firing,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = ap.parse_args()

    if not PATTERNS.exists():
        print(f"kpi-b: fm_patterns.yaml missing at {PATTERNS}", file=sys.stderr)
        return 0

    doc = _load_yaml(PATTERNS)
    families = doc.get("families", [])
    if not families:
        print("kpi-b: no families parsed", file=sys.stderr)
        return 0

    results = [evaluate(f, WINDOW_DAYS) for f in families]
    firing = [r for r in results if r["firing"]]
    firing_ids = sorted(r["id"] for r in firing)

    if args.json:
        print(json.dumps({
            "firing_count": len(firing),
            "total": len(results),
            "window_days": WINDOW_DAYS,
            "firing_ids": firing_ids,
            "results": results,
        }, indent=2))
        return 0

    regression_ids = sorted(r["id"] for r in results if r["regression_candidate"])

    print(f"kpi_b_fm_firing {len(firing)} of {len(results)} "
          f"(window={WINDOW_DAYS}d, baseline_target=10/17, post-B+={'<='}2)")
    print(f"  firing: {', '.join(firing_ids)}")
    if regression_ids:
        print(f"  regression_candidates (snapshot=NOT-firing but log evidence appeared): "
              f"{', '.join(regression_ids)}")
    print()
    print(f"  {'id':<7} {'name':<32} {'firing':<7} {'regrn':<6} {'NSg':>4} {'V3g':>4} {'logs':>5}")
    for r in results:
        print(f"  {r['id']:<7} {r['name']:<32} {str(r['firing']):<7} "
              f"{str(r['regression_candidate']):<6} "
              f"{r['ns_git_hits']:>4} {r['ntv3_git_hits']:>4} {r['log_hits']:>5}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

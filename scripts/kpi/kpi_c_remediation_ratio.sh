#!/usr/bin/env bash
# scripts/kpi/kpi_c_remediation_ratio.sh
#
# KPI-C: remediation hours ratio (fix:/(fix:+feat:+refactor:+chore:)) over a trailing window.
# Baseline 2026-05-21: ~33% (per 02_failure_modes_history.md line 9; "62/204 NS + 84/268 NT-V3").
# Target post-A: ≤25%; post-B: ≤15%; post-B+: ≤10%.
#
# Methodology:
#   For each repo in {NS, NTV3} over $WINDOW_DAYS (default 30):
#     fixes = commits matching `^fix(` OR `^fix:`
#     total = ALL commits in window (matches audit denominator: 62/204 NS, 84/268 NT-V3)
#   ratio = fixes / total * 100
#   Per-prefix tally (feat/refactor/chore/docs/test) reported as supporting context.
#
# Usage:
#   bash scripts/kpi/kpi_c_remediation_ratio.sh
#   WINDOW_DAYS=14 bash scripts/kpi/kpi_c_remediation_ratio.sh
#
# Exit 0.

set -u

NS_REPO="${NS_REPO:-/home/neelesh/Nautilus_Strategies}"
NTV3_REPO="${NTV3_REPO:-/home/neelesh/NT-V3}"
WINDOW_DAYS="${WINDOW_DAYS:-30}"

count_for() {
  local repo="$1" pat="$2"
  if [ -d "$repo/.git" ]; then
    (cd "$repo" && git log --since="${WINDOW_DAYS}.days" --pretty='%s' \
       --regexp-ignore-case --extended-regexp --grep="$pat" 2>/dev/null | wc -l)
  else
    echo 0
  fi
}

count_all() {
  local repo="$1"
  if [ -d "$repo/.git" ]; then
    (cd "$repo" && git log --since="${WINDOW_DAYS}.days" --pretty='%s' 2>/dev/null | wc -l)
  else
    echo 0
  fi
}

declare -A totals
for label in fix feat refactor chore docs test; do
  totals["${label}_ns"]=$(count_for "$NS_REPO" "^${label}(\(|:)")
  totals["${label}_v3"]=$(count_for "$NTV3_REPO" "^${label}(\(|:)")
done

ns_fix="${totals[fix_ns]}"; v3_fix="${totals[fix_v3]}"
ns_total=$(count_all "$NS_REPO")
v3_total=$(count_all "$NTV3_REPO")
grand_fix=$(( ns_fix + v3_fix ))
grand_total=$(( ns_total + v3_total ))

ratio_ns=$(awk -v f="$ns_fix" -v t="$ns_total" 'BEGIN{ if (t==0) print "n/a"; else printf "%.1f", (f/t)*100 }')
ratio_v3=$(awk -v f="$v3_fix" -v t="$v3_total" 'BEGIN{ if (t==0) print "n/a"; else printf "%.1f", (f/t)*100 }')
ratio_all=$(awk -v f="$grand_fix" -v t="$grand_total" 'BEGIN{ if (t==0) print "n/a"; else printf "%.1f", (f/t)*100 }')

printf "kpi_c_remediation_ratio combined=%s%% (window=%dd, baseline_target=33%%, post-B+=10%%)\n" "$ratio_all" "$WINDOW_DAYS"
printf "  NS    : fix=%4d / total=%4d → %s%%\n" "$ns_fix" "$ns_total" "$ratio_ns"
printf "  NT-V3 : fix=%4d / total=%4d → %s%%\n" "$v3_fix" "$v3_total" "$ratio_v3"
printf "  combined: fix=%4d / total=%4d → %s%%\n" "$grand_fix" "$grand_total" "$ratio_all"
printf "  per-prefix counts (NS / NT-V3): "
for label in fix feat refactor chore docs test; do
  printf "%s=%d/%d  " "$label" "${totals[${label}_ns]}" "${totals[${label}_v3]}"
done
printf "\n"

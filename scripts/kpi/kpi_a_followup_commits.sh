#!/usr/bin/env bash
# scripts/kpi/kpi_a_followup_commits.sh
#
# KPI-A: median follow-up commits per new-strategy add over a trailing window.
# Baseline 2026-05-21: 13 (per 00_journey_today.md §6).
# Target post-A: ≤5; post-B: ≤3 (IMP-5); post-B+: ≤2.
#
# Methodology:
#   1. Find the last N new-strategy "add" commits in $NS_REPO (default 3).
#      Heuristic: commit message matches `^feat.*(slbt-port|S\d+(V\d+\w*)?-|s\d+_).+(:|port|add)`
#   2. For each add commit, count `^fix(...)` commits in next $WINDOW_DAYS (default 14)
#      in EITHER repo that mention the strategy alias (S1V12/S2/S3/.../ns4dca).
#   3. Emit median across the N counts.
#
# Usage:
#   bash scripts/kpi/kpi_a_followup_commits.sh                      # last 3 adds, 14d window
#   N=5 WINDOW_DAYS=21 bash scripts/kpi/kpi_a_followup_commits.sh   # tuneable
#
# Exit 0 always; non-numeric "n/a" if zero adds detected (e.g. fresh repo).

set -u

NS_REPO="${NS_REPO:-/home/neelesh/Nautilus_Strategies}"
NTV3_REPO="${NTV3_REPO:-/home/neelesh/NT-V3}"
N="${N:-3}"
WINDOW_DAYS="${WINDOW_DAYS:-14}"
ADD_REGEX="${ADD_REGEX:-^feat.*(slbt-port|S[0-9]+(V[0-9]+\w*)?-|s[0-9]+_)}"

cd "$NS_REPO" 2>/dev/null || { echo "kpi-a: NS_REPO=$NS_REPO not reachable" >&2; exit 0; }

mapfile -t ADD_COMMITS < <(
  git log --pretty='%H|%ci|%s' --regexp-ignore-case --extended-regexp --grep="$ADD_REGEX" \
    | head -n "$N"
)

if [ "${#ADD_COMMITS[@]}" -eq 0 ]; then
  echo "kpi_a_followup_commits median=n/a (no add commits matched)"
  exit 0
fi

declare -a counts=()
declare -a per_add_detail=()

for entry in "${ADD_COMMITS[@]}"; do
  sha="${entry%%|*}"; rest="${entry#*|}"
  ts="${rest%%|*}"; msg="${rest#*|}"
  alias_re='S[0-9]+(V[0-9]+\w*)?|s[0-9]+_|ns4dca|slbt-port|at-v11-ho'
  alias_match=$(echo "$msg" | grep -oE "$alias_re" | head -1 || echo "?")

  since="$ts"
  until_ts=$(date -d "$ts +$WINDOW_DAYS days" +'%Y-%m-%d %H:%M:%S %z' 2>/dev/null || echo "$ts")

  ns_fixes=$( (cd "$NS_REPO" 2>/dev/null && git log --since="$since" --until="$until_ts" \
    --pretty='%s' --regexp-ignore-case --extended-regexp --grep='^fix' 2>/dev/null \
    | grep -iE "$alias_re" | wc -l) 2>/dev/null )
  ntv3_fixes=$( (cd "$NTV3_REPO" 2>/dev/null && git log --since="$since" --until="$until_ts" \
    --pretty='%s' --regexp-ignore-case --extended-regexp --grep='^fix' 2>/dev/null \
    | grep -iE "$alias_re" | wc -l) 2>/dev/null )
  ns_fixes="${ns_fixes:-0}"
  ntv3_fixes="${ntv3_fixes:-0}"

  total=$(( ns_fixes + ntv3_fixes ))
  counts+=("$total")
  per_add_detail+=("$(printf '  %s %s (%s): NS=%d NTV3=%d total=%d' "${sha:0:8}" "${ts:0:10}" "$alias_match" "$ns_fixes" "$ntv3_fixes" "$total")")
done

# Median
IFS=$'\n' sorted=($(sort -n <<<"${counts[*]}")); unset IFS
n=${#sorted[@]}
if (( n == 0 )); then
  median="n/a"
elif (( n % 2 == 1 )); then
  median="${sorted[$((n/2))]}"
else
  a="${sorted[$((n/2 - 1))]}"; b="${sorted[$((n/2))]}"
  median=$(( (a + b) / 2 ))
fi

echo "kpi_a_followup_commits median=$median  (N=$N adds, window=${WINDOW_DAYS}d, baseline_target=13)"
for line in "${per_add_detail[@]}"; do echo "$line"; done

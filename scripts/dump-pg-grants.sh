#!/usr/bin/env bash
# T-P1-05 — least-privilege audit: dump live PG role attributes + public-schema
# grant matrix + per-role timeout settings as a machine-readable YAML snapshot.
#
# READ-ONLY. Runs only SELECTs against pg_roles / information_schema /
# pg_db_role_setting — it never ALTERs, GRANTs, or REVOKEs anything. Safe to run
# against the live cluster.
#
# Usage:
#   scripts/dump-pg-grants.sh > docs/sys_docs/_evidence/2026-07/captured_grants.yaml
#
# This is a RECONCILIATION gate, NOT an automatic live-drift detector: nothing
# re-runs this in CI. `tests/test_p1_least_privilege.py` compares the COMMITTED
# captured_grants.yaml against the sanctioned expected_grants.yaml, so it catches
# a human editing one file without the other. To catch LIVE drift you must re-run
# this script and commit the result — do so after any grant change.
#
# The grant matrix is captured as the actual {table -> [privileges]} SET per role
# (not aggregate counts) so a same-count table swap (REVOKE SELECT on tableA,
# GRANT SELECT on secret tableB) cannot evade the gate (R1 audit A2).
set -euo pipefail

CONTAINER="${PG_CONTAINER:-nt-v3-postgres}"
PG_USER="${PG_AUDIT_USER:-nt_trading_ops}"
PG_DB="${PG_AUDIT_DB:-nt_trading}"

# Plain query (no role parameter).
psql() { docker exec "$CONTAINER" psql -U "$PG_USER" -d "$PG_DB" -At -F '|' -c "$1"; }
# Role-parameterised query — role name is bound as a psql variable and referenced
# with :'r' (quote+escape), so a role name containing a quote cannot inject SQL
# (R1 audit A4). NB: psql performs variable interpolation only for queries read
# from stdin/-f, NOT for -c, so the SQL is piped in.
psql_r() {
  local role="$1" sql="$2"
  printf '%s\n' "$sql" | docker exec -i "$CONTAINER" psql -U "$PG_USER" -d "$PG_DB" -At -F '|' -v r="$role"
}

echo "# captured_grants.yaml — live PG least-privilege snapshot (read-only)."
echo "# Regenerate: scripts/dump-pg-grants.sh > docs/sys_docs/_evidence/2026-07/captured_grants.yaml"
echo "# Source of truth is the LIVE cluster; do not hand-edit — re-run the script."
echo "roles:"

ROLES=$(psql "SELECT rolname FROM pg_roles WHERE rolname NOT LIKE 'pg\_%' ORDER BY rolname;")
for role in $ROLES; do
  attrs=$(psql_r "$role" "SELECT rolsuper,rolcreaterole,rolcreatedb,rolreplication,rolbypassrls,rolcanlogin FROM pg_roles WHERE rolname=:'r';")
  IFS='|' read -r su cr cd rep brls login <<< "$attrs"
  b() { [[ "$1" == "t" ]] && echo true || echo false; }
  echo "  ${role}:"
  echo "    attributes: {superuser: $(b "$su"), createrole: $(b "$cr"), createdb: $(b "$cd"), replication: $(b "$rep"), bypassrls: $(b "$brls"), login: $(b "$login")}"
  echo "    table_grants:"
  # One line per granted table: "table: [PRIV1, PRIV2, ...]" (privs sorted).
  grants=$(psql_r "$role" "SELECT table_name, string_agg(privilege_type, ', ' ORDER BY privilege_type) FROM information_schema.role_table_grants WHERE table_schema='public' AND grantee=:'r' GROUP BY table_name ORDER BY table_name;")
  if [[ -z "$grants" ]]; then
    echo "      {}"
  else
    while IFS='|' read -r tbl privs; do
      [[ -z "$tbl" ]] && continue
      echo "      ${tbl}: [${privs}]"
    done <<< "$grants"
  fi
  timeouts=$(psql_r "$role" "SELECT coalesce(array_to_string(setconfig, '; '), '') FROM pg_db_role_setting s JOIN pg_roles r ON r.oid=s.setrole WHERE r.rolname=:'r';")
  echo "    role_settings: \"${timeouts}\""
done

"""PF6.4 static/non-live restore contract tests."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess

import pytest


REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests/v4/fixtures/restore_cases.json"
SPEC = REPO / "docs/superpowers/specs/2026-12-21-v4-pf6-restore-contract.md"
RESTORE_SCRIPT = REPO / "scripts/restore.sh"
CONTRACT_MARKER = "NT_V4_PF64_RESTORE_CONTRACT_V1"

EXPECTED_CASE_IDS = {
    "restore.stop_every_writer",
    "restore.isolated_copy",
    "restore.checksum_schema_verification",
    "restore.rebuild_projections",
    "restore.detect_uncertain_commands",
    "restore.post_backup_venue_delta_tieout",
    "restore.preserve_paused_killed",
    "restore.failure_stays_stopped_or_reducing",
}

EXPECTED_WRITERS = {
    "manager",
    "supervisor",
    "strategy",
    "recovery-worker",
    "ingestion",
    "accounting-coordinator",
    "spot-accounting-coordinator",
    "backup-scheduler",
}

EXPECTED_DELTA_COMPONENTS = {
    "orders",
    "fills",
    "fees",
    "funding",
    "cashflows",
    "assets",
    "wallets",
}


def _strict_json_loads(text: str) -> dict:
    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(text, object_pairs_hook=reject_duplicate_keys)


def _fixture() -> dict:
    payload = _strict_json_loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(payload) == {"schema_version", "task", "status", "contract", "cases"}
    assert payload["schema_version"] == "nt-v4-pf6-restore-cases/v1"
    assert payload["task"] == "V4-PF6.4"
    assert payload["status"] == "offline_static_non_live_only"
    return payload


def _contract_from_spec() -> dict:
    text = SPEC.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"<!-- {CONTRACT_MARKER}_BEGIN -->\s*```json\s*(.*?)\s*```\s*"
        rf"<!-- {CONTRACT_MARKER}_END -->",
        re.DOTALL,
    )
    matches = pattern.findall(text)
    assert len(matches) == 1, f"expected one {CONTRACT_MARKER} JSON block"
    return _strict_json_loads(matches[0])


def test_pf64_fixture_is_complete_and_fail_closed() -> None:
    payload = _fixture()
    contract = payload["contract"]

    assert contract["runtime_effect"] is False
    assert contract["venue_mutation"] is False
    assert contract["database_execution"] is False
    assert contract["writers"] == sorted(EXPECTED_WRITERS)
    assert contract["venue_delta_components"] == sorted(EXPECTED_DELTA_COMPONENTS)
    assert contract["failure_states"] == ["STOPPED", "REDUCING"]
    assert contract["entry_admission_on_failure"] == "DENY"
    assert contract["writer_inventory"] == "required_and_exact"
    assert contract["receipt_binding"] == "sha256_bound_to_attempt_target_and_backup"
    assert set(contract["required_receipts"]) == {
        "backup_checksum",
        "schema_revision",
        "migration_compatibility",
        "projection_rebuild_receipt",
        "uncertain_command_classification",
        "complete_venue_delta",
        "venue_delta_tieout",
        "durable_lifecycle_state",
        "restore_receipt",
        "writer_inventory",
        "receipt_binding",
    }
    assert contract["required_bindings"] == [
        "binding_integrity",
        "restore_attempt_id",
        "active_database",
        "target_database",
        "source_identity",
        "accounting_epoch",
        "v3_processes",
        "restart_policy_fenced",
        "credential_revocation",
        "backup_file_sha256",
        "writer_inventory_sha256",
        "schema_manifest_sha256",
        "lifecycle_state_sha256",
        "uncertain_commands_sha256",
        "projection_receipt_sha256",
        "venue_delta_receipt_sha256",
        "receipt_sha256",
        "backup_manifest_sha256",
        "backup_snapshot_sha256",
    ]

    cases = {case["id"]: case for case in payload["cases"]}
    assert set(cases) == EXPECTED_CASE_IDS
    for case in payload["cases"]:
        assert set(case) == {
            "id",
            "required_evidence",
            "outcome",
            "must_not",
            "requirements",
            "mutates_venue",
            "auto_remediation",
        }
        assert case["required_evidence"]
        assert case["outcome"]
        assert case["mutates_venue"] is False
        assert case["auto_remediation"] is False


def test_pf64_spec_is_machine_readable_and_matches_fixture() -> None:
    payload = _fixture()
    contract = _contract_from_spec()

    assert contract["schema_version"] == "nt-v4-pf6-restore-contract/v1"
    assert contract["task"] == "V4-PF6.4"
    assert contract["verification_scope"] == "static_non_live"
    assert contract["runtime_effect"] is False
    assert contract["venue_mutation"] is False
    assert contract["database_execution"] is False
    assert set(contract["case_ids"]) == EXPECTED_CASE_IDS
    assert contract["writers"] == payload["contract"]["writers"]
    assert contract["venue_delta_components"] == payload["contract"]["venue_delta_components"]
    assert contract["required_bindings"] == payload["contract"]["required_bindings"]
    assert contract["controls"]["required_receipts"] == payload["contract"]["required_receipts"]
    assert contract["controls"]["receipt_binding"] == payload["contract"]["receipt_binding"]
    assert contract["controls"]["writer_inventory"] == payload["contract"]["writer_inventory"]


def test_restore_script_is_fail_closed_and_isolated() -> None:
    text = RESTORE_SCRIPT.read_text(encoding="utf-8")

    for required in (
        "set -euo pipefail",
        "NT_V4_RESTORE_APPROVAL",
        "NT_V4_RESTORE_TARGET_DB",
        "NT_V4_RESTORE_BACKUP_MANIFEST",
        "NT_V4_RESTORE_SCHEMA_MANIFEST",
        "NT_V4_RESTORE_LIFECYCLE_STATE",
        "NT_V4_RESTORE_UNCERTAIN_COMMANDS",
        "NT_V4_RESTORE_PROJECTION_RECEIPT",
        "NT_V4_RESTORE_VENUE_DELTA_RECEIPT",
        "NT_V4_RESTORE_WRITER_INVENTORY",
        "NT_V4_RESTORE_RECEIPT_BINDING",
        "NT_V4_RESTORE_ATTEMPT_ID",
        "restore_attempt_id",
        "backup_file_sha256",
        "writer_inventory_sha256",
        "receipt_sha256",
        "target_database",
        "NT_V4_RESTORE_RECEIPT",
        "NT_V4_RESTORE_SOURCE_IDENTITY",
        "NT_V4_RESTORE_ACCOUNTING_EPOCH",
        "nt.v4.restore.writer",
        "BACKUP_SNAPSHOT",
        "backup_snapshot_sha256",
        "backup_manifest_sha256",
        "final_snapshot_digest",
        "BACKUP_DIGEST",
        "POST_BACKUP_DELTA_TIEOUT=VERIFIED",
        "STOPPED",
        "REDUCING",
        "sha256sum",
        "schema_revision",
        "projection_rebuild_receipt",
        "complete_venue_delta",
        "PAUSED",
        "KILLED",
    ):
        assert required in text, required

    for writer in EXPECTED_WRITERS:
        assert writer in text, writer

    assert '[[ "$TARGET_DB" != "$ACTIVE_DB" ]]' in text
    assert 'docker compose "${COMPOSE_ARGS[@]}" stop "${RESTORE_WRITERS[@]}"' in text
    assert "WRITERS_FENCED=true" in text
    assert "--filter 'label=nt.v4.restore.writer'" in text
    assert "--format '{{.ID}}|{{.Label \"com.docker.compose.service\"}}'" in text
    assert 'require_binding_value "binding_integrity" "verified"' in text
    assert "sort \"$WRITER_INVENTORY\"" in text
    assert "require_bound_hash" in text
    assert "RESTORE_NOT_READY_UNTIL_POST_BACKUP_DELTA_TIES_OUT" not in text
    assert "READINESS=DENY" in text

    required_binding_keys = (
        "binding_integrity",
        "restore_attempt_id",
        "active_database",
        "target_database",
        "source_identity",
        "accounting_epoch",
        "v3_processes",
        "restart_policy_fenced",
        "credential_revocation",
        "backup_file_sha256",
        "writer_inventory_sha256",
        "schema_manifest_sha256",
        "lifecycle_state_sha256",
        "uncertain_commands_sha256",
        "projection_receipt_sha256",
        "venue_delta_receipt_sha256",
        "receipt_sha256",
        "backup_manifest_sha256",
        "backup_snapshot_sha256",
    )
    for key in required_binding_keys:
        assert f'require_binding_value "{key}"' in text or f'require_bound_hash "{key}"' in text, key

    assert text.index("docker compose \"${COMPOSE_ARGS[@]}\" stop") < text.index(
        "mandatory pre-restore snapshot"
    )
    assert text.index("mandatory pre-restore snapshot") < text.index(
        "verifying immutable backup and schema evidence"
    )
    assert text.index("verifying immutable backup and schema evidence") < text.index(
        "loading backup into isolated target only"
    )
    assert 'require_receipt_line "$RESTORE_RECEIPT"' in text
    assert text.index('require_receipt_line "$RESTORE_RECEIPT"') < text.index(
        "stopping every V4 writer"
    )
    assert text.index("backup checksum manifest does not bind") < text.index(
        "BACKUP_SNAPSHOT="
    )
    assert text.index("BACKUP_SNAPSHOT=") < text.index("loading backup into isolated target only")
    assert text.index("final_snapshot_digest") < text.index(
        'if ! gunzip -c "$BACKUP_FILE"'
    )
    assert text.index("isolated target existence could not be verified") < text.index(
        "CREATE DATABASE"
    )
    assert text.index("venue_delta_tieout") < text.index("POST_BACKUP_DELTA_TIEOUT=VERIFIED")
    assert '*) failure_state="REDUCING" ;;' in text
    assert text.index("loading backup into isolated target only") < text.index(
        "projection_rebuild_receipt"
    )

    forbidden = (
        "DROP DATABASE",
        "docker compose \"${COMPOSE_ARGS[@]}\" up",
        "|| true",
        "Continue anyway",
        "read -rp",
        "read -r confirm",
        "restore with active writer",
    )
    for unsafe in forbidden:
        assert unsafe not in text, unsafe


def test_restore_script_passes_bash_syntax_without_executing_it() -> None:
    result = subprocess.run(
        ["bash", "-n", str(RESTORE_SCRIPT)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


# Run only this fixed text parser against synthetic stdin. Never execute or
# source the restore wrapper. Assert the production call sites use these bytes.
_RECEIPT_PARSER = r"""
    !/^[a-z][a-z0-9_]*=[!-~]([ -~]*[!-~])?$/ || seen[$1]++ { invalid=1 }
    $1 == expected_key { found=1; value=substr($0, index($0, "=") + 1) }
    END { if (invalid || !found) exit 1; print value }
"""


def _receipt_value(key: str, synthetic: str) -> subprocess.CompletedProcess:
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    assert f'''  LC_ALL=C awk -F= -v expected_key="$key" '{_RECEIPT_PARSER}' < "$path"''' in script
    return subprocess.run(
        ["awk", "-F=", "-v", f"expected_key={key}", _RECEIPT_PARSER],
        input=synthetic, env={"LC_ALL": "C"}, text=True, capture_output=True, check=False,
    )


@pytest.mark.parametrize("key,value", [
    ("state", "PAUSED"), ("state", "KILLED"), ("uncertain_commands", "0"),
    ("restore_attempt_id", "v4.1:2-3"), ("venue_delta_tieout", "verified"),
    ("source_identity", "account=scope 2"), ("accounting_epoch", "001"),
])
def test_unique_receipt_field_preserves_exact_text(key: str, value: str) -> None:
    result = _receipt_value(key, f"other=value\n{key}={value}\n")
    assert result.returncode == 0 and result.stdout == value + "\n"


@pytest.mark.parametrize("key,good,bad", [
    ("state", "PAUSED", "RUNNING"), ("state", "KILLED", "PAUSED"),
    ("uncertain_commands", "0", "1"), ("projection_checksum", "verified", "failed"),
    ("venue_delta_tieout", "verified", "failed"), ("schema_revision", "018", "017"),
    ("target_database", "copy", "active"), ("binding_integrity", "verified", "verified"),
])
@pytest.mark.parametrize("reverse", [False, True])
def test_conflicting_receipt_fields_never_prove_success(key, good, bad, reverse) -> None:
    values = (bad, good) if reverse else (good, bad)
    result = _receipt_value(key, "".join(f"{key}={v}\n" for v in values))
    assert result.returncode != 0 and not result.stdout


@pytest.mark.parametrize("extra", [
    "state", " state=RUNNING", "state =RUNNING", "STATE=RUNNING", "state=",
    "other= leading", "other=trailing ", "other=a\x00b", "other=bad\r",
    "other=bad\ttext", "other=x\nother=y", "other=非", "",
])
def test_malformed_or_ambiguous_receipt_denied(extra: str) -> None:
    result = _receipt_value("state", f"state=KILLED\n{extra}\n")
    assert result.returncode != 0 and not result.stdout


def test_receipt_guards_require_unique_values_before_comparison() -> None:
    assert _receipt_value("state", "prior_state=PAUSED\n").returncode != 0
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    _assert_receipt_guards(script)


def _assert_receipt_guards(script: str) -> None:
    # Compare complete statements, including the failure paths. A token
    # in a comment, a disabled check or a trailing fallback is not a guard.
    assert 'set -euo pipefail\nshopt -u nocasematch\n' in script
    assert 'shopt -s nocasematch' not in script
    assert 'grep -Fqx "$line"' not in script
    assert "grep -Eq '^state=" not in script
    for guard in (
        '  if ! actual="$(receipt_value "$path" "${line%%=*}")"; then',
        '  if ! actual="$(receipt_value "$RECEIPT_BINDING" "$key")"; then',
        'if ! preserved_state="$(receipt_value "$LIFECYCLE_STATE" "state")"; then',
    ):
        indent = ' ' * (len(guard) - len(guard.lstrip()))
        pattern = re.escape(guard) + rf'\n{indent}  fail_restore "[^"\n]+"\n{indent}fi$'
        assert re.search("^" + pattern, script, re.MULTILINE)
    for check in (
        '  [[ "$actual" == "${line#*=}" ]] ||',
        '  [[ "$actual" == "$expected" ]] ||',
        '[[ "$preserved_state" == PAUSED || "$preserved_state" == KILLED ]] ||',
    ):
        pattern = re.escape(check + " \\") + r'\n +fail_restore "[^"\n]+"$'
        assert re.search("^" + pattern, script, re.MULTILINE)
    expected = '''  require_binding_value "$key" "$actual"
require_binding_value "binding_integrity" "verified"
require_binding_value "restore_attempt_id" "$RESTORE_ATTEMPT_ID"
require_binding_value "active_database" "$ACTIVE_DB"
require_binding_value "target_database" "$TARGET_DB"
require_binding_value "source_identity" "$SOURCE_IDENTITY"
require_binding_value "accounting_epoch" "$ACCOUNTING_EPOCH"
require_binding_value "v3_processes" "absent"
require_binding_value "restart_policy_fenced" "verified"
require_binding_value "credential_revocation" "verified"
require_binding_value "backup_file_sha256" "$BACKUP_DIGEST"
require_bound_hash "backup_manifest_sha256" "$BACKUP_MANIFEST"
require_bound_hash "writer_inventory_sha256" "$WRITER_INVENTORY"
require_bound_hash "schema_manifest_sha256" "$SCHEMA_MANIFEST"
require_bound_hash "lifecycle_state_sha256" "$LIFECYCLE_STATE"
require_bound_hash "uncertain_commands_sha256" "$UNCERTAIN_COMMANDS"
require_bound_hash "projection_receipt_sha256" "$PROJECTION_RECEIPT"
require_bound_hash "venue_delta_receipt_sha256" "$VENUE_DELTA_RECEIPT"
require_bound_hash "receipt_sha256" "$RESTORE_RECEIPT"
require_receipt_line "$RESTORE_RECEIPT" "restore_attempt_id=${RESTORE_ATTEMPT_ID}"
require_receipt_line "$RESTORE_RECEIPT" "target_database=${TARGET_DB}"
require_receipt_line "$RESTORE_RECEIPT" "backup_boundary=verified"
require_binding_value "backup_snapshot_sha256" "$snapshot_digest"
require_receipt_line "$SCHEMA_MANIFEST" "source_immutable=verified"
require_receipt_line "$SCHEMA_MANIFEST" "schema_revision=${EXPECTED_SCHEMA_REVISION}"
require_receipt_line "$SCHEMA_MANIFEST" "migration_compatibility=verified"
require_receipt_line "$LIFECYCLE_STATE" "state_hash_or_version=verified"
require_receipt_line "$UNCERTAIN_COMMANDS" "uncertain_commands=0"
require_binding_value "backup_snapshot_sha256" "$final_snapshot_digest"
require_receipt_line "$PROJECTION_RECEIPT" "projection_rebuild_receipt=verified"
require_receipt_line "$PROJECTION_RECEIPT" "projection_checksum=verified"
require_receipt_line "$PROJECTION_RECEIPT" "row_or_event_counts=verified"
require_receipt_line "$VENUE_DELTA_RECEIPT" "backup_boundary=verified"
require_receipt_line "$VENUE_DELTA_RECEIPT" "complete_venue_delta=verified"
require_receipt_line "$VENUE_DELTA_RECEIPT" "journal_ingestion=verified"
require_receipt_line "$VENUE_DELTA_RECEIPT" "venue_delta_tieout=verified"
for component in orders fills fees funding cashflows assets wallets; do
  require_receipt_line "$VENUE_DELTA_RECEIPT" "venue_delta_${component}=verified"'''.splitlines()
    before_success = script.split('echo "RESTORE_OUTCOME=ISOLATED_COPY', 1)[0]
    calls = [line for line in before_success.splitlines() if line.lstrip().startswith((
        "require_binding_value ", "require_bound_hash ", "require_receipt_line ", "for component in ",
    ))]
    assert calls == expected


@pytest.mark.parametrize("marker", [
    'require_receipt_line "$UNCERTAIN_COMMANDS" "uncertain_commands=0"',
    'require_receipt_line "$VENUE_DELTA_RECEIPT" "venue_delta_tieout=verified"',
    'require_bound_hash "lifecycle_state_sha256" "$LIFECYCLE_STATE"',
    'require_binding_value "credential_revocation" "verified"',
    'fail_restore "missing or ambiguous lifecycle state"',
    'fail_restore "receipt-binding mismatch for ${key}"',
    'fail_restore "receipt mismatch for ${line%%=*} in ${path}"',
    "shopt -u nocasematch",
])
@pytest.mark.parametrize("change", ["", "# {}", "{} || :"])
def test_static_receipt_checks_detect_disabled_guards(marker: str, change: str) -> None:
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    _assert_receipt_guards(script)
    assert script.count(marker) == 1
    with pytest.raises(AssertionError):
        _assert_receipt_guards(script.replace(marker, change.format(marker)))


@pytest.mark.parametrize("writer", sorted(EXPECTED_WRITERS))
@pytest.mark.parametrize("pattern,present", [
    ("", False), ("{}", True), ("{}\nreader", True), ("reader\n{}", True),
    ("reader\n{}\nother", True), ("{0}-aux\nother-{0}", False),
])
def test_writer_membership_uses_literal_lines_without_an_external_lookup(writer, pattern, present):
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    start = script.index('for writer in "${RESTORE_WRITERS[@]}"')
    end = script.index('if ! labeled_running_writers=', start)
    assert script.index("writer stop state could not be verified") < start < end
    assert end < script.index("WRITERS_FENCED=true")
    comparison = r"""[[ $'\n'"$running_writers"$'\n' == *$'\n'"$writer"$'\n'* ]]"""
    assert script[start:end] == (
        'for writer in "${RESTORE_WRITERS[@]}"; do\n'
        f'  if {comparison}; then\n'
        '    fail_restore "writer remains running: $writer"\n'
        '  fi\n'
        'done\n'
    )
    # Only the fixed expression above with synthetic positional arguments.
    # No shell code is read from the wrapper and no services are queried.
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c",
         'running_writers=$1\nwriter=$2\n' + comparison, "probe", pattern.format(writer), writer],
        env={"LC_ALL": "C"}, capture_output=True, check=False,
    )
    assert result.returncode == (0 if present else 1)


def _assert_writer_fence(script: str) -> None:
    arrays = re.findall(r"^RESTORE_WRITERS=\(\n([^)]*)\n\)$", script, re.MULTILINE)
    assert len(arrays) == 1
    assert sorted(arrays[0].splitlines()) == sorted(f"  {name}" for name in EXPECTED_WRITERS)
    assert script.count("WRITERS_FENCED=true") == 1
    assert '\n  exit 1\n}\n\nrequire_file()' in script
    assert r"""if ! running_writers="$(docker compose "${COMPOSE_ARGS[@]}" ps --status running --services)"; then
  fail_restore "writer stop state could not be verified"
fi
for writer in "${RESTORE_WRITERS[@]}"; do
""" in script
    assert r"""done
if ! labeled_running_writers="$(docker ps --filter 'label=nt.v4.restore.writer' --filter status=running \
    --format '{{.ID}}|{{.Label "com.docker.compose.service"}}')"; then
  fail_restore "labeled writer inventory could not be verified"
fi
[[ -z "$labeled_running_writers" ]] || \
  fail_restore "unknown or declared writer remains running"
WRITERS_FENCED=true
""" in script


def test_writer_fence_requires_all_writers_and_both_inventories():
    _assert_writer_fence(RESTORE_SCRIPT.read_text(encoding="utf-8"))


@pytest.mark.parametrize("marker", [
    "  accounting-coordinator",
    '  fail_restore "writer stop state could not be verified"',
    '  fail_restore "labeled writer inventory could not be verified"',
    '  fail_restore "unknown or declared writer remains running"',
    "  exit 1",
])
@pytest.mark.parametrize("change", ["", "# {}"])
def test_writer_fence_rejects_disabled_denials(marker, change):
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    _assert_writer_fence(script)
    assert script.splitlines().count(marker) == 1
    mutated = script.replace("\n" + marker + "\n", "\n" + change.format(marker) + "\n")
    with pytest.raises(AssertionError):
        _assert_writer_fence(mutated)


# Fixed parsers only, never a command extracted from the wrapper.
_EMPTY_TARGET = "END { exit (NR != 0) }"
_ONE_REVISION = "{ rev=$0 } END { if (NR != 1 || rev !~ /^[!-~]+$/) exit 1; print rev }"


def _assert_query_fences(script):
    assert "\nset -euo pipefail\nshopt -u nocasematch\n" in script
    assert rf'''
if ! docker exec -i "$PG_CONTAINER" psql -U "$PG_USER" -d postgres -Atqc \
    "SELECT 1 FROM pg_database WHERE datname='${{TARGET_DB}}'" | LC_ALL=C awk '{_EMPTY_TARGET}'; then
  fail_restore "isolated target existence could not be verified"
fi
''' in script
    assert rf'''
if ! restored_revision="$(docker exec -i "$PG_CONTAINER" psql -U "$PG_USER" -d "$TARGET_DB" -Atqc \
    "SELECT version_num FROM alembic_version" | LC_ALL=C awk '{_ONE_REVISION}')"; then
  fail_restore "restored schema revision could not be read"
fi
[[ "$restored_revision" == "$EXPECTED_SCHEMA_REVISION" ]] || \
  fail_restore "restored schema revision mismatch: ${{restored_revision:-missing}}"
''' in script


@pytest.mark.parametrize("raw", ["", "\n", "1\n", "0\n", " \n", "1\n1\n", "notice\n", "\x00"])
def test_target_absence_requires_empty_successful_output(raw):
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    _assert_query_fences(script)
    result = subprocess.run(["awk", _EMPTY_TARGET], input=raw, text=True,
                            env={"LC_ALL": "C"}, capture_output=True, check=False)
    assert (result.returncode == 0) is (raw == "")


@pytest.mark.parametrize("raw", [
    "", "\n", "018_epoch_owned_progress\n", "001\n", "018_epoch_\nowned_progress\n",
    "018_ epoch_owned_progress\n", "018_epoch_owned_progress\n\n", " 018\n", "018\t",
    "018\r\n", "018\x00", "018\n018\n", "018\n019\n", "018",
])
def test_schema_evidence_is_one_exact_token(raw):
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    _assert_query_fences(script)
    result = subprocess.run(["awk", _ONE_REVISION], input=raw, text=True,
                            env={"LC_ALL": "C"}, capture_output=True, check=False)
    if re.fullmatch(r"[!-~]+\n?", raw):
        assert result.returncode == 0 and result.stdout == raw.removesuffix("\n") + "\n"
    else:
        assert result.returncode != 0 and not result.stdout


@pytest.mark.parametrize("prefix", [
    "set -euo pipefail", "shopt -u nocasematch",
    '  fail_restore "isolated target existence',
    '  fail_restore "restored schema revision could not',
    '  fail_restore "restored schema revision mismatch:',
])
def test_query_fences_reject_disabled_guards(prefix):
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    _assert_query_fences(script)
    line, = [row for row in script.splitlines() if row.startswith(prefix)]
    for replacement in ("# " + line, "  :"):
        with pytest.raises(AssertionError):
            _assert_query_fences(script.replace(line, replacement))


@pytest.mark.parametrize("parser,output", [(_EMPTY_TARGET, ""), (_ONE_REVISION, "018_epoch_owned_progress\n")])
@pytest.mark.parametrize("status", [0, 1, 2, 127])
def test_synthetic_producer_failure_overrides_acceptable_output(parser, output, status):
    # Fixed producer and parser only. No command or argument from the wrapper.
    _assert_query_fences(RESTORE_SCRIPT.read_text(encoding="utf-8"))
    pipeline = r'''set -euo pipefail
if ! { printf '%s' "$1"; exit "$2"; } | LC_ALL=C awk "$3"; then
    exit 42
fi'''
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c", pipeline, "probe", output, str(status), parser],
        env={"LC_ALL": "C"}, text=True, capture_output=True, check=False,
    )
    assert result.stdout == output and not result.stderr
    assert result.returncode == (42 if status else 0)


def test_snapshot_reservation_is_exclusive_and_precedes_writer_stop(tmp_path):
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    guard = '''umask 077
PRE_DUMP_DIR="${BACKUP_DIR}/pre-restore"
if ! mkdir -p -- "$PRE_DUMP_DIR" || [[ -L "$PRE_DUMP_DIR" ]]; then
  fail_restore "pre-restore snapshot directory is unavailable"
fi
ATTEMPT_DIR="${PRE_DUMP_DIR}/restore-${RESTORE_ATTEMPT_ID}"
if ! mkdir -m 700 -- "$ATTEMPT_DIR"; then
  fail_restore "restore attempt directory is not new or cannot be reserved"
fi'''
    assert script.count(guard) == 1
    assert script.index('require_receipt_line "$RESTORE_RECEIPT" "backup_boundary=verified"') < (
        script.index(guard)
    ) < script.index('docker compose "${COMPOSE_ARGS[@]}" stop')
    assert re.findall(r"^ATTEMPT_DIR=.*$", script, re.M) == [
        'ATTEMPT_DIR="${PRE_DUMP_DIR}/restore-${RESTORE_ATTEMPT_ID}"'
    ]
    assert re.findall(r"^PRE_DUMP_FILE=.*$", script, re.M) == [
        'PRE_DUMP_FILE="${ATTEMPT_DIR}/pre-restore.sql.gz"'
    ]
    assert re.findall(r"^BACKUP_SNAPSHOT=.*$", script, re.M) == [
        'BACKUP_SNAPSHOT="${ATTEMPT_DIR}/source.sql.gz"'
    ]
    assert 'gzip -6 > "$PRE_DUMP_FILE"' in script
    assert 'cp -- "$ORIGINAL_BACKUP_FILE" "$BACKUP_SNAPSHOT"' in script

    # Exercise only the fixed directory primitive, never script content.
    def reserve(path):
        return subprocess.run(
            ["mkdir", "-m", "700", "--", str(path)], capture_output=True, check=False
        ).returncode

    attempt = tmp_path / "restore-same"
    assert reserve(attempt) == 0
    assert attempt.stat().st_mode & 0o777 == 0o700
    assert reserve(attempt) != 0
    assert reserve(tmp_path / "restore-other") == 0
    alias = tmp_path / "restore-alias"
    alias.symlink_to(attempt, target_is_directory=True)
    assert reserve(alias) != 0


def _assert_snapshot_retention(script):
    # Narrow regression guard for the reviewed wrapper, not a shell parser.
    for line in script.splitlines():
        if not line.lstrip().startswith("#"):
            assert not re.search(r"(?:^|[\s;/|&])(?:trap|rm|rmdir|unlink)(?:\s|$)", line), line


def test_snapshot_reservation_rejects_cleanup():
    _assert_snapshot_retention(RESTORE_SCRIPT.read_text(encoding="utf-8"))


@pytest.mark.parametrize("cleanup", [
    "trap cleanup EXIT",
    '/usr/bin/unlink -- "$BACKUP_SNAPSHOT"',
    'rmdir -- "$ATTEMPT_DIR"',
    'rm -- "$PRE_DUMP_FILE"',
])
def test_snapshot_reservation_detects_cleanup_mutations(cleanup):
    # These strings are test data only; no script or cleanup is executed.
    script = RESTORE_SCRIPT.read_text(encoding="utf-8")
    marker = "  exit 1\n"
    assert marker in script
    with pytest.raises(AssertionError):
        _assert_snapshot_retention(script.replace(marker, f"  {cleanup}\n{marker}", 1))

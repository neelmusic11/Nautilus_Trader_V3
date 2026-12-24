# V4-PF6.4 Restore and Disaster-Recovery Contract

Status: implemented-candidate for bounded static/non-live evidence only. This
contract does not authorize a database restore, DDL, Docker/Compose operation,
credential use, venue access, deployment, release, production mutation or
cutover.

The controlled wrapper is `scripts/restore.sh`. It is an evidence-gated
operator path: every writer is fenced before a restore, the source backup is
verified, the database target is isolated from the active database, and the
wrapper remains stopped after the isolated copy. Projection rebuild,
uncertain-command classification and complete post-backup venue-delta
ingestion/tie-out are required receipts; they are never inferred from a loaded
database. A failed or incomplete gate denies entry admission and reports
`STOPPED` when flat or `REDUCING` when open, protected or uncertain.

<!-- NT_V4_PF64_RESTORE_CONTRACT_V1_BEGIN -->
```json
{
  "schema_version": "nt-v4-pf6-restore-contract/v1",
  "task": "V4-PF6.4",
  "verification_scope": "static_non_live",
  "runtime_effect": false,
  "venue_mutation": false,
  "database_execution": false,
  "requirements": ["REC-01", "DB-01", "ACCT-01", "FND-019"],
  "case_ids": [
    "restore.checksum_schema_verification",
    "restore.detect_uncertain_commands",
    "restore.failure_stays_stopped_or_reducing",
    "restore.isolated_copy",
    "restore.post_backup_venue_delta_tieout",
    "restore.preserve_paused_killed",
    "restore.rebuild_projections",
    "restore.stop_every_writer"
  ],
  "writers": [
    "accounting-coordinator",
    "backup-scheduler",
    "ingestion",
    "manager",
    "recovery-worker",
    "spot-accounting-coordinator",
    "strategy",
    "supervisor"
  ],
  "venue_delta_components": [
    "assets",
    "cashflows",
    "fees",
    "fills",
    "funding",
    "orders",
    "wallets"
  ],
  "required_bindings": [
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
    "backup_snapshot_sha256"
  ],
  "controls": {
    "stop_every_writer": true,
    "isolated_restore": true,
    "checksum_and_schema_verification": true,
    "projection_rebuild_receipt": true,
    "uncertain_command_detection": true,
    "post_backup_venue_delta_ingestion": true,
    "post_backup_venue_delta_tieout": true,
    "preserve_states": ["PAUSED", "KILLED"],
    "failure_states": ["STOPPED", "REDUCING"],
    "entry_admission_on_failure": "DENY",
    "writer_inventory": "required_and_exact",
    "receipt_binding": "sha256_bound_to_attempt_target_and_backup",
    "required_receipts": [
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
      "receipt_binding"
    ],
    "automatic_service_start": false,
    "active_database_overwrite": false
  }
}
```
<!-- NT_V4_PF64_RESTORE_CONTRACT_V1_END -->

## Acceptance and rollback

Acceptance is limited to the static fixture/test, shell syntax, documentation
traceability, fleet-lock hashes and exact-head CI. A future runtime qualification
must additionally prove RPO/RTO, restore-copy schema/catalog equivalence, native
cache equivalence, complete venue delta coverage and financial tie-out before
any entry admission. The rollback is to the previous committed wrapper and
fixture/spec bytes; no runtime state is created by this task.

## Receipt fields (§20.66)

Binding, restore, schema, lifecycle, uncertainty, projection and delta
receipts use one unique lowercase ASCII key per line. Keys start with
a letter; remaining characters are letters, digits or underscores.
The first equals sign separates a nonempty printable ASCII value without
leading or trailing whitespace. Internal spaces and equals signs are
literal. Blank lines, control bytes, comments, duplicate keys (including
identical values) and malformed lines invalidate the whole receipt.
A well-formed extra key cannot satisfy a missing required field. Compare
the full value, including leading zeroes. One lifecycle state is required:
PAUSED or KILLED. Neither a positive line alongside a conflicting one nor
a digest of that conflict is valid evidence. The separate checksum and
writer manifests retain their existing formats.

The static test passes synthetic text only to a fixed awk parser, checks
that its bytes and guards match the wrapper, and uses bash syntax checking.
It never invokes the restore path. It does not prove receipt authenticity,
immutability between checks, target isolation, actual restored state or
fresh post-restore tie-out; those remain runtime qualification requirements.

### Writer membership (§20.66.1)

Compare each declared writer literally against whole lines in the
captured service inventory. No external lookup exit status can stand for
absence. Fail closed on either inventory query failure or a running
writer. The static suite checks the fixed Bash expression on synthetic
service names only. Completeness and freshness of real inventory, label
coverage and persistent restart fencing still require host qualification.

### §20.66.2 Query evidence

The isolated target must be proven absent: successful inventory with
zero output rows. Any output, including a blank row, blocks creation.
Require one nonempty printable ASCII schema revision token without
whitespace and exact equality to the bound revision. Never combine
multiple versions or strip whitespace to manufacture a match. These
checks are static predicates, not proof of a performed restore.

### §20.66.3 Single-use snapshot destinations

Require a trusted, operator-controlled backup root. After the existing
receipt and binding checks, before stopping writers, require a private
new directory for the attempt under pre-restore. Never accept a link
as the pre-restore directory or reuse an attempt directory. An exclusive
mkdir must succeed; a time string or existence pre-check is insufficient.

The mandatory pre-restore dump and the checked input copy use distinct
filenames inside this directory. Preserve the directory on failure. A
new attempt needs a fresh identity and independent bindings, not cleanup
or replacement of older evidence. This is a collision guard, not a host
lease, cross-attempt writer fence or proof of backup trust or durability.

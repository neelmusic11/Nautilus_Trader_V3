-- ============================================================================
-- WS-1 Stage 4 — Cold-archive audit log (CSV+zstd cold tier)
-- ============================================================================
-- Tracks every (table, partition_key) tuple that cold-archive.sh has
-- written to the host-mounted CSV+zstd cold tier. Acts as the canonical
-- truth source for the verify-before-destroy gate in hot-tier-trim.sh
-- (the §4f CTE LEFT JOINs this table to detect un-archived partitions).
--
-- Architecture: docs/STORAGE_TIERING.md §Layer 3 + Diagrams A/B/C
-- Plan:         docs/STORAGE_TIERING_PLAN.md §4b
--
-- IDEMPOTENT — uses CREATE TABLE IF NOT EXISTS so cold-archive.sh's R-1
-- audit-table-absent recovery path can re-apply this file via psql -f
-- after a pgBackRest PITR to a time before this DDL was first applied.

CREATE TABLE IF NOT EXISTS cold_archive_log (
    id                    BIGSERIAL   PRIMARY KEY,
    table_name            TEXT        NOT NULL,
    partition_key         DATE        NOT NULL,        -- first-of-month, e.g. '2025-08-01'
    rows_archived         BIGINT      NOT NULL,        -- 0 is valid (empty-partition rule, audit-4 F-BOUND-2)
    csv_zst_bytes         BIGINT      NOT NULL,        -- stat -c%s of the .csv.zst file
    csv_zst_sha256        TEXT        NOT NULL,        -- hex sha256 of data.csv.zst (P-2)
    predicate_used        TEXT        NOT NULL,        -- exact WHERE-clause text (R-2 drift comparison; audit-only)
    predicate_canonical_v INT         NOT NULL DEFAULT 1, -- which §4d canonical predicate version writer used
    archived_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    archive_version       INT         NOT NULL DEFAULT 1, -- bumped on row-count drift OR schema mismatch (P-3)
    UNIQUE (table_name, partition_key)
);

CREATE INDEX IF NOT EXISTS idx_cold_archive_log_archived_at
    ON cold_archive_log (archived_at DESC);

-- Permissions: cold-archive.sh connects as nt_trading_ops via PGPASSFILE
-- (P-8). nt_trading_ops already has SELECT/INSERT/UPDATE on public schema
-- objects per 02_permissions.sql; no extra grant required here. If a
-- future hardening pass introduces a dedicated `cold_archiver` role
-- (audit-3 F-SEC-5 optional PoLP), grant only:
--   GRANT SELECT ON ALL TABLES IN SCHEMA public TO cold_archiver;
--   GRANT INSERT, UPDATE ON cold_archive_log TO cold_archiver;
--   GRANT USAGE, SELECT ON cold_archive_log_id_seq TO cold_archiver;

COMMENT ON TABLE cold_archive_log IS
    'WS-1 Stage 4 audit log — one row per (table, monthly partition) cold-archived. '
    'Verify-before-destroy gate in hot-tier-trim.sh LEFT JOINs this table.';

COMMENT ON COLUMN cold_archive_log.predicate_used IS
    'Exact WHERE-clause text used at archive time. AUDIT-ONLY — never eval/exec this column. '
    'R-2 drift detection compares it whitespace-insensitively against PREDICATE_CANONICAL_VERSIONS in cold-archive.sh.';

COMMENT ON COLUMN cold_archive_log.predicate_canonical_v IS
    'Version of the §4d canonical predicate text the writer used. Bumped in lockstep with §4d edits '
    '(enforced by scripts/validate-storage-predicates.sh pre-commit lint). R-2 cheap-int drift trigger.';

COMMENT ON COLUMN cold_archive_log.archive_version IS
    'Bumped on row-count drift OR schema mismatch (P-3 partition-specific _schema.json comparison). '
    'archive_version=1 means "first archive of this partition"; never bumped on first emit.';

INSERT INTO schema_migrations(filename, checksum) VALUES ('31_cold_archive_log.sql', '5c98b0d4e0f83e72ce9827e13130ac48') ON CONFLICT DO NOTHING;

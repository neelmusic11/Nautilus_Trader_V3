-- 55a_strategy_capital_pnl_summary_checksum_repair.sql
--
-- Existing-database repair for a previously generated bad tail checksum in
-- 55_strategy_capital_pnl_summary.sql. The official path is to run
-- scripts/init-db.sh: 55 is replay-safe and 55a then corrects only the known
-- legacy ledger value. Fresh init inserts the corrected 55 checksum before this
-- migration runs, so this block is a no-op there.

BEGIN;

DO $$
DECLARE
    expected_filename CONSTANT text := '55_strategy_capital_pnl_summary.sql';
    legacy_checksum CONSTANT text := '7a4e0bfb965a52bd0f95ead24832ff63';
    corrected_checksum CONSTANT text := 'f39df0927cb44242ba92f2323e210b3c';
    current_checksum text;
BEGIN
    SELECT checksum
      INTO current_checksum
      FROM schema_migrations
     WHERE filename = expected_filename
     FOR UPDATE;

    IF current_checksum IS NULL THEN
        RAISE NOTICE
            '% is not present in schema_migrations; leaving fresh/apply path to 55 tail insert',
            expected_filename;
        RETURN;
    END IF;

    IF current_checksum = corrected_checksum THEN
        RETURN;
    END IF;

    IF current_checksum = legacy_checksum THEN
        UPDATE schema_migrations
           SET checksum = corrected_checksum,
               applied_ts = NOW(),
               applied_by = CURRENT_USER
         WHERE filename = expected_filename
           AND checksum = legacy_checksum;
        RETURN;
    END IF;

    RAISE EXCEPTION
        '% checksum % is neither known legacy % nor corrected %; refusing arbitrary mismatch',
        expected_filename,
        current_checksum,
        legacy_checksum,
        corrected_checksum;
END
$$;

COMMIT;

INSERT INTO schema_migrations(filename, checksum) VALUES ('55a_strategy_capital_pnl_summary_checksum_repair.sql', 'e28ff435536b9ad6bb1720c3b661f136') ON CONFLICT DO NOTHING;

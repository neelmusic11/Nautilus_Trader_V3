-- 53_nt_core_portfolio_projection.sql rollback
-- Drops durable NT core Portfolio projection tables.

DROP TABLE IF EXISTS nt_core_account_snapshots CASCADE;
DROP TABLE IF EXISTS nt_core_portfolio_snapshots CASCADE;
DROP TABLE IF EXISTS nt_core_closed_position_ledger CASCADE;
DROP TABLE IF EXISTS nt_core_position_snapshots CASCADE;

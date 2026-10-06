-- 55_strategy_capital_pnl_summary.sql rollback
-- Drops the operator-facing strategy_capital_pnl_summary(...) projection.

DROP FUNCTION IF EXISTS strategy_capital_pnl_summary(text, date);

-- 54_verified_realized_pnl_function.sql rollback
-- Drops the pure verified_realized_pnl(...) helper.

DROP FUNCTION IF EXISTS verified_realized_pnl(
    text, text, numeric, double precision, numeric, double precision,
    numeric, double precision, numeric, double precision,
    numeric, double precision, text, integer
);

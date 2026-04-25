-- Rollback for 03_capital_pool_seed.sql.
-- Removes the default capital_pool / capital_pool_config seed rows.
-- The tables themselves are owned by 01_schema.sql.

DELETE FROM capital_pool_log;
DELETE FROM capital_pool;
DELETE FROM capital_pool_config;

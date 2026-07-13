 SELECT strategy_id,
    symbol,
    date_trunc('day'::text, fill_ts) AS fill_date,
    avg((fill_price - signal_price) / signal_price * 10000::double precision) AS avg_slippage_bp,
    stddev((fill_price - signal_price) / signal_price * 10000::double precision) AS std_slippage_bp,
    avg(EXTRACT(epoch FROM fill_ts - order_ts) * 1000::numeric) AS avg_latency_ms,
    avg((exchange_fee - estimated_fee) / NULLIF(fill_price * fill_qty, 0::double precision) * 10000::double precision) AS avg_fee_error_bp,
    count(*) AS n_fills
   FROM order_attempts
  WHERE state = 'FILLED'::text
  GROUP BY strategy_id, symbol, (date_trunc('day'::text, fill_ts));

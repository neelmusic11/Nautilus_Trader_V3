# NautilusTrader Docs Cross-Check Validation

Timestamp: 2026-08-04

Official sources checked:
- https://nautilustrader.io/docs/latest/concepts/execution/
- https://nautilustrader.io/docs/python-api-latest/config.html
- https://nautechsystems.github.io/nautilus_docs/python-api-latest/risk.html

## Official Contract Summary

The latest concepts documentation says:
- submit and submit-list commands route through `RiskEngine` unless routed through emulation or execution algorithms;
- cancel and query commands do not pass through `RiskEngine`;
- `RiskEngine` validates price/trigger precision, positive prices, quantity bounds, GTD expiry, reduce-only exposure, max notional limits, cash-account balance impact, submit/modify rate limits, and trading-state restrictions;
- submit-time failures produce `OrderDenied`; modify-time failures produce `OrderModifyRejected`;
- `HALTED` denies new submit and modify commands while cancels still pass;
- `REDUCING` allows cancels and only submit/modify commands that do not increase exposure.

The current Python API reference documents upstream `RiskEngineConfig` fields:
- `bypass`
- `max_order_submit_rate`
- `max_order_modify_rate`
- `max_notional_per_order`
- `debug`

The current Python API reference documents `LiveRiskEngineConfig` as exposing the inherited risk fields plus live queue/shutdown fields.

## NT-V3 Development Cross-Check

Verified against local source:
- `LiveRiskEngineConfig` still inherits `RiskEngineConfig`.
- The documented upstream `RiskEngineConfig` fields remain present.
- Existing pre-trade checks and trading-state gates remain before the new safety-lane egress routing.
- The local safety-lane/backlog keys are an NT-V3 fork extension, not an upstream-documented NautilusTrader public API.
- `run.py` treats those local extension keys as explicit NT-V3 live-contract keys and rejects missing keys in non-demo/non-testnet live mode.
- Active strategy YAMLs declare the local extension keys.

## Fresh Validation Evidence

Passing:
- `docs_crosscheck_ntv3_validation.txt`: 54 passed.
- `docs_crosscheck_nautilus_strategies_validation.txt`: 51 passed.

Still failing before rebuild:
- `docs_crosscheck_core_pre_rebuild_validation.txt`: 5 failed, 5 passed.

The core failures are still at the compiled-extension boundary: the imported `RiskEngine` does not yet expose `_order_submit_safety_throttler` or `_safety_backlog_*` fields. That remains expected until Step 7 rebuilds the runner image from the patched Cython source.

## Conclusion

The current development preserves the documented upstream risk-engine contract and layers NT-V3-specific safety-lane/backlog controls on top. The development is source-validated and runner/SDK/route-validated pre-rebuild, but it is not runtime-proven in NT-V3 until the Cython extension is rebuilt and the canary is restarted.

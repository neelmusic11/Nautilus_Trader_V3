# Frozen futures fleet — root cause (Bug A masking bug + Bug B underlying)

## Bug A (masking, FIXED — bind-mounted, no recompile)
`strategies/shared/sidecar_instrument_provider.py` :164 (spot) + :305 (futures):
`except Exception:` + `self._log.exception("<message only>")` — 1 arg. NT
`Logger.exception(self, str message, ex)` REQUIRES `ex` → the 1-arg call raises
`TypeError(exception() takes exactly 2 positional arguments (1 given))`, which aborts
`_connect` BEFORE the designed fallback `return await super().load_all_async()` runs → node
hangs degraded, never connects. Spot (S11) connects because its convert succeeds so line 164/165
never fires; futures convert fails so line 305/306 fires → futures fleet frozen.
FIX: `except Exception as e:` + pass `e` as the 2nd arg at both sites. Restores the fallback.

## Bug B (underlying, sidecar-payload-specific — SEPARATE sidecar-service follow-up)
The futures `msgspec.convert(envelope, BinanceFuturesExchangeInfo)` fails because the sidecar's
`get_instruments(venue="futures")` per-symbol dicts don't satisfy `BinanceFuturesSymbolInfo`
(requires ~20 fields: pair, deliveryDate, onboardDate, underlyingSubType, triggerProtect,
liquidationFee, marketTakeBound, contractType, …).
PROOF the fallback is viable (Scenario 1, NOT a Binance schema change): the SAME vendored struct
converts the REAL testnet /exchangeInfo cleanly (722 symbols; only Optional `settlePlan` absent).
See bugB_convtest.py output. So direct /exchangeInfo (the fallback) parses fine → Bug A fix
recovers the fleet. Exact sidecar-omitted field(s) = captured from the unmasked runtime
ValidationError after deploy.
IMPACT: futures strategies fall back to direct /exchangeInfo (works) but bypass the sidecar's
A-6 ≤24/24h budget → cold-start -1003 risk. Fix belongs in the instrument-provider sidecar's
futures serialization, not the strategy. Non-blocking.

## ✅ RECOVERY VERIFIED + Bug B exact field (2026-07-02T09:30)
at-v11-ho restarted with the fix → convert fallback runs → CONNECTED (data+exec engines, NUIBridge, healthy).
Bug B exact: `ValidationError(Invalid enum value 'TRADING_HALT' - at $.symbols[768].status)` — the sidecar futures
payload has a symbol with status=TRADING_HALT, not in vendored BinanceFuturesContractStatus enum. Direct
/exchangeInfo fallback SUCCEEDED → fleet recovers. Follow-up: add TRADING_HALT to the NT-core enum (or
sidecar normalize) so the sidecar fast-path is restored (else A-6 budget erosion). Evidence:
logs/at-v11-ho_RECOVERED_after-fix.log.

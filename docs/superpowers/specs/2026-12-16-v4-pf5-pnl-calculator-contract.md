# NT V4 PF5.2 Versioned PnL Calculator Contract

**Status:** approved bounded static/non-live contract evidence. This document
does not authorize database adoption, a database writer, credentials, venue
access, runtime activation, Docker, deployment, release, strategy
qualification, or cutover.

## Purpose and authority

PF5.2 defines one deterministic calculator for ACCT-02, ATTR-01 and API-01.
It consumes immutable, already-verified journal facts and signed/hashed
valuation evidence. NautilusTrader remains the only execution, order,
position, portfolio and native-risk authority. The calculator is a projection
consumer; it cannot submit orders, mutate positions, edit source facts or
replace native accounting evidence.

The implementation identity is:

```text
contract:          V4-PF5.2
calculator_id:     nt-v4-pnl
calculator_version: 1.0.0
reporting_currency: USDT
```

The input boundary is `nui/sdk/pnl_calculator.py::CalculatorInput`. It is
composed by a future approved journal reader from the append-only PF5.1
evidence. The current batch proves the pure seam with in-memory fixtures only.
The calculator never reads `live_trades`, JavaScript state, a mutable cache or
an unversioned report helper.

## Exact input model

`JournalFact` carries a source identity, economic root, strategy identity,
component, signed exact `Decimal` amount, currency, event time, source payload
hash and accounting source generation. The fact generation must match the
projection generation; mixed-epoch facts are incomplete. The accepted component vocabulary is `TRADE_REALIZED_PNL`,
`COMMISSION`, `FUNDING`, `REBATE`, `CORRECTION`,
`OPENING_ALLOCATION` and `CAPITAL_TRANSFER`. PF5.1 remains responsible for
source identity, correction/reclassification lineage, conservation and
append-only persistence.

`PositionMark` carries native position identity, instrument, explicit base
asset, side, quantity, entry price, mark price and valuation evidence. The
explicit base asset is required because native Nautilus identifiers such as
`BTCUSDT-PERP.BINANCE` are not slash-delimited. Non-USDT quote assets require
an explicit USDT conversion observation. Each valuation and conversion carries
its source identity, payload hash, valuation timestamp, observation timestamp
and source generation.

`CapitalSnapshot` carries opening/current capital, optional margin used, an
as-of timestamp and the same source-generation/evidence identity. A missing,
cross-generation or malformed capital observation is unknown; it is never
silently replaced with a configuration default.

All amounts and intermediate products remain exact `Decimal` values. Floats,
implicit binary conversion, non-finite values and silent rounding are outside
the contract.

## Projection semantics

For a complete input, the calculator emits these exact metrics:

- realised PnL: `TRADE_REALIZED_PNL` total;
- fees: `COMMISSION` total;
- funding: `FUNDING` total;
- rebates: `REBATE` total;
- correction PnL: explicit `CORRECTION` total from the canonical corrected
  journal projection;
- basis: open-position quantity multiplied by entry price and the applicable
  reporting-currency conversion;
- valuation/notional: open-position quantity multiplied by mark price and the
  applicable conversion;
- unrealised PnL: signed quantity multiplied by mark-minus-entry and the
  applicable conversion;
- gross PnL: realised plus unrealised plus correction PnL;
- net PnL: gross PnL plus fees, funding and rebates;
- capital and margin: exact values from the capital evidence;
- leverage: notional divided by positive margin evidence;
- return percentage: net PnL divided by non-zero opening capital;
- current and maximum drawdown, with percentage forms, from the deterministic
  event-time ordered net-PnL replay.

Empty journal and flat-position totals are known zero when their evidence is
complete. Known zero is not the same state as unknown.

## Freshness and fail-closed states

The projection carries `COMPLETE`, `INCOMPLETE` or `STALE` status. Every metric
also carries `KNOWN`, `UNKNOWN` or `STALE`, a string value when known, and a
reason when not known. `COMPLETE` is reserved for projections whose metrics
are all `KNOWN` and whose evidence has no outstanding reason. Any non-stale
unknown metric, including missing capital or margin evidence, makes the
projection `INCOMPLETE` rather than allowing a partially evidenced projection
to appear complete.

- duplicate replay of an identical journal identity is idempotent;
- a duplicate identity with different economic/source fields is a conflict;
- unattributed, conflicting or non-reporting-currency financial facts make
  financial PnL unknown;
- missing, wrong-generation or incomplete valuation/conversion makes
  valuation-dependent metrics unknown;
- valuation older than the declared maximum age makes valuation-dependent
  metrics stale, and net/gross/performance remain stale rather than presenting
  a partial total;
- unknown/stale evidence is never filled with zero, a legacy `live_trades`
  value, a JavaScript calculation or an optimistic carryover;
- sorting by event time and identity makes replay and differential rebuild
  order-independent.

## API and export identity

`build_versioned_pnl_api_projection` and
`render_versioned_pnl_export_csv` in `nui/manager/routers/reports.py` are
read-only adapters. Both call the same `calculate` function and canonical
serializer. The payload includes contract, calculator identity/version,
reporting currency, as-of time, journal watermark, source generation, status,
metric state/value/reason and a read-only marker.

This batch proves adapter equality with fixture data. PF7.1 remains responsible
for binding a durable journal projection query and versioned route lifecycle;
that later task must not reintroduce a `live_trades` financial authority.

## Verification and rollback

The focused contract suite is:

```text
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
python3 -m pytest -q -p no:cacheprovider \
tests/v4/test_pf5_pnl_calculator.py
```

Acceptance requires worked examples for realised/unrealised/gross/net PnL,
fees/funding/rebates, basis, valuation/conversion, capital/margin/leverage/
notional, drawdown/performance, replay/differential rebuild, exact precision,
stale valuation, incomplete attribution, duplicate conflict and API/export
equality. Broader documentation, source-lock, governance and regression gates
must also pass before the task is implemented-verified.

Rollback is additive: stop consuming the PF5.2 projection and retain the prior
versioned read surface. Never edit or delete PF5.1 journal/source facts.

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
- return percentage: net PnL divided by opening capital, expressed as a
  percentage;
- current and maximum drawdown from the deterministic event-time ordered
  net-PnL replay. Return and drawdown percentages require positive equity
  at opening, throughout replay and at the terminal mark.

Empty journal and flat-position totals are known zero when their evidence is
complete. Known zero is not the same state as unknown.

## Freshness and fail-closed states

The projection cut is inclusive. Reject journal event times after the
cut, including non-PnL transfers. Unlike journal events, positions are
a snapshot: every native position identity must occur exactly once.
Reject duplicates, even identical rows. Distinct native identities for
opposing legs of the same instrument are not duplicates.

A same-generation capital snapshot from the future is unknown. At age
30,000 ms or more it is stale, independently of any configurable mark
window. Neither case may supply capital, used margin, leverage, return
or drawdown values. Independent PnL components remain reportable when
their own inputs are valid. This check compares timestamps at the
projection cut; it does not attest the source or the age at later use.

Check the generation of every event, including opening allocations and
capital transfers. Mismatched facts invalidate journal totals and
dependent performance. Neither allocation nor transfer is trading PnL.
Leverage is stale if either notional or used margin is stale.

A transfer row cannot by itself establish the consolidated scope, matched
sides or marked-equity boundaries required by §§7.2 and 7.6. Any such row
in this input shape, or an unattributed or unvalued opening allocation,
withholds return and drawdown. Do not drop these facts to produce a
complete projection. Valid independent trading PnL is still reported.
This validation does not implement segmented cash-flow performance.

Financial tokens use ASCII case matching. A lookalike attribution or
reporting currency cannot qualify journal evidence. Reject non-ASCII
position sides, valuation assets and quote codes before case conversion.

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

## §7.6 marked-equity development method

`segmented_performance` is a pure offline method in the same calculator,
identified by `nt-v4-marked-equity/1`. It does not change the existing
`calculate`, API, export or admission contract. Its inputs must already
be authenticated, classified, converted to USDT and independently checked
for completeness. It neither infers transfer matching nor proves coverage.

- Bind each cut to one scope, methodology epoch, source generation,
  journal watermark, start time and positive reference. Supply an
  independent ordered tuple of unique cut IDs and explicit complete
  coverage, including material peaks, troughs and any loss crossing.
  Strictly increasing millisecond cuts only, 1–128, ending at the
  requested as-of time with a zero-flow mark. The valuation must be
  later than the previous cut, no later than its own cut and younger
  than 30 seconds then. This is historical freshness, not live freshness.
- MARK has zero flow. Use it for a fully paired transfer only at the
  consolidated scope where that movement is internal. EXTERNAL has a
  signed nonzero amount, including a constituent account leg. Require
  exact after = before + flow. Fees and funding remain in equity.
- Begin at index and high-water 1. Chain before / previous after,
  starting with the immutable reference, including the terminal mark.
  Current percentage drawdown compares the index to its running peak;
  amount is reference times index minus reference times peak. Track the
  most negative percentage and amount separately. Percentages use percent
  units. At the first nonpositive boundary retain CAPITAL_LOSS and its
  cut ID; withhold all numeric results. A deposit cannot reset the epoch.
  This value is not a durable breach receipt. A new approved epoch and
  external persistence are required.
- Reject unsupported or incomplete series with ValueError: no partial
  result, no inferred breach and no fallback. Decimal inputs must be
  finite, magnitude below 10^20 and exponent from −18 through 19.
  Keep exact numerator/denominator products. Round once, half-even to
  18 places per output. Reject overflow or a positive index rounding
  to zero. This is a bounded synthetic profile, not a production limit.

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

## Ordinary projection arithmetic (§20.56)

For each v1 report isolate all Decimal settings, including exponent limits,
traps and flags, from the caller and mutable defaults. Monetary sums, leg
differences, products, net and drawdown amounts must be exact. With
NUMERIC(38,18) sources, even a quantity × price × conversion product
needs at most 114 digits at common scale 54. A signed 64-bit inventory
count adds at most 19 digits; 160 allows further carries for differences
and totals. Inexact monetary operations beyond this budget raise instead
of returning COMPLETE. This is not a storage-range validation step.

Only final leverage, drawdown percentages and return percentage use the
v1 report boundary: 28 significant digits, ROUND_HALF_EVEN, with exact
power-of-ten percentage scaling retaining existing display conventions.
Reject underflow or overflow. No rounded ratio feeds monetary calculations.
API and export serialize the same values; no method, schema, Spot policy
or segmented-series change. A corrected amount is not admission evidence
without all independent checks.

## Static PF5.3 comparison values (§20.57)

`calculate_admission_values` takes trusted, already verified calculator
inputs and a separately supplied strategy ID. Require nonempty tuples of
journal facts and marked positions, all for that strategy. Reject a report
other than COMPLETE, including zero or missing margin under the existing
leverage rule. The returned view retains the original report with its
calculator ID, version, projection time in milliseconds, generation and
watermark. Its six immutable decimal strings are capital, margin_used,
realized_pnl, unrealized_pnl and net_pnl from that report, plus
negative_upnl = min(aggregate unrealized_pnl, 0). Use canonical zero and
the original exact negative text. Never subtract the loss again.

This is a strategy aggregate, not an instrument allocation. It does not
prove input coverage, validate arbitrary objects, attest an account, infer
an epoch, compute a journal root, fabricate per-value source links, sign
anything or produce the PF5.3 bundle. The caller must independently tie
the trusted cut, complete inventory, lineage and original evidence to the
decision context. Do not use the view as proof or permission. No change
to report/export metrics or runtime wiring.

## Replay scale (§20.74)

A repeated journal identity with identical source fields and numerically
equal amounts represents one fact, as in PF5.1. Decimal equality ignores
trailing zeros; fixed-point report text does not. Among equivalent copies
retain the largest supplied decimal exponent (least fractional scale).
This selects an observation without normalizing or rounding it. Keep a
single observation unchanged. Reordering a fixed batch must not change
API, CSV or comparison values. Different amounts or source fields remain
a conflict. This is not permission to discard a changed source hash.

The currency and attribution token types are part of that comparison
because the calculator checks for plain text. An enum and a plain string
can compare equal but provide different validation results. Reject that
conflict before selecting a scale, in either order.

## Exact evidence records (§20.77)

Require a CalculatorInput with tuples of JournalFact and PositionMark
records at calculation time. Reject other request, inventory or row
types with TypeError before arithmetic. The ordinary report still
permits empty tuples. The comparison view does not.

Only an exact CapitalSnapshot, or an exact ValuationEvidence for the mark
and any required conversion, can supply that observation. Treat absent
and wrong-type observations as unavailable, without reading substitute
attributes. Preserve known independent components. Withhold dependent
metrics in the report, API and CSV and deny a comparison on incomplete
evidence. Typed observations still have to satisfy the constructor,
generation, freshness and consistency rules. A USDT leg cannot carry
a conversion. Type checks do not authenticate a payload or establish
that the inventory is complete.

## Ordinary replay peaks and percentage availability (§20.78)

Replay eligible components in the established event order, starting
at opening capital. Include the final opening-plus-net observation
exactly once; it can contain an unrealized loss. Compare every loss
with its own running peak. Track the most negative signed amount
and the most negative percentage separately. A later high cannot
reduce a previously observed maximum percentage loss. Compare the
ratios before final v1 rounding. This replay does not supply historical
observations that were never in the input.

A nonpositive opening, intermediate or terminal replay equity invalidates
return and drawdown percentages, including maximum drawdown percentage.
Use UNKNOWN, not zero, even if the last value is positive. The report
is incomplete and cannot establish an admission comparison. Preserve
independent known PnL. An ordinary replay is not the §7.6 marked series,
a durable capital-loss record or authority to reset an epoch.

### Policy equity at a single cut (§20.85)

`calculate_policy_equity` returns a separate immutable diagnostic,
`nt-v4-policy-equity/1`. Supply a trusted expected PolicyCut and a
complete EntitlementCheckpoint. Match account UID, epoch, strategy,
execution identity digest (including product, configuration and fence),
journal root, source generation, watermark, as-of millisecond, policy
revision and digest, and checkpoint digest exactly. Compare generation,
watermark and time directly with the request; require strategy coverage
through the comparison view. The caller must independently authenticate
the envelope, the roots and their payloads, including both amounts. The
request itself cannot prove account or instrument provenance. Matching
labels alone are insufficient. No signature or wall-clock check here.

Require exact NUMERIC(38,18)-representable USDT inputs: signed raw
entitlement and nonnegative approved maximum. Never infer entitlement
from current capital, margin or net PnL: an unallocated gain need not
reverse an earlier entitlement debit. Reuse the complete calculator
comparison once at the supplied cut, including its freshness checks.
For total unrealized PnL U across the strategy:

- C_policy = max(0, min(raw entitlement, hard capital maximum)).
- E_policy = max(0, C_policy + min(U, 0)).

Offset gains and losses before taking the negative part. A positive
aggregate contributes nothing. Preserve full derived precision. Missing,
inconsistent or incomplete evidence raises ValueError (unavailable),
not a zero result. An evidenced zero is valid. No change to v1 reporting,
margin-based leverage, six comparison strings, API or export. This is
not a collateral bound, E_admit, a gross limit or permission to trade.

### Synthetic capital ceilings (§20.91)

`calculate_capital_ceilings` is a distinct replay diagnostic
(`nt-v4-capital-ceilings/1`). Require the §20.85 expected cut and
calculator input, a NormalizedCollateral record and GrossLimits
including its EntitlementCheckpoint. The caller authenticates the cut,
valuation inventory, limit policy, records and the two independent pins.
Never derive trusted pins from the submitted records.

Pin each exact record as lowercase SHA-256 of compact sorted-key ASCII
JSON with keys `schema` and `record`. Use `nt-v4-collateral/1` for the
collateral record and `nt-v4-gross-limits/1` for limits. Encode nested
dataclasses as field dictionaries. Decimal fields are fixed-point strings
(Python format f, retaining fractional trailing zeros). No floats. The
three additional amounts must be nonnegative and meet the same §20.85
bounds. Confirm every coverage flag literally true, including pending
orders, liabilities, reservations, treasury and suspense, and require
USDT collateral already inclusive of unrealized PnL. The observation
must be no later than the calculation cut and younger than 30,000 ms
there. Incomplete, stale, mismatched or unsupported evidence is unavailable
(ValueError), not zero. This does not measure current wall-clock age.

Compute policy equity once. E_admit is the lesser of E_policy and
the supplied collateral ceiling, without subtracting unrealized losses
again. The gross ceiling is the lesser of the hard gross maximum and
maximum leverage times E_admit. Preserve full product precision. These
are ceilings only. This view does not calculate actual or pending gross,
remaining capacity or order size, authorize trading, map venue fields,
select limits, authenticate sources or change the v1 projection.

### PF5.2 policy replay and gross inventory (§§20.91.2–3, 20.99)

Check exact source generation text on every original journal row (including
duplicates), capital record, mark and any conversion before deduplication.
Inexact policy arithmetic raises ValueError with the original cause.

`calculate_gross_exposure` compares a complete synthetic linear USDT cut
against the §20.91 ceilings. The caller separately authenticates those
inputs, the calculator evidence and the inventory, including product,
unit multiplier, attribution, order status, coverage, conservative prices
and which orders can increase exposure. An inventory pin binds evidence;
it cannot establish these facts. No unsupported products or flat inventory.
A proposal must have a client ID and no assigned native ID.

Supply a third independent pin over GrossInventory using the same record
encoding with schema `nt-v4-gross-exposure/1`. Bind the exact cut, ordered
original position marks and pending rows including repeats, valuation age
limit, proposed client ID and literal completeness flag. Identity text
must be plain, printable, nonempty and unpadded. Require positive exact
amounts in the §20.85 profile, including entry prices for both sides.
Marks and pending prices must be younger than 30 seconds at the cut;
also respect the existing calculator valuation age limit for marks.

Use unsigned marked notional from v1. Add remaining quantity times
conservative USDT price for each distinct pending increase including the
proposal. Count an equivalent client replay once. Reject conflicting rows
or any native ID shared by different clients. No credits for reductions.
Compare the exact sum with the lesser gross ceiling, equality included.
Missing evidence is unavailable, never zero. This diagnostic grants no
execution, risk or accounting authority and does not change any v1 output.

For each instrument all hedge legs must use the same valuation record,
including its asset, price, generation, source, payload and timestamps.
Validate printable unpadded position and valuation asset codes. Reject
contradictory marks even if pinned together. Keep both leg notionals.

Apply the valuation consistency rule at the standalone policy boundary
too, before any ceiling or gross comparison. Require one conversion
record per quote currency when FX is used. Reject malformed position or
valuation identities and nonpositive entry prices at this boundary.

Group conversions by the ASCII uppercase quote code. Retain exact
original FX records when comparing evidence, including asset spelling.

### §20.105 — complete gross pin records

The v1 collateral, gross-limits and gross-exposure digests retain their
canonical JSON and exact fixed-point Decimal text. Use the fields declared
by each supported record class. For every nested record require an exact
set of plain string field names. Reject hidden, extra or missing fields
and per-instance metadata before accepting a pin, even when the supplied
digest was recomputed from the malformed view. A malformed row cannot
choose which economic fields enter serialization. This protects the
offline comparison; it does not authenticate the input source, determine
the intended order, dispatch orders or authorize admission.

At the public policy equity, capital ceiling and gross comparison
boundaries, check the complete shape before reading the affected
record. A missing field, including one with a class default, raises
ValueError (unavailable), not AttributeError. No change to v1 reports.

# NT V4 PF5.3 Financial Admission Contract

Status: implementation candidate, bounded static/non-live evidence only

This contract binds complete financial evidence to the PF4.1 account-bound
admission seam. It does not create a database writer, submit a venue order,
manage credentials, start Docker, or authorize deployment, release, or
cutover.

## Authority and identity

PF5.3 accepts a proof only when all of these identities agree with the
PF4.1 request and signed financial evidence:

- account UID and account mode;
- credential version, strategy/config/source identity, LiveNode ID and
  deployment identity (separate PF1.2 fields);
- accounting epoch and monotonic fencing context;
- signed journal-root reference, signing-key version, and verified status;
- source generation, journal watermark, and projection as-of timestamp.

For PF5.3, `financial_evidence` must also carry the signed
`source_generation` and `journal_watermark` fields. A standalone PF4.1 v3
request may omit them. PF5.3 rejects such a request rather than treating
an unsigned generation or watermark as authoritative.

The proof schema is `nt-v4-pf5-financial-admission/v3`. Its top-level
`identity` must repeat the entire PF4.1 v3 execution-authority tuple.
Reject v1, v2 or missing identity; do not reuse a proof across nodes even
on the same deployment and accounting epoch. Every object has an
exact field set; unknown or missing fields fail closed. Numeric financial
values are finite, exact Decimal strings. A known zero is valid evidence;
unknown is not equivalent to zero.

The calculator identity is deliberately represented at two seams:

| Field | Canonical value | Purpose |
| --- | --- | --- |
| `calculator_id` | `nt-v4-pnl` | shared calculator identity |
| `calculator_version` | `1.0.0` | PF5.2 release/versioned projection |
| `admission_binding_version` | `nt-v4-pnl/v1` | PF4/PF5 evidence seam already carried by `financial_evidence` |

PF5.3 consumes the versioned PF5.2 projection. It does not recalculate PnL,
capital, margin, or risk and does not create a competing accounting
authority.

## Required lineage

The proof must establish this complete, context-consistent chain:

```text
signal
  -> intent
  -> native order (FILLED)
  -> economic events (FILL + FEE; also FUNDING for the futures profile)
  -> position
  -> append-only journal facts/root
  -> COMPLETE versioned projection
  -> six required admission metrics
```

The signal, intent, native order, economic events, position, journal and
projection must carry the same account, strategy and instrument context. The
exact instrument comes from the independently supplied financial evidence,
not the signal. Require the signal and every later record to match it.
Changing every link together cannot override the product and instrument
supplied at PF4.1.
The intent references the signal; the native order references the intent;
fill and fee events reference the native order; funding is explicitly
unattributed to an order; every economic event has a unique native identity
and journal fact identity; the position binds every fill and journal fact.
Signal, intent, native order and position must each have a distinct
`event_identity`. This does not conflate those identities with other
namespaces such as native economic event IDs or journal fact IDs.

The journal root must equal the signed root and the projection must equal the
journal root, watermark, source generation and as-of timestamp. Each required
metric must be `KNOWN`, contain a finite Decimal string, and reference only
facts present in the journal:

`capital`, `margin_used`, `realized_pnl`, `unrealized_pnl`, `net_pnl`, and
`negative_upnl`.

The six values must use the calculator's ASCII fixed-point format:
zero is `0`; otherwise no leading plus, redundant leading zeroes,
separators, exponent or incomplete fraction. Preserve significant
digits. Used margin cannot be negative. Under §7.2 the claimed
`negative_upnl` must exactly equal the supplied `unrealized_pnl` if
negative and be zero otherwise. Reject contradictions as
`PF5_PROJECTION_NOT_TIED`. Compare the two claims without applying the
haircut, calculating collateral or crediting gains.

This does not establish that a proof was produced by the calculator.
PF5.2 does not yet emit a bound loss field or a full signed admission
bundle. The generic filled futures fixture cannot be used as Spot proof:
cash Spot requires exactly the fill and fee kinds, zero known margin, and
no funding. The futures profile still requires all three kinds. Never
invent funding to complete a proof. Both profiles require a filled order.
This is not support for a partial order or initial empty account. Keep
runtime admission disabled.

## Admission and replay behavior

For `evaluate_financial_admission`, an invalid request or non-mapping
proof returns `INVALID_REQUEST` before authority checks. With a valid
request and mapping proof, this structural gate evaluates PF4.1 before
proof content. The separate `evaluate_calculator_bound_admission` checks
PF4.1 before inspecting the proof. A stale lease, identity mismatch, unavailable
authority store, non-`RUNNING` desired state, incomplete reconciliation,
uncertain command, unavailable native risk, stale evidence, unverified
signature, or unbound calculator remains a denial. `PAUSED`, `REDUCING`, and
`STOPPED` therefore block new entries; this contract never flattens or
cancels positions as a side effect.

After PF4.1 allows, any broken lineage or context link denies with a typed
reason. A complete proof returns the immutable PF4.1 binding with
`entry_admitted=true` and `venue_dispatch=false`. Re-evaluating the same
proof at the same accounting epoch is a pure deterministic replay and must
produce the same decision; it does not append, dispatch, or mutate state.

The principal fail-closed reasons are:

- `PF5_EVENT_CHAIN_INVALID` for malformed, incomplete, duplicate, or
  context-inconsistent lineage;
- `PF5_PROJECTION_NOT_TIED` for a projection not tied to the exact journal;
- `PF5_CAPITAL_EVIDENCE_INCOMPLETE` for incomplete or unknown required
  capital/margin/PnL evidence;
- the existing PF4/PF5 reasons for identity, signature, staleness and
  calculator-binding failures.

## Static acceptance fixture

`tests/v4/fixtures/financial_admission_cases.json` is an adversarial fixture
only. It covers the futures profile. Separate cash Spot and product
substitution tests are in `tests/v4/test_pf5_financial_admission.py`.
The futures fixture covers complete admission, same-epoch replay, wrong account/epoch,
missing fill/fee/funding lineage, non-filled order, incomplete position,
root/watermark/generation mismatch, unknown metrics, unknown metric sources,
signature/calculator mismatch, conflicting identities, database loss,
paused/REDUCING/stopped state, incomplete reconciliation and uncertain
commands.

The test is intentionally importable without a database or exchange. It must
assert that no decision can dispatch directly to a venue.

## Scope, rollback and future gates

This PF5.3 batch is static/design-only. No DDL, migration, restore, network
acquisition, credential access, exchange/demo/paper access, Docker startup,
deployment, release, production mutation, or cutover rehearsal is performed.

Rollback is limited to reverting this contract, its fixture/test, the pure
admission seam and authorized governance documentation. Any future runtime
integration must first preserve the append-only journal and native Nautilus
Trader execution/risk authority, then pass the reconciliation and
runtime gates defined in the canonical plan, including G-CORE.

## Offline independent calculation check (§20.58)

The two-argument structural fixture evaluator is insufficient for a
calculator-backed comparison. For the single marked position example
use evaluate_calculator_bound_admission with an independent trusted PF5.2
CalculatorInput and the account UID, accounting epoch and journal root
from its enclosing evidence. Never construct these from the claimed
projection. Accept only a plain JSON proof. Require prior PF4.1 and PF5.3
structural checks; do not treat the result as execution permission.

Require exact calculator ID/version, watermark, generation and
millisecond-to-nanosecond equality (no truncation), position ID, instrument,
strategy, event membership and all six canonical value strings. The
bounded fixture uses one realized component per fill, one commission per
fee and one funding component per funding event, each economic root the
corresponding native event ID. Every value refers to this entire journal
cut. No duplicated or omitted facts. This example does not support other
component mappings, partial or split histories, multiple positions, an
empty inventory or zero-margin Spot. No fallback to structural checks
on a failed calculation.

The check cannot verify the upstream trust assertions, establish actual
root derivation, authenticate signatures or configuration, prove coverage
of all economic events or qualify a runtime package. No venue dispatch or
runtime integration. Keep the seam disabled.

Require a separately supplied native base asset; never parse it from
the symbol. The bounded comparison supports only USDT marks without
conversion. Recheck underlying freshness at decision time without rounding
nanoseconds. Capital expires at 30 seconds inclusive; the mark expires
strictly beyond its configured window. Check PF4 denial precedence before
reading the proof. Preserve disabled, lease and native-risk denials.

### Financial proof references (§20.69)

PF4.1 reference checks also apply to PF5.3. A null object ID, placeholder
digest or non-printable identifier is invalid even in a consistent signed
context. An invalid request denies admission before proof comparison.
An invalid event identity in the proof is a chain failure. Exact printable
values are not rewritten. These checks do not authenticate an evidence
provider, verify a signature or authorize dispatch.

### Strategy eligibility (§20.82)

The structural and calculator-bound entry points inherit PF4.1’s PF1.2
launch binding before comparing journal lineage. Consistent relabelling
does not authorize a strategy on another product. The cash fixture uses
the identifier S11 on a synthetic account to exercise the Spot profile.
It does not load strategy code or prove S11 eligibility, leverage
semantics, calculator-bound Spot admission or release qualification.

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

### Disabled PF2.1 host binding (§20.97)

The calculator-bound comparison additionally requires an independent
`host_config` (exact NativeHostConfig with exact NativeSourceIdentity).
After earlier request and structural denials, revalidate the disabled
LIVE-mode configuration without constructing a client. Require no
credential reference, no bypass and no activation. Check all 15 shared
identity fields, product, exact instrument membership and product-correct
inventory. On absence or mismatch return IDENTITY_MISMATCH before
calculator replay. A structural pass alone is not a substitute.

The caller authenticates input provenance, including the source files,
imports and configuration bytes. The 15-field request has no independent
source-file digest. The calculator-bound caller must additionally pass
`expected_source_identity_sha256` (§20.113.1), an independent lowercase
SHA-256 of all eleven fields of the intended NativeSourceIdentity. Hash
compact sorted-key ASCII JSON of the field mapping (ensure_ascii=true,
separators comma and colon), with no text normalization or trailing newline.
Do not derive this pin from the presented host. The executable and config
must have distinct paths. A missing, malformed or different pin produces
IDENTITY_MISMATCH at the same host gate, before calculator replay.

The pin does not prove that matching bytes are present, correctly loaded
or authorized. Matching declarations cannot prove a running deployment,
a lease renewal, instrument coverage or credential ownership. Keep both
structural evaluators unchanged.

Revalidate exact typed requests at the calculator-bound boundary before
comparing values. Reject invalid requests as INVALID_REQUEST. Mutable
strategy settings, even nested in a frozen outer object, and unreadable
settings must deny with IDENTITY_MISMATCH. Preserve earlier denials.

Require consistent field views before validating a snapshot of raw or
typed request evidence. Compare the original frozen host settings with
the revalidated PF2.1 copy. Reject hidden extra fields and unreadable
mappings. This protects data consistency, not arbitrary code execution:
the caller remains responsible for trusted Python objects and provenance.

Check direct lookup in addition to iteration and field views. Request
records may return defensive copies with equal typed content. Do not
coerce a Boolean to an integer. Host settings remain frozen, not copied
from mutable containers.

Each separately returned copy of a nested risk, lease or identity
record must itself have consistent field views. Bound recursive comparison
to the declared shape, ending at the financial identity. Contradictory
copies are INVALID_REQUEST before replay.

### §20.100 — required synthetic gross comparison

The historical structural evaluators do not establish affordability.
Their flags and the six projection strings are insufficient. After all
previous checks, evaluate_calculator_bound_admission requires a plain
gross_evidence dictionary of the nine keyword arguments accepted by
PF5.2 calculate_gross_exposure. The request for that calculation is the
same independent calculator_input, never caller-selectable a second
time. No structural fallback. Preserve earlier denial precedence.

For this bounded one-position, one-instrument USDT futures example the
caller must independently verify the expected PolicyCut, current policy,
checkpoint, exact proposal, completeness, pins and source payloads.
The new increase is not the historical filled order. The caller must
check the proposed client ID, price, remaining size and instrument against
the actual intent; this fixture has no submission caller or live intent.
No order may reuse the historical native order ID. No flat, Spot, FX,
multi-instrument or multi-position qualification follows.

Require the cut's UID, strategy, epoch and journal root to match. Bind
execution_identity_sha256 to SHA-256 of compact, sorted-key ASCII JSON
(Python ensure_ascii=True) of exactly identity, account_type and
instrument_id. Use the whole durable PF4.1 identity including fence and
the checked product and instrument. Compare every pending instrument.
PF5.2 checks all three record pins, generation and amounts at the cut.
At decision time also require mark valuation, collateral and each
pending observation age in [0, 30 seconds), measured in nanoseconds.

Deny missing or invalid gross evidence as PF5_CAPITAL_EVIDENCE_INCOMPLETE,
wrong binding as PF5_PROJECTION_NOT_TIED and expired observations as
PF5_EVIDENCE_STALE. A valid comparison above the ceiling denies with
PF5_GROSS_LIMIT_EXCEEDED. Equality is within the ceiling. Both outcomes
retain the frozen GrossInventory and GrossExposure including policy,
limits, collateral and hashes in the in-memory binding; the structural
checks alone leave these absent. Use PF5.2 precision without rounding.
This is comparison evidence only, not a durable receipt or trading
authority. No database action, native submission or venue dispatch.

Classify expiry at the calculation cut exactly like expiry between
that cut and the decision. Check times before PF5.2 gross replay;
malformed timestamps and observations after the cut are incomplete,
not proof of freshness. Prior structural and report denials still win.

### §20.104 — compare a separately supplied proposal

For the same one-position synthetic profile the comparator now requires
expected_proposal, a PendingIncrease supplied independently of the gross
inventory by the caller. It describes the intended increase at the same
cut. This is not the historical signal, intent or already filled order.
The caller still owns authentication, account and side binding, correct
conservative pricing, sizing, source verification and completeness.
Copying the pending row cannot establish independent provenance.

After all earlier checks, including the three PF5.2 pins and evidence
ages, compare the selected proposal against that separate record before
using the gross verdict. Require exact field types and values, including
Decimal sign, digits and exponent, on every replay of that client. A
different pending row cannot satisfy the comparison. Reject incomplete
records or instance metadata hiding fields from the inventory pin as
PF5_CAPITAL_EVIDENCE_INCOMPLETE. Reject a different proposal as
PF5_PROJECTION_NOT_TIED. A tied proposal still requires the ceiling
check; its inventory already retains the full proposal. No dispatcher,
runtime adapter, native permission or external action.

Check the full record shape of the collateral, limits and exposure
inputs before gross replay. This includes every individual PolicyCut,
the entitlement checkpoint, the single position, its mark, and every
pending row. Instance overrides cannot hide fields from these pins.
Incomplete gross record shapes deny as PF5_CAPITAL_EVIDENCE_INCOMPLETE
at this boundary; earlier report or structural denials still win.

A complete six-value projection need not have consumed the position
instrument, base asset or each journal fact's economic root. Compare
only exact plain strings. Reject non-plain journal IDs, components and
position IDs as PF5_CALCULATOR_UNBOUND before the calculator uses them
as keys. Preserve independently determinable projection mismatches and
stale capital or mark denials before deciding record completeness.
If the report otherwise matches, deny missing or non-plain links and
incomplete position or journal record shapes with
PF5_CAPITAL_EVIDENCE_INCOMPLETE. Never infer identity from equality
defined by a supplied object.

Before PF5.2 replay, require plain report operands, including the
watermark, source and row generations and observation timestamps.
Invalid report operands are PF5_CALCULATOR_UNBOUND. The admission
profile requires unique journal IDs even if rows replay identically.
Repeated plain IDs are PF5_PROJECTION_NOT_TIED before report deduplication;
do not invoke duplicate economic-root comparison. No change to PF5.2
reporting, which has its own replay semantics.

A matching pin does not prove that a record could be constructed.
After earlier report checks, require complete records and re-run the
PF5.2 constructors for the input, journal, capital, single marked
position and valuation. This enforces consistent price, asset, quote
and side, source metadata, nonnegative timestamps and observation
chronology. Inconsistent evidence is PF5_CAPITAL_EVIDENCE_INCOMPLETE.
No coercion or substituted valuation; the original pins still apply.

### §20.113 — full account coverage at the calculator boundary

A true reconciliation flag is necessary but does not establish account
coverage. After all existing denials, `evaluate_calculator_bound_admission`
requires the separate `reconciliation` argument. The two structural
evaluators remain unchanged. A missing or failed comparison yields
`RECONCILIATION_INCOMPLETE`, never a dispatch.

Supply a plain snapshot with exactly these fields:

- `as_of_ns` is a nonnegative integer, never a Boolean, even at zero.
  It and `observed_generation` must match the financial proof's
  decision cut and source generation. The decision clock and freshness
  checks already applied to this cut still apply.
- `pages`, `account_inventory` and `retry_counts` as in PF6.1 §§20.94.1–2.
  Include all five streams. The host instrument set must equal the
  independent selection. Use the request account UID and mode, not
  caller-selectable alternative reconciliation context.
- `uncertain_items`, `stale_streams`, `dedupe_conflicts`, `manual_activity`
  and `external_activity` as explicit empty lists for a passing comparison.
  Do not discard activity or uncertainty to construct a passing cut.

Replay PF6.1 on the observations. Neither page completeness alone nor
a supplied coverage verdict suffices. In this single-position synthetic
profile, order report identities are the filled native order ID and
each working native ID included in gross. An unsubmitted proposal has
no venue order. Fill identities are the normalized native fill event
IDs in this proof; the one position ID is the proof position. All
non-account reports must refer to the same instrument. Compare after
PF6.1 replay deduplication. Protection stream coverage is not proof of
protection adequacy.

The caller must authenticate the independent reports and their source,
time, payload digests and normalization. This comparison cannot establish
that two fabricated snapshots are authentic, infer quantities from IDs,
or replace native reconciliation, protection or financial conservation.
No client, strategy, runtime entry point or operational action is enabled.

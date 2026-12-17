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
- credential version, strategy/config/source identity, and deployment
  identity (carried by the immutable PF4.1 identity binding);
- accounting epoch and monotonic fencing context;
- signed journal-root reference, signing-key version, and verified status;
- source generation, journal watermark, and projection as-of timestamp.

For PF5.3, `financial_evidence` must also carry the signed
`source_generation` and `journal_watermark` fields. The older PF4.1 request
shape may omit those optional fields, but PF5.3 rejects such a request rather
than treating an unsigned generation or watermark as authoritative.

The proof schema is `nt-v4-pf5-financial-admission/v1`. Every object has an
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
  -> economic events (FILL + FEE + FUNDING)
  -> position
  -> append-only journal facts/root
  -> COMPLETE versioned projection
  -> six required admission metrics
```

The signal, intent, native order, economic events, position, journal and
projection must carry the same account, strategy and instrument context. The
instrument is canonicalized from the signal and every later object must match
it; a self-consistent but different event or position instrument is invalid.
The intent references the signal; the native order references the intent;
fill and fee events reference the native order; funding is explicitly
unattributed to an order; every economic event has a unique native identity
and journal fact identity; the position binds every fill and journal fact.

The journal root must equal the signed root and the projection must equal the
journal root, watermark, source generation and as-of timestamp. Each required
metric must be `KNOWN`, contain a finite Decimal string, and reference only
facts present in the journal:

`capital`, `margin_used`, `realized_pnl`, `unrealized_pnl`, `net_pnl`, and
`negative_upnl`.

## Admission and replay behavior

PF5.3 evaluates PF4.1 first. A stale lease, identity mismatch, unavailable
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
only. It covers complete admission, same-epoch replay, wrong account/epoch,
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
Trader execution/risk authority, then pass separately approved PF5.4+
runtime/reconciliation gates.

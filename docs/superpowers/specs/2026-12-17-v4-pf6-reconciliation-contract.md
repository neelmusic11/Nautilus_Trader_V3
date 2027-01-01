# V4-PF6.1 Native Reconciliation and Typed Completeness Contract

Status: `implementation_candidate_non_live`

This contract defines the static evidence boundary for `RECON-01`, `ACCT-01`,
`EXCH-01`, `POS-01` and finding `V4-4.1`. It reuses NautilusTrader/native
execution state as the order, position and protection authority while keeping
accounting conservation in the signed append-only journal authority. The
contract does not contact a venue, read or write a database, dispatch a
command, cancel an order, flatten a position, or enable a runtime caller.

The evaluator accepts already-observed page evidence. It must return
`unknown` whenever the evidence cannot prove the exact account/mode/authority,
one generation, complete pagination, non-empty watermarks, exact retry
evidence, and deterministic record identity. Manual and external activity is
retained as visible evidence and is never silently attributed to the strategy.

<!-- NT_V4_PF61_RECONCILIATION_CONTRACT_V1_BEGIN -->
```json
{
  "schema_version": "nt-v4-pf6-reconciliation-contract/v1",
  "task": "V4-PF6.1",
  "status": "implementation_candidate_non_live",
  "requirements": ["RECON-01", "ACCT-01", "EXCH-01", "POS-01", "V4-4.1"],
  "authority": {
    "execution": "nautilus_trader",
    "orders_positions_protection": "nautilus_trader",
    "accounting": "signed_append_only_journal",
    "operator_recovery": "separate_pf6_2_contract"
  },
  "runtime_effect": false,
  "venue_mutation": false,
  "observe_only": {
    "default": true,
    "false_outcome": "unknown",
    "cancel_enabled": false,
    "flatten_enabled": false
  },
  "input": {
    "account_uid": "required exact account identity",
    "account_mode": "required exact native account mode",
    "generation": "required expected reconciliation generation",
    "observed_generation": "optional and must equal generation",
    "required_streams": ["account", "orders", "fills", "positions", "protection"],
    "allowed_stream_scope": "a declared stream must be one of the five native reconciliation streams",
    "retry_counts": "non-negative integer for every required stream",
    "manual_activity": "preserved list of explicit observations",
    "external_activity": "preserved list of explicit observations",
    "uncertain_items": "explicit command/order identities that block attestation"
  },
  "account_coverage": {
    "input": "account_inventory",
    "source": "independent_account",
    "result": "account_coverage_complete",
    "when_absent": false,
    "streams": ["account", "orders", "fills", "positions", "protection"],
    "mismatch_outcome": "unknown",
    "activation_authority": false
  },
  "page_contract": {
    "required_fields": [
      "stream",
      "page_index",
      "page_count",
      "generation",
      "watermark",
      "account_uid",
      "account_mode",
      "authority",
      "records"
    ],
    "context": "page account_uid, account_mode and authority must match the requested scope",
    "generation": "every page generation must equal the requested generation",
    "pagination": "each stream must contain exactly page indexes 0..page_count-1 with one consistent page_count",
    "watermark": "every page must carry a non-empty stream watermark",
    "record_identity": "every record requires a non-empty identity; identical replay is deduplicated, conflicting payload is unknown",
    "stale": "explicit stale evidence makes the result unknown"
  },
  "outcomes": {
    "attested": "all required evidence is complete and no blocking reason exists",
    "unknown": "missing, incomplete, stale, crossed, conflicting or uncertain evidence"
  },
  "unknown_on": [
    "missing account/mode/authority context",
    "unsupported or duplicate required stream scope",
    "wrong account, mode or authority",
    "missing or crossed generation",
    "stale page or stale stream",
    "missing, duplicated or non-contiguous pagination",
    "missing watermark",
    "missing retry evidence or invalid retry scope",
    "missing stream or invalid record identity",
    "conflicting duplicate identity",
    "uncertain command or order",
    "observe_only is false"
  ],
  "visibility": {
    "manual_activity": "returned unchanged as manual_activity",
    "external_activity": "returned unchanged as external_activity",
    "open_orders_positions_protection": "returned under records_by_stream; no implicit cancel or flatten",
    "deduplication": "returned under deduplicated_identities and dedupe_conflicts"
  },
  "separation": {
    "accounting_conservation": "not calculated by this evaluator",
    "accounting_source": "signed_append_only_journal",
    "operator_recovery": "not dispatched by this evaluator",
    "database_or_venue_io": false
  },
  "rollback": {
    "action": "disable the feature/cancel action and retain observe-only evidence",
    "runtime_state": "none created by this contract"
  }
}
```
<!-- NT_V4_PF61_RECONCILIATION_CONTRACT_V1_END -->

## Acceptance

The static fixture covers complete evidence, page gaps, crossed and stale
generations, wrong context, deterministic replay/conflict handling, retry
counts, manual/external activity, uncertain commands/orders and the mandatory
observe-only boundary. Acceptance is limited to focused and broader static
tests plus exact-SHA CI. It is not a runtime, database, exchange, deployment,
release or cutover qualification.

## §20.61 — exact observation semantics

Use plain trimmed printable identities, HEDGING or NETTING, exact
generation and explicit Boolean flags. Optional inventory arguments
default to empty only when omitted; a supplied null is not an inventory.
Manual/external rows preserve explicit activity identities. Record and
activity content must be JSON data with string keys and finite numbers.
Keep detached snapshots, never stringify unsupported values.

Scope is exactly the requested subset. It is not proof for missing
account streams or trading. A stream's pagination_complete describes
index coverage alone. Its complete flag requires a whole attested cut.
Sort page indexes and watermarks together. Count all valid observations
in record_count and distinct stream-local identities in unique_record_count.
Publish an identical payload only once per stream and ID; preserve
different payloads under the same identity and block on conflict.

Report up to 128 missing page indexes across the cut and flag truncation.
missing_page_count is the total number of known index gaps, or null
when a required stream has no consistent page count. Never infer
completeness from an empty diagnostic sample. No action is authorized.

A mutable cursor observation is copied before requesting its successor.
Stream scope may be an ordered iterable or a set/frozenset (ordered
lexically for reporting). Repeated scope is invalid; report each stream
once. A malformed page index also invalidates its stream's page count.
An explicit observation sequence cannot be a string, mapping or set.

## §20.88 — manual and external observation context

Activity may omit reconciliation context. When present at the top
level, account_uid, account_mode and authority must match the cut, or
the outcome is unknown with context_mismatch. A generation mismatch
gives crossed_generation. Explicit nulls and malformed values are not
omissions. These fields refer to the reconciliation authority and cut,
not the actor or historical event. Nested details are not context.

Keep otherwise valid observations as detached snapshots in source
order, even on mismatch. Preserve successive activity observations;
stream-local record deduplication does not apply to this history.
A contradictory observation leaves page-index diagnostics intact but
blocks attestation for the whole cut and each stream. No attribution,
order cancellation or automatic correction follows.

Malformed pagination for a requested stream cannot supply coverage or
watermarks. Still examine context and staleness, and retain valid record
observations and conflicts. An interrupted observation iterator invalidates
the cut without discarding the prefix already consumed. Neither case is
authority to act.

## §20.94.1 — synthetic account inventory

Without an independent inventory (omitted or null), the existing
complete flags describe only the requested pages. The additional
account_coverage_complete flag is false. A supplied mismatch gives
unknown for the whole cut without discarding native observations.

Supply a plain account_inventory object with exact account_uid,
account_mode, generation, source independent_account, complete true,
selected_instruments, cached_instruments and reports. Use nonempty
lists of distinct exact instrument IDs and cache every selected ID.
Extra cached IDs do not expand selection. Reports maps every one of
the five stream names to a list, even if empty. Include exactly one
account row identified by account UID. Each normalized record on both
sides contains identity and report_sha256 (64 lowercase hex characters
for the same normalized report content), plus instrument_id on all
non-account rows. Require exact selected IDs. No extra fields.

Compare every stream by unique identity after native replay deduplication.
Reject duplicates in the independent inventory, missing or additional
reports, different hashes or instruments, or any incomplete page cut.
Freeze the independent observations before advancing the native cursor.
The caller supplies trusted normalized observations for this synthetic
check. The evaluator does not derive or authenticate digests, prove
freshness of a generation or establish source independence, selection,
cache provenance, attribution or permission to trade.

## §20.94.2 — native pages used with an independent inventory

Require only the page_contract required fields plus optional exact
Boolean flags: complete must be true, partial, skipped and stale must
be false. Reject other page fields in this comparison. In particular,
a skipped page cannot prove an empty report set. Keep all distinct
native report strings distinct before deduplication, including malformed
surrogate pairs that share the ASCII escape of a valid scalar. Do not
expand this stricter input profile to callers without an inventory.

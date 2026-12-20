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

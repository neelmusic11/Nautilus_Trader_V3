# NT-V4 PF3.1 — Native Execution-Event Journal Contract

Status: `implementation-candidate/non-live`

PF3.1 establishes the durable identity and attribution boundary around native
Nautilus order and position events. It does not create a competing execution
engine, order book, position book, risk engine, or financial journal.

The implementation reuses the existing generic `events` table from
`postgres/init/43_events_unified.sql`, with `category = 'execution'`. That
table is already granted to `strategy_user`; PF3.1 adds no migration, DDL,
database operation, credential, venue, deployment, or release action.

The native `event.id` is the immutable replay identity. The canonical writer
serializes on that identity, accepts an exact replay, and rejects a different
payload under the same identity. The strategy bridge uses this writer for
owned native events and records external/manual events as explicitly
unattributed instead of assigning them to the local strategy. The bridge
prefers the canonical strategy-container `sdk` layout, then manager layouts,
and accepts a provider only when its PF3.1 schema/category marker matches this
contract; foreign-tagged events are journaled before projection suppression.

<!-- NT_V4_PF31_EXECUTION_EVENT_JOURNAL_CONTRACT_V1_BEGIN -->
```json
{
  "schema_version": "nt-v4-execution-event-journal-contract/v1",
  "task": "V4-PF3.1",
  "status": "implementation_candidate_non_live",
  "requirements": ["EXEC-01", "POS-01", "ATTR-01"],
  "authority": {
    "execution_engine": "NautilusTrader native execution engine",
    "event_source": "native MessageBus order and position events",
    "journal_table": "events",
    "journal_category": "execution",
    "financial_journal_table": "accounting_journal_events",
    "financial_journal_is_distinct": true
  },
  "identity": {
    "native_event_id_field": "event.id",
    "immutable": true,
    "fingerprint": "sha256-canonical-json-v1",
    "same_identity_same_fingerprint": "duplicate",
    "same_identity_different_fingerprint": "conflict_rejected",
    "database_serialization": "pg_advisory_xact_lock(native_event_id)"
  },
  "payload": {
    "immutable_after_construction": true,
    "nested_containers_immutable": true,
    "unsupported_values": "rejected",
    "mapping_keys": "strings_only"
  },
  "event_types": {
    "order": [
      "ORDER_INITIALIZED",
      "ORDER_SUBMITTED",
      "ORDER_ACCEPTED",
      "ORDER_REJECTED",
      "ORDER_DENIED",
      "ORDER_EMULATED",
      "ORDER_RELEASED",
      "ORDER_CANCELED",
      "ORDER_CANCEL_REJECTED",
      "ORDER_EXPIRED",
      "ORDER_TRIGGERED",
      "ORDER_PENDING_UPDATE",
      "ORDER_PENDING_CANCEL",
      "ORDER_UPDATED",
      "ORDER_MODIFY_REJECTED",
      "ORDER_PARTIALLY_FILLED",
      "ORDER_FILLED"
    ],
    "position": [
      "POSITION_OPENED",
      "POSITION_CHANGED",
      "POSITION_CLOSED",
      "POSITION_ADJUSTED"
    ]
  },
  "attribution": {
    "states": ["OWNED", "EXTERNAL_UNATTRIBUTED", "UNKNOWN"],
    "owned_requires_strategy_id": true,
    "unowned_strategy_id": null,
    "external_manual_is_silent_strategy_projection": false
  },
  "protection": {
    "states": ["NONE", "MANAGED", "UNVERIFIED"],
    "managed_when": ["safety_tag", "hard_floor_tag", "native_reduce_only"],
    "unverified_when": ["native_order_not_available"]
  },
  "write_outcomes": [
    "inserted",
    "duplicate",
    "conflict_rejected",
    "unavailable_not_persisted"
  ],
  "effects": {
    "native_order_submission": false,
    "native_position_mutation": false,
    "financial_journal_write": false,
    "database_execution_performed_for_acceptance": false,
    "venue_access": false,
    "credentials_access": false,
    "deployment": false
  },
  "provider_binding": {
    "import_order": ["sdk", "nui.sdk", "nautilus_ui.sdk"],
    "schema_version": "nt-v4-execution-event/v1",
    "journal_category": "execution",
    "marker_validation": true
  },
  "rollback": {
    "action": "disable PF3.1 consumers/readers and retain immutable captured events plus existing V3 projections",
    "financial_history_deleted": false
  }
}
```
<!-- NT_V4_PF31_EXECUTION_EVENT_JOURNAL_CONTRACT_V1_END -->

## Boundaries and follow-on work

- PF3.1 records native facts and explicit attribution only. It does not make
  database availability an entry-admission decision; that belongs to the
  later lifecycle, risk, reconciliation, and recovery tasks.
- A missing writer import or database write is logged as missing execution
  evidence. It must not be converted into a successful order, a strategy
  attribution, or a financial posting.
- Partial and terminal fills are separate event states. Position opened,
  changed, and closed facts remain separate from order lifecycle facts.
- Protection state is descriptive evidence from native order state/tags. It
  is not a new protection engine and does not authorize flattening or cancel
  actions.
- External/manual activity remains visible in the execution category with
  `EXTERNAL_UNATTRIBUTED`; it is never inserted as a local strategy event.
- A later task must provide runtime restore/reconciliation evidence and any
  needed database-level uniqueness/index migration before this static seam can
  support a release or live admission claim.

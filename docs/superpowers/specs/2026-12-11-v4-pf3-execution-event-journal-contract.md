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

The pinned psycopg2 bridge serializes callbacks for the duration of one
cursor and normally uses autocommit. The writer requires an idle connection
with explicit Boolean transaction mode. It never changes that mode. It
uses a READ COMMITTED transaction across lock, lookup, insert if absent,
and commit, all within the same serialized cursor. A second stored row is
a conflict even if the fingerprints agree. Failed persistence is not
acknowledged and an uncertain commit is never retried automatically.
Require a single affected row on insert. Reject transaction loss, a failed
commit or ambiguous evidence. Discard a connection if rollback cannot
be confirmed. Do not derive trade identifiers from arbitrary objects.
Simulated cursor tests are not evidence of PostgreSQL durability.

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
    "unverified_when": [
      "native_order_not_available",
      "invalid_or_conflicting_reduce_only_flags",
      "explicit_state_disagrees_with_observation"
    ]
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
- On OrderFilled, retain NautilusTrader v1.224.0 `trade_id` as the payload's
  `venue_trade_id`. Reject blank native values and conflicting compatibility
  aliases. Do not replace event.id, infer venue_fill_id, or rewrite prior
  evidence. An existing fingerprint mismatch remains a hard conflict.
- The native order flag is `is_reduce_only`; the compatibility field is
  `reduce_only`. If present, both must be boolean and agree. Invalid or
  conflicting flags yield UNVERIFIED even for tagged orders. An explicit
  state must agree with the observation or the result is UNVERIFIED; an
  unknown state is rejected. Classification alone does not establish
  active coverage of any position.
- Protection state is descriptive evidence from native order state/tags. It
  is not a new protection engine and does not authorize flattening or cancel
  actions.
- External/manual activity remains visible in the execution category with
  `EXTERNAL_UNATTRIBUTED`; it is never inserted as a local strategy event.
- A later task must provide runtime restore/reconciliation evidence and any
  needed database-level uniqueness/index migration before this static seam can
  support a release or live admission claim.

## Exact replay envelope (§20.31.3)

The mapping reader accepts the complete 16-field fixture shape with
explicit nullable fields, with either no version (legacy v1 fixture only)
or the exact v1 schema_version returned by canonical_record(). Never
parse a flattened journal row through this interface. Reject other
versions, unknown fields, missing fields and supplied fingerprints.

Use exact nonempty printable text without leading or trailing whitespace
for native_event_id. Only the native adapter also accepts Nautilus UUID4
and converts it to its native string. Never trim IDs or infer one from
a name attribute. Require plain string keys in the record and at every
payload depth. Reserve every record field, schema_version and
fingerprint at the top level of payload; retain opaque nested data.
Reject collisions before serialization. No change to canonical bytes
for accepted fixtures, table shape, historical data or transactions.

### §20.31.4 — replay is not native conversion

Both versioned and legacy full v1 mappings supply already-serialized
fields. Optional top-level strategy, account, instrument, client order,
venue order, position and side fields require plain nonblank printable
text without surrounding whitespace or explicit null where permitted.
Do not normalize a conflicting identity into the same fingerprint.
Require exact case for enumerated event, aggregate, attribution and
protection fields and plain integer nanosecond timestamps. Preserve
v1 payload encoding and field meanings. These checks do not authenticate
a source, validate venue semantics or change native object adaptation.

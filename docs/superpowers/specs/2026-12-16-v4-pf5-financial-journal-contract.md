# V4-PF5.1 Financial Journal and Economic-Root Contract

Status: static/non-live implementation candidate; no runtime authority

Task: `V4-PF5.1`

Requirements: `ACCT-01`, `ACCT-02`, `ATTR-01`, `DB-01`

## Purpose and boundary

PF5.1 fixes the financial-evidence vocabulary before any V4 runtime or schema
adoption work. The signed per-account observer remains the source of venue
facts. The append-only journal remains the financial authority. The existing
protected accounting repository functions remain the only persistence writer.
The pure `EconomicRoot` and `ExactAmount` values in
`ops/accounting-coordinator/ledger.py` are offline contract values; they do
not connect to PostgreSQL, read credentials, contact a venue, submit an order,
or change a process.

NautilusTrader remains the sole execution, order, position, portfolio and
native-risk authority. A fill or execution event can explain and attribute a
financial root, but it cannot become a second PnL/fee/funding root.

<!-- NT_V4_PF51_FINANCIAL_JOURNAL_CONTRACT_V1_BEGIN -->
```json
{
  "schema_version": "nt-v4-financial-journal-contract/v1",
  "status": "implementation_candidate_non_live",
  "authority": {
    "financial_root": "one canonical root per economic fact class",
    "persistence": "existing protected accounting functions",
    "runtime_effect": false,
    "venue_dispatch": false
  },
  "identity": {
    "composite_fields": [
      "pool_id",
      "epoch_id",
      "source_endpoint",
      "venue_identity"
    ],
    "retained_evidence": [
      "source_payload_hash",
      "raw_payload_ref",
      "request_id",
      "page_identity",
      "effective_time_ms",
      "ingested_at_ms"
    ],
    "fallback": {
      "method_version": "nt-v4-venue-identity/v1",
      "source_fields": [
        "source_endpoint",
        "event_type",
        "currency",
        "asset",
        "amount",
        "effective_time_ms",
        "source_payload_hash",
        "postings"
      ],
      "collision": "conflict_blocks_automation"
    }
  },
  "amount": {
    "type": "Decimal",
    "known_zero_distinct_from_unknown": true,
    "unknown_aggregation": "unknown",
    "empty_aggregation": "unknown"
  },
  "replay": {
    "same_identity_and_content": "no_op",
    "same_identity_changed_content": "conflict_unsettled",
    "different_epoch_or_endpoint": "distinct_root"
  },
  "root_methods": [
    "signed_futures_income",
    "signed_spot_trade",
    "signed_cash_movement",
    "paired_transfer",
    "venue_root_suspense",
    "append_compensation",
    "append_reclassification"
  ],
  "event_types": {
    "FUTURES_REALIZED": ["TRADE_REALIZED_PNL"],
    "FUTURES_FEE": ["COMMISSION"],
    "FUTURES_FUNDING": ["FUNDING"],
    "FUTURES_REBATE": ["REBATE"],
    "SPOT_TRADE": ["SPOT_TRADE"],
    "DEPOSIT": ["DEPOSIT"],
    "WITHDRAWAL": ["WITHDRAWAL"],
    "TRANSFER": ["POOL_TRANSFER"],
    "MANUAL_UNMATCHED": ["UNATTRIBUTED"],
    "CORRECTION": ["CORRECTION"],
    "RECLASSIFICATION": [
      "TRADE_REALIZED_PNL",
      "COMMISSION",
      "FUNDING",
      "REBATE",
      "SPOT_TRADE",
      "DEPOSIT",
      "WITHDRAWAL",
      "POOL_TRANSFER"
    ]
  },
  "transfer": {
    "group_field": "transfer_group_id",
    "legs": 2,
    "must_balance": true,
    "unknown_amount": "reject"
  },
  "manual_unmatched": {
    "settlement_states": ["UNSETTLED", "SUSPENSE"],
    "attribution_states": ["UNATTRIBUTED", "UNKNOWN"]
  },
  "lineage": {
    "correction": "append_compensation_exact_inverse",
    "reclassification": "append_zero_net_with_parent",
    "history": "never_edit_in_place"
  }
}
```
<!-- NT_V4_PF51_FINANCIAL_JOURNAL_CONTRACT_V1_END -->

## Canonical roots

Exactly one financial root is recognized for each fact class:

| Fact | Canonical root | Supporting evidence | Recognition |
|---|---|---|---|
| Futures realized PnL | signed Futures income `REALIZED_PNL` | fill/order/trade identity | signed amount once |
| Futures commission/rebate | signed Futures income commission/rebate row | fill fee fields | signed amount once |
| Futures funding | signed Futures income `FUNDING_FEE` | funding rate/schedule | signed amount once |
| Spot trade and attached fee/rebate | signed Spot trade | order lifecycle and fill attribution | weighted-average inventory per fill |
| Deposit/withdrawal | signed venue cash movement | account balance and transaction evidence | external flow, never trading PnL |
| Internal transfer | paired roots with one transfer group | both endpoint movements | no duplicate consolidated-fleet flow |
| Manual/unmatched activity | its venue root | complete account evidence | `UNATTRIBUTED`/suspense; never inferred |
| Unrealized PnL | no journal root | complete position and named valuation | versioned projection only |

The composite identity is `(pool_id, epoch_id, source_endpoint,
venue_identity)`. The venue identity is immutable and is never replaced by a
local timestamp or aggregate position. If an endpoint has no venue identifier,
`nt-v4-venue-identity/v1` derives one from the documented immutable source
fields in the machine-readable contract; a collision is a changed-content
conflict and blocks automation. `source_payload_hash` is a lowercase SHA-256
digest, and the raw payload reference is retained alongside it.

The raw payload hash and reference, request/page identity, ingestion time and
venue effective time are retained. Request/page/ingestion context may differ
when an overlap query returns the same immutable fact; the composite identity
and canonical economic content decide replay versus conflict.

## Amount and settlement semantics

Every authoritative amount is a finite Python `Decimal`. A known zero is
`ExactAmount.known(Decimal("0"))`; an unproven amount is
`ExactAmount.unknown()`. Unknown values never become zero through aggregation,
empty or missing rows, default dictionaries or UI formatting. An empty
aggregation is unknown. A root with an unknown amount is not `SETTLED`; it
remains `UNSETTLED` or `SUSPENSE` and dependent financial admission is blocked.

An exact replay of the same composite identity and canonical content is a
no-op. The same composite identity with a changed amount, asset, event type,
source hash, method, version or other economic content is a blocking conflict;
it is never updated in place and remains unsettled. A different epoch or
source endpoint is a distinct root even if the venue identity is repeated.

## Attribution and correction lineage

Attribution moves ownership through append-only zero-net reclassification
postings. A fill may reclassify a proven root but cannot book the same fee,
funding or realized amount again. Aggregate exchange positions never prove
strategy ownership. Missing or ambiguous ownership stays `UNATTRIBUTED` or
`UNKNOWN`. `MANUAL_UNMATCHED` roots are restricted to `UNSETTLED`/`SUSPENSE`
and `UNATTRIBUTED`/`UNKNOWN`; they cannot become settled owned activity.

An internal transfer group contains exactly two known legs with the same
currency/asset, one debit and one credit, and an exact zero sum. A lone,
unbalanced or unknown transfer group is invalid; transfer evidence is not
recognized as a consolidated-fleet movement until both legs are present.

Corrections append an exact inverse root referencing the original root. A
reclassification references its parent and is known zero-net. The original
root, correction, reclassification, requester/reason and method version are
retained; history is never edited or deleted. Broken, missing, partial or
cyclic lineage is invalid and keeps the affected scope unsettled.

## Coordinator and persistence boundary

`ops/accounting-coordinator/main.py` may collect signed observations and build
existing journal events. It does not submit venue orders or become an
accounting authority separate from the journal. `repository.py` persists only
through the existing protected append functions and attribution/correction
functions. PF5.1 adds no DDL, migration execution, database connection,
credential access, venue access, or runtime caller.

## Static acceptance

`tests/v4/fixtures/financial_journal_cases.json` covers Futures realized,
fees, funding, rebates, Spot trades, deposits, withdrawals, balanced and
unpaired transfers, manual/unmatched activity, known zero, unknown valuation,
overlap replay, changed-payload conflict, endpoint/epoch separation,
correction/reclassification lineage including cycles, source-identity fallback,
event-class mismatches and malformed evidence.

Required focused check:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/v4/test_pf5_financial_journal.py
```

This evidence is static/non-live only. Database-level uniqueness, schema
adoption, complete venue reconciliation, versioned PnL calculators, capital
admission, runtime deployment, release and cutover remain later gates.

## Rollback

Rollback is limited to the PF5.1 pure ledger seam, fixture, test and contract
documentation. No database rows, venue state, process state or credentials are
created or changed by this contract.

### Exact monetary checks (§20.72)

Sum complete economic-root amounts without inheriting caller precision,
exponent bounds, flags or rounding. Allow for the aligned integer and
fractional digits plus carry, including cancellations. A zero's exponent
does not change the required precision. Empty or incomplete input stays
unknown; known values cancelling exactly produce a known zero.
Compare an inverse directly using sign reversal without arithmetic
rounding for corrections and both legs of each transfer. Never use a
tolerance or a display-rounded value. These are pure PF5.1 checks only;
no change to journal storage, wallet calculation or writer semantics.

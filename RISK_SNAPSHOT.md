# Risk Snapshot

## Classification

- Level: critical
- Reason: Phase 2 creates a financial ledger, exact reconciliation authority, and an operator reset lifecycle in an automated trading system. Incorrect precision, balance, idempotency, privilege, or reset semantics could corrupt evidence or enable unsafe activation.

## Primary Risks

- Ledger integrity: unbalanced, mutable, duplicated, cross-pool, or cross-asset postings.
- Precision: float conversion, premature quantization, or discarded HOUSE/ROUNDING residuals.
- Source completeness: missed pagination, non-overlapping cursors, ambiguous Binance identities, or silently classified cash flows.
- Reset safety: stale preview reuse, token/hash/operator drift, non-flat exposure, open orders, partial epoch creation, or non-atomic audit evidence.
- Authorization: coordinator or manager receiving broad table DML, inherited grants, or callable `SECURITY DEFINER` functions exposed to `PUBLIC`/strategy roles.
- Restart: creation of a new epoch, duplicate postings, lost cursor progress, or projection drift after a crash.
- Calendar: mutable server timezone, fixed-offset arithmetic, or incorrect DST 23/25-hour boundaries.
- Scope: accidental Phase 3 attribution/allocation/reservation/sizing or live behavior.

## Required Controls

- Use `Decimal` for every authoritative amount and preserve raw venue precision.
- Append-only events/postings; corrections use compensating events; each event balances by pool/currency/asset.
- Idempotent source-event posting and deterministic full projection rebuild compared to incremental state.
- Fixed-search-path, least-privilege `SECURITY DEFINER` mutations following migration-58 patterns; explicit revokes before narrow grants; live-catalog role tests and safe downgrade proof.
- Reset preview is immutable, expiring, single-use control evidence. Reset performs CAS, final signed re-read outside a DB transaction, and one all-or-nothing activation transaction with hash-chained audit writes.
- No reset, signed read, Phase 2 deployment, or ledger activation without separate operator authority.
- TDD for each behavior, one scoped commit per plan task, then spec and quality review.
- UI work must use the mandatory Playwright screenshot chain and remove stale/error evidence before a passing run.

## Canonical Boundaries

- Binance signed account, positions, orders, income, trades, deposits, withdrawals, and transfers are venue authority.
- Core fills may corroborate but cannot hide external/manual activity.
- Futures and Spot are independent accounting domains.
- Strategy attribution is deferred; unproven economics post to `HOUSE/UNATTRIBUTED`.
- Positive local test evidence is not a live reset, soak, deployment, or active-ledger approval.

## Stop Conditions

- Any unexplained lineage or source drift from `56e44336c6a9553c887bc27ec0135c19ad4b98ec`.
- Any need for signed Binance access, real reset, production secret, live-mode transition, strategy restart, or deployment not separately approved.
- Any use of float for authoritative money, truthiness for valid zero, mutable journal evidence, broad direct DML, a second auth/transport/store/modal, or a new parallel ledger/config registry.
- Any implementation that activates a reconstructed epoch without the required exact tie-out and evidence.
- Any Strategies source/YAML edit or Phase 3–5 behavior.
- Any task-caused regression that cannot be understood and corrected with focused evidence.

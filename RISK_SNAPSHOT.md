# Risk Snapshot

## Risk Classification

- Level: critical
- Reason: Phase 1 introduces the observation foundation for financial account truth in an automated trading system. Incorrect authority, precision, freshness, permissions, or fallback behavior could mislead operators even though this session is local-only and cannot change strategy execution.

## Primary Risk Areas

- Production impact: an incorrect headline or mode transition could present stale or duplicated PnL as Binance truth; production transition is therefore operator-gated.
- Data or schema risk: observations and income events require exact `Decimal` handling, stable venue identity, explicit pool/epoch provenance, overlap pagination, and least-privilege grants. Phase 1 must add observation tables only.
- Cadence/freshness risk: current Binance account data is connect-time/on-demand and per-runner rows may be stale; required display age is at most 5 seconds and later entry authorization requires a configurable ceiling initially set to 15 seconds. Missing or stale data must never silently become zero.
- Deployment/runtime risk: no deploy, container restart, reset, live-mode switch, allocation change, or production `ACCOUNTING_MODE` transition is authorized in this session.
- Security or secrets risk: signed Binance reads require separate operator approval. Development uses mocks/fixtures and must not print or commit credentials.
- Strategy regression risk: Phase 1 must not modify Strategies, strategy YAML, allocation, sizing, reservations, compounding, order/execution behavior, Binance margin/leverage, or core risk state.
- Compatibility risk: existing account-state, capital-summary, NUI, Telegram, health, event/SSE, Binance SDK, DSN/settings, and PostgreSQL security seams must be extended rather than duplicated.

## Required Controls

- Planning required: yes; the audited design, phased plan, and development handoff are authoritative.
- Tests required: yes; TDD for each implementation task, one focused accounting release lane, existing identity-repair/terminal-latch regression coverage, frontend build checks, and UI flow verification.
- Review required: yes; each task uses a fresh implementation subagent, followed by spec-compliance review first and code-quality review second, then verification-before-completion before any success claim.
- Runtime verification required: only in disposable/local environments during development. Signed read-only canary, shadow soak, and restart/deduplication verification are operator-only post-review gates.
- Deployment verification required: yes, later and separately authorized; local code completion is not deployment, soak, or production approval.
- Evidence required: revision-labelled command/result records, source and fetch timestamps, mode/freshness behavior, schema/role/downgrade proof, reuse/do-not-create assertions, and confirmation that Strategies remained untouched.

## Canonical Source and Data Boundaries

- Canonical source: signed Binance live/demo account observations and income events; Futures and Spot remain separate pools.
- Current cadence: connect-time/on-demand account observations; no Binance income ingestion; 300-second manager reconciliation; few-minute strategy snapshots; about 30-second NUI full fetch with up to 1 Hz uPnL SSE.
- Required cadence: account display at most 5 seconds old; planned reservation snapshot ceiling initially 15 seconds; overlapping post-fill and periodic income polling with no missed economic event.
- Diagnostic-only sources: duplicated per-runner core portfolio rows and legacy strategy journal estimates.

## Known Gaps

- No focused accounting release lane, durable observation schema, income watermark, or single-writer coordinator exists yet.
- Missing, stale, reconstructing, invalid-mode, and legitimate-zero states are not yet carried through every account display.
- The startup regression has one pre-existing static assertion mismatch: `test_terminal_kill_latch_schema.py` expects literal count 56 while the exact-base count gate is correctly 57 after migration 58. The implicated files are unchanged from `64fe936277b973b985843e74b0bf8a3ad88d4245`; this is not a runtime latch failure and is not fixed in Task 0.
- Signed read-only comparison, epoch-cutoff income pagination, a full funding interval or 24-hour soak, revision-labelled image evidence, and production mode approval remain operator-only.

## Stop Conditions

- Any lineage, scope, or relevant-code drift from the exact tested base that cannot be explained solely by the five documented Markdown imports.
- Any proposed deployment, signed read, reset, restart, mode/allocation transition, strategy edit, or Phase 2–5 behavior without explicit operator approval.
- Any attempt to use hard-coded wallet values, `float` for authoritative amounts, duplicated signers/transports/stores/endpoints, or a silent legacy/truthiness fallback.
- Any new regression other than the documented pre-existing static count assertion, or failure to preserve unrelated dirty/untracked content.

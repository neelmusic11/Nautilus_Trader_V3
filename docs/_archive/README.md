# Archived Documentation (Frozen Historical Records)

These documents are **frozen historical records** from completed workstreams,
shipping plans, or session handovers. They are kept for forensic context
(why a decision was made, what the state was at a point in time) but
**should not be acted on** as current guidance.

Current canonical sources:

- Architecture: [`../ARCHITECTURE.md`](../ARCHITECTURE.md)
- Release history: [`../../CHANGELOG.md`](../../CHANGELOG.md)
- Operations: [`../OPERATIONS.md`](../OPERATIONS.md)
- Troubleshooting: [`../TROUBLESHOOTING.md`](../TROUBLESHOOTING.md)
- DR drill: [`../DR_DRILL_RUNBOOK.md`](../DR_DRILL_RUNBOOK.md)
- Redis-loss rehearsal: [`../REDIS_LOSS_REHEARSAL.md`](../REDIS_LOSS_REHEARSAL.md)
- CDC translator runbook: [`../CDC_TRANSLATOR_RUNBOOK.md`](../CDC_TRANSLATOR_RUNBOOK.md)

## Archive Index

| File | Original purpose | Superseded by |
|---|---|---|
| `WS3_OPTION_E_PLAN.md` | WS-3 (Redis MsgBus + CDC translator) plan, decision log, gate items | `CHANGELOG.md` `[3.1.13]`–`[3.1.16]` |
| `WS3_PHASE1_RUNBOOK.md` | Original CachePostgresAdapter Phase 1 plan (abandoned) | `CHANGELOG.md` `[3.1.13]` (pivot to Option E) |
| `RECONCILIATION_PLAN.md` | WS-2 staged reconciliation refactor plan | `CHANGELOG.md` `[3.1.8]`–`[3.1.10]`, `RECONCILIATION_ARCHITECTURE.md` |
| `LOG_TRUTH_MIGRATION_PLAN.md` | Log-truth migration (WS-2.1) plan | `CHANGELOG.md` `[3.1.10]` |
| `STORAGE_TIERING_PLAN.md` | WS-1 storage tiering plan | `CHANGELOG.md` `[3.1.11]`, `STORAGE_TIERING.md` |
| `WS1_STAGE_2_3_PLAN.md` | WS-1 Stage 2+3 plan | `CHANGELOG.md` `[3.1.11]` |
| `HANDOVER_2026-05-01.md` | Session handover after WS-2 ship | `CHANGELOG.md` `[3.1.10]` |
| `HANDOVER_2026-05-03.md` | Session handover after WS-3 fleet rollout | `CHANGELOG.md` `[3.1.14]`–`[3.1.16]` |
| `CUTOVER_PLAYBOOK.md` | NT-V2 → NT-V3 cutover playbook | `MIGRATING_FROM_V2.md` |
| `CUTOVER_PORT_LOG.md` | Cutover backlog of items to port | retired (items either shipped or dropped per `WS3_OPTION_E_PLAN.md` §0.5) |
| `SESSION_STATE.md` | Per-session state dumps | n/a (point-in-time only) |
| `_OPS_LOG.md` | Loose ops log | n/a (point-in-time only) |
| `MIGRATION_LEDGER.md` | Migration tracking ledger | n/a (migrations complete) |
| `OPEN_QUESTIONS.md` | Open-questions tracker | n/a (resolved or moved to issues) |
| `INTEGRATION_CHECKLIST.md` | NUI integration checklist (INT-001..011, all complete 2026-04-25) | `../NUI_FIX_PLAN.md` (INT-012 onwards) |

## INT-032 — living-docs policy (decided 2026-05-09)

The four documents that the prior session called "living docs" — `INTEGRATION_CHECKLIST.md`, `NUI_INTEGRATION_MAP.md`, `OPEN_QUESTIONS.md`, `SESSION_STATE.md` — are split into two new categories going forward:

1. **Frozen historical records** (this directory) — committed read-only references for completed waves. The old INT-001..011 wave is here as `INTEGRATION_CHECKLIST.md`. Operators may read but never edit these files except to add an "→ superseded by" pointer.

2. **Active checklist** (committed at `docs/sys_docs/NUI_FIX_PLAN.md`) — the canonical, committable, edit-as-you-go plan for in-flight INT items. Replaces the gitignored `INTEGRATION_CHECKLIST.md` pattern. Survives session loss because it is in git.

The `.gitignore` rules excluding the four old names remain in place so a stray operator local copy of the historical docs doesn't accidentally get committed and overwrite the archived one.

**Why this is the long-term-robust choice:** the prior pattern's failure mode was "operator's local working copy is the only source of truth and disappears with the session". Today's incident (2026-05-09) almost lost the audit trail because three of the four files were missing locally. Moving the active plan into git eliminates that risk; archiving the historical wave alongside it preserves the forensic context.

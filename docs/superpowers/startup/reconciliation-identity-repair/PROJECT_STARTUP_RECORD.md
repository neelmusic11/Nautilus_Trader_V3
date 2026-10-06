# Project Startup Record

## Project

- Name: Reconciliation identity-repair workflow
- Date: 2026-10-06
- Requested by: Operator

## Startup Decision

- Gate mode: hard-gate
- Project type: feature plus incident-prevention repair
- Risk level: critical
- Repo state: known-repo; working tree is dirty and unrelated changes must be preserved
- Selected workflow: brainstorming -> writing-plans -> test-driven-development -> verification-before-completion
- Implementation allowed: no; a reviewed design and implementation plan are required first

## Scope Snapshot

- Requested outcome: give operators a queue-driven way to diagnose and repair proven
  open-position identity mismatches without mutating unrelated live positions.
- In scope: detection, evidence display, per-position review, guarded repair command,
  audit trail, alert deduplication, and front-page/health-page presentation.
- Out of scope: automatic mutation based only on symbol, direction, timing, or quantity;
  closing, purging, or adopting currently journalled live positions; runtime deployment.

## Immediate Next Step

- Compare UI placement and repair-flow options, then obtain the operator's design approval.

# Project Startup Record

## Project

- Name: NT-V3 live strategy exit-error hardening
- Date: 2026-07-18
- Requested by: Operator

## Startup Decision

- Gate mode: hard-gate
- Project type: bugfix plus live deployment
- Risk level: critical
- Repo state: dirty, inspect-first
- Selected workflow: systematic-debugging -> test-driven-development -> verification-before-completion
- Implementation allowed: local code, tests, and docs only before operator approval for DB mutation, git push, rebuild, or live restart

## Scope Snapshot

- Requested outcome: reduce live strategy exit errors and document/deploy the fix safely.
- In scope: strategy-owned exit selection, unsupported mark-price unsubscribe suppression, cancel-reject handler coverage, docs, tests, deployment preparation.
- Out of scope: blind SQL reconciliation, live restart, and remote push without explicit operator confirmation.

## Startup Assumptions

- Assumption 1: The running NT-V3 strategy containers are the target live stack.
- Assumption 2: The `Nautilus_Strategies` repository is the runtime source mounted into the NT-V3 strategy containers.

## Immediate Next Step

- Next action: write failing regression tests for the observed exit-error families.
- Owner: Codex

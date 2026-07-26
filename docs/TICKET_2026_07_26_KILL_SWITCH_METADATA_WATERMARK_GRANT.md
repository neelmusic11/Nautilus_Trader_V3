# Ticket: Kill-switch metadata watermark grant

Date: 2026-07-26
Component: `nt-v3-telegram-relay` / `kill_switch_daemon.py`
Severity: High

## Problem

The kill switch repeatedly issued pause commands and alerts for the same S3
loss breach because it could not persist the breach watermark.

## Evidence

- Relay logs repeatedly showed `psycopg2.errors.InsufficientPrivilege:
  permission denied for table metadata`.
- The failing write path is `_set_metadata()`, which performs
  `INSERT INTO metadata ... ON CONFLICT DO UPDATE`.
- Runtime grants showed `relay_rw` had only `SELECT` on `metadata`.
- `metadata` contained no `auto_pause_loss_guard%` watermark rows.

## Root Cause

`relay_rw` can write `nui_commands`, audit rows, events, notification events,
and `relay_state`, but cannot insert/update `metadata`. The kill-switch
watermark persistence path therefore fails every cycle and the same breach is
rediscovered after cooldown.

## Fix Plan

- Grant `INSERT` and `UPDATE` on `metadata` to `relay_rw`.
- Add static regression coverage to `tests/test_p1_05_role_separation_grants.py`.
- Apply the grant to the live Postgres database during deployment.
- Restart the relay so subsequent kill-switch cycles use the corrected runtime
  permissions.

## Validation

- Targeted grant test passes.
- Runtime grant query shows `relay_rw` has `INSERT`, `SELECT`, and `UPDATE` on
  `metadata`.
- Insert/update/delete probe for an `auto_pause_loss_guard` metadata key works
  under `SET ROLE relay_rw`.

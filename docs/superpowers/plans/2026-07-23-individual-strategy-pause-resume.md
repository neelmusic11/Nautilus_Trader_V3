# Individual Strategy Pause/Resume Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development if subagents are available, or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make pause/resume universal for every runnable NT-V3 strategy, make ordinary pause/resume strategy-scoped, and keep systemwide pause/kill only as explicit operator/user commands.

**Architecture:** Use the existing command bus and SDK pause persistence. Strategy-level pause/resume remains the default control path through `POST /api/v1/strategies/{sid}/pause|resume`, CLI aliases, dashboard strategy cards, and Telegram targeted commands. Systemwide controls such as `/pause_all` and `/kill_all` may exist only as explicit user commands with confirmation and per-strategy result reporting; automated daemons must not silently invoke user-style fleet controls.

**Tech Stack:** Python FastAPI manager, NUI SDK command poller, React/Babel static dashboard, Telegram relay, pytest, static source-contract tests.

---

## Updated Product Contract

1. Every runnable strategy must support pause and resume.
2. `pause` and `resume` without an explicit systemwide verb are strategy-scoped.
3. `/pause_all`, `/resume_all`, and `/kill_all` are allowed only as explicit operator/user commands with confirmation.
4. Automated systemwide logic must not call user-command helpers such as `/pause_all`, `/resume_all`, `/kill_all`, or generic fleet fan-out resume.
5. Automated risk daemons may still evaluate fleet or portfolio risk, but their actions must be explicit per-strategy command rows with per-strategy evidence.
6. Existing positions remain managed when a strategy is paused. Pause blocks new entries only.
7. Strategy stop remains container/process lifecycle, not trading pause.
8. Force-exit remains strategy-scoped by default; fleet close is allowed only through explicit user `/kill_all`.

## Tickets

| ID | Title | Depends | Owner | Status | Files affected |
| --- | --- | --- | --- | --- | --- |
| T001 | Pin explicit-user-only systemwide contract with tests | - | Codex | DONE | `tests/test_individual_strategy_pause_contract.py`, `tests/test_b1_telegram_relay.py` |
| T002 | Make pause capability mandatory at strategy admission | T001 | Codex | DONE | `ntv3/strategy/validate.py`, `tests/test_ntv3_cli_validate.py` |
| T003 | Make SDK advertise pause/resume capability by default | T001 | Codex | DONE | `nui/sdk/client.py`, `tests/test_sdk_pause_persistence.py` |
| T004 | Make Telegram pause/resume targeted by default while preserving `/pause_all`, `/resume_all`, and `/kill_all` as explicit user commands | T001 | Codex | DONE | `ops/telegram-relay/bot_handler.py`, `tests/test_b1_telegram_relay.py` |
| T005 | Remove non-user automatic systemwide dashboard controls | T001 | Codex | DONE | `nui/manager/static/v3/components/v3_app.jsx`, `nui/manager/static/v3/dist/v3_app.js`, tests |
| T006 | Keep manager API strategy-scoped; do not add batch pause/resume | T004,T005 | Codex | DONE | `docs/API.md`, source contract |
| T007 | Replace bare resume flows with explicit strategy resume | T004,T005 | Codex | DONE | Telegram, NUI dispatcher, docs, tests |
| T008 | Enable and audit current runnable strategy support | T002,T003 | Codex | DONE | SDK default capability + CLI validation |
| T009 | Update operator docs for explicit user-only systemwide commands | T004,T005,T006,T007 | Codex | DONE | `docs/OPERATOR_GUIDE.md`, `docs/API.md`, `docs/SDK_INTEGRATION.md` |
| T010 | Run verification and produce rollout checklist | T001-T009 | Codex/User | PARTIAL | local tests passed; live operator dry-run still required |

## Acceptance Summary

- All runnable strategies advertise `cap_pause_entries=true`.
- `ntv3 strategy pause <alias>` and `ntv3 strategy resume <alias>` continue to route to one strategy.
- Telegram `/stop_entries <name>` and `/resume <name>` target one strategy.
- Telegram `/pause_all`, `/resume_all`, and `/kill_all` remain available as explicit user commands only and trigger only after confirmation.
- Automated kill-switch code does not call Telegram user-command handlers.
- NUI does not expose hidden/automatic fleet pause or resume behavior.

## Rollout Checklist

- [x] Local focused regression tests pass.
- [x] Static contracts verify no daemon use of generic user-command fanout.
- [x] SDK advertises `cap_pause_entries=true` by default.
- [x] NUI systemwide reset/disarm requires typed confirmation.
- [ ] Live dry-run in operator environment: confirm `/pause_all`, `/resume_all`, and NUI Disarm require confirmation before enqueueing/triggering.

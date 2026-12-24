# V4-PF4.2 Risk-Stop and Terminal-Protection Contract

Status: static/non-live implementation; no runtime authority

Task: `V4-PF4.2`

Requirements: `RISK-01`, `POS-01`, `REC-01`

## Purpose and boundary

This contract defines the smallest fail-closed decision seam for persistent
risk/operator stops, terminal `KILLED` state and native protection evidence.
The implementation in `nui/manager/commands.py` and
`nui/manager/order_reconciler.py` is pure evidence evaluation. It does not
open a database, create or clear a kill latch, change a restart policy, read
credentials, contact a venue, submit or cancel an order, flatten a position,
or mutate a process.

NautilusTrader remains the only execution, order, position, portfolio and
native-risk authority. The helper's native-dispatch flag is always false; an
admitted entry/reduce/protection decision only describes what a future,
separately authorized native caller may do.

The existing `nui/manager/routers/strategies_2.py` terminal-latch guard remains
the runtime route boundary: start/resume/reset-halt require a persisted
`NOT_KILLED` latch, and unknown, malformed or unavailable latch evidence fails
closed. PF4.2 adds no runtime caller or schema writer.

## Durable stop evidence

A future authority store must persist a stop snapshot with all of these fields:

- `state`: `ACTIVE`, `PAUSED`, `STOPPED`, `REDUCING`, `HALTED` or `KILLED`;
- `operator_stop` and `risk_stop` booleans;
- `terminal_latch`, which is true exactly for `KILLED`;
- `persistent=true`;
- positive monotonic `version` and fencing `generation`; and
- a non-empty immutable `evidence_id`.

Missing, unavailable, malformed, stale or contradictory stop evidence is never
interpreted as `ACTIVE`. The static evaluator returns a stopped/reducing
fail-closed result with no dispatch capability. The snapshot is treated as an
immutable input and is not changed by evaluation.

The terminal latch is durable across manager and runner restart. A `KILLED`
snapshot fences restart and entry admission. It can be cleared only by an
explicitly authorized reset; the static helper returns
`reset_authorized` with `latch_cleared=false` to show that persistence is still
required. An unauthorized reset, manager-owned restart or unknown latch state
cannot clear the terminal stop.

## Admission and stop semantics

The pure decision seam evaluates four distinct intents:

| Intent | Persisted state | Static decision |
|---|---|---|
| `entry` | `ACTIVE` only | Requires explicit `native_authority=nautilus_trader`, native risk readiness and exact-Decimal requested quantity no greater than the configured maximum. It is admitted only toward future NautilusTrader risk; venue dispatch remains false. |
| `entry` | `PAUSED`, `STOPPED`, `REDUCING`, `HALTED` or `KILLED` | Denied before any native submission attempt. `KILLED` reports the terminal latch reason. |
| `exit` / reduce-only | any valid stop state | Remains available as an explicit reduce-only intent. The helper never submits it and never implicitly flattens or deletes history. |
| `protection` | any valid stop state | Available only when complete native protection evidence qualifies every open native leg, with matching generation and NautilusTrader authority. |

An oversized or malformed entry quantity is denied before native execution.
Quantity comparison uses `Decimal` strings; floating-point arithmetic is not
used. Native risk readiness is an additional prerequisite and is never
reimplemented by this contract.

`PAUSED` and operator/risk stops block new entries but do not silently cancel,
flatten or remove history. `REDUCING` is the explicit lane for reduce-only
work. Protection remains managed until the native position is flat or the
venue-native protection is verifiably replaced. A plain `KILLED` state does
not authorize an implicit flatten; an explicit reduce/protection intent still
requires native authority and evidence.

### Static clearance and conflict checks

Use ASCII lifecycle tokens. Use literal Boolean `true` for explicit supervisor ownership on reset
and restart, for reset authorization, and for native risk readiness on
entry. Omission does not grant permission. The reset observation and
desired state must both still identify the persisted KILLED state.
A valid reset decision does not change it.

A persisted ACTIVE record is necessary but insufficient: entry also
requires observed RUNNING and desired RUNNING. A supervised restart
requires OFFLINE or STOPPED observation and desired RUNNING, then native
reconciliation before entry. Never infer a restart from a paused,
reducing or killed node. Use positive ASCII decimal strings (digits
with an optional fractional part), not JSON numbers, exponents or
whitespace. This is a size check, not tick-size or venue qualification.

A protection intent requires at least one exact, nonblank native leg,
without duplicates in either list. Require the matching decimal-text
generation and a non-mutating coverage observation. An empty book is
not a protection intent. Require the producer's
every_native_leg_protected reason and no conflicting native authority.
Explicit reduce-only requires NautilusTrader authority and never releases
a terminal stop. Denials must not return ACTIVE or RUNNING as the target.
Report the persisted KILLED restart fence even without owner clearance.

## Native terminal-protection evidence

`evaluate_native_protection_coverage` consumes only native observations:

- every open position must have a native identifier;
- every protective order must retain its native identifier, status and explicit
  `position_native_id` correlation;
- only active native protection statuses qualify;
- reconciliation must be complete and carry a non-empty generation; and
- authority must be `nautilus_trader`.

Unrelated, inactive, duplicate/malformed or incomplete evidence fails closed.
The result lists required, qualified and missing native position IDs and sets
`all_legs_qualified` only when every supplied native leg is covered. It does
not derive quantity, PnL, exposure or a parallel position book.

The risk-stop evaluator accepts protection only from an `attested` coverage
result with native authority, matching generation, `complete=true`,
`all_legs_qualified=true`, a duplicate-free `required_position_ids` list equal
to `qualified_position_ids`, and an empty `missing_position_ids` list. Summary
flags without this complete shape are denied; callers cannot bypass the
per-leg coverage seam by constructing only boolean claims.

## Restart, reset and recovery preconditions

- A restart is supervisor-owned and cannot clear a persisted stop.
- A `KILLED` latch remains fenced until authorized reset and fresh evidence are
  handled by a later runtime task.
- A risk/operator stop remains durable through manager/runner reboot.
- Reset approval is not reset persistence, process control or venue mutation.
- Missing protection, incomplete reconciliation, uncertain commands or wrong
  native authority keep the strategy stopped/reducing and retain evidence.
- Flattening, order cancellation, database leases, recovery episodes,
  credentials and exchange actions are outside this static task and require
  their own authority.

## Fixture and acceptance evidence

`tests/v4/fixtures/risk_stop_protection_cases.json` covers active admission,
oversize denial, operator/risk stops, reduce-only continuation, protection
attestation, terminal-latch restart/reset behavior, missing/malformed state,
native-risk unready, supervisor ownership and every-leg native protection
coverage. `tests/v4/test_pf4_risk_stops.py` also audits the existing
terminal-latch route guard and the pure helpers' lack of dispatch/persistence
side channels.

Required static checks:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  python3 -m pytest -q -p no:cacheprovider \
  tests/v4/test_pf4_risk_stops.py
```

The focused fixture is adversarial design evidence only. PF4.2 does not
authorize schema/DDL, database access, credentials, venue/demo/paper/live
access, Docker/Compose, deployment, release, strategy qualification or
cutover.

## Rollback

Rollback is limited to reverting the PF4.2 pure helpers, fixture, tests and
contract/governance documentation after preserving prior PF3/PF4.1 evidence.
No runtime state exists to roll back, and no persisted stop or protection
state is changed by this task.

### Current native coverage (§20.46.1)

For an attestation pass explicit lists of OPEN positions and current,
active protective orders only. Use distinct, printable, unpadded native
IDs per list and an exact position link on each order. Separate active
stops may cover one position. Reject empty exposure, unmatched links,
closed positions, mixed inactive evidence and non-ASCII status tokens.
An empty inventory is not a positive terminal-protection attestation,
even if a separate restart check proves flatness.

Supply the exact printable reconciliation generation or a positive
integer stop generation. Only the latter is rendered as decimal text.
A stop decision still requires an exact match to its persisted generation.
An opaque native generation does not establish that match by itself.
A coverage result does not prove freshness, quantity or venue state.

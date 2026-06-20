# `retired/` — legacy v1 parity gates (reference only)

**Status: RETIRED 2026-06-20 (BP-004). Not collected by CI.**

This directory preserves the NT-V3 side of the **v1 strategy-mixin subsystem**
that the fleet migrated off during Phase B / BP-003. It is kept as **legacy
reference** only. CI never collects it: the repo's pytest config pins
`testpaths = ["tests"]`, so anything under `retired/` is outside the test sweep.

> ⚠ These files keep their original import paths and depend on the v1 mixins +
> oracles that were retired to `Nautilus_Strategies/retired/`. They are a frozen
> snapshot, **not runnable as-is**.

## What's here

| Path | What | Why retired |
|---|---|---|
| `tests/migration/test_*_parity.py` (8 per-strategy + `test_demo_forwarder_parity.py`) | The LD-22 v1-vs-v2 parity gates | Their one-time job — proving each B-006/B-007/BP-003 migration was byte-faithful — is done. They import the now-retired v1-frozen oracles. |
| `tests/migration/_demo_parity_strategy_v1_frozen.py` | The demo strategy's v1 4-mixin reference fixture | Used only by `test_demo_forwarder_parity.py`. |
| `tests/test_shared_mixin_signatures.py` + `tests/snapshots/mixin_signatures.json` | The fleet-wide mixin-signature snapshot gate (former `ntv3 strategy validate` check #5) | It imported the 4 v1 mixins to snapshot their call surface; with the mixins retired there is nothing to snapshot. `check_mixin_signatures` / `build_mixin_snapshot` were removed from `nui/sdk/strategy_checks.py`, and `validate` now runs 5 checks (was 6). |

## What stayed live

- The v2 demo fixture `tests/migration/_demo_parity_strategy.py` stays (used by
  `test_demo_strategy_parity.py` + `test_parity_harness_failure_modes.py`); its
  `BaseEntryMetadata` import was repointed to the non-deprecated
  `shared.entry_metadata`.
- The parity harness (`_parity_harness.py` / `_parity_trace.py`) + its
  self-tests stay.
- `check_canonical_mro` stays (now asserts strategies are composed, not that
  they match the v1 chain); `test_mixin_mro_canonical.py` was rewritten to the
  post-retirement reality (8 migrated strategies, no v1 conformers).

The captured green parity proof is in
`Nautilus_Strategies/retired/FINAL_PARITY_PASS_2026-06-20.txt`.

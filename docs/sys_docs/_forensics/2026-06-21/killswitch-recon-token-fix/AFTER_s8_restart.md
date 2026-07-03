# AFTER — S8 restart activated the NS token root-cause fix (2026-06-21)

S8 restarted via `fleet-restart.sh nt-v3-s8-elliotv5ho-5m --rate-aware` (rate-aware
cleared fut weight 476<1000; booted HEALTHY ~3min; imports OK; no degraded boot —
recon fix #89 in runner image held). Picked up the bind-mounted log_truth.py with
the new S8-ELLIOT- token.

PROOF root cause is active:
- 11 open S8-ELLIOT- positions SURVIVED the boot recon (NOT phantom-orphaned).
- Post-grace: 10 `confirmed` (owned) + 1 fresh; **0 new cross_strategy_orphan
  mislabels since restart** (vs the prior flip-flop every recon cycle).
- No orphan-close fired, no DecodeError, no crash.

Combined with the NT-V3 telegram-relay deploy (kill-switch SKIP every-cycle -> 0),
BOTH layers are now live: root cause (NS tokens) + defence-in-depth (NULL-conditional
breaker guard). S8 position-tracking churn stopped at source; breakers armed.

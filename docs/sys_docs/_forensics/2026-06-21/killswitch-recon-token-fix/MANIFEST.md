# Forensic capture — kill-switch recon/token fix deploy (2026-06-21)

Pre-deploy snapshot for: NS #57 (S8-ELLIOT-/S3-MACHETE- ownership tokens, root cause)
+ NT-V3 #94 (NULL-pnl-conditional exclusion of recon-cleanup closes, defence-in-depth).

- image_ids.txt — image ids before rebuild (running relay = bb760f91cc52, #92 only).
- docker_ps.txt — relay + S8 container state pre-deploy.
- s8_mislabeled_orphan_rows.txt — the 12 cross_strategy_orphan rows = S8's OWN
  positions mislabelled (all S8-ELLIOT- ids). id=2 carries a real -0.22 loss.
- killswitch_skip_before.txt — daemon SKIP behaviour before the fix.

Bug: STRATEGY_PREFIX_TOKENS lacked S8-ELLIOT- -> _has_strategy_prefix False ->
bridge orphan-close pass mislabelled S8's positions -> NULL pnl rows blinded both
kill-switch breakers (>50%-NULL skip). Root cause NS #57; consumer guard NT-V3 #94.

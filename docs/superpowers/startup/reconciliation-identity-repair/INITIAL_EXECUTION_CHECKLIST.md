# Initial Execution Checklist

- [x] Gate mode confirmed as hard-gate.
- [x] Project classified as a critical live-trading feature/repair.
- [x] Dirty repository state recorded; unrelated changes must be preserved.
- [x] Runtime cause and relevant UI/API/bridge paths inspected.
- [x] Data and live-system boundaries recorded.
- [x] Operator approved the workflow design and UI placement.
- [x] Detailed implementation plan is written and reviewed.
- [x] Failing tests define candidate detection, eligibility, preview, commit, rollback,
  audit, and Telegram deduplication behavior.
- [x] Implementation is independently reviewed and verified before deployment planning.
- [x] Operator classified the environment as demo-only and authorized a complete recoverable
  venue, PostgreSQL, Redis, and strategy-state reset.
- [x] Executor credential provisioning and strategy-overlay mounting are tested and verified.
- [x] A named PostgreSQL backup, Redis snapshot/archive, and deployment-config manifest are
  created and verified before the first destructive operation.
- [x] Signed inventory proves exact Binance demo Spot and USD-M Futures endpoints and records
  orders, algo orders, positions, and non-cash spot balances without exposing credentials.
- [x] Demo orders are cancelled and demo futures exposure is zero; spot residuals are recorded
  or cleared through a supported demo flow.
- [x] PostgreSQL/Redis are reset from archived demo state and initialized through migration 58.
- [x] Manager/API/UI, restricted roles, schema checksum, Redis health, empty state, and
  `auto_enqueue_enabled = FALSE` pass while every strategy remains stopped.
- [x] Strategies restart sequentially with a stop-on-failure canary gate.
  - [x] All five Futures strategies passed sequential canaries; S8 later opened two ordinary demo
    positions with exact complete journal identity matches and protective algo orders.
  - [x] Spot `ns4dca-ctl` passed after its account-scoped 5m seed completed.
- [x] Deployment evidence is recorded and corrections are committed/pushed to the draft
  integration branches without merging to main.

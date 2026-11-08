# NUI PnL misattribution — review-ready evidence

Date completed: 2026-11-08
Execution mode: critical / hard gate / local review only
Reviewed plan: `/home/neelesh/docs/superpowers/plans/2026-10-30-nui-pnl-misattribution-fix.md`
Scope: Chunk 1 only. No deployment or Phase 4 work was performed.

## Decision summary

The implementation and fresh final-HEAD release evidence are ready for sequential specification
and quality re-review. Strategy PnL now comes only
from strategy-owned journal evidence. Shared core portfolio snapshots are explicitly classified
as unscoped diagnostics and never substituted for strategy ownership. Any incomplete arithmetic,
unknown realized PnL, unpriced open trade, inconsistent coverage, or attribution conflict remains
unknown through SQL, API, and UI. Signed account truth remains a separate account-level domain.

This evidence is review-ready, not deployment approval. The dirty runtime worktrees were kept
read-only; deployed containers and the deployed database were not changed.

## Repositories and commits

Clean isolated worktrees were created from the incident heads recorded by the reviewed plan:

- NT-V3 base: `741efbecf7e71e9b50724aaacacbb310389762f4`
- Nautilus_Strategies base: `cf404b42d04101d4c67b7a1b71c612acc691a0d7`

NT-V3 review commits, oldest first:

1. `90f45f94513deaa08f265eb399c02e5e4776b0aa` — `docs: gate NUI PnL misattribution fix`
2. `1adf94b9aec0c749dec9269bba63d80d0594cfc6` — `fix(accounting): reject unscoped strategy PnL`
3. `aae1aa7fcc427dd483d64a1ca1e50bdf46bdf4a7` — `fix(api): propagate incomplete strategy PnL`
4. `2760b525b867e293549f521333347b69e4920d75` — `fix(ui): show incomplete PnL as unavailable`
5. `a27c705877805d5a76d8706d3326e5d92ee75641` — `fix(accounting): clarify attribution conflict evidence`
6. `6545b68f53d8935f42de209322b8577ffa213fe2` — `fix(ui): track capital summary response presence`
7. `91d26698cbe16cfa129569596dfdaf898c2426ed` — `docs: integrate NUI PnL fix into phase 3 lane`
8. `598defca9e2317c1d4be0e540fdd346e92ec88a0` — `test(accounting): align downgrade lifecycle with revision 015`
9. `e52509b062e1697e7f641518b65f2fbb070719ad` — `fix(accounting): mask unavailable PnL evidence`
10. `662bff0961924dc46d09a0de2377e60046a53b25` — `fix(ui): reject structured PnL coverage counts`
11. `35af570383e7a81187ce8112733f13734e5d61e4` — `fix(reports): preserve unknown trade journal PnL`
12. `a32f959253543db4fd61124beb622c2c31ad1ba8` — `test(reports): exercise journal nulls through PostgreSQL`
13. `b3b889bcd4fe2efee7796cb0b4d322544abf16da` — `test(ui): capture settled journal null evidence`

Nautilus_Strategies review commit:

- `fb2e1046c5374163979d9a57bd06ddb6b193a22e` — `fix: mark core portfolio snapshots unscoped`

Before the final Task 7 release lane, Nautilus_Strategies was clean at `fb2e1046...`. NT-V3's
production and test changes were committed through `b3b889b...`; only the intentionally uncommitted
Task 7 checklist/handoff bookkeeping remained. The earlier selected-lane RED proved the
separately authorized test-only lifecycle correction at `598defca...`; later review REDs produced
the isolated fail-closed commits above. The final lane therefore tested the final code HEAD,
not the earlier `598defca...` evidence state.

## RED and GREEN development evidence

### Diagnostic producer

RED coverage made the bridge's implicit provenance observable: its real SQL insert and payload
did not identify a reconciled core `Portfolio` aggregate as unscoped. The minimal change added
only the explicit producer value `nt_core_reconciled_portfolio_unscoped`.

Exact RED command:

```bash
cd /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/fix-nui-pnl-misattribution
python3 -m pytest -q tests/test_nui_bridge_portfolio_projection.py
```

Observed RED: the new shared-Portfolio/two-observer test failed its required SQL/payload
provenance assertions because the insert omitted the explicit `source` column/value and relied on
the table default. While adding the S8 contract, the plan's first fixture assumption also proved
wrong: the actual entry seam is `ElliotV5HO_NT._open_position(canon, bar)`. Work stopped at that
discrepancy; after authorization, the test was corrected to the real seam before implementation.

GREEN commands included:

```bash
python3 -m pytest -q tests/test_nui_bridge_portfolio_projection.py
python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py \
  tests/test_strategy_capital_config.py tests/test_strategy_accounting_runner.py
```

The final six-path/default-off lane passed `60 passed`.

### Revision 015 SQL projection

RED tests first exercised the deployed revision-014 behavior: an unscoped shared core row could
be preferred as strategy PnL, while unknown or incomplete journal evidence could become an
apparently known number. Revision 015 replaces only the projection function. It creates no table
or column and preserves append-only accounting storage.

Exact RED command:

```bash
cd /home/neelesh/.config/superpowers/worktrees/NT-V3/fix-nui-pnl-misattribution
python3 -m pytest -q tests/accounting/test_015_nui_pnl_misattribution.py \
  tests/test_capital_summary_core_projection.py \
  tests/accounting/test_strategy_wallet_api.py
```

Observed RED: revision 015 did not exist and the revision-014 projection accepted unscoped core
aggregates/fallback zeros, so the new null, attribution-conflict, diagnostic-only, rolling-window,
source-classification, and downgrade expectations failed. Subsequent RED review cases also caught
zero current price being treated as a priced mark before the final minimal SQL correction.

GREEN coverage includes shared-core non-authority, two-strategy isolation, unknown closed PnL,
unpriced and zero-price open trades, missing arithmetic inputs, mixed complete/incomplete rows,
unknown rolling-window membership, deterministic latest-core selection, date overrides, signed
account-table isolation, ownership/grants, and downgrade/re-upgrade fidelity.

```bash
python3 -m pytest -q tests/accounting/test_015_nui_pnl_misattribution.py
```

The same tests ran in the focused and complete Phase 3 schema/wallet lanes below.

### API boundary

The API RED truth table showed that missing coverage, malformed/Boolean/non-finite numerics,
textual Boolean flags, explicit zero counters, and mixed coverage could fail open or serialize an
invented number. Minimal production work was limited to the existing report adapter; no endpoint,
store, or ledger was duplicated.

Exact initial RED command:

```bash
cd /home/neelesh/.config/superpowers/worktrees/NT-V3/fix-nui-pnl-misattribution
python3 -m pytest -q tests/accounting/test_accounting_account_api.py \
  tests/test_capital_summary_core_projection.py
```

Observed RED: `4 failed, 57 passed`; explicit `None` totals were coerced or aggregated into known
numbers instead of remaining unavailable. The planned broader regression command then exposed two
pre-existing stale assertions in `tests/test_nui_capital_trade_journal.py` (a blanket no-table
check despite the existing loss-rank table, and an inline-SQL expectation after projection
delegation). Work stopped and those test-only assumptions were corrected after authorization.

The final focused API/regression lane used:

```bash
python3 -m pytest -q tests/accounting/test_accounting_account_api.py \
  tests/test_capital_summary_core_projection.py tests/test_nui_capital_trade_journal.py
```

`ATTRIBUTION_CONFLICT` has deterministic precedence, exact `COMPLETE` coverage is required for a
known aggregate, invalid/non-finite money remains `null`, and missing diagnostics fail closed.

### UI boundary

The browser RED had seven existing tests pass and the new incident test fail because the
Portfolio cards did not yet render the server's unavailable state. The implementation added
null-aware em-dash rendering and an explicit `UNAVAILABLE` reason/coverage banner. A present
capital-summary response is authoritative even if its diagnostic summary is missing; only a
truly absent/failed response permits the documented legacy store fallback.

The planned RED command initially proved an environment bootstrap discrepancy before it could
exercise product behavior:

```bash
cd /home/neelesh/.config/superpowers/worktrees/NT-V3/fix-nui-pnl-misattribution
npx playwright test --config tests/ui/playwright.config.js \
  tests/ui/accounting_strategy_wallets_manager.spec.js
```

Observed bootstrap failure: the specs require `@playwright/test`, but the clean worktree had no
declared/installed runner. A first disposable-runner attempt through `npx` mixed two runner
instances and failed before tests at `test.beforeAll()`. After authorization, the exact single
temporary runner was invoked directly:

```bash
/tmp/nui-task5-playwright.fjNxpDyU/node_modules/.bin/playwright test \
  --config tests/ui/playwright.config.js \
  tests/ui/accounting_strategy_wallets_manager.spec.js
```

Observed intended UI RED: `7 passed, 1 failed`; only the new incident test failed, because
unavailable rendering was absent. The first planned build command also failed with
`babel: not found`:

```bash
npm --prefix nui/manager/static/v3 run build
```

The authorized correction was the committed-lockfile bootstrap
`npm ci --prefix nui/manager/static/v3 --ignore-scripts`, after which both explicitly
exit-checked builds succeeded and browser GREEN was established.

```bash
python3 -m pytest -q tests/test_frontend_build.py tests/test_nui_capital_trade_journal.py
npx playwright test --config tests/ui/playwright.config.js \
  tests/ui/accounting_strategy_wallets_manager.spec.js
```

The final Phase 3 run passed `45 passed, 1 skipped` for the UI contract grouping and `16 passed`
for Playwright. The committed generated bundle was rebuilt successfully by the release lane; its
current SHA-256 is `c903f51224ee4c78bc3a8c2df5b229d98a702a876675bb2a311051ec79f43a95`.

### Task 7 lifecycle RED and GREEN

The first selected accounting run caught one stale lifecycle assertion:

```text
expected: live_trades_fallback
actual:   live_trades_strategy_owned
```

The authorized test-only correction retained every revision-013 downgrade assertion, expected
revision 015 before downgrade, and added a re-upgrade query proving the revision-015 scoped
provenance and full 24-column parity are restored.

```bash
python3 -m pytest -q \
  tests/accounting/test_014_strategy_accounting.py::test_live_empty_downgrade_restores_legacy_contract_and_reupgrade
# 1 passed

python3 -m pytest -q tests/accounting \
  -k 'strategy or attribution or funding or external_activity or wallet or income'
# 194 passed, 356 deselected
```

### Quality-review fail-closed RED and GREEN

The first quality review was **NOT CLEAN** with two blocking findings:

1. the reports adapter could retain completeness-dependent realized/unrealized/net/rolling,
   current/marked, and available-capital numerics after the final projection status was
   unavailable; the UI also needed to distrust contradictory numeric unavailable/conflict
   payloads independently of API normalization; and
2. null, missing, or invalid coverage counters could be rendered as zero/no rows rather than
   remaining unknown.

The focused API/source RED was:

```bash
python3 -m pytest -q tests/test_capital_summary_core_projection.py \
  -k 'unavailable_projection_masks_all_completeness_dependent_money' \
  tests/test_frontend_build.py \
  -k 'unavailable_projection_masks_all_completeness_dependent_money or legacy_diagnostics_fail_closed_independently_of_api_normalization'
# 4 failed, 58 deselected
```

All three API cases exposed `11.0` instead of `null`, and the required independent UI guard was
absent. The focused browser RED received `Closed PnL coverage — no closed rows · 0 unknown
closed · -1 unknown in rolling 7d` from an invalid/unavailable payload. Commit `e52509b...`
masks completeness-dependent fields in the existing reports adapter, preserves only independently
known allocation/deployment and the known realized subtotal, validates coverage counters without
zero coercion, and independently masks UI values for incomplete coverage, conflict, unavailable
status/reason, invalid counters, or missing required evidence.

GREEN included `102 passed` for the complete Task 4 API lane, `24 passed, 1 skipped` for the Task 5
Python lane, `14 passed` for the then-current wallet Playwright lane, `85 passed` for the relevant
release/revision lane, and `133 passed` for the Phase 3 wallet lane. The browser proof isolates
conflict-only and reason-only numeric payloads so one fail-closed condition cannot mask another.

### Structured coverage-count RED and GREEN

The subsequent specification re-review was **NOT CLEAN** because the post-`e52509b` release
evidence was stale and JavaScript's `Number(...)` coercion still accepted structured JSON counts:
`[]` became `0` and `[1]` became `1`. The exact source RED was:

```bash
python3 -m pytest -q tests/test_frontend_build.py \
  -k legacy_diagnostics_fail_closed_independently_of_api_normalization
# 1 failed, 17 deselected
```

The exact browser RED was:

```bash
/tmp/nui-array-playwright.A8k7jR/node_modules/.bin/playwright test \
  --config tests/ui/playwright.config.js \
  tests/ui/accounting_strategy_wallets_manager.spec.js \
  --grep 'JSON arrays and objects'
# 1 failed: received "Closed PnL coverage 1/0 verified/total"
```

Commit `662bff0...` minimally requires a primitive number or numeric string before applying the
existing safe, nonnegative integer conversion. Arrays and objects now remain unknown. GREEN was
`1 passed` for each focused source/browser regression, `24 passed, 1 skipped` for Task 5 Python,
`15 passed` for the full wallet Playwright lane, and `44 passed, 1 skipped` for the UI contract.
Two explicit Babel builds produced the same final bundle hash
`ac3ae9f939e36a08c24cd1c0cf8088ee94dd8937bace4dff45903015677a0903`.

### Trade Journal unknown-PnL RED and GREEN

After the final-head specification review at `662bff...` was clean, the user explicitly
authorized the remaining Trade Journal scope correction. The journal had a separate fail-open
path: SQL defaulted missing open uPnL to zero, `_adapt_journal_row` converted missing closed/open
PnL to `0.0`, derived `net_pnl` from those fabricated values, and the UI rendered `+$0.00`.

The exact focused RED was:

```bash
python3 -m pytest -q tests/test_nui_capital_trade_journal.py \
  -k 'preserves_applicable_unknown or keeps_unpriced_open' \
  tests/test_frontend_build.py \
  -k 'preserves_applicable_unknown or keeps_unpriced_open or trade_journal_does_not_coerce_unknown_pnl_to_zero'
# 3 failed, 25 deselected
```

The failures proved: a closed row with applicable unknown realized PnL adapted to `0.0`; the open
trade SQL contained `COALESCE(lt.upnl_usdt_num, lt.upnl_usdt::numeric, 0)`; and the UI lacked an
unknown-aware renderer. The exact browser RED was:

```bash
/tmp/nui-journal-playwright.EYmxlf/node_modules/.bin/playwright test \
  --config tests/ui/playwright.config.js \
  tests/ui/accounting_strategy_wallets_manager.spec.js \
  --grep 'Trade Journal distinguishes unknown PnL'
# 1 failed: expected em dash, received +$0.00
```

Commit `35af570...` removes only the applicable open-uPnL SQL zero fallback, adds a nullable
finite-number adapter for journal PnL, makes `net_pnl` null whenever an applicable component is
unknown, and preserves zero for non-applicable components. `None`, Booleans, invalid strings,
NaN, and Infinity cannot become JSON numerics. Applicable known zero remains numeric `0.0` in the
API and CSV; applicable unknowns remain JSON `null` and blank CSV cells. The UI independently
accepts only finite primitive number/numeric-string values and renders unknown as an em dash with
`UNAVAILABLE` semantics, while known zero remains `+$0.00`.

GREEN included `104 passed` for the complete API/capital/journal lane, `27 passed, 1 skipped` for
the Task 5 source lane, `16 passed` for the exact wallet Playwright lane, `85 passed` for the
release/revision lane, and `45 passed, 1 skipped` for the UI contract. Two explicitly checked
Babel builds produced the same final bundle hash
`c903f51224ee4c78bc3a8c2df5b229d98a702a876675bb2a311051ec79f43a95`.

### Final-head PostgreSQL and settled-screenshot review remediation

The next specification review was **NOT CLEAN** because the Trade Journal SQL contract was only
source-inspected, the API/CSV unit test monkeypatched `_fetch_trade_journal`, and the browser edge
test route-mocked its journal response. It therefore lacked an executable proof that SQL `NULL`
survived the actual PostgreSQL query and the real HTTP JSON and CSV routes.

Commit `a32f959...` adds a disposable-revision-015 PostgreSQL regression that inserts exactly
three unique rows: a closed applicable-unknown realized-PnL row, an open unpriced row, and a
closed known-zero row. It calls the real `_fetch_trade_journal` query, then mounts the real reports
router and calls its JSON and CSV routes without monkeypatching the fetch or query. The test proves
unknown values remain JSON `null` and blank CSV cells, non-applicable components remain numeric
zero, `net_pnl` is null whenever an applicable component is unknown, and known zero remains zero.

The first test run failed before reaching SQL because psycopg2's exposed `connection.dsn` redacted
the disposable password to `xxx`. After a hard-gate stop and authorization, the test reused the
existing fixture's `_mapped_port(name)` and established test-only credentials. The actual database,
JSON, and CSV behavior was GREEN at inception: `1 passed`; the full revision-015 module then passed
`22 passed`. This is the documented TDD exception for a missing integration proof over behavior
already implemented and reviewed, not a production-code correction.

A subsequent evidence inspection found that frame 010 was correctly an immediate post-click
transient but the handoff had incorrectly described it as settled row proof. Commit `b3b889b...`
preserves frame 010, waits for and asserts all three row/cell outcomes, and then captures new frame
011. The focused browser check passed `1 passed`; visual inspection confirms frame 010 contains
the loading/empty transient and frame 011 contains the settled unknown/known-zero rows. No
production, SQL, API, CSV, or UI bundle code changed in either remediation commit.

## Immutable migration evidence

The immutable files were checked with `git hash-object`, as required by the plan:

- `alembic/versions/014_extend_strategy_accounting.py`:
  `b0435d02eaaa342c4d9f142be551a86600712fab`
- `postgres/init/55_strategy_capital_pnl_summary.sql`:
  `6189002137c9a714b94a6194fdb2e3f0919f03b3`

Both match the recorded pre-change values. Neither deployed revision 014 nor frozen init
migration 55 was modified.

Revision 015 declares:

```text
revision      = 015_fix_nui_pnl_misattribution
down_revision = 014_extend_strategy_accounting
```

Upgrade/downgrade evidence:

- `test_z_live_downgrade_restores_revision_014_shape_behavior_and_grants` starts at 015, confirms
  the 015 return shape, downgrades to 014, confirms the frozen 014 shape, legacy core-first
  behavior, owner/execute grants, and then re-upgrades to 015 in a `finally` block.
- `test_live_empty_downgrade_restores_legacy_contract_and_reupgrade` downgrades an empty 015/014
  database to revision 013, proves its frozen two-argument/equity-snapshot contract, upgrades to
  head, confirms `015_fix_nui_pnl_misattribution`, and proves scoped projection parity is restored.
- The Phase 3 schema lane ran both revision-014 and revision-015 suites with role-separation
  checks: `62 passed`.
- The migration preserves function ownership, fixed `search_path`, revokes, and named grants.

## API and database-backed incident fixture

`NUI_PNL_MISATTRIBUTION_FIXTURE=1` uses the existing manager DB fixture server and a uniquely
named disposable PostgreSQL container. It does not call Binance. The real database fixture
explicitly stores `pnl_usdt=NULL` and `pnl_usdt_num=NULL` for the unknown closed trade, because
omitting those fields can activate schema defaults and fabricate zero.

The browser test first queries the real API, before rendering, and proves:

```json
{
  "realized_pnl": null,
  "known_realized_pnl": -17.25,
  "unrealized_pnl": null,
  "pnl_7d": null,
  "capital_deployed": null,
  "capital_available": null,
  "status": "unavailable",
  "coverage": {
    "closed_total": 2,
    "closed_verified": 1,
    "closed_unknown": 1,
    "pnl_7d_unknown": 1
  },
  "consistency": {"attribution_conflict": true}
}
```

The evidence-specific reason is `unscoped core unrealized PnL or exposure contradicts zero
strategy-owned open trades`. The independent account headline remains
`source=binance_futures_signed_account`, `status=stale`, and `display_authoritative=false`.

## Mandatory Playwright/MCP screenshot chain

The successful final chain is:

1. `tmp/screenshots/NuiPnlMisattribution/portfolio_and_account_fail_closed/001_after_visit_root.png`
   — `b308cf14ca83135d0aed616948c409cdaa6c605762e159efd0cfe6dfc35b4b54`
2. `tmp/screenshots/NuiPnlMisattribution/portfolio_and_account_fail_closed/002_after_fill_password.png`
   — `0ace35a4baebabbba171637b0f5cec00a99a03a2e631d2c66a3f003aebff28f0`
3. `tmp/screenshots/NuiPnlMisattribution/portfolio_and_account_fail_closed/003_before_click_unlock.png`
   — `0ace35a4baebabbba171637b0f5cec00a99a03a2e631d2c66a3f003aebff28f0`
4. `tmp/screenshots/NuiPnlMisattribution/portfolio_and_account_fail_closed/004_after_click_unlock.png`
   — `623c1bd73443313e6252b29b5c51e0d5cf1ac75cd9f02f4df864fea1386bc184`
5. `tmp/screenshots/NuiPnlMisattribution/portfolio_and_account_fail_closed/005_before_click_portfolio.png`
   — `f05a1489849914f5ff7062db35e313bf8592f375b1be604c3d50c70db3ebfeab`
6. `tmp/screenshots/NuiPnlMisattribution/portfolio_and_account_fail_closed/006_after_click_portfolio.png`
   — `6d6a959c8210b1d775fced1543770270ff55222a1f7885807bd4553e5a4742d1`
7. `tmp/screenshots/NuiPnlMisattribution/portfolio_and_account_fail_closed/007_before_click_logs_and_reports.png`
   — `db2dc96fb8b35a065985471c740942195120d0cf8ed6c471160a15ad7d451f24`
8. `tmp/screenshots/NuiPnlMisattribution/portfolio_and_account_fail_closed/008_after_click_logs_and_reports.png`
   — `e12aedea39164e35ef53554cbda262b180c11f5787eba73959060a5f4350a004`
9. `tmp/screenshots/NuiPnlMisattribution/portfolio_and_account_fail_closed/009_before_click_account.png`
   — `e12aedea39164e35ef53554cbda262b180c11f5787eba73959060a5f4350a004`
10. `tmp/screenshots/NuiPnlMisattribution/portfolio_and_account_fail_closed/010_after_click_account.png`
    — `8b7d2b5c517c47fef3f38e85747739c03f747f818770775254a6de95fed54f61`

The separately authorized Trade Journal click chain is:

1. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/001_after_visit_root.png`
   — `0a99b7ce9a64226fb0b6be38c0df1971f686da391c2902803597e3ad74fd801a`
2. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/002_after_fill_password.png`
   — `f1996b80e7f769aa7df9b221ebcbf6de568444e3144ab84973f0335c631ee9c1`
3. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/003_before_click_button_unlock.png`
   — `f1996b80e7f769aa7df9b221ebcbf6de568444e3144ab84973f0335c631ee9c1`
4. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/004_after_click_button_unlock.png`
   — `0572df6424f3a6600779857a89d75928c3d35e4c9e4bdbba21773db3e17e4bcf`
5. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/005_before_click_link_portfolio.png`
   — `dbf669498b84eb2758eb7a556726d7cb13029a643e21bb80f5b1ad79933686ed`
6. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/006_after_click_link_portfolio.png`
   — `d21a59cd1b2a41f1094606f1aa823bcb2eba87bc47bab20f946825b08315b649`
7. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/007_before_click_logs_and_reports.png`
   — `d21a59cd1b2a41f1094606f1aa823bcb2eba87bc47bab20f946825b08315b649`
8. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/008_after_click_logs_and_reports.png`
   — `3450f26ff460003b30e8df6a069a085411021330454615228fe042f16b085a61`
9. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/009_before_click_trade_journal.png`
   — `3450f26ff460003b30e8df6a069a085411021330454615228fe042f16b085a61`
10. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/010_after_click_trade_journal.png`
    — `4764288a7e18dccd08f739a130e3deae01d7cec13f85b80f4dab103669a283fe`
11. `tmp/screenshots/AccountingStrategyWallets/trade_journal_unknown_vs_zero/011_after_trade_journal_loaded.png`
    — `59756f54051962783ddbd8b82ad6b5c48ec4423e0ded20f23477de8134833862`

Frame 010 preserves the immediate post-click transient and shows the empty/loading table before
the asynchronous journal response is rendered. Frame 011 is captured only after the browser
asserts all three named rows: the closed unknown realized cell and unpriced-open unrealized cell
are em dashes/`UNAVAILABLE`, while the separately applicable known-zero row remains `+$0.00`.
No error frame was produced.

The retained live-incident comparisons are:

- `/home/neelesh/tmp/screenshots/LiveNuiPnlInvestigation/current_portfolio_pnl/008_before_click_logs.png`
  — `699727559491b905008c4c42436fce709aa623eb5a0a4e1459467b251894d5cd`
- `/home/neelesh/tmp/screenshots/LiveNuiPnlInvestigation/current_portfolio_pnl/009_after_click_logs.png`
  — `f4922a6db4dee80e377d0c2139c84ed70b2bff2331015430005959aeeec5708f`
- `/home/neelesh/tmp/screenshots/LiveNuiPnlInvestigation/current_portfolio_pnl/011_after_click_account.png`
  — `3f4379c8261795612bbd48a580f7ff6492124a87c0895f9fb11d6aee183ec65f`

Semantic comparison: the incident Portfolio showed apparently known `-$1,229.88` realized PnL,
`-$349.93` unrealized PnL, `$1,455` deployed capital, and `-$635` free capital. The fixed fixture
shows em dashes for every dependent headline, retains the independently known `-$17` realized
subtotal only as coverage context, and displays the exact unavailable reason. The Account panel
remains independently `STALE`, retains `binance_futures_signed_account` as its source, and does
not borrow strategy/allocation values.

The earlier coverage corrections, Trade Journal correction, and test-only PostgreSQL/screenshot
proofs do not change this final
Portfolio/Account incident rendering: its real DB-backed
payload already has null completeness-dependent money and valid `2/1/1/1` coverage counts. The
coverage behavior applies only to contradictory numeric unavailable/conflict payloads and to
null/missing/invalid/structured coverage-count types; the journal behavior is captured in its own
chain above. Both DB-backed final incident flows and the mocked Trade Journal edge flow passed
again in the final `16 passed` Playwright
lane, so recapturing an identical Portfolio/Account MCP chain would not add evidence; the exact
paths and hashes above remain the applicable before/after/error protocol records.

Failed screenshot attempts were preserved under `tmp/screenshots/NuiPnlMisattribution/` rather
than deleted or silently renumbered. They document the protocol failures listed in the errata.

## Complete Task 7 verification

### Focused NT-V3

```bash
python3 -m pytest -q tests/accounting/test_015_nui_pnl_misattribution.py \
  tests/accounting/test_strategy_wallet_api.py \
  tests/accounting/test_accounting_account_api.py \
  tests/test_capital_summary_core_projection.py \
  tests/test_nui_capital_trade_journal.py tests/test_frontend_build.py
# 161 passed, 1 skipped, 1 pre-existing datetime deprecation warning

python3 -m pytest -q tests/accounting \
  -k 'strategy or attribution or funding or external_activity or wallet or income'
# 195 passed, 356 deselected by the explicit -k selection, 1 warning
```

Tool-orchestration erratum: the selected suite exceeded the initial 30-second command yield.
Retrying before resuming the returned session left three duplicate read-only pytest processes.
Only the exact identified pytest/shell PIDs were terminated; the single command was then rerun
and resumed through its returned session to the recorded exit `0` in `119.59s`. Those interrupted
processes also orphaned three disposable containers named for their exact PIDs:
`nt-accounting-012-2337423-84b59fc6`, `nt-accounting-012-2343296-814c0804`, and
`nt-accounting-012-2353476-743dbc6e`. After a hard-gate stop and explicit authorization, each was
revalidated with `codex.accounting-schema-test=true` and then removed. The final audit found no
other task fixture container and no listener on port `18767`; no deployed/runtime container,
repository content, or deployed database was changed by the cleanup.

### Focused Nautilus_Strategies

```bash
python3 -m pytest -q tests/test_nui_bridge_portfolio_projection.py \
  tests/test_strategy_accounting_runner.py tests/test_phase3_fill_funding_evidence.py
# 60 passed
```

### Complete Phase 3 release lane

```bash
test -z "$(git -C /home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/fix-nui-pnl-misattribution status --porcelain)"
STRATEGIES_REPO=/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/fix-nui-pnl-misattribution \
  bash scripts/test-accounting-release.sh phase3
# exit 0
```

Generated release evidence:
`docs/sys_docs/_forensics/accounting/phase3/2026-11-08T10-41-47Z-b3b889bcd4fe.md`

Release sections passed:

- settings/reuse contract: `21 passed`
- schema: `62 passed`
- client SDK: `24 passed`
- attribution: `39 passed`
- wallet/API: `134 passed`
- reset: `39 passed`
- UI contract: `45 passed, 1 skipped`
- Playwright UI: `16 passed`
- NT core tests in local image: `356 passed`
- Strategies integration: `97 passed`

Local evidence artifacts only:

- wheel SHA-256: `868d50c620dda3257f9f12829b8b94c9c57dbdb8b0d14d0dde583e0418323227`
- local image tag: `nt-v3-accounting-phase3-core:b3b889bcd4fe`
- local image manifest/ID: `sha256:d3ee3863e314639314f1693a08ebf910332c059dfc3c7ae5802f4dbdd889a2ee`
- image revision label: `b3b889bcd4fe2efee7796cb0b4d322544abf16da`

Neither artifact was deployed or used to restart a runtime container.

### Six-runner non-trading invariants and scoped diff

```bash
python3 -m pytest -q tests/test_strategy_accounting_entry_paths.py \
  tests/test_strategy_capital_config.py tests/test_strategy_accounting_runner.py
# 60 passed

git diff cf404b42d04101d4c67b7a1b71c612acc691a0d7 -- \
  strategies/shared/nui_bridge_actor.py

git diff --name-only cf404b42d04101d4c67b7a1b71c612acc691a0d7...HEAD
```

The production diff is only the diagnostic snapshot insert's explicit `source` column and
`nt_core_reconciled_portfolio_unscoped` value. The full Strategies diff is exactly:

```text
strategies/shared/nui_bridge_actor.py
tests/test_nui_bridge_portfolio_projection.py
tests/test_strategy_accounting_entry_paths.py
```

All six active runner fixtures retain their submitted quantities and default-off accounting
behavior. No entry, claim, reservation, execution, order, or position production file differs.

## Runtime preservation and operational gates

The runtime worktrees at
`/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration`
and
`/home/neelesh/.config/superpowers/worktrees/Nautilus_Strategies/universal-reconciliation-identity-repair-routing-integration`
still have their original heads and dirty paths:

```text
NT-V3 runtime head 741efbecf7e71e9b50724aaacacbb310389762f4
 M nui/sdk/pnl_carryover.py
 M runner/Dockerfile
 M tests/test_sdk_pnl_carryover.py
?? docs/sys_docs/_forensics/2026-10-11/
?? docs/sys_docs/_forensics/2026-10-29/
?? test-results/
?? tests/test_runner_runtime_dependencies.py

Strategies runtime head cf404b42d04101d4c67b7a1b71c612acc691a0d7
 M strategies/S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py
?? tests/test_s11_nui_sdk_import.py
```

They were not cleaned, reset, staged, overwritten, or incorporated.

Read-only post-lane inspection confirmed the six deployed runners remain on image
`sha256:3fdcf7ab80359cb51f319524646c696017ccf022e482b33bed355416e8446925`,
healthy, with `STRATEGY_ACCOUNTING_MODE=off`, and with their 2026-11-07 start timestamps. The
manager remains on `sha256:a0ab4e818341f21ccc22c877137eea0364bb5b87cda0ed3ea675f6a61920eda3`
with its original 2026-11-07 start time and `ACCOUNTING_MODE=observe` /
`STRATEGY_ACCOUNTING_MODE=off`. No deployed container was restarted.

The final read-only database query still shows the incident ownership split: S4's latest
unscoped core observation has `realized_pnl=-0.941022510000`,
`unrealized_pnl=-9.544905400000`, and `net_exposure=469.970781200000`, while its owned journal
has `closed_count=0` and `open_count=0`. These market-sensitive observation values advanced
normally; the invariant shape did not change, and no account value was used as strategy truth.

The accounting coordinator remains exited 137, `oom=false`, on image
`sha256:ae71627a81ce85136e675c0c399198dd2f72de72834919bc5deda0864666bedb`.
Its income identity conflict is Chunk 2 and remains blocked. No new signed Binance read was made,
no identity logic was investigated or changed, and no coordinator activation was attempted.
A separately authorized signed-read/evidence gate is still required before Chunk 2.

No accounting reset, allocation/baseline change, display-mode enablement, deployment, order
submission/cancellation, position closure, or Phase 4 action occurred.

## Durable Task 5 environment/protocol errata

These points are recorded to prevent repetition in future clean worktrees:

1. A clean Git worktree does not contain ignored frontend dependencies. Run the committed
   frontend lockfile with `npm ci --prefix nui/manager/static/v3 --ignore-scripts` before Babel.
2. The JavaScript specs import `@playwright/test`, which is not declared by the frontend package.
   Use one pinned disposable runner and make both the CLI and module import resolve that same
   installation. Mixing an `npx` runner with a different imported runner causes hook errors.
3. A deterministic-build comparison is valid only after checking both build exit codes. Equal
   hashes of a stale file after two failed builds are not evidence.
4. Pre-create the absolute MCP screenshot directory. Relative MCP screenshot paths may resolve
   outside the worktree, and a missing parent causes `ENOENT`.
5. Closing the MCP browser does not necessarily discard its persistent profile. Explicitly clear
   cookies and storage before an authenticated retry; otherwise an HttpOnly session can bypass
   the planned unlock flow.
6. Unknown database fixtures must explicitly write SQL `NULL` to `pnl_usdt` and `pnl_usdt_num`.
   Omitting the columns can activate defaults and turn unknown PnL into zero.
7. Assert the incident shape through the real database-backed API before UI assertions. Route
   mocks can hide a broken SQL fixture.
8. Preserve every failed screenshot attempt and capture its required error frame; do not delete
   evidence or silently reuse sequence numbers.
9. A long command that returns a continuation/session identifier is still running. Resume that
   identifier; do not retry the command merely because its first output chunk lacks the pytest
   summary. Before any retry, inspect for the original process to avoid duplicate read-only lanes.
10. Keep the immediate after-click screenshot even when it captures a transient, but do not claim
    it proves settled asynchronous data. Wait for and assert the target rows/cells, then capture a
    new sequential settled-state frame.
11. psycopg2 redacts passwords in `connection.dsn`. A disposable test pool that needs a second
    connection must use the fixture's mapped port and established test-only credentials; never
    treat the redacted DSN as reconnectable or substitute runtime credentials.

For this run, the retained ignored toolchains were used only for local verification and were
removed after the lane. The generated Phase 3 evidence is intentionally left untracked under the
repository's established Phase 3 policy. `test-results/` was removed after verification.

## Review status and stop point

The first Task 7 specification review was **NOT CLEAN** for five evidence/bookkeeping gaps:
abbreviated screenshot paths, incomplete RED/bootstrap command evidence, four unchecked Task 2
exit checkpoints, stale external-plan checkboxes, and a provisional review-status paragraph.
Those gaps were remediated, no port `18767` listener or disposable fixture container remained,
and the first specification re-review was **CLEAN**.

The following quality review was **NOT CLEAN** with the two blocking fail-closed findings recorded
above: completeness-dependent money could survive an unavailable API projection, and UI coverage
counters could coerce missing/invalid evidence to zero. Commit `e52509b...` corrected both and
the focused/full API, UI, release, build, lint, and browser lanes passed.

The next specification re-review was **NOT CLEAN** for two reasons: all Task 7 Steps 1–4 evidence
predated `e52509b...`, and structured JSON coverage types (`[]`, `[1]`, and object-shaped values)
were not proven unknown. Commit `662bff0...` added the primitive-type gate and regression proof.
The obsolete `598defca...` generated release artifact was removed, Task 7 Steps 1–4 were reopened,
and every exact lane was rerun from final code HEAD. The new evidence artifact and image are
commit-stamped `662bff...`; external-plan Steps 1–4 were checked again only after their fresh
proof completed.

The final-head specification re-review at `662bff0961924dc46d09a0de2377e60046a53b25`
was **CLEAN**. Before its quality re-review, the user explicitly authorized the separate Trade
Journal correction described above. That production change invalidated the `662bff...` release
evidence, so Task 7 Steps 1–4 were reopened. Commit `35af570...` corrected the journal boundary;
the obsolete `662bff...` artifact was removed; and every exact Task 7 Step 1–4 lane was rerun from
`35af570383e7a81187ce8112733f13734e5d61e4`. The external plan boxes were rechecked only after
their fresh proof completed.

The final-head specification review at `35af570...` was **NOT CLEAN** because no test executed the
actual PostgreSQL Trade Journal query through the HTTP JSON and CSV routes. Commit `a32f959...`
added that test-only proof, with no production defect exposed. Task 7 Steps 1–4 were reopened and
rerun from `a32f959...`, producing a fresh passing artifact and image.

Review of that regenerated evidence found one screenshot-bookkeeping defect: frame 010 was an
immediate post-click transient with no rows, while its handoff description incorrectly treated it
as settled proof. Commit `b3b889b...` preserves frame 010 and adds settled frame 011 after all row
assertions. Task 7 Steps 1–4 were reopened again, the obsolete `a32f959...` artifact was removed,
and every exact lane passed from final HEAD `b3b889bcd4fe2efee7796cb0b4d322544abf16da`.
External-plan Steps 1–4 were checked only after that fresh proof completed.

The fresh specification review at `b3b889bcd4fe2efee7796cb0b4d322544abf16da` was **CLEAN**.
The final quality re-review at the same final HEAD was also **CLEAN**, including the real
PostgreSQL/HTTP JSON/CSV Trade Journal proof and the 11-frame browser evidence with transient
frame 010 separated from settled frame 011. Chunk 1 is review-ready and stops here without
deployment. Task 7 Step 6 and final acceptance are closed only by the final evidence commit;
Chunk 2 remains separately blocked and unchecked.

This handoff does not authorize deployment, runtime restart, signed read, coordinator work,
accounting reset, allocation/baseline mutation, display mode, trading action, Phase 4, or Chunk 2.

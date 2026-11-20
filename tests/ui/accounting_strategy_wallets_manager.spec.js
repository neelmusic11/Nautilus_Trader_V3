const { test, expect } = require("@playwright/test");
const { spawn, spawnSync } = require("child_process");
const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");

const repo = path.resolve(__dirname, "../..");
const fixtureToken = crypto.randomUUID();
const fixtureLabel = `codex.identity-repair-test-run=${fixtureToken}`;
let server;
let serverOutput = "";
let port;
let base;

function allocatePort() {
  return new Promise((resolve, reject) => {
    const listener = net.createServer();
    listener.once("error", reject);
    listener.listen(0, "127.0.0.1", () => {
      const address = listener.address();
      listener.close(error => error ? reject(error) : resolve(address.port));
    });
  });
}

function waitForFixture() {
  return new Promise((resolve, reject) => {
    const deadline = Date.now() + 180000;
    const probe = () => {
      if (server.exitCode !== null) return reject(new Error(`fixture exited:\n${serverOutput}`));
      const request = http.get(`${base}/__fixture/identity`, response => {
        let body = "";
        response.on("data", chunk => { body += chunk; });
        response.on("end", () => {
          try {
            const identity = JSON.parse(body);
            if (identity.fixture_token === fixtureToken
                && identity.capital_reservation_mode === "enforce"
                && identity.strategy_accounting_display_max_age_seconds === 30) return resolve();
          } catch (_) {}
          if (Date.now() >= deadline) reject(new Error("fixture identity did not match"));
          else setTimeout(probe, 250);
        });
      });
      request.once("error", () => Date.now() >= deadline
        ? reject(new Error("fixture did not start")) : setTimeout(probe, 250));
      request.setTimeout(1000, () => request.destroy());
    };
    probe();
  });
}

function cleanFixtureContainers() {
  const listed = spawnSync("docker", ["container", "ls", "-aq", "--filter", `label=${fixtureLabel}`], {encoding:"utf8"});
  const ids = listed.stdout.trim().split(/\s+/).filter(Boolean);
  if (ids.length) spawnSync("docker", ["container", "rm", "--force", "--volumes", ...ids], {encoding:"utf8"});
}

test.beforeAll(async () => {
  port = await allocatePort();
  base = `http://127.0.0.1:${port}`;
  server = spawn("python3", [path.join(repo, "tests/ui/manager_db_fixture_server.py"), String(port)], {
    cwd: repo,
    env: {
      ...process.env,
      MANAGER_UI_FIXTURE_TOKEN: fixtureToken,
      ACCOUNTING_MODE: "display",
      STRATEGY_ACCOUNTING_MODE: "display",
      CAPITAL_RESERVATION_MODE: "enforce",
      STRATEGY_ACCOUNTING_DISPLAY_MAX_AGE_SECONDS: "30",
      NUI_PNL_MISATTRIBUTION_FIXTURE: "1",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  server.stdout.on("data", chunk => { serverOutput += chunk.toString(); });
  server.stderr.on("data", chunk => { serverOutput += chunk.toString(); });
  await waitForFixture();
});

test.afterAll(async () => {
  if (server && server.exitCode === null) {
    const exited = new Promise(resolve => server.once("exit", resolve));
    server.kill("SIGTERM");
    const stopped = await Promise.race([
      exited.then(() => true),
      new Promise(resolve => setTimeout(() => resolve(false), 15000)),
    ]);
    if (!stopped && server.exitCode === null) server.kill("SIGKILL");
  }
  cleanFixtureContainers();
});

function displayResponse() {
  const projectionAsOf = new Date().toISOString();
  const rows = [
    {
      strategy_id: "S5-ELLIOT", strategy_name: "S5 Elliot", pool_key: "binance_usdtm_futures",
      pool_kind: "FUTURES", epoch_id: "11111111-1111-1111-1111-111111111111", epoch_state: "ACTIVE",
      pool_eligibility: "ELIGIBLE", allocation_version: 4, allocation_config_hash: "a".repeat(64),
      allocation_state: "ACTIVE", allocation_pct: "35.000000000000000000", opening_allocation: "1725.123456789012345678",
      capital_transfers: "0.000000000000000000", frozen_allocated_budget: "1725.123456789012345678",
      trade_realized_pnl: "-42.123456789012345678", fee_pnl: "-1.250000000000000001",
      funding_pnl: "-0.625000000000000001", correction_pnl: "0.000000000000000000",
      realized_wallet: "1681.125000000000000000", unrealized_pnl: null, marked_equity: null,
      capital_deployed: null, capital_available: null, unattributed_balance: "0.000000000000000000",
      rounding_balance: "0.000456789012345678", loss_contribution: "-43.998456789012345680",
      loss_contribution_rank: 1, coverage_status: "COMPLETE", availability_status: "available",
      availability_reason: null, authority: "strategy_accounting", authority_label: "epoch strategy ledger projection",
      net_transfers:"0.000000000000000000", net_contributed_capital:"1725.123456789012345678",
      trading_contribution:"-43.998456789012345680", downside_unrealized_pnl:"-9.125000000000000000",
      held_capital:"100.000000000000000000", committed_capital:"25.000000000000000000",
      max_deployable:"1547.000000000000000000", reservation_health:[],
    },
    {
      strategy_id: "S3-MACHETE", strategy_name: "S3 Machete", pool_key: "binance_usdtm_futures",
      pool_kind: "FUTURES", epoch_id: "11111111-1111-1111-1111-111111111111", epoch_state: "ACTIVE",
      pool_eligibility: "ELIGIBLE", allocation_version: 4, allocation_config_hash: "a".repeat(64),
      allocation_state: "ACTIVE", allocation_pct: "25.000000000000000000", opening_allocation: "1232.231000000000000000",
      capital_transfers: "10.000000000000000000", frozen_allocated_budget: "1242.231000000000000000",
      trade_realized_pnl: "12.500000000000000000", fee_pnl: "-0.750000000000000000",
      funding_pnl: "0.125000000000000000", correction_pnl: "0.000000000000000000",
      realized_wallet: "1254.106000000000000000", unrealized_pnl: null, marked_equity: null,
      capital_deployed: null, capital_available: null, unattributed_balance: "0.000000000000000000",
      rounding_balance: "0.000000000000000000", loss_contribution: "11.875000000000000000",
      loss_contribution_rank: 2, coverage_status: "COMPLETE", availability_status: "available",
      availability_reason: null, authority: "strategy_accounting", authority_label: "epoch strategy ledger projection",
      net_transfers:"10.000000000000000000", net_contributed_capital:"1242.231000000000000000",
      trading_contribution:"11.875000000000000000", downside_unrealized_pnl:"0.000000000000000000",
      held_capital:"0.000000000000000000", committed_capital:"0.000000000000000000",
      max_deployable:"1254.106000000000000000", reservation_health:[],
    },
  ];
  return {
    currency: "USDT", conversion_applied: false, account_headline: {},
    summary: {currency:"USDT", pool_key:"binance_usdtm_futures", epoch_id:"11111111-1111-1111-1111-111111111111",
      allocated_capital:"2957.354456789012345678", capital_available:"2701.106000000000000000",
      capital_deployed:"256.248456789012345678", realized_pnl:"-32.123456789012345678",
      unrealized_pnl:"-9.125000000000000000", net_pnl:"-41.248456789012345678",
      pnl_7d:"-18.000000000000000000"},
    strategies: rows,
    strategy_accounting: {
      mode: "display", reservation_mode: "enforce", status: "available", reason: null,
      display_ready: true, authoritative: true,
      pool: {key:"binance_usdtm_futures", kind:"FUTURES", eligibility_state:"ELIGIBLE"},
      epoch: {id:"11111111-1111-1111-1111-111111111111", state:"ACTIVE"},
      coverage_status: "COMPLETE", unattributed_balance:"0.000000000000000000",
      rounding_balance:"0.000456789012345678", projection_as_of:projectionAsOf,
      display_max_age_seconds:30,
      reservation_health:{pool_id:"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",pool_key:"binance_usdtm_futures",
        source_fresh_at:projectionAsOf,block_reason:null,strategies:rows.map(row=>({
          strategy_id:row.strategy_id,opening_allocation:row.opening_allocation,
          net_transfers:row.net_transfers,net_contributed_capital:row.net_contributed_capital,
          trading_contribution:row.trading_contribution,realized_wallet:row.realized_wallet,
          downside_unrealized_pnl:row.downside_unrealized_pnl,held:row.held_capital,
          committed:row.committed_capital,max_deployable:row.max_deployable,reservations:[],
        }))},
    },
    legacy_diagnostics: {label:"legacy journal estimate — not account authority", authority:"diagnostic_only"},
  };
}

function unavailableResponse() {
  return {
    currency: "USDT", conversion_applied: false, account_headline: {},
    summary: {allocated_capital:"999.999000000000000000"}, strategies: [],
    strategy_accounting: {
      mode: "shadow", status: "shadow", reason: "operator-approved allocations are missing",
      display_ready: false, authoritative: false,
      pool: {key:"binance_usdtm_futures", kind:"FUTURES", eligibility_state:"ELIGIBLE"},
      epoch: {id:"22222222-2222-2222-2222-222222222222", state:"RECONSTRUCTING"},
      coverage_status: "blocked", unattributed_balance:"14.250000000000000000", rounding_balance:"0.000100000000000000",
    },
    legacy_diagnostics: {
      label:"legacy journal estimate — not account authority", authority:"diagnostic_only",
      summary:{allocated_capital:123}, strategies:[],
    },
  };
}

function task47UnavailableResponse(reason, {settlementBlocked=true}={}) {
  const response = displayResponse();
  Object.assign(response.strategy_accounting, {
    status:"unavailable",reason,display_ready:false,authoritative:false,
  });
  response.strategy_accounting.reservation_health.block_reason = settlementBlocked ? reason : null;
  for (const health of response.strategy_accounting.reservation_health.strategies) {
    health.block_reason = settlementBlocked ? reason : null;
    health.max_deployable = null;
  }
  for (const row of response.strategies) {
    row.availability_status = "unavailable";
    row.availability_reason = reason;
  }
  response.legacy_diagnostics = {
    label:"legacy journal estimate — not account authority",
    authority:"diagnostic_only",
    summary:{
      allocated_capital:9999,capital_deployed:8888,capital_available:7777,
      realized_pnl:6666,known_realized_pnl:5555,unrealized_pnl:4444,
      net_pnl:3333,pnl_7d:2222,status:"unavailable",
      coverage_status:"INCOMPLETE",projection_unavailable_reason:reason,
      coverage:{closed_total:1,closed_verified:0,closed_unknown:1,pnl_7d_unknown:1},
      consistency:{attribution_conflict:false},
    },strategies:[],
  };
  return response;
}

async function assertTask47UnavailablePortfolioAndAccount(page, shot, reason) {
  const unavailable = page.getByTestId("strategy-wallets-unavailable");
  await expect(unavailable).toBeVisible();
  await expect(unavailable).toContainText(reason);
  await expect(page.getByTestId("legacy-pnl-unavailable")).toContainText(reason);
  for (const label of [
    "Allocated equity", "Allocated free", "Capital deployed",
    "7d rolling PnL", "Realized PnL", "Unrealized PnL",
  ]) {
    const value = page.locator(".kpi").filter({hasText:label}).first().locator(".k-v");
    await expect(value).toHaveText("—");
  }
  await expect(page.locator("body")).not.toContainText("$9,999");
  await expect(page.locator("body")).not.toContainText("$8,888");
  await expect(page.locator("body")).not.toContainText("$5,555");
  await expect(page.locator("body")).not.toContainText("$4,444");
  await expect(page.locator("body")).not.toContainText("$3,333");
  await expect(page.locator("body")).not.toContainText("$2,222");

  await shot("before_click_logs_and_reports");
  await page.getByText("Logs & Reports", {exact:true}).first().click();
  await shot("after_click_logs_and_reports");
  await shot("before_click_account");
  await page.getByRole("button", {name:"Account", exact:true}).click();
  await shot("after_click_account");
  await expect(page.getByTestId("account-wallet-balance").locator(".h-v")).toHaveText("—");
  for (const value of await page.locator(".hl-grid .hl-cell .h-v").allTextContents()) {
    expect(value.trim()).toBe("—");
  }
}

function missingLegacySummaryResponse() {
  return {
    currency: "USDT", conversion_applied: false, account_headline: {},
    allocated_capital: "7593.000000000000000000",
    realized_pnl: "-1229.879724870000000000",
    unrealized_pnl: "-349.930000000000000000",
    pnl_7d: "-18.000000000000000000",
    capital_deployed: "1455.000000000000000000",
    capital_available: "-635.000000000000000000",
    strategies: [],
    strategy_accounting: {
      mode: "off", status: "off", reason: null, display_ready: false,
      authoritative: false, pool: null, epoch: null, coverage_status: null,
      unattributed_balance: null, rounding_balance: null,
    },
    legacy_diagnostics: {
      label: "legacy journal estimate — not account authority",
      authority: "diagnostic_only",
      summary: null,
      strategies: [],
    },
  };
}

function contradictoryUnavailableLegacyResponse() {
  return {
    currency: "USDT", conversion_applied: false, account_headline: {}, strategies: [],
    strategy_accounting: {
      mode: "off", status: "off", reason: null, display_ready: false,
      authoritative: false, pool: null, epoch: null, coverage_status: null,
      unattributed_balance: null, rounding_balance: null,
    },
    legacy_diagnostics: {
      label: "legacy journal estimate — not account authority",
      authority: "diagnostic_only",
      summary: {
        allocated_capital: 100,
        capital_deployed: 20,
        capital_available: 91,
        realized_pnl: 11,
        known_realized_pnl: 7,
        unrealized_pnl: 13,
        net_pnl: 24,
        pnl_7d: 5,
        current_capital: 111,
        marked_equity: 124,
        status: "unavailable",
        coverage_status: "ATTRIBUTION_CONFLICT",
        projection_unavailable_reason: "unscoped core attribution conflict",
        coverage: {
          closed_total: null,
          closed_verified: "invalid",
          pnl_7d_unknown: -1,
        },
        consistency: {attribution_conflict: true},
      },
      strategies: [],
    },
  };
}

function numericLegacyResponseWithUnavailableSignal(signal) {
  const response = contradictoryUnavailableLegacyResponse();
  const summary = response.legacy_diagnostics.summary;
  summary.status = "ok";
  summary.coverage_status = "COMPLETE";
  summary.projection_unavailable_reason = null;
  summary.coverage = {
    closed_total: 1,
    closed_verified: 1,
    closed_unknown: 0,
    pnl_7d_unknown: 0,
  };
  summary.consistency = {attribution_conflict: false};
  if (signal === "conflict") summary.consistency.attribution_conflict = true;
  if (signal === "reason") summary.projection_unavailable_reason = "upstream projection is unavailable";
  return response;
}

function completeKnownZeroLegacyResponse() {
  const response = displayResponse();
  Object.assign(response.summary, {
    allocated_capital: 0,
    capital_deployed: 0,
    capital_available: 0,
    realized_pnl: 0,
    known_realized_pnl: 0,
    unrealized_pnl: 0,
    net_pnl: 0,
    pnl_7d: 0,
    current_capital: 0,
    marked_equity: 0,
  });
  response.legacy_diagnostics = {
    label:"legacy journal estimate — not account authority",authority:"diagnostic_only",
    summary:{
      allocated_capital:0,capital_deployed:0,capital_available:0,realized_pnl:0,
      known_realized_pnl:0,unrealized_pnl:0,net_pnl:0,pnl_7d:0,status:"ok",
      coverage_status:"COMPLETE",projection_unavailable_reason:null,
      coverage:{closed_total:0,closed_verified:0,closed_unknown:0,pnl_7d_unknown:0},
      consistency:{attribution_conflict:false},
    },strategies:[],
  };
  return response;
}

function invalidJsonCoverageTypesLegacyResponse() {
  const response = numericLegacyResponseWithUnavailableSignal(null);
  response.legacy_diagnostics.summary.coverage = {
    closed_total: [],
    closed_verified: [1],
    closed_unknown: {},
    pnl_7d_unknown: 0,
  };
  return response;
}

function legacyFallbackPortfolioResponse() {
  return {
    strategies: [{
      id: "FALLBACK", display_name: "Fallback Strategy", status: "online",
      mode: "dry", initial_equity: "1200.000000000000000000",
    }],
    equity: {
      FALLBACK: {
        equity: "1245.000000000000000000",
        open_pnl: "45.000000000000000000",
      },
    },
    open_trades: [{
      strategy_id: "FALLBACK", symbol: "BTCUSDT", direction: "long",
      qty: "2.000000000000000000", entry_price: "100.000000000000000000",
      last_price: "150.000000000000000000",
      unrealized_pnl: "45.000000000000000000",
    }],
  };
}

function capitalPreviewPayload(targets, economics, overrides={}) {
  return {
    preview_id:crypto.randomUUID(),preview_token:"preview-token",
    pool_id:"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",epoch_id:"11111111-1111-1111-1111-111111111111",
    expected_version:4,expected_hash:"a".repeat(64),next_version:5,capital_version:5,capital_hash:"b".repeat(64),
    reason:"rebalance capital",operator_identity:"fixture-operator",expires_at:new Date(Date.now()+30000).toISOString(),
    targets,economics,...overrides,
  };
}

function mixedEpochResponse() {
  const response = displayResponse();
  response.strategies[1].epoch_id = "33333333-3333-3333-3333-333333333333";
  return response;
}

function selectedEpochMismatchResponse() {
  const response = displayResponse();
  response.strategy_accounting.epoch.id = "44444444-4444-4444-4444-444444444444";
  return response;
}

function missingScopeResponse() {
  const response = displayResponse();
  response.strategies.push({
    ...response.strategies[0],
    strategy_id: "MALFORMED",
    strategy_name: "Malformed scope",
    pool_key: null,
    epoch_id: null,
  });
  return response;
}

function shadowAuthoritativeResponse() {
  const response = displayResponse();
  response.strategy_accounting.mode = "shadow";
  return response;
}

function missingSummarySelectionResponse() {
  const response = displayResponse();
  delete response.summary.pool_key;
  delete response.summary.epoch_id;
  return response;
}

async function verifyWalletFlow(page, response, flowName, assertion, options={}) {
  test.setTimeout(120000);
  page.setDefaultTimeout(15000);
  const shots = path.join(repo, "tmp/screenshots/AccountingStrategyWallets", flowName);
  fs.rmSync(shots, {recursive:true, force:true});
  fs.mkdirSync(shots, {recursive:true});
  let number = 0;
  const shot = async label => {
    number += 1;
    await page.screenshot({
      path: path.join(shots, `${String(number).padStart(3, "0")}_${label.replace(/[^A-Za-z0-9_-]+/g, "_")}.png`),
      fullPage: true,
    });
  };
  if (response !== null) {
    await page.route("**/api/v1/reports/capital-summary*", route => route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(response),
    }));
  }
  try {
    await page.goto(base, {waitUntil:"networkidle"});
    await shot("after_visit_root");
    await page.getByPlaceholder("Password").fill("db-gate-password");
    await shot("after_fill_password");
    if (options.beforeUnlock) await options.beforeUnlock();
    await shot("before_click_button_unlock");
    await page.getByRole("button", {name:"Unlock"}).click();
    await shot("after_click_button_unlock");
    await expect(page.getByText("Portfolio", {exact:true}).first()).toBeVisible();
    if (options.beforePortfolioClick) await options.beforePortfolioClick();
    await shot("before_click_link_portfolio");
    await page.getByText("Portfolio", {exact:true}).first().click();
    if (options.afterPortfolioClickBeforeAfterShot) {
      await options.afterPortfolioClickBeforeAfterShot();
    }
    await shot("after_click_link_portfolio");
    await assertion(shot);
    expect(fs.readdirSync(shots).filter(name => name.includes("_error_")).length).toBe(
      options.expectedErrorFrames || 0,
    );
  } catch (error) {
    await shot(`error_${String(error.message || "failure").replace(/[^A-Za-z0-9_-]+/g, "_").slice(0, 60)}`);
    throw error;
  }
}

test("display mode shows one Futures epoch loss ranking with exact three-decimal money", async ({page}) => {
  await verifyWalletFlow(page, displayResponse(), "display_futures_strategy_wallets", async () => {
    const panel = page.getByTestId("strategy-wallets");
    await expect(panel).toBeVisible();
    await expect(panel.getByText("FUTURES pool", {exact:true})).toBeVisible();
    await expect(panel.getByText("S5 Elliot", {exact:true})).toBeVisible();
    await expect(panel.getByText("-$43.998", {exact:true})).toBeVisible();
    await expect(panel.getByText("-$9.125", {exact:true})).toBeVisible();
    await expect(panel.getByText("$100.000", {exact:true})).toBeVisible();
    await expect(panel.getByText("$25.000", {exact:true})).toBeVisible();
    await expect(panel.getByText("$1,547.000", {exact:true})).toBeVisible();
    await expect(panel.getByText("#1", {exact:true})).toBeVisible();
    await expect(panel.getByTestId("strategy-wallet-coverage").first()).toHaveText("COMPLETE");
    await expect(panel.getByTestId("strategy-wallet-capital-state").first()).toContainText("none");
    await expect(page.getByTestId("strategy-wallets-unavailable")).toHaveCount(0);
  });
});

test("shadow mode explains why wallets are unavailable without rendering money", async ({page}) => {
  await verifyWalletFlow(page, unavailableResponse(), "shadow_wallets_unavailable", async () => {
    const unavailable = page.getByTestId("strategy-wallets-unavailable");
    await expect(unavailable).toBeVisible();
    await expect(unavailable.getByText("SHADOW", {exact:true})).toBeVisible();
    await expect(unavailable.getByText("operator-approved allocations are missing", {exact:true})).toBeVisible();
    await expect(unavailable.getByText(/never authorize display/)).toBeVisible();
    await expect(unavailable).not.toContainText("14.250");
    await expect(page.getByTestId("strategy-wallets")).toHaveCount(0);
    const allocated = page.locator(".kpi").filter({hasText:"Allocated equity"}).first();
    await expect(allocated).toContainText("—");
    await expect(allocated).not.toContainText("$123");
  });
});

for (const scenario of [
  {
    name:"task47_pending_settlement_masks_money",
    reason:"source settlement evidence pending",
    settlementBlocked:true,
  },
  {
    name:"task47_expired_settlement_masks_money",
    reason:"source settlement deadline expired",
    settlementBlocked:true,
  },
  {
    name:"task47_broken_margin_masks_money",
    reason:"signed margin evidence contradicts wallet state",
    settlementBlocked:true,
  },
  {
    name:"task47_healthy_attribution_incomplete_masks_money",
    reason:"strategy attribution coverage is incomplete",
    settlementBlocked:false,
  },
]) {
  test(`Task 4.7 ${scenario.name} fails closed in Portfolio and Account`, async ({page}) => {
    const response = task47UnavailableResponse(scenario.reason, scenario);
    await verifyWalletFlow(page, response, scenario.name, async shot => {
      await assertTask47UnavailablePortfolioAndAccount(page, shot, scenario.reason);
    });
  });
}

test("display mode fails closed when strategy rows span epochs", async ({page}) => {
  await verifyWalletFlow(page, mixedEpochResponse(), "mixed_epoch_wallets_unavailable", async () => {
    const unavailable = page.getByTestId("strategy-wallets-unavailable");
    await expect(unavailable).toBeVisible();
    await expect(unavailable.getByText("UNAVAILABLE", {exact:true})).toBeVisible();
    await expect(unavailable.getByText(/Mixed or mismatched epoch rows/)).toBeVisible();
    await expect(page.getByTestId("strategy-wallets")).toHaveCount(0);
  });
});

test("display mode fails closed when row epoch differs from selected epoch", async ({page}) => {
  await verifyWalletFlow(page, selectedEpochMismatchResponse(), "selected_epoch_mismatch_unavailable", async () => {
    const unavailable = page.getByTestId("strategy-wallets-unavailable");
    await expect(unavailable).toBeVisible();
    await expect(unavailable.getByText("UNAVAILABLE", {exact:true})).toBeVisible();
    await expect(unavailable.getByText(/do not match the top-level strategy summary/)).toBeVisible();
    await expect(page.getByTestId("strategy-wallets")).toHaveCount(0);
  });
});

test("display mode fails closed when any strategy row lacks pool or epoch scope", async ({page}) => {
  await verifyWalletFlow(page, missingScopeResponse(), "missing_scope_wallets_unavailable", async () => {
    const unavailable = page.getByTestId("strategy-wallets-unavailable");
    await expect(unavailable).toBeVisible();
    await expect(unavailable.getByText("UNAVAILABLE", {exact:true})).toBeVisible();
    await expect(unavailable.getByText(/missing pool or epoch scope/)).toBeVisible();
    await expect(page.getByTestId("strategy-wallets")).toHaveCount(0);
  });
});

test("shadow mode cannot become authoritative from contradictory availability flags", async ({page}) => {
  await verifyWalletFlow(page, shadowAuthoritativeResponse(), "shadow_authoritative_wallets_unavailable", async () => {
    const unavailable = page.getByTestId("strategy-wallets-unavailable");
    await expect(unavailable).toBeVisible();
    await expect(unavailable.getByText("UNAVAILABLE", {exact:true})).toBeVisible();
    await expect(unavailable).not.toContainText("AUTHORITATIVE");
    await expect(page.getByTestId("strategy-wallets")).toHaveCount(0);
  });
});

test("display mode requires an explicit top-level pool and epoch selection", async ({page}) => {
  await verifyWalletFlow(page, missingSummarySelectionResponse(), "missing_summary_selection_wallets_unavailable", async () => {
    const unavailable = page.getByTestId("strategy-wallets-unavailable");
    await expect(unavailable).toBeVisible();
    await expect(unavailable.getByText("UNAVAILABLE", {exact:true})).toBeVisible();
    await expect(unavailable).not.toContainText("AUTHORITATIVE");
    await expect(page.getByTestId("strategy-wallets")).toHaveCount(0);
  });
});

test("present capital response without legacy summary fails closed instead of falling back", async ({page}) => {
  await verifyWalletFlow(page, missingLegacySummaryResponse(), "missing_legacy_summary_fails_closed", async () => {
    const unavailable = page.getByTestId("legacy-pnl-unavailable");
    await expect(unavailable).toBeVisible();
    await expect(unavailable.getByText("UNAVAILABLE", {exact:true})).toBeVisible();
    await expect(unavailable).toContainText("Capital summary diagnostic payload is unavailable");

    for (const label of [
      "Allocated equity", "Allocated free", "Capital deployed",
      "7d rolling PnL", "Realized PnL", "Unrealized PnL",
    ]) {
      const card = page.locator(".kpi").filter({hasText:label}).first();
      await expect(card).toContainText("—");
    }
    await expect(page.locator("body")).not.toContainText("-1229");
    await expect(page.locator("body")).not.toContainText("1,455");
  });
});

test("unavailable legacy diagnostics mask present money and preserve unknown coverage", async ({page}) => {
  await verifyWalletFlow(page, contradictoryUnavailableLegacyResponse(), "legacy_unavailable_diagnostics_masks_money", async () => {
    const unavailable = page.getByTestId("legacy-pnl-unavailable");
    await expect(unavailable).toBeVisible();
    await expect(unavailable.getByText("UNAVAILABLE", {exact:true})).toBeVisible();
    await expect(unavailable).toContainText("unscoped core attribution conflict");
    await expect(unavailable).toContainText("Closed PnL coverage unavailable");
    await expect(unavailable).toContainText("Unknown closed count unavailable");
    await expect(unavailable).toContainText("Rolling 7d unknown count unavailable");

    for (const label of ["Allocated free", "7d rolling PnL", "Realized PnL", "Unrealized PnL"]) {
      const card = page.locator(".kpi").filter({hasText:label}).first();
      await expect(card).toContainText("—");
    }
    await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("—");
    await expect(page.locator(".kpi").filter({hasText:"Capital deployed"}).first()).toContainText("—");
    await expect(page.locator("body")).not.toContainText("0 unknown closed");
    await expect(page.locator("body")).not.toContainText("0 unknown in rolling 7d");
    await expect(page.locator("body")).not.toContainText("no closed rows");
  });
});

for (const signal of ["conflict", "reason"]) {
  test(`${signal} independently masks present legacy diagnostic money`, async ({page}) => {
    await verifyWalletFlow(page, numericLegacyResponseWithUnavailableSignal(signal), `legacy_${signal}_masks_money`, async () => {
      const unavailable = page.getByTestId("legacy-pnl-unavailable");
      await expect(unavailable).toBeVisible();
      await expect(unavailable.getByText("UNAVAILABLE", {exact:true})).toBeVisible();
      for (const label of ["Allocated free", "7d rolling PnL", "Realized PnL", "Unrealized PnL"]) {
        await expect(page.locator(".kpi").filter({hasText:label}).first()).toContainText("—");
      }
      await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("—");
      await expect(page.locator(".kpi").filter({hasText:"Capital deployed"}).first()).toContainText("—");
    });
  });
}

test("complete diagnostic zeros remain known zero after loading settles", async ({page}) => {
  await verifyWalletFlow(page, completeKnownZeroLegacyResponse(), "complete_diagnostic_known_zero", async () => {
    const expected = new Map([
      ["Allocated equity", "$0"],
      ["Allocated free", "$0"],
      ["Capital deployed", "$0"],
      ["7d rolling PnL", "+$0"],
      ["Realized PnL", "+$0"],
      ["Unrealized PnL", "+$0"],
    ]);
    for (const [label, value] of expected) {
      await expect(page.locator(".kpi").filter({hasText:label}).first().locator(".k-v")).toHaveText(value);
    }
  });
});

test("JSON arrays and objects cannot become numeric coverage counts", async ({page}) => {
  await verifyWalletFlow(page, invalidJsonCoverageTypesLegacyResponse(), "invalid_json_coverage_types", async () => {
    const unavailable = page.getByTestId("legacy-pnl-unavailable");
    await expect(unavailable).toBeVisible();
    await expect(unavailable).toContainText("Closed PnL coverage unavailable");
    await expect(unavailable).toContainText("Unknown closed count unavailable");
    await expect(unavailable).not.toContainText("1/0 verified/total");
    for (const label of ["Allocated free", "7d rolling PnL", "Realized PnL", "Unrealized PnL"]) {
      await expect(page.locator(".kpi").filter({hasText:label}).first()).toContainText("—");
    }
  });
});

test("settled capital summary failure clears authority and never restores runner fallback", async ({page}) => {
  await page.route("**/api/v1/portfolio", route => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(legacyFallbackPortfolioResponse()),
  }));
  await page.route("**/api/v1/strategies/FALLBACK/profit", route => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({
      profit_today_realized: "25.000000000000000000",
      profit_7d: "70.000000000000000000",
    }),
  }));
  await page.route("**/api/v1/reports/capital-summary*", route => route.fulfill({
    status: 503,
    contentType: "application/json",
    body: JSON.stringify({detail: "capital summary unavailable"}),
  }));

  await verifyWalletFlow(page, null, "failed_capital_summary_clears_authority", async shot => {
    await expect(page.getByTestId("legacy-pnl-unavailable")).toBeVisible();
    for (const label of [
      "Allocated equity", "Allocated free", "Capital deployed",
      "7d rolling PnL", "Realized PnL", "Unrealized PnL",
    ]) {
      const card = page.locator(".kpi").filter({hasText:label}).first();
      await expect(card).toContainText("—");
      await expect(card).not.toContainText("$1,200");
      await expect(card).not.toContainText("+$25");
    }
    await expect.poll(() => page.evaluate(() => NTStore.capitalSummaryUnavailableReason)).toContain("request failed");
    await shot("after_settled_failure_fails_closed");
  });
});

for (const testCase of [
  {name:"off", patch:{mode:"off",status:"off",authoritative:false,display_ready:false}},
  {name:"shadow", patch:{mode:"shadow",status:"shadow",authoritative:false,display_ready:false}},
  {name:"display_not_authoritative", patch:{mode:"display",status:"available",authoritative:false,display_ready:true}},
  {name:"display_not_ready", patch:{mode:"display",status:"available",authoritative:true,display_ready:false}},
  {name:"display_incomplete_coverage", patch:{mode:"display",status:"available",authoritative:true,display_ready:true,coverage_status:"INCOMPLETE"}},
  {name:"display_inactive_epoch", patch:{mode:"display",status:"available",authoritative:true,display_ready:true}, epochState:"RECONSTRUCTING"},
]) {
  test(`strategy-money cards fail closed for ${testCase.name}`, async ({page}) => {
    const response = displayResponse();
    Object.assign(response.strategy_accounting, testCase.patch);
    if (testCase.epochState) response.strategy_accounting.epoch.state = testCase.epochState;
    await verifyWalletFlow(page, response, `task45_gate_${testCase.name}`, async shot => {
      for (const label of [
        "Allocated equity", "Allocated free", "Capital deployed",
        "7d rolling PnL", "Realized PnL", "Unrealized PnL",
      ]) {
        await expect(page.locator(".kpi").filter({hasText:label}).first()).toContainText("—");
      }
      await expect(page.getByTestId("strategy-wallets")).toHaveCount(0);
      await shot("after_gate_fails_closed");
    });
  });
}

test("client-side projection aging revokes strategy-money authority", async ({page}) => {
  const response = displayResponse();
  response.strategy_accounting.display_max_age_seconds = 3;
  await verifyWalletFlow(page, response, "task45_client_side_aging", async shot => {
    await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("$2,957");
    await page.waitForTimeout(3250);
    await expect.poll(
      () => page.evaluate(() => NTStore.capitalSummaryUnavailableReason),
      {timeout:5000},
    ).toContain("aged past its display threshold");
    for (const label of ["Allocated equity", "Allocated free", "Capital deployed", "7d rolling PnL", "Realized PnL", "Unrealized PnL"]) {
      await expect(page.locator(".kpi").filter({hasText:label}).first()).toContainText("—");
    }
    await shot("after_client_age_revokes_authority");
  });
});

test("stale projection-expiry timer cannot revoke a newer accepted generation", async ({page}) => {
  let requestCount = 0;
  await page.route("**/api/v1/reports/capital-summary*", route => {
    requestCount += 1;
    const response = displayResponse();
    response.strategy_accounting.display_max_age_seconds = requestCount === 1 ? 2 : 5;
    return route.fulfill({
      status:200, contentType:"application/json", body:JSON.stringify(response),
    });
  });
  await verifyWalletFlow(page, null, "task45_stale_expiry_timer_newer_generation", async shot => {
    await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("$2,957");
    await page.waitForTimeout(1000);
    const previousGeneration = await page.evaluate(() => NTStore.capitalSummaryGeneration);
    await page.evaluate(() => NTBus.refreshData());
    await expect.poll(
      () => page.evaluate(() => NTStore.capitalSummaryGeneration),
    ).toBeGreaterThan(previousGeneration);
    await page.waitForTimeout(1250);
    await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("$2,957");
    expect(await page.evaluate(() => NTStore.capitalSummaryUnavailableReason)).toBeNull();
    await shot("after_stale_timer_cannot_revoke_newer_generation");
  });
});

test("in-flight refresh cannot suspend expiry of the rendered accepted summary", async ({page}) => {
  let holdRefresh = false;
  let markRefreshStarted;
  let releaseRefresh;
  const refreshStarted = new Promise(resolve => { markRefreshStarted = resolve; });
  const refreshRelease = new Promise(resolve => { releaseRefresh = resolve; });
  await page.route("**/api/v1/reports/capital-summary*", async route => {
    const response = displayResponse();
    response.strategy_accounting.display_max_age_seconds = holdRefresh ? 5 : 3;
    if (holdRefresh) {
      markRefreshStarted();
      await refreshRelease;
    }
    return route.fulfill({
      status:200, contentType:"application/json", body:JSON.stringify(response),
    });
  });
  await verifyWalletFlow(page, null, "task45_inflight_refresh_preserves_expiry", async shot => {
    const allocated = page.locator(".kpi").filter({hasText:"Allocated equity"}).first();
    await expect(allocated).toContainText("$2,957");
    await page.waitForTimeout(1500);
    holdRefresh = true;
    await page.evaluate(() => { NTBus.refreshData(); });
    await refreshStarted;
    await shot("after_refresh_started_before_old_expiry");
    try {
      await expect.poll(
        () => page.evaluate(() => NTStore.capitalSummaryUnavailableReason),
        {timeout:5000},
      ).toContain("aged past its display threshold");
      await expect(allocated).toContainText("—");
      await shot("after_old_summary_expires_while_refresh_stalls");
    } finally {
      releaseRefresh();
    }
  });
});

test("never-resolving capital-summary request times out and clears authority", async ({page}) => {
  test.setTimeout(30000);
  await page.route("**/api/v1/reports/capital-summary*", async route => {
    await new Promise(resolve => setTimeout(resolve, 11000));
    try { await route.abort("timedout"); } catch (_) {}
  });
  await verifyWalletFlow(page, null, "task45_never_resolving_timeout", async shot => {
    await expect.poll(
      () => page.evaluate(() => NTStore.capitalSummaryUnavailableReason),
      {timeout:15000},
    ).toContain("request failed");
    await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("—");
    await shot("after_timeout_clears_authority");
  });
});

test("capital-summary timeout covers a response body that never finishes", async ({page}) => {
  test.setTimeout(30000);
  await verifyWalletFlow(
    page, null, "task45_partial_body_timeout", async shot => {
      await expect.poll(
        () => page.evaluate(() => NTStore.capitalSummaryUnavailableReason),
        {timeout:15000},
      ).toContain("timeout 10000ms");
      await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("—");
      await shot("after_partial_body_timeout_clears_authority");
    }, {
      beforeUnlock: async () => page.evaluate(() => {
        const nativeFetch = window.fetch.bind(window);
        window.fetch = (url, options) => {
          if (String(url).includes("/api/v1/reports/capital-summary")) {
            return Promise.resolve({
              status: 200,
              ok: true,
              json: () => new Promise(() => {}),
            });
          }
          return nativeFetch(url, options);
        };
      }),
    },
  );
});

test("capital-summary timeout covers a stalled auth refresh before replay", async ({page}) => {
  test.setTimeout(30000);
  await verifyWalletFlow(
    page, null, "task45_auth_replay_timeout", async shot => {
      await expect.poll(
        () => page.evaluate(() => NTStore.capitalSummaryUnavailableReason),
        {timeout:15000},
      ).toContain("timeout 10000ms");
      await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("—");
      await shot("after_auth_replay_timeout_clears_authority");
    }, {
      beforeUnlock: async () => page.evaluate(() => {
        const nativeFetch = window.fetch.bind(window);
        let capitalSummaryAttempts = 0;
        window.fetch = (url, options) => {
          const target = String(url);
          if (target.includes("/api/v1/reports/capital-summary")) {
            capitalSummaryAttempts += 1;
            if (capitalSummaryAttempts === 1) {
              return Promise.resolve(new Response("{}", {status:401}));
            }
          }
          if (target.includes("/api/v1/token/refresh")) {
            return new Promise(() => {});
          }
          return nativeFetch(url, options);
        };
      }),
    },
  );
});

test("older capital-summary success cannot overwrite a newer failure", async ({page}) => {
  let requestCount = 0;
  let releaseOlder;
  let markOlderStarted;
  const olderStarted = new Promise(resolve => { markOlderStarted = resolve; });
  const olderRelease = new Promise(resolve => { releaseOlder = resolve; });
  await page.route("**/api/v1/reports/capital-summary*", async route => {
    requestCount += 1;
    if (requestCount === 1) return route.fulfill({status:200,contentType:"application/json",body:JSON.stringify(displayResponse())});
    if (requestCount === 2) {
      markOlderStarted();
      await olderRelease;
      return route.fulfill({status:200,contentType:"application/json",body:JSON.stringify(displayResponse())});
    }
    return route.fulfill({status:503,contentType:"application/json",body:JSON.stringify({detail:"newer failure"})});
  });
  try {
    await verifyWalletFlow(page, null, "task45_older_success_after_newer_failure", async shot => {
      const firstRefresh = page.evaluate(() => NTBus.refreshData());
      await olderStarted;
      await page.evaluate(() => NTBus.refreshData());
      releaseOlder();
      await firstRefresh;
      await expect.poll(() => page.evaluate(() => NTStore.capitalSummaryUnavailableReason)).toContain("request failed");
      await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("—");
      await shot("after_newer_failure_wins");
    });
  } finally {
    releaseOlder();
  }
});

test("fixed-capital panel requires complete exact targets and two-step confirmation", async ({page}) => {
  const previewRequests = [];
  await page.route("**/api/v1/accounting/pools/*/capital-adjustments/preview", async route => {
    previewRequests.push(route.request().postDataJSON());
    await route.fulfill({status:200,contentType:"application/json",body:JSON.stringify({
      preview_id:"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",preview_token:"preview-token",
      pool_id:"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",epoch_id:"11111111-1111-1111-1111-111111111111",
      expected_version:4,expected_hash:"a".repeat(64),next_version:5,capital_version:5,capital_hash:"b".repeat(64),
      reason:"rebalance capital",operator_identity:"fixture-operator",expires_at:new Date(Date.now()+30000).toISOString(),
      targets:[{strategy_id:"S3-MACHETE",target_realized_wallet:"1254.106"},{strategy_id:"S5-ELLIOT",target_realized_wallet:"1681.125"}],
      economics:[{strategy_id:"S3-MACHETE",opening_allocation:"1232.231",net_transfers:"10.000",net_contributed_capital:"1242.231",trading_contribution:"11.875",current_realized_wallet:"1254.106",requested_target:"1254.106",computed_delta:"0.000",strategy_free_capital:"1254.106",resulting_house:"100.000",free_capital_check:true}],
    })});
  });
  await verifyWalletFlow(page, displayResponse(), "task45_fixed_capital_confirmation", async shot => {
    await shot("before_click_health");
    await page.getByText("Health", {exact:true}).first().click();
    await shot("after_click_health");
    const controls = page.getByTestId("capital-adjustment-controls");
    await expect(controls).toBeVisible();
    await shot("before_click_preview_capital_targets");
    await controls.getByRole("button", {name:"Preview capital targets"}).click();
    await shot("after_click_preview_capital_targets");
    const create = page.getByRole("button", {name:"Create preview"});
    await expect(create).toBeDisabled();
    await page.getByPlaceholder("Operational reason for this capital adjustment").fill("rebalance capital");
    await shot("after_fill_adjustment_reason");
    await expect(create).toBeEnabled();
    await shot("before_click_create_preview");
    await create.click();
    await shot("after_click_create_preview");
    expect(previewRequests).toHaveLength(1);
    expect(previewRequests[0]).toEqual({reason:"rebalance capital",targets:[
      {strategy_id:"S3-MACHETE",target_realized_wallet:"1254.106"},
      {strategy_id:"S5-ELLIOT",target_realized_wallet:"1681.125"},
    ]});
    await expect(page.getByText("Execute fixed-capital adjustment", {exact:true})).toBeVisible();
    await expect(page.getByRole("button", {name:"Execute adjustment"})).toBeDisabled();
  });
});

for (const scenario of [
  {name:"allocation_increase",target:"1300.000",delta:"45.894",house:"54.106"},
  {name:"strategy_to_house_reduction",target:"1200.000",delta:"-54.106",house:"154.106"},
]) {
  test(`${scenario.name} preview shows exact basis, delta, and resulting HOUSE`, async ({page}) => {
    await page.route("**/api/v1/accounting/pools/*/capital-adjustments/preview", async route => {
      const request = route.request().postDataJSON();
      await route.fulfill({status:200,contentType:"application/json",body:JSON.stringify(capitalPreviewPayload(
        request.targets,
        [{strategy_id:"S3-MACHETE",opening_allocation:"1232.231",net_transfers:"10.000",net_contributed_capital:"1242.231",trading_contribution:"11.875",current_realized_wallet:"1254.106",requested_target:scenario.target,computed_delta:scenario.delta,strategy_free_capital:"1254.106",resulting_house:scenario.house,free_capital_check:true}],
      ))});
    });
    await verifyWalletFlow(page, displayResponse(), `task45_${scenario.name}`, async shot => {
      await shot("before_click_health");
      await page.getByText("Health", {exact:true}).first().click();
      await shot("after_click_health");
      await shot("before_click_preview_capital_targets");
      await page.getByRole("button", {name:"Preview capital targets"}).click();
      await shot("after_click_preview_capital_targets");
      await page.getByPlaceholder("Operational reason for this capital adjustment").fill("rebalance capital");
      await shot("after_fill_adjustment_reason");
      await page.getByTestId("capital-target-S3-MACHETE").fill(scenario.target);
      await shot("after_fill_complete_target_vector");
      await shot("before_click_create_preview");
      await page.getByRole("button", {name:"Create preview"}).click();
      await shot("after_click_create_preview");
      await expect(page.getByText("Execute fixed-capital adjustment", {exact:true})).toBeVisible();
      await expect(page.getByText(new RegExp(`delta ${scenario.delta.replace("-", "\\-")} .* HOUSE ${scenario.house}`))).toBeVisible();
      await expect(page.getByText(/Prepare HOUSE capital only/)).toBeVisible();
    });
  });
}

test("stale capital preview is not executed and replacement requires review", async ({page}) => {
  let previewCount = 0;
  await page.route("**/api/v1/accounting/pools/*/capital-adjustments/preview", async route => {
    previewCount += 1;
    const request = route.request().postDataJSON();
    await route.fulfill({status:200,contentType:"application/json",body:JSON.stringify(capitalPreviewPayload(
      request.targets,
      [{strategy_id:"S3-MACHETE",opening_allocation:"1232.231",net_transfers:"10.000",net_contributed_capital:"1242.231",trading_contribution:"11.875",current_realized_wallet:"1254.106",requested_target:"1300.000",computed_delta:"45.894",strategy_free_capital:"1254.106",resulting_house:previewCount===1?"54.106":"53.106",free_capital_check:true}],
      {next_version:previewCount===1?5:6,capital_version:previewCount===1?5:6},
    ))});
  });
  await page.route("**/api/v1/accounting/pools/*/capital-adjustments/execute", route => route.fulfill({
    status:409,contentType:"application/json",body:JSON.stringify({detail:"capital adjustment version is stale"}),
  }));
  await verifyWalletFlow(page, displayResponse(), "task45_stale_preview_replaced", async shot => {
    await shot("before_click_health");
    await page.getByText("Health", {exact:true}).first().click();
    await shot("after_click_health");
    await shot("before_click_preview_capital_targets");
    await page.getByRole("button", {name:"Preview capital targets"}).click();
    await shot("after_click_preview_capital_targets");
    await page.getByPlaceholder("Operational reason for this capital adjustment").fill("rebalance capital");
    await shot("after_fill_adjustment_reason");
    await page.getByTestId("capital-target-S3-MACHETE").fill("1300.000");
    await shot("after_fill_stale_preview_vector");
    await shot("before_click_create_preview");
    await page.getByRole("button", {name:"Create preview"}).click();
    await shot("after_click_create_preview");
    await page.getByPlaceholder("ADJUST").fill("ADJUST");
    await shot("after_fill_adjust_confirmation");
    await shot("before_click_execute_adjustment");
    await page.getByRole("button", {name:"Execute adjustment"}).click();
    await shot("after_click_execute_adjustment");
    await expect(page.getByText("Capital preview refreshed", {exact:true})).toBeVisible();
    await expect(page.getByText("Execute fixed-capital adjustment", {exact:true})).toBeVisible();
    expect(previewCount).toBe(2);
  });
});

for (const failure of [
  {name:"insufficient_house",detail:"insufficient HOUSE reserve for requested capital increase"},
  {name:"insufficient_strategy_free_capital",detail:"strategy free capital is below requested reduction"},
]) {
  test(`${failure.name} preview fails closed`, async ({page}) => {
    await page.route("**/api/v1/accounting/pools/*/capital-adjustments/preview", route => route.fulfill({
      status:409,contentType:"application/json",body:JSON.stringify({detail:failure.detail}),
    }));
    await verifyWalletFlow(page, displayResponse(), `task45_${failure.name}`, async shot => {
      await shot("before_click_health");
      await page.getByText("Health", {exact:true}).first().click();
      await shot("after_click_health");
      await shot("before_click_preview_capital_targets");
      await page.getByRole("button", {name:"Preview capital targets"}).click();
      await shot("after_click_preview_capital_targets");
      await page.getByPlaceholder("Operational reason for this capital adjustment").fill("rebalance capital");
      await shot("after_fill_rejected_vector");
      await shot("before_click_create_preview");
      await page.getByRole("button", {name:"Create preview"}).click();
      await shot("after_click_create_preview");
      await expect(page.getByText(failure.detail, {exact:true})).toBeVisible();
      await shot(`error_${failure.name}`);
      await expect(page.getByText("Execute fixed-capital adjustment", {exact:true})).toHaveCount(0);
    }, {expectedErrorFrames:1});
  });
}

test("held committed and recovery-blocked reservation health stays bounded", async ({page}) => {
  const response = displayResponse();
  response.strategy_accounting.reservation_health.strategies[0].block_reason = "max deployable is unavailable";
  response.strategy_accounting.reservation_health.strategies[0].max_deployable = null;
  response.strategy_accounting.reservation_health.strategies[0].reservations = [{
    reservation_id:"cccccccc-cccc-4ccc-8ccc-cccccccccccc",state:"SUBMITTED",
    held:"100.000",committed:"25.000",orphan_recovery_candidate:true,
  }];
  response.strategies[0].reservation_health = response.strategy_accounting.reservation_health.strategies[0].reservations;
  await verifyWalletFlow(page, response, "task45_reservation_recovery_blocked", async shot => {
    await shot("before_click_health");
    await page.getByText("Health", {exact:true}).first().click();
    await shot("after_click_health");
    const health = page.getByTestId("reservation-health");
    await expect(health).toContainText("SUBMITTED");
    await expect(health).toContainText("RECOVERY BLOCKED");
    const controls = page.getByTestId("capital-adjustment-controls");
    await expect(controls).toContainText("100.000");
    await expect(controls).toContainText("25.000");
    await expect(controls.getByRole("button", {name:"Preview capital targets"})).toBeDisabled();
    await expect(controls.getByRole("button", {name:"Recover proven orphan"})).toHaveCount(0);
    await expect(controls.locator("tbody tr").first().locator("td").last()).toHaveText("—");
    await shot("after_reservation_health_review");
  });
});

for (const reservationMode of ["off", "observe", "enforce"]) {
  test(`${reservationMode} reservation mode labels unavailable health and disables reservation actions`, async ({page}) => {
    const response = displayResponse();
    response.strategy_accounting.reservation_mode = reservationMode;
    if (reservationMode === "off") {
      response.strategy_accounting.reservation_health = null;
    } else if (reservationMode === "observe") {
      delete response.strategy_accounting.reservation_health.strategies;
    } else {
      response.strategy_accounting.reservation_health.strategies = {};
    }
    response.strategies.forEach(row => { row.reservation_health = null; });
    await verifyWalletFlow(page, response, `task45_${reservationMode}_reservation_health_unavailable`, async shot => {
      await shot("before_click_health");
      await page.getByText("Health", {exact:true}).first().click();
      await shot("after_click_health");
      const controls = page.getByTestId("capital-adjustment-controls");
      await expect(controls.getByText(`RESERVATION ${reservationMode.toUpperCase()}`, {exact:true})).toBeVisible();
      await expect(controls.getByText("Reservation health unavailable", {exact:true})).toBeVisible();
      await expect(controls.getByRole("button", {name:"Preview capital targets"})).toBeDisabled();
      await expect(controls.getByRole("button", {name:"Recover proven orphan"})).toHaveCount(0);
      await shot("after_unavailable_reservation_actions_review");
    });
  });
}

for (const reservationMode of ["off", "observe"]) {
  test(`${reservationMode} reservation mode does not block a fresh fixed-capital preview`, async ({page}) => {
    const response = displayResponse();
    response.strategy_accounting.reservation_mode = reservationMode;
    await verifyWalletFlow(page, response, `task45_${reservationMode}_fresh_capital_preview`, async shot => {
      await shot("before_click_health");
      await page.getByText("Health", {exact:true}).first().click();
      await shot("after_click_health");
      const controls = page.getByTestId("capital-adjustment-controls");
      await expect(controls.getByRole("button", {name:"Preview capital targets"})).toBeEnabled();
      await expect(controls.getByText(`RESERVATION ${reservationMode.toUpperCase()}`, {exact:true})).toBeVisible();
    });
  });
}

test("proven orphan recovery reuses ConfirmDialog and requires reason", async ({page}) => {
  const response = displayResponse();
  response.strategy_accounting.reservation_health.strategies[0].reservations = [{
    reservation_id:"dddddddd-dddd-4ddd-8ddd-dddddddddddd",state:"ORPHANED",
    held:"100.000",committed:"0.000",orphan_recovery_candidate:true,
  }];
  await verifyWalletFlow(page, response, "task45_proven_orphan_recovery_confirmation", async shot => {
    await shot("before_click_health");
    await page.getByText("Health", {exact:true}).first().click();
    await shot("after_click_health");
    await shot("before_click_recover_proven_orphan");
    await page.getByRole("button", {name:"Recover proven orphan"}).click();
    await shot("after_click_recover_proven_orphan");
    await expect(page.getByRole("button", {name:"Recover reservation"})).toBeDisabled();
    await page.getByText("Required recovery reason", {exact:true}).locator("..").locator("input").fill("terminal venue evidence confirmed");
    await shot("after_fill_recovery_reason");
    await page.getByPlaceholder("RECOVER").fill("RECOVER");
    await shot("after_fill_recovery_confirmation");
    await expect(page.getByRole("button", {name:"Recover reservation"})).toBeEnabled();
  });
});

test("Trade Journal distinguishes unknown PnL from known zero", async ({page}) => {
  await page.route("**/api/v1/reports/trade-journal*", route => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({
      total: 3,
      journal: [
        {id:1, strategy_id:"S3-MACHETE", symbol:"UNKNOWN-CLOSED", status:"closed", realized_pnl:null, unrealized_pnl:0, net_pnl:null},
        {id:2, strategy_id:"S4-RALLI", symbol:"UNPRICED-OPEN", status:"open", realized_pnl:0, unrealized_pnl:null, net_pnl:null},
        {id:3, strategy_id:"S5-ELLIOT", symbol:"KNOWN-ZERO", status:"closed", realized_pnl:0, unrealized_pnl:0, net_pnl:0},
      ],
    }),
  }));

  await verifyWalletFlow(page, displayResponse(), "trade_journal_unknown_vs_zero", async shot => {
    await shot("before_click_logs_and_reports");
    await page.getByText("Logs & Reports", {exact:true}).first().click();
    await shot("after_click_logs_and_reports");
    await shot("before_click_trade_journal");
    await page.getByRole("button", {name:"Trade journal", exact:true}).click();
    await shot("after_click_trade_journal");

    const closedUnknown = page.locator("tr").filter({hasText:"UNKNOWN-CLOSED"});
    const openUnpriced = page.locator("tr").filter({hasText:"UNPRICED-OPEN"});
    const knownZero = page.locator("tr").filter({hasText:"KNOWN-ZERO"});
    await expect(closedUnknown.locator("td").nth(9)).toHaveText("—");
    await expect(closedUnknown.locator("td").nth(9).getByTitle("UNAVAILABLE")).toBeVisible();
    await expect(closedUnknown.locator("td").nth(9)).not.toContainText("+$0.00");
    await expect(openUnpriced.locator("td").nth(10)).toHaveText("—");
    await expect(openUnpriced.locator("td").nth(10).getByTitle("UNAVAILABLE")).toBeVisible();
    await expect(openUnpriced.locator("td").nth(10)).not.toContainText("+$0.00");
    await expect(knownZero.locator("td").nth(9)).toHaveText("+$0.00");
    await shot("after_trade_journal_loaded");
  });
});

test("disposable DB incident fixture preserves unknown PnL and independent account truth", async ({request}) => {
  const login = await request.post(`${base}/api/v1/token/login`, {
    data: {password: "db-gate-password"},
  });
  expect(login.ok()).toBeTruthy();

  const response = await request.get(`${base}/api/v1/reports/capital-summary`);
  if (!response.ok()) {
    throw new Error(`capital-summary fixture request failed: ${response.status()} ${await response.text()}`);
  }
  const payload = await response.json();
  const summary = payload.legacy_diagnostics.summary;

  expect(summary).toMatchObject({
    realized_pnl: null,
    known_realized_pnl: -17.25,
    unrealized_pnl: null,
    pnl_7d: null,
    capital_deployed: null,
    capital_available: null,
    status: "unavailable",
    coverage: {
      closed_total: 2,
      closed_verified: 1,
      closed_unknown: 1,
      pnl_7d_unknown: 1,
    },
    consistency: {attribution_conflict: true},
  });
  expect(summary.projection_unavailable_reason).toBe(
    "unscoped core unrealized PnL or exposure contradicts zero strategy-owned open trades",
  );
  expect(payload.account_headline).toMatchObject({
    source: "binance_futures_signed_account",
    status: "stale",
    display_authoritative: false,
  });
});

test("incomplete shared-core PnL fails closed across Portfolio and Account", async ({page, request}) => {
  const seeded = await request.post(`${base}/__fixture/accounting/stale`);
  expect(seeded.ok()).toBeTruthy();
  let releaseCapitalSummary;
  let markCapitalSummaryIntercepted;
  let pendingCardsAsserted = false;
  const capitalSummaryRelease = new Promise(resolve => { releaseCapitalSummary = resolve; });
  const capitalSummaryIntercepted = new Promise(resolve => { markCapitalSummaryIntercepted = resolve; });
  const assertPendingCardsAreUnknown = async () => {
    for (const label of [
      "Allocated equity", "Allocated free", "Capital deployed",
      "7d rolling PnL", "Realized PnL", "Unrealized PnL",
    ]) {
      const firstPaint = await page.locator(".kpi").filter({hasText:label}).first().locator(".k-v").textContent();
      expect(firstPaint.trim(), `${label} first post-click paint`).not.toMatch(/[+-]?\$0(?:\D|$)/);
      expect(firstPaint.trim(), `${label} first post-click paint`).toBe("—");
    }
    pendingCardsAsserted = true;
  };
  try {
    await verifyWalletFlow(
      page,
      null,
      "incomplete_shared_core_pnl_fails_closed",
      async shot => {
        expect(pendingCardsAsserted, "pending cards asserted before frame 006").toBeTruthy();
        releaseCapitalSummary();

        const unavailable = page.getByTestId("legacy-pnl-unavailable");
        await expect(unavailable).toBeVisible();
        await expect(unavailable.getByText("UNAVAILABLE", {exact:true})).toBeVisible();
        await expect(unavailable).toContainText("unscoped core unrealized PnL or exposure contradicts zero strategy-owned open trades");
        await expect(unavailable).toContainText("Closed PnL coverage 1/2 verified/total");
        await expect(unavailable).toContainText("1 unknown closed");
        await expect(unavailable).toContainText("1 unknown in rolling 7d");
        await expect(unavailable).toContainText("Known realized subtotal —");
        await expect(unavailable).not.toContainText("-$17");

        for (const label of [
          "Allocated free", "Capital deployed", "7d rolling PnL",
          "Realized PnL", "Unrealized PnL",
        ]) {
          const card = page.locator(".kpi").filter({hasText:label}).first();
          await expect(card).toContainText("—");
          await expect(card).not.toContainText("$0");
        }
        await expect(page.locator("body")).not.toContainText("-1229");
        await expect(page.locator("body")).not.toContainText("-$1,229");
        await shot("after_capital_summary_settled");

        await shot("before_click_logs_and_reports");
        await page.getByText("Logs & Reports", {exact:true}).first().click();
        await shot("after_click_logs_and_reports");
        await shot("before_click_account");
        await page.getByRole("button", {name:"Account", exact:true}).click();
        await shot("after_click_account");
        const authority = page.getByTestId("account-authority-state");
        await expect(authority.getByText("STALE", {exact:true})).toBeVisible();
        await expect(authority).toContainText("source binance_futures_signed_account");
        await expect(page.getByTestId("account-wallet-balance")).toContainText("—");
      },
      {
        beforeUnlock: async () => {
          await page.route("**/api/v1/reports/capital-summary*", async route => {
            const response = await route.fetch();
            markCapitalSummaryIntercepted();
            await capitalSummaryRelease;
            await route.fulfill({response});
          });
        },
        beforePortfolioClick: async () => {
          await capitalSummaryIntercepted;
        },
        afterPortfolioClickBeforeAfterShot: assertPendingCardsAreUnknown,
      },
    );
  } finally {
    releaseCapitalSummary();
  }
});

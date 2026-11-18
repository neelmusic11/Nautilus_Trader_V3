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
          try { if (JSON.parse(body).fixture_token === fixtureToken) return resolve(); } catch (_) {}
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
      loss_contribution_rank: 1, coverage_status: "UNREALIZED_AND_DEPLOYED_UNAVAILABLE", availability_status: "available",
      availability_reason: null, authority: "strategy_accounting", authority_label: "epoch strategy ledger projection",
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
      loss_contribution_rank: 2, coverage_status: "UNREALIZED_AND_DEPLOYED_UNAVAILABLE", availability_status: "available",
      availability_reason: null, authority: "strategy_accounting", authority_label: "epoch strategy ledger projection",
    },
  ];
  return {
    currency: "USDT", conversion_applied: false, account_headline: {},
    summary: {currency:"USDT", pool_key:"binance_usdtm_futures", epoch_id:"11111111-1111-1111-1111-111111111111"},
    strategies: rows,
    strategy_accounting: {
      mode: "display", status: "available", reason: null, display_ready: true, authoritative: true,
      pool: {key:"binance_usdtm_futures", kind:"FUTURES", eligibility_state:"ELIGIBLE"},
      epoch: {id:"11111111-1111-1111-1111-111111111111", state:"ACTIVE"},
      coverage_status: "UNREALIZED_AND_DEPLOYED_UNAVAILABLE", unattributed_balance:"0.000000000000000000",
      rounding_balance:"0.000456789012345678",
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
  const response = numericLegacyResponseWithUnavailableSignal(null);
  Object.assign(response.legacy_diagnostics.summary, {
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
    expect(fs.readdirSync(shots).filter(name => name.includes("_error_")).length).toBe(0);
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
    await expect(panel.getByText("-$42.123", {exact:true})).toBeVisible();
    await expect(panel.getByText("-$1.250", {exact:true})).toBeVisible();
    await expect(panel.getByText("-$0.625", {exact:true})).toBeVisible();
    await expect(panel.getByText("#1", {exact:true})).toBeVisible();
    await expect(panel.getByText("—", {exact:true}).first()).toBeVisible();
    await expect(panel.getByTestId("strategy-wallet-coverage").first()).toHaveText("UNREALIZED_AND_DEPLOYED_UNAVAILABLE");
    await expect(panel.getByTestId("strategy-wallet-capital-state").first()).toContainText("Marked —");
    await expect(panel.getByTestId("strategy-wallet-capital-state").first()).toContainText("Deployed —");
    await expect(panel.getByTestId("strategy-wallet-capital-state").first()).toContainText("Available —");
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
    await expect(allocated).toContainText("$123");
    await expect(allocated).not.toContainText("$1,000");
  });
});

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
  await verifyWalletFlow(page, contradictoryUnavailableLegacyResponse(), "legacy_conflict_masks_money", async () => {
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
    await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("$100");
    await expect(page.locator(".kpi").filter({hasText:"Capital deployed"}).first()).toContainText("$20");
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
      await expect(page.locator(".kpi").filter({hasText:"Allocated equity"}).first()).toContainText("$100");
      await expect(page.locator(".kpi").filter({hasText:"Capital deployed"}).first()).toContainText("$20");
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

test("failed capital summary fetch restores intentional legacy store fallback", async ({page}) => {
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

  await verifyWalletFlow(page, null, "failed_capital_summary_uses_legacy_fallback", async () => {
    await expect(page.getByTestId("legacy-pnl-unavailable")).toHaveCount(0);
    const expected = new Map([
      ["Allocated equity", "$1,200"],
      ["Allocated free", "$900"],
      ["Capital deployed", "$300"],
      ["7d rolling PnL", "+$70"],
      ["Realized PnL", "+$25"],
      ["Unrealized PnL", "+$45"],
    ]);
    for (const [label, value] of expected) {
      await expect(page.locator(".kpi").filter({hasText:label}).first()).toContainText(value);
    }
    await expect.poll(() => page.evaluate(() => NTStore.capitalSummary)).toBeNull();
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
  expect(response.ok()).toBeTruthy();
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
        await expect(unavailable).toContainText("Known realized subtotal -$17");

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

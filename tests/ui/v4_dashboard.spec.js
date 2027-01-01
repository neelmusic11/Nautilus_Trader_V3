const { test, expect } = require("@playwright/test");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const { createInterface } = require("node:readline");
const path = require("node:path");

const root = path.resolve(__dirname, "../..");
let server, base;

test.beforeAll(async () => {
  server = spawn("python3", ["-B", "tests/ui/v4_fixture_server.py"], {
    cwd: root, stdio: ["ignore", "pipe", "inherit"],
  });
  const lines = createInterface({input: server.stdout});
  const [url] = await Promise.race([
    once(lines, "line"),
    once(server, "exit").then(() => { throw new Error("Fixture server failed to start"); }),
  ]);
  expect(url).toMatch(/^http:\/\/127\.0\.0\.1:\d+$/);
  base = url;
});
test.afterAll(() => { if (server) server.kill(); });

function interceptDashboard(page, handler) {
  return page.route(base + "/api/v4/dashboard", route => {
    const request = route.request();
    if (request.method() !== "GET" || request.url() !== base + "/api/v4/dashboard") return route.abort();
    return handler(route);
  });
}

let shot;
test.beforeEach(async ({ page }, info) => {
  const folder = path.join(root, "tmp/screenshots/NTV4Dashboard", process.env.PF9_RED ? "red_" + info.title : info.title);
  let number = 0;
  shot = async label => {
    const safe = label.replace(/[^a-zA-Z0-9_-]+/g, "_").replace(/_+/g, "_").slice(0,80);
    await page.screenshot({path: path.join(folder, String(++number).padStart(3,"0") + "_" + safe + ".png"), fullPage: true});
  };
  await page.route("**/*", route => {
    const request = route.request();
    if (new URL(request.url()).origin !== base || request.method() !== "GET") {
      return route.abort();
    }
    return route.continue();
  });
});
test.afterEach(async ({page}, info) => {
  if (info.status !== info.expectedStatus && !page.isClosed()) await shot("error_assertion");
});

async function open(page) {
  await page.goto(base + "/static/v3/v4.html");
  await shot("visit_dashboard");
}

async function click(page, name) {
  const target = page.getByRole("button", { name, exact: true });
  await shot("before_click_" + name);
  await target.click();
  await shot("after_click_" + name);
}

test("overview_and_reconciliation", async ({page}) => {
  const requests = [];
  page.on("request", request => requests.push(request.method()));
  await open(page);
  await expect(page.getByText("12345.000000000000000123", {exact:true}).first()).toBeVisible();
  await expect(page.getByText(/synthetic/i).first()).toBeVisible();
  await expect(page.getByText(/nt-v4-pnl/).first()).toBeVisible();
  await expect(page.getByText(/Coverage: complete/)).toBeVisible();
  await expect(page.getByText(/Valued at/)).toBeVisible();
  await expect(page.getByText(/Calculated at/)).toBeVisible();
  await expect(page.getByText("External flows", {exact:true})).toBeVisible();
  await click(page, "Reconciliation");
  await click(page, "View");
  await expect(page.getByText("Order acknowledgement pending", {exact:true})).toBeVisible();
  await expect(page.getByText("UNCERTAIN", {exact:true}).first()).toBeVisible();
  await expect(page.getByText("UNCERTAIN", {exact:true}).first()).toBeInViewport();
  await click(page, "Hide");
  await expect(page.getByText("Order acknowledgement pending", {exact:true})).toHaveCount(0);
  expect(requests.every(method => method === "GET")).toBeTruthy();
});

test("missing_field_definition", async ({page}) => {
  await interceptDashboard(page, async route => {
    const response = await route.fetch({maxRedirects:0});
    const data = await response.json();
    delete data.payload.fields.equity;
    await route.fulfill({response, json:data});
  });
  await open(page);
  await click(page, "Analytics");
  const equity = page.locator("dl div").filter({hasText:"Equity"});
  await expect(equity.first()).toHaveText(/Definition and unit unknown/);
  await expect(equity.first()).not.toContainText("Account equity");
});

test("revoke_before_denial_detail", async ({page}) => {
  await page.addInitScript(() => {
    const original = Response.prototype.json;
    Response.prototype.json = async function () {
      if (this.status === 403) {
        window.receivedDenial = true;
        await new Promise(resolve => setTimeout(resolve, 1100));
      }
      return original.call(this);
    };
  });
  let revoked = false;
  await interceptDashboard(page, route => revoked
    ? route.fulfill({status:403, json:{detail:"Access revoked"}})
    : route.continue());
  await open(page);
  await click(page, "Financial journal");
  const control = page.getByRole("button", {name:"Export journal JSON"});
  await expect(control).toBeVisible();
  revoked = true;
  await page.waitForFunction(() => window.receivedDenial);
  await shot("denial_headers");
  await expect(control).toHaveCount(0, {timeout:400});
  await expect(page.locator("main")).not.toContainText("J-42");
  await expect(page.getByText("Access revoked")).toBeVisible();
  await shot("denial_detail");
});

test("journal_snapshot_export", async ({page}) => {
  await open(page);
  await click(page, "Financial journal");
  await expect(page.getByRole("button", {name:"Export journal JSON"})).toBeVisible();
  const download = page.waitForEvent("download");
  await click(page, "Export journal JSON");
  const file = await download;
  const chunks = [];
  for await (const chunk of await file.createReadStream()) chunks.push(chunk);
  const result = JSON.parse(Buffer.concat(chunks));
  expect(result.journal[0].amount).toBe("-0.00412000");
  expect(result.source.journal_watermark).toBe("journal:42");
  expect(result.method).toBe("nt-v4-pnl");
  expect(result.commands).toBeUndefined();
});

test("strategy_scope_and_receipts", async ({page}) => {
  await open(page);
  await click(page, "Strategies");
  await click(page, "Atlas");
  const expected = {
    Performance:"176.4200", Orders:"O-82", Logs:"Paused by operator", Risk:"Entry limit",
    Plan:"Confirm protection", Config:"config-a", Metadata:"1.0", Commands:"Risk stop persists",
  };
  await expect(page.locator("main")).not.toContainText("Beacon");
  for (const tab of Object.keys(expected)) {
    await click(page, tab);
    await expect(page.locator('main')).toContainText(expected[tab]);
    await expect(page.locator("main")).not.toContainText("OTHER-STRATEGY-ONLY");
    if (tab === "Performance") {
      await expect(page.getByText("Cumulative PnL", {exact:true})).toBeVisible();
      await expect(page.getByText("Trade count", {exact:true})).toBeVisible();
      await expect(page.getByText("Winning trades as a fraction of closed trades", {exact:true})).toBeVisible();
      await expect(page.getByText("Reporting period result after fees", {exact:true})).toBeVisible();
    }
  }
  for (const state of ["queued","claimed","dispatched","uncertain","verified","failed"]) {
    await expect(page.getByText(state, {exact:true}).first()).toBeVisible();
  }
  await expect(page.getByText("Risk stop persists", {exact:true})).toBeVisible();
});

test("narrow_keyboard_and_surfaces", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await shot("resize_mobile");
  await open(page);
  await expect(page.getByText(/12345\.0000/).first()).toBeVisible();
  await page.keyboard.press("Tab");
  await shot("press_key_tab");
  await expect(page.locator(":focus")).toHaveCount(1);
  await page.keyboard.press("Enter");
  await shot("press_key_enter");
  await expect(page.locator("main")).toBeFocused();
  await click(page, "Reconciliation");
  await expect(page.getByText("UNCERTAIN", {exact:true}).first()).toBeInViewport();
  for (const name of ["Positions & orders","Analytics","Financial journal","Exchanges","Data",
                      "System health","Deployment & config","Logs & reports"]) {
    await click(page, name);
    await expect(page.getByRole("heading", {name, exact:true}).first()).toBeVisible();
    const signals = {
      "Positions & orders": "Partial fill", "Analytics": "Daily return", "Financial journal": "Source event",
      "Exchanges": "Rate budget", "Data": "Warmup", "Deployment & config": "Backup",
    };
    if (signals[name]) await expect(page.getByText(signals[name], {exact:true}).first()).toBeAttached();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  }
});

test("poll_cadence_and_expiry", async ({page}) => {
  const arrivals = [];
  await interceptDashboard(page, async route => {
    arrivals.push(Date.now());
    if (arrivals.length > 1) return;
    await new Promise(resolve => setTimeout(resolve, 820));
    const response = await route.fetch({maxRedirects:0});
    const data = await response.json();
    // Expire well before the second request times out. A timeout correctly
    // replaces Stale with Error, which can mask a very short stale interval.
    data.as_of_ms -= 8800;
    data.payload.valuation.valued_at_ms = data.payload.valuation.calculated_at_ms = data.as_of_ms;
    for (const row of [...data.payload.commands,...data.payload.recoveries]) row.as_of_ms = data.as_of_ms;
    await route.fulfill({response,json:data});
  });
  await open(page);
  await expect(page.getByText("Fresh", {exact:true})).toBeVisible();
  await shot("observed_fresh");
  await expect(page.getByText("Stale", {exact:true})).toBeVisible();
  await shot("observed_expiration");
  await expect(page.locator("main")).not.toContainText("Atlas");
  expect(arrivals[1] - arrivals[0]).toBeLessThanOrEqual(2000);
});

test("loading_then_permission_revoked", async ({page}) => {
  let release;
  const pending = new Promise(resolve => { release = resolve; });
  let count = 0;
  await interceptDashboard(page, async route => {
    if (++count > 1) return route.fulfill({status:403, json:{detail:"Access revoked"}});
    await pending;
    await route.continue();
  });
  await open(page);
  await expect(page.getByText("Loading", {exact:true})).toBeVisible();
  await shot("observed_loading");
  release();
  await expect(page.getByText("Fresh", {exact:true})).toBeVisible();
  await shot("observed_fresh");
  await expect(page.getByText("Access revoked")).toBeVisible();
  await expect(page.locator("main")).not.toContainText("Atlas");
  await shot("observed_revoked");
});

for (const mode of ["stale","unknown","error","denied","malformed","expired"]) {
  test("projection_" + mode, async ({page}) => {
    await interceptDashboard(page, async route => {
      if (mode === "denied") return route.fulfill({status:403, json:{detail:"Dashboard scope required"}});
      const response = await route.fetch({maxRedirects:0});
      const data = await response.json();
      if (mode === "malformed") data.payload.metrics.equity.value = 123.4;
      else if (mode === "expired") data.as_of_ms -= 11000;
      else Object.assign(data, {state:mode, reason:"Projection " + mode, payload:null});
      await route.fulfill({response, json:data});
    });
    await open(page);
    const label = {denied:"Dashboard scope required",malformed:"Invalid projection",expired:"Stale"}[mode] || "Projection " + mode;
    await expect(page.getByText(label, {exact:true}).first()).toBeVisible();
    await expect(page.locator("body")).not.toContainText("12345.000000000000000123");
    await shot("observed_" + mode);
  });
}

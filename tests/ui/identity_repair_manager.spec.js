const { test, expect } = require("@playwright/test");
const { spawn } = require("child_process");
const fs = require("fs");
const net = require("net");
const path = require("path");

const repo = path.resolve(__dirname, "../..");
const port = 18765;
const base = `http://127.0.0.1:${port}`;
const shots = path.join(repo, "tmp/screenshots/identity-repair/manager-flow");
let server;

function waitForPort() {
  return new Promise((resolve, reject) => {
    const deadline = Date.now() + 10000;
    const probe = () => {
      const socket = net.createConnection({host: "127.0.0.1", port});
      socket.once("connect", () => { socket.destroy(); resolve(); });
      socket.once("error", () => {
        socket.destroy();
        if (Date.now() >= deadline) reject(new Error("fixture server did not start"));
        else setTimeout(probe, 100);
      });
    };
    probe();
  });
}

async function shot(page, number, label) {
  await page.screenshot({
    path: path.join(shots, `${String(number).padStart(3, "0")}_${label}.png`),
    fullPage: true,
  });
}

test.beforeAll(async () => {
  fs.mkdirSync(shots, {recursive: true});
  server = spawn("python3", [path.join(repo, "tests/ui/identity_repair_fixture_server.py"), String(port)], {
    cwd: repo,
    stdio: ["ignore", "pipe", "pipe"],
  });
  await waitForPort();
});

test.afterAll(async () => {
  if (server) server.kill("SIGTERM");
});

test("operator reviews exact evidence and queues only candidate/version intent", async ({page}) => {
  await page.goto(base + "/__fixture/reset");
  await page.goto(base, {waitUntil: "networkidle"});
  await shot(page, 1, "after_dashboard_load");

  const health = page.getByText("Health", {exact: true}).first();
  await shot(page, 2, "before_health_click");
  await health.click();
  await expect(page.getByTestId("identity-repair-panel")).toBeVisible();
  await shot(page, 3, "after_health_click");

  const panel = page.getByTestId("identity-repair-panel");
  await panel.scrollIntoViewIfNeeded();
  await shot(page, 4, "after_panel_scroll");
  await expect(panel.getByText("AUTO ENQUEUE OFF", {exact: true})).toBeVisible();
  await expect(panel.getByText("Needs decision", {exact: true})).toBeVisible();
  await expect(panel.getByTestId("identity-repair-row-42").getByText("S6-ETHUSDT-LEGACY-001", {exact: true})).toBeVisible();
  await expect(panel.getByTestId("identity-repair-row-42").getByText(/BINANCE-ETHUSDT-LONG/)).toBeVisible();
  await expect(panel.getByTestId("identity-repair-row-43").getByText("Manual review required", {exact: true}))
    .toBeVisible()
    .catch(async (error) => {
      await shot(page, 13, "error_manual_review_state_priority");
      throw error;
    });

  const queue = panel.getByTestId("identity-repair-row-42").getByTestId("identity-repair-confirm");
  await expect(queue).toBeDisabled();

  const review = panel.getByTestId("identity-repair-row-42").getByRole("button", {name: "Review"});
  await shot(page, 5, "before_review_click");
  await review.click();
  await expect(panel.getByText("Evidence checks", {exact: true})).toBeVisible();
  await expect(panel.getByText("opening order matches", {exact: true})).toBeVisible();
  await expect(panel.getByText("cache / native / journal", {exact: true})).toBeVisible();
  await expect(panel.getByText("qty 0.250000000000 / 0.250000000000 / 0.250000000000", {exact: true})).toBeVisible();
  await expect(panel.getByText("entry price 3125.500000000000 / 3125.500000000000 / 3125.500000000000", {exact: true})).toBeVisible();
  await expect(panel.getByText("fresh when recorded pass · journal revision 7", {exact: true})).toBeVisible();
  await expect(panel.getByText("NT StrategyId S6-AT-V11-001", {exact: true})).toBeVisible();
  await expect(panel.getByText("mode source runner_config", {exact: true})).toBeVisible();
  await expect(panel.getByText("journal PositionId S6-ETHUSDT-LEGACY-001", {exact: true})).toBeVisible();
  await expect(panel.getByText("current cache PositionId BINANCE-ETHUSDT-LONG", {exact: true})).toBeVisible();
  await expect(panel.getByText("native reported PositionId BINANCE-ETHUSDT-LONG", {exact: true})).toBeVisible();
  await expect(queue).toBeEnabled();
  await shot(page, 6, "after_review_click");

  await shot(page, 7, "before_queue_click");
  await queue.click().catch(async (error) => {
    await shot(page, 14, "error_multiple_confirm_selector");
    throw error;
  });
  await expect(page.getByText("Repair #42 · candidate version 3", {exact: true})).toBeVisible();
  await expect(page.getByText(/This does not mark the position repaired/))
    .toBeVisible()
    .catch(async (error) => {
      await shot(page, 12, "error_effect_copy_selector");
      throw error;
    });
  await shot(page, 8, "after_queue_click");

  const typed = page.getByPlaceholder("REPAIR 42");
  await typed.fill("REPAIR 42");
  await shot(page, 9, "after_confirmation_input");

  const confirm = page.getByRole("button", {name: "Queue fresh proof"}).last();
  await shot(page, 10, "before_confirm_click");
  await confirm.click();
  await expect(panel.getByText("Fresh proof queued", {exact: true})).toBeVisible();
  await shot(page, 11, "after_confirm_click");

  const payload = await page.evaluate(async () => {
    const response = await fetch("/__fixture/last-command");
    return response.json();
  });
  expect(payload).toEqual({repair_id: 42, expected_candidate_version: 3});
});

test("candidate version advance replaces expanded evidence before intent", async ({page}) => {
  const raceShots = path.join(repo, "tmp/screenshots/identity-repair/version-race");
  fs.mkdirSync(raceShots, {recursive: true});
  const raceShot = async (number, label) => {
    await page.screenshot({
      path: path.join(raceShots, `${String(number).padStart(3, "0")}_${label}.png`),
      fullPage: true,
    });
  };

  await page.goto(base + "/__fixture/reset");
  await page.goto(base, {waitUntil: "networkidle"});
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  await expect(panel).toBeVisible();
  await raceShot(1, "after_health_load");

  const row = panel.getByTestId("identity-repair-row-42");
  await raceShot(2, "before_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await expect(panel.getByText(/strategy_user-v3/)).toBeVisible();
  await raceShot(3, "after_version_3_review");

  await page.evaluate(async () => {
    await fetch("/__fixture/advance-candidate");
    await window.NTBus.refreshData();
  });
  await expect(row.locator("td").nth(2)).toContainText(/version\s+4\s+·/);
  await expect(panel.getByText(/strategy_user-v4/))
    .toBeVisible()
    .catch(async (error) => {
      await raceShot(7, "error_stale_version_3_detail");
      throw error;
    });
  await expect(panel.getByText(/strategy_user-v3/)).toHaveCount(0);
  await raceShot(4, "after_version_4_refetch");

  await raceShot(5, "before_version_4_queue_click");
  await row.getByTestId("identity-repair-confirm").click();
  await expect(page.getByText("Repair #42 · candidate version 4", {exact: true})).toBeVisible();
  await raceShot(6, "after_version_4_queue_click");
});

test("slower older list response cannot roll current evidence and action backward", async ({page, request}) => {
  const orderShots = path.join(repo, "tmp/screenshots/identity-repair/list-ordering");
  fs.mkdirSync(orderShots, {recursive: true});
  const orderShot = async (number, label) => {
    await page.screenshot({
      path: path.join(orderShots, `${String(number).padStart(3, "0")}_${label}.png`),
      fullPage: true,
    });
  };

  await request.get(base + "/__fixture/reset");
  await page.goto(base, {waitUntil: "networkidle"});
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await row.getByRole("button", {name: "Review"}).click();
  await expect(panel.getByText(/strategy_user-v3/)).toBeVisible();
  await orderShot(1, "after_version_3_review");

  const version3List = await (await request.get(base + "/api/v1/identity-repairs?limit=50&offset=0")).json();
  let version4List = null;
  let releaseOldList;
  const oldListRelease = new Promise(resolve => { releaseOldList = resolve; });
  let markOldListStarted;
  const oldListStarted = new Promise(resolve => { markOldListStarted = resolve; });
  let intercepted = 0;
  await page.route("**/api/v1/identity-repairs?*", async route => {
    intercepted += 1;
    if (intercepted === 1) {
      markOldListStarted();
      await oldListRelease;
      await route.fulfill({status: 200, contentType: "application/json", body: JSON.stringify(version3List)});
      return;
    }
    await route.fulfill({status: 200, contentType: "application/json", body: JSON.stringify(version4List)});
  });
  await page.evaluate(() => {
    window.__slowIdentityRepairRefresh = window.NTBus.refreshData();
  });
  await oldListStarted;

  await request.get(base + "/__fixture/advance-candidate");
  version4List = await (await request.get(base + "/api/v1/identity-repairs?limit=50&offset=0")).json();
  await page.evaluate(() => window.NTBus.refreshData());
  await expect(row.locator("td").nth(2)).toContainText(/version\s+4\s+·/);
  await expect(panel.getByText(/strategy_user-v4/)).toBeVisible();
  await orderShot(2, "after_fast_version_4_refresh");

  releaseOldList();
  await page.evaluate(() => window.__slowIdentityRepairRefresh);
  const storedVersion = await page.evaluate(() => {
    const current = window.NTStore.identityRepairs.rows.find(item => item.repair_id === 42);
    return current && current.candidate_version;
  });
  try {
    expect(storedVersion).toBe(4);
  } catch (error) {
    await orderShot(5, "error_slow_version_3_overwrite");
    throw error;
  }
  await expect(row.locator("td").nth(2))
    .toContainText(/version\s+4\s+·/);
  await expect(panel.getByText(/strategy_user-v4/)).toBeVisible();
  await expect(panel.getByText(/strategy_user-v3/)).toHaveCount(0);
  await orderShot(3, "after_slow_version_3_ignored");

  await orderShot(4, "before_version_4_queue_click");
  await row.getByTestId("identity-repair-confirm").click();
  await expect(page.getByText("Repair #42 · candidate version 4", {exact: true})).toBeVisible();
  await orderShot(6, "after_version_4_queue_click");
});

test("failed older detail response is inert after newer evidence loads", async ({page, request}) => {
  const detailShots = path.join(repo, "tmp/screenshots/identity-repair/detail-lifecycle");
  fs.mkdirSync(detailShots, {recursive: true});
  const detailShot = async (number, label) => {
    await page.screenshot({
      path: path.join(detailShots, `${String(number).padStart(3, "0")}_${label}.png`),
      fullPage: true,
    });
  };

  await request.get(base + "/__fixture/reset");
  await page.goto(base, {waitUntil: "networkidle"});
  await detailShot(1, "after_dashboard_load");
  await detailShot(2, "before_health_click");
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await expect(panel).toBeVisible();
  await detailShot(3, "after_health_click");
  await page.evaluate(() => {
    window.__identityRepairDetailToasts = [];
    const originalToast = window.NTBus.toast;
    window.NTBus.toast = function (title, body, tone, ttlMs) {
      if (title === "Identity repair detail") {
        window.__identityRepairDetailToasts.push({title, body, tone});
      }
      return originalToast(title, body, tone, ttlMs);
    };
  });

  let releaseOldDetail;
  const oldDetailRelease = new Promise(resolve => { releaseOldDetail = resolve; });
  let markOldDetailStarted;
  const oldDetailStarted = new Promise(resolve => { markOldDetailStarted = resolve; });
  let intercepted = 0;
  await page.route("**/api/v1/identity-repairs/42", async route => {
    intercepted += 1;
    if (intercepted === 1) {
      markOldDetailStarted();
      await oldDetailRelease;
      await route.abort("failed");
      return;
    }
    await route.continue();
  });

  await detailShot(4, "before_version_3_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await oldDetailStarted;
  await detailShot(5, "after_version_3_detail_started");

  await request.get(base + "/__fixture/advance-candidate");
  await page.evaluate(() => window.NTBus.refreshData());
  await expect(row.locator("td").nth(2)).toContainText(/version\s+4\s+·/);
  await expect(panel.getByText(/strategy_user-v4/)).toBeVisible();
  await detailShot(6, "after_version_4_detail_loaded");

  const oldRequestFailed = page.waitForEvent(
    "requestfailed",
    request => request.url().endsWith("/api/v1/identity-repairs/42"),
  );
  releaseOldDetail();
  await oldRequestFailed;
  await page.waitForTimeout(100);
  const staleFailureToasts = await page.evaluate(() => window.__identityRepairDetailToasts);
  try {
    expect(staleFailureToasts).toEqual([]);
  } catch (error) {
    await detailShot(9, "error_stale_detail_failure_toast");
    throw error;
  }
  await expect(page.getByText("Identity repair detail", {exact: true}))
    .toHaveCount(0)
    .catch(async (error) => {
      await detailShot(9, "error_stale_detail_failure_toast");
      throw error;
    });
  await expect(panel.getByText(/strategy_user-v4/)).toBeVisible();
  await expect(panel.getByText(/strategy_user-v3/)).toHaveCount(0);
  await detailShot(7, "after_old_detail_failure_ignored");

  await detailShot(8, "before_version_4_queue_click");
  await row.getByTestId("identity-repair-confirm").click();
  await expect(page.getByText("Repair #42 · candidate version 4", {exact: true})).toBeVisible();
  await detailShot(10, "after_version_4_queue_click");
});

test("closing review revokes late success and same-version reopen starts empty", async ({page, request}) => {
  const flowShots = path.join(repo, "tmp/screenshots/identity-repair/selection-close-success");
  fs.mkdirSync(flowShots, {recursive: true});
  const flowShot = async (number, label) => page.screenshot({
    path: path.join(flowShots, `${String(number).padStart(3, "0")}_${label}.png`),
    fullPage: true,
  });

  await request.get(base + "/__fixture/reset");
  await page.goto(base, {waitUntil: "networkidle"});
  await flowShot(1, "after_dashboard_load");
  await flowShot(2, "before_health_click");
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await flowShot(3, "after_health_click");

  const releases = [];
  const starts = [];
  for (let i = 0; i < 2; i += 1) {
    releases.push({});
    releases[i].promise = new Promise(resolve => { releases[i].resolve = resolve; });
    starts.push({});
    starts[i].promise = new Promise(resolve => { starts[i].resolve = resolve; });
  }
  let intercepted = 0;
  await page.route("**/api/v1/identity-repairs/42", async route => {
    const index = intercepted;
    intercepted += 1;
    starts[index].resolve();
    await releases[index].promise;
    await route.continue();
  });

  await flowShot(4, "before_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await starts[0].promise;
  await expect(row.getByTestId("identity-repair-confirm")).toBeDisabled();
  await flowShot(5, "after_detail_started");
  await flowShot(6, "before_hide_click");
  await row.getByRole("button", {name: "Hide"}).click();
  await expect(panel.getByText("Evidence checks", {exact: true})).toHaveCount(0);
  await flowShot(7, "after_hide_click");

  const oldResponse = page.waitForResponse(response => response.url().endsWith("/api/v1/identity-repairs/42"));
  releases[0].resolve();
  await oldResponse;
  await expect.poll(() => page.evaluate(() => window.NTStore.identityRepairs.detail)).toBeNull();

  await flowShot(8, "before_same_version_reopen");
  await row.getByRole("button", {name: "Review"}).click();
  await starts[1].promise;
  await expect(panel.getByText("Loading exact evidence and audit timeline…", {exact: true})).toBeVisible();
  await expect(panel.getByText(/strategy_user-v3/)).toHaveCount(0);
  await flowShot(9, "after_same_version_reopen_empty");
  releases[1].resolve();
  await expect(panel.getByText(/strategy_user-v3/)).toBeVisible();
  await flowShot(10, "after_same_version_detail_loaded");
});

test("closing review suppresses a late detail failure", async ({page, request}) => {
  const flowShots = path.join(repo, "tmp/screenshots/identity-repair/selection-close-failure");
  fs.mkdirSync(flowShots, {recursive: true});
  const flowShot = async (number, label) => page.screenshot({
    path: path.join(flowShots, `${String(number).padStart(3, "0")}_${label}.png`),
    fullPage: true,
  });

  await request.get(base + "/__fixture/reset");
  await page.goto(base, {waitUntil: "networkidle"});
  await flowShot(1, "after_dashboard_load");
  await flowShot(2, "before_health_click");
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await flowShot(3, "after_health_click");
  await page.evaluate(() => {
    window.__identityRepairDetailToasts = [];
    const originalToast = window.NTBus.toast;
    window.NTBus.toast = function (title, body, tone, ttlMs) {
      if (title === "Identity repair detail") window.__identityRepairDetailToasts.push({title, body, tone});
      return originalToast(title, body, tone, ttlMs);
    };
  });

  let releaseDetail;
  const detailRelease = new Promise(resolve => { releaseDetail = resolve; });
  let markDetailStarted;
  const detailStarted = new Promise(resolve => { markDetailStarted = resolve; });
  await page.route("**/api/v1/identity-repairs/42", async route => {
    markDetailStarted();
    await detailRelease;
    await route.abort("failed");
  });
  await flowShot(4, "before_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await detailStarted;
  await flowShot(5, "after_detail_started");
  await flowShot(6, "before_hide_click");
  await row.getByRole("button", {name: "Hide"}).click();
  await flowShot(7, "after_hide_click");
  const failed = page.waitForEvent("requestfailed", req => req.url().endsWith("/api/v1/identity-repairs/42"));
  releaseDetail();
  await failed;
  await page.waitForTimeout(100);
  const toasts = await page.evaluate(() => window.__identityRepairDetailToasts);
  try {
    expect(toasts).toEqual([]);
  } catch (error) {
    await flowShot(9, "error_late_failure_after_close");
    throw error;
  }
  await expect.poll(() => page.evaluate(() => window.NTStore.identityRepairs.detail)).toBeNull();
  await flowShot(8, "after_late_failure_ignored");
});

test("row removal revokes an in-flight detail success", async ({page, request}) => {
  const flowShots = path.join(repo, "tmp/screenshots/identity-repair/selection-row-removal");
  fs.mkdirSync(flowShots, {recursive: true});
  const flowShot = async (number, label) => page.screenshot({
    path: path.join(flowShots, `${String(number).padStart(3, "0")}_${label}.png`),
    fullPage: true,
  });

  await request.get(base + "/__fixture/reset");
  await page.goto(base, {waitUntil: "networkidle"});
  await flowShot(1, "after_dashboard_load");
  await flowShot(2, "before_health_click");
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await flowShot(3, "after_health_click");

  let releaseDetail;
  const detailRelease = new Promise(resolve => { releaseDetail = resolve; });
  let markDetailStarted;
  const detailStarted = new Promise(resolve => { markDetailStarted = resolve; });
  await page.route("**/api/v1/identity-repairs/42", async route => {
    markDetailStarted();
    await detailRelease;
    await route.continue();
  });
  await flowShot(4, "before_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await detailStarted;
  await flowShot(5, "after_detail_started");

  const currentList = await (await request.get(base + "/api/v1/identity-repairs?limit=50&offset=0")).json();
  const removedList = {...currentList, repairs: currentList.repairs.filter(item => item.repair_id !== 42), total: 1};
  await page.route("**/api/v1/identity-repairs?*", route => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(removedList),
  }));
  await page.evaluate(() => window.NTBus.refreshData());
  await expect(panel.getByTestId("identity-repair-row-42")).toHaveCount(0);
  await flowShot(6, "after_selected_row_removed");
  const oldResponse = page.waitForResponse(response => response.url().endsWith("/api/v1/identity-repairs/42"));
  releaseDetail();
  await oldResponse;
  await expect.poll(() => page.evaluate(() => window.NTStore.identityRepairs.detail)).toBeNull();
  await flowShot(7, "after_late_success_ignored");
});

test("panel unmount revokes an in-flight detail failure", async ({page, request}) => {
  const flowShots = path.join(repo, "tmp/screenshots/identity-repair/selection-unmount");
  fs.mkdirSync(flowShots, {recursive: true});
  const flowShot = async (number, label) => page.screenshot({
    path: path.join(flowShots, `${String(number).padStart(3, "0")}_${label}.png`),
    fullPage: true,
  });

  await request.get(base + "/__fixture/reset");
  await page.goto(base, {waitUntil: "networkidle"});
  await flowShot(1, "after_dashboard_load");
  await flowShot(2, "before_health_click");
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await flowShot(3, "after_health_click");
  await page.evaluate(() => {
    window.__identityRepairDetailToasts = [];
    const originalToast = window.NTBus.toast;
    window.NTBus.toast = function (title, body, tone, ttlMs) {
      if (title === "Identity repair detail") window.__identityRepairDetailToasts.push({title, body, tone});
      return originalToast(title, body, tone, ttlMs);
    };
  });

  let releaseDetail;
  const detailRelease = new Promise(resolve => { releaseDetail = resolve; });
  let markDetailStarted;
  const detailStarted = new Promise(resolve => { markDetailStarted = resolve; });
  await page.route("**/api/v1/identity-repairs/42", async route => {
    markDetailStarted();
    await detailRelease;
    await route.abort("failed");
  });
  await flowShot(4, "before_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await detailStarted;
  await flowShot(5, "after_detail_started");
  await flowShot(6, "before_portfolio_click");
  await page.getByText("Portfolio", {exact: true}).first().click();
  await expect(panel).toHaveCount(0);
  await flowShot(7, "after_panel_unmount");
  const failed = page.waitForEvent("requestfailed", req => req.url().endsWith("/api/v1/identity-repairs/42"));
  releaseDetail();
  await failed;
  await page.waitForTimeout(100);
  const toasts = await page.evaluate(() => window.__identityRepairDetailToasts);
  try {
    expect(toasts).toEqual([]);
  } catch (error) {
    await flowShot(9, "error_late_failure_after_unmount");
    throw error;
  }
  await expect.poll(() => page.evaluate(() => window.NTStore.identityRepairs.detail)).toBeNull();
  await flowShot(8, "after_late_failure_ignored");
});

test("list unavailability revokes an in-flight detail success", async ({page, request}) => {
  const flowShots = path.join(repo, "tmp/screenshots/identity-repair/selection-unavailable");
  fs.mkdirSync(flowShots, {recursive: true});
  const flowShot = async (number, label) => page.screenshot({
    path: path.join(flowShots, `${String(number).padStart(3, "0")}_${label}.png`),
    fullPage: true,
  });

  await request.get(base + "/__fixture/reset");
  await page.goto(base, {waitUntil: "networkidle"});
  await flowShot(1, "after_dashboard_load");
  await flowShot(2, "before_health_click");
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await flowShot(3, "after_health_click");

  let releaseDetail;
  const detailRelease = new Promise(resolve => { releaseDetail = resolve; });
  let markDetailStarted;
  const detailStarted = new Promise(resolve => { markDetailStarted = resolve; });
  await page.route("**/api/v1/identity-repairs/42", async route => {
    markDetailStarted();
    await detailRelease;
    await route.continue();
  });
  await flowShot(4, "before_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await detailStarted;
  await flowShot(5, "after_detail_started");

  await page.route("**/api/v1/identity-repairs?*", route => route.abort("failed"));
  await page.evaluate(() => window.NTBus.refreshData());
  await expect(panel.getByRole("alert")).toContainText("Identity-repair capability unavailable");
  await flowShot(6, "after_list_unavailable");
  const oldResponse = page.waitForResponse(response => response.url().endsWith("/api/v1/identity-repairs/42"));
  releaseDetail();
  await oldResponse;
  await expect.poll(() => page.evaluate(() => window.NTStore.identityRepairs.detail)).toBeNull();
  await flowShot(7, "after_late_success_ignored");
});

test("current owned detail failure remains visible to the operator", async ({page, request}) => {
  const flowShots = path.join(repo, "tmp/screenshots/identity-repair/current-detail-failure");
  fs.mkdirSync(flowShots, {recursive: true});
  const flowShot = async (number, label) => page.screenshot({
    path: path.join(flowShots, `${String(number).padStart(3, "0")}_${label}.png`),
    fullPage: true,
  });

  await request.get(base + "/__fixture/reset");
  await page.goto(base, {waitUntil: "networkidle"});
  await flowShot(1, "after_dashboard_load");
  await flowShot(2, "before_health_click");
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await flowShot(3, "after_health_click");
  await page.route("**/api/v1/identity-repairs/42", route => route.abort("failed"));
  await flowShot(4, "before_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await expect(page.getByText("Identity repair detail", {exact: true})).toBeVisible();
  await expect(page.getByText("Failed to fetch", {exact: true})).toBeVisible();
  await expect(row.getByTestId("identity-repair-confirm")).toBeDisabled();
  await flowShot(5, "after_current_failure_toast");
});

test("failed exact evidence invariant keeps queue disabled", async ({page, request}) => {
  const flowShots = path.join(repo, "tmp/screenshots/identity-repair/invariant-failure");
  fs.mkdirSync(flowShots, {recursive: true});
  const flowShot = async (number, label) => page.screenshot({
    path: path.join(flowShots, `${String(number).padStart(3, "0")}_${label}.png`),
    fullPage: true,
  });

  await request.get(base + "/__fixture/reset");
  await page.route("**/api/v1/identity-repairs/42", async route => {
    const response = await route.fetch();
    const payload = await response.json();
    payload.repair.evidence_checks.freshness_validated_at_observation = false;
    await route.fulfill({response, json: payload});
  });
  await page.goto(base, {waitUntil: "networkidle"});
  await flowShot(1, "after_dashboard_load");
  await flowShot(2, "before_health_click");
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await flowShot(3, "after_health_click");
  await flowShot(4, "before_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await expect(panel.getByText("freshness validated at observation", {exact: true})).toBeVisible();
  await expect(panel.getByText("fail", {exact: true})).toBeVisible();
  await expect(row.getByTestId("identity-repair-confirm")).toBeDisabled();
  await flowShot(5, "after_failed_invariant_loaded");
});

test("exact detail ineligibility keeps queue disabled after list race", async ({page, request}) => {
  const flowShots = path.join(repo, "tmp/screenshots/identity-repair/detail-ineligible");
  fs.mkdirSync(flowShots, {recursive: true});
  const flowShot = async (number, label) => page.screenshot({
    path: path.join(flowShots, `${String(number).padStart(3, "0")}_${label}.png`),
    fullPage: true,
  });

  await request.get(base + "/__fixture/reset");
  await page.route("**/api/v1/identity-repairs/42", async route => {
    const response = await route.fetch();
    const payload = await response.json();
    payload.repair.command_eligible = false;
    payload.repair.command_id = 999;
    await route.fulfill({response, json: payload});
  });
  await page.goto(base, {waitUntil: "networkidle"});
  await flowShot(1, "after_dashboard_load");
  await flowShot(2, "before_health_click");
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await flowShot(3, "after_health_click");
  await flowShot(4, "before_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await expect(panel.getByText("freshness validated at observation", {exact: true})).toBeVisible();
  await expect(row.getByTestId("identity-repair-confirm")).toBeDisabled();
  await flowShot(5, "after_ineligible_detail_loaded");
});

test("incomplete immutable detail scope keeps queue disabled", async ({page, request}) => {
  const flowShots = path.join(repo, "tmp/screenshots/identity-repair/incomplete-scope");
  fs.mkdirSync(flowShots, {recursive: true});
  const flowShot = async (number, label) => page.screenshot({
    path: path.join(flowShots, `${String(number).padStart(3, "0")}_${label}.png`),
    fullPage: true,
  });

  await request.get(base + "/__fixture/reset");
  await page.route("**/api/v1/identity-repairs/42", async route => {
    const response = await route.fetch();
    const payload = await response.json();
    delete payload.repair.nt_strategy_id;
    await route.fulfill({response, json: payload});
  });
  await page.goto(base, {waitUntil: "networkidle"});
  await flowShot(1, "after_dashboard_load");
  await flowShot(2, "before_health_click");
  await page.getByText("Health", {exact: true}).first().click();
  const panel = page.getByTestId("identity-repair-panel");
  const row = panel.getByTestId("identity-repair-row-42");
  await flowShot(3, "after_health_click");
  await flowShot(4, "before_review_click");
  await row.getByRole("button", {name: "Review"}).click();
  await expect(panel.getByText("NT StrategyId —", {exact: true})).toBeVisible();
  await expect(row.getByTestId("identity-repair-confirm")).toBeDisabled();
  await flowShot(5, "after_incomplete_scope_loaded");
});

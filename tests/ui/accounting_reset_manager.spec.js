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
      CAPITAL_RESERVATION_MODE: "enforce",
      STRATEGY_ACCOUNTING_DISPLAY_MAX_AGE_SECONDS: "30",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  server.stdout.on("data", chunk => { serverOutput += chunk.toString(); });
  server.stderr.on("data", chunk => { serverOutput += chunk.toString(); });
  await waitForFixture();
});

test.afterAll(() => {
  if (server) server.kill("SIGTERM");
  cleanFixtureContainers();
});

test("operator previews exact Binance baseline then executes one explicit reset", async ({page, request}) => {
  test.setTimeout(120000);
  const shots = path.join(repo, "tmp/screenshots/AccountingReset/preview_and_execute_reset");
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
  try {
    const seeded = await request.post(`${base}/__fixture/accounting/fresh`);
    expect(seeded.ok()).toBeTruthy();

    await page.goto(base, {waitUntil:"networkidle"});
    await shot("after_visit_root");
    await page.getByPlaceholder("Password").fill("db-gate-password");
    await shot("after_fill_password");
    await shot("before_click_button_unlock");
    await page.getByRole("button", {name:"Unlock"}).click();
    await shot("after_click_button_unlock");
    await expect(page.getByText("Health", {exact:true}).first()).toBeVisible();

    await shot("before_click_link_health");
    await page.getByText("Health", {exact:true}).first().click();
    await shot("after_click_link_health");
    const controls = page.getByTestId("accounting-reset-controls");
    await expect(controls).toBeVisible();
    await expect(controls.getByText("HEALTHY", {exact:true})).toBeVisible();

    await shot("before_click_button_preview_accounting_reset");
    await controls.getByRole("button", {name:"Preview accounting reset"}).click();
    await shot("after_click_button_preview_accounting_reset");
    await expect(page.getByText("Fetch signed reset preview", {exact:true})).toBeVisible();
    const resetTarget = page.getByTestId("accounting-reset-target-RESET-COMPAT");
    await expect(resetTarget).toHaveValue("100.000");
    await resetTarget.fill("125.000");
    await shot("after_fill_changed_reset_target");

    await shot("before_click_button_fetch_signed_preview");
    const previewRequestPromise = page.waitForRequest(request =>
      request.method() === "POST" &&
      /\/api\/v1\/accounting\/pools\/[^/]+\/reset\/preview$/.test(new URL(request.url()).pathname)
    );
    await page.getByRole("button", {name:"Fetch signed preview"}).click();
    await shot("after_click_button_fetch_signed_preview");
    const previewRequest = await previewRequestPromise;
    expect(previewRequest.postDataJSON()).toEqual({
      reason: "operator-requested reset",
      targets: [{strategy_id: "RESET-COMPAT", target_realized_wallet: "125.000"}],
    });
    await expect(page.getByText("Execute accounting reset", {exact:true})).toBeVisible();
    await expect(page.getByText(/421\.123456789012345678 USDT/)).toBeVisible();

    await page.getByPlaceholder("RESET").fill("RESET");
    await shot("after_fill_reset_confirmation");
    await shot("before_click_button_execute_reset");
    const resetRequestPromise = page.waitForRequest(request =>
      request.method() === "POST" &&
      /\/api\/v1\/accounting\/pools\/[^/]+\/reset$/.test(new URL(request.url()).pathname)
    );
    const resetResponsePromise = page.waitForResponse(response =>
      response.request().method() === "POST" &&
      /\/api\/v1\/accounting\/pools\/[^/]+\/reset$/.test(new URL(response.url()).pathname)
    );
    await page.getByRole("button", {name:"Execute reset"}).click();
    await shot("after_click_button_execute_reset");
    const resetRequest = await resetRequestPromise;
    expect(resetRequest.postDataJSON()).toMatchObject({
      reason: "operator-requested reset",
      targets: [{strategy_id: "RESET-COMPAT", target_realized_wallet: "125.000"}],
    });
    const resetResponse = await resetResponsePromise;
    expect(resetResponse.ok(), await resetResponse.text()).toBeTruthy();
    await expect(page.getByText("Accounting reset complete", {exact:true})).toBeVisible({timeout:20000});
    await expect(controls.getByText("ACTIVE", {exact:true})).toBeVisible();
    await shot("after_reset_completed");

    await expect(controls.getByRole("button", {name:"Preview accounting reset"})).toBeEnabled();
    await shot("before_click_button_preview_refreshed_accounting_reset");
    await controls.getByRole("button", {name:"Preview accounting reset"}).click();
    await shot("after_click_button_preview_refreshed_accounting_reset");
    await expect(page.getByTestId("accounting-reset-target-RESET-COMPAT")).toHaveValue("125.000");

    const state = await request.get(`${base}/__fixture/accounting-reset-state`);
    expect(await state.json()).toMatchObject({
      preview_state: "SUCCEEDED",
      epoch_state: "ACTIVE",
      entry_authorization_enabled: false,
    });
    expect(fs.readdirSync(shots).filter(name => name.includes("_error_"))).toEqual([]);
  } catch (error) {
    await shot(`error_${String(error.message || "failure").slice(0, 60)}`);
    throw error;
  }
});

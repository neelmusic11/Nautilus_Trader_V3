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
const shots = path.join(
  repo,
  "tmp/screenshots/IdentityRepairDB/restricted_role_operator_flow",
);
let server;
let serverOutput = "";
let port;
let base;
let shotNumber = 0;

function allocatePort() {
  return new Promise((resolve, reject) => {
    const listener = net.createServer();
    listener.once("error", reject);
    listener.listen(0, "127.0.0.1", () => {
      const address = listener.address();
      listener.close(error => {
        if (error) reject(error);
        else resolve(address.port);
      });
    });
  });
}

function waitForFixture() {
  return new Promise((resolve, reject) => {
    const deadline = Date.now() + 120000;
    const probe = () => {
      if (server.exitCode !== null) {
        reject(new Error(`DB fixture exited before readiness:\n${serverOutput}`));
        return;
      }
      const request = http.get(`${base}/__fixture/identity`, response => {
        let body = "";
        response.setEncoding("utf8");
        response.on("data", chunk => { body += chunk; });
        response.on("end", () => {
          try {
            const identity = JSON.parse(body);
            if (identity.fixture_token === fixtureToken) {
              resolve();
              return;
            }
          } catch (_) {
            // The intended fixture is not ready yet.
          }
          if (Date.now() >= deadline) {
            reject(new Error("DB fixture identity did not match"));
          } else {
            setTimeout(probe, 250);
          }
        });
      });
      request.once("error", () => {
        if (Date.now() >= deadline) reject(new Error("DB fixture server did not start"));
        else setTimeout(probe, 250);
      });
      request.setTimeout(1000, () => request.destroy());
    };
    probe();
  });
}

function cleanFixtureContainers() {
  const listed = spawnSync(
    "docker",
    ["container", "ls", "-aq", "--filter", `label=${fixtureLabel}`],
    {encoding: "utf8"},
  );
  const ids = listed.stdout.trim().split(/\s+/).filter(Boolean);
  if (ids.length > 0) {
    spawnSync(
      "docker",
      ["container", "rm", "--force", "--volumes", ...ids],
      {encoding: "utf8"},
    );
  }
}

async function shot(page, label) {
  shotNumber += 1;
  await page.screenshot({
    path: path.join(
      shots,
      `${String(shotNumber).padStart(3, "0")}_${label}.png`,
    ),
    fullPage: true,
  });
}

test.beforeAll(async () => {
  fs.rmSync(shots, {recursive: true, force: true});
  fs.mkdirSync(shots, {recursive: true});
  port = await allocatePort();
  base = `http://127.0.0.1:${port}`;
  server = spawn(
    "python3",
    [path.join(repo, "tests/ui/manager_db_fixture_server.py"), String(port)],
    {
      cwd: repo,
      env: {...process.env, MANAGER_UI_FIXTURE_TOKEN: fixtureToken},
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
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
    if (!stopped && server.exitCode === null) {
      server.kill("SIGKILL");
      await Promise.race([
        exited,
        new Promise(resolve => setTimeout(resolve, 5000)),
      ]);
    }
  }
  cleanFixtureContainers();
});

test("restricted manager role reviews and queues exact versioned intent", async ({page}) => {
  test.setTimeout(60000);
  page.setDefaultTimeout(10000);
  try {
    await page.goto(base, {waitUntil: "networkidle"});
    await shot(page, "after_visit_root");

    await page.getByPlaceholder("Password").fill("db-gate-password");
    await shot(page, "after_fill_password");
    await shot(page, "before_click_sign_in");
    await page.getByRole("button", {name: "Unlock"}).click();
    await expect(page.getByText("Health", {exact: true}).first()).toBeVisible();
    await shot(page, "after_click_sign_in");

    const health = page.getByText("Health", {exact: true}).first();
    await shot(page, "before_click_health");
    await health.click();
    const panel = page.getByTestId("identity-repair-panel");
    await expect(panel).toBeVisible();
    await shot(page, "after_click_health");

    await expect(panel.getByText("AUTO ENQUEUE OFF", {exact: true})).toBeVisible();
    const row = panel.locator('[data-testid^="identity-repair-row-"]').first();
    const review = row.getByRole("button", {name: "Review"});
    await shot(page, "before_click_review");
    await review.click();
    await expect(panel.getByText("Evidence checks", {exact: true})).toBeVisible();
    await expect(panel.getByText("mode source runner_config", {exact: true})).toBeVisible();
    await shot(page, "after_click_review");

    const queue = row.getByTestId("identity-repair-confirm");
    await expect(queue).toBeEnabled();
    await shot(page, "before_click_queue_fresh_proof");
    await queue.click();
    await expect(page.getByText(/This does not mark the position repaired/)).toBeVisible();
    await shot(page, "after_click_queue_fresh_proof");

    const confirmationInput = page.locator('input[placeholder^="REPAIR "]').last();
    const phrase = await confirmationInput.getAttribute("placeholder");
    await confirmationInput.fill(phrase);
    await shot(page, "after_fill_confirmation");

    const confirm = page.getByRole("button", {name: "Queue fresh proof"}).last();
    await shot(page, "before_click_confirm");
    await confirm.click();
    await expect(panel.getByText("Fresh proof queued", {exact: true})).toBeVisible();
    await shot(page, "after_click_confirm");

    const state = await page.evaluate(async () => {
      const response = await fetch("/__fixture/state");
      return response.json();
    });
    expect(state).toEqual({
      manager_role: "identity_repair_manager",
      direct_repair_table_select: false,
      auto_enqueue_enabled: false,
      command_count: 1,
      command_status: "pending",
      command_lifecycle: "queued",
      accounting_role: "accounting_manager",
      accounting_snapshot_select: false,
      accounting_result_function_execute: true,
    });
  } catch (error) {
    await shot(page, "error_restricted_role_operator_flow");
    throw error;
  }
});

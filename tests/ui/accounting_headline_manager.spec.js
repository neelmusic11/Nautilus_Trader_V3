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
            if (JSON.parse(body).fixture_token === fixtureToken) return resolve();
          } catch (_) {}
          if (Date.now() >= deadline) reject(new Error("DB fixture identity did not match"));
          else setTimeout(probe, 250);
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
  if (ids.length) {
    spawnSync("docker", ["container", "rm", "--force", "--volumes", ...ids], {encoding: "utf8"});
  }
}

test.beforeAll(async () => {
  port = await allocatePort();
  base = `http://127.0.0.1:${port}`;
  server = spawn(
    "python3",
    [path.join(repo, "tests/ui/manager_db_fixture_server.py"), String(port)],
    {
      cwd: repo,
      env: {...process.env, MANAGER_UI_FIXTURE_TOKEN: fixtureToken, ACCOUNTING_MODE: "display"},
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
    if (!stopped && server.exitCode === null) server.kill("SIGKILL");
  }
  cleanFixtureContainers();
});

const scenarios = [
  ["fresh", "FRESH", "$421.12"],
  ["stale", "STALE", "—"],
  ["reconstructing", "RECONSTRUCTING", "—"],
  ["missing", "MISSING", "—"],
  ["zero", "FRESH", "$0.00"],
];

for (const [scenario, status, wallet] of scenarios) {
  test(`Binance account headline ${scenario}`, async ({page, request}) => {
    test.setTimeout(90000);
    page.setDefaultTimeout(15000);
    const shots = path.join(repo, "tmp/screenshots/AccountingHeadline", `${scenario}_account_headline`);
    fs.rmSync(shots, {recursive: true, force: true});
    fs.mkdirSync(shots, {recursive: true});
    let shotNumber = 0;
    const shot = async label => {
      shotNumber += 1;
      await page.screenshot({
        path: path.join(shots, `${String(shotNumber).padStart(3, "0")}_${label}.png`),
        fullPage: true,
      });
    };
    try {
      const seeded = await request.post(`${base}/__fixture/accounting/${scenario}`);
      expect(seeded.ok()).toBeTruthy();

      await page.goto(base, {waitUntil: "networkidle"});
      await shot("after_visit_root");

      await page.getByPlaceholder("Password").fill("db-gate-password");
      await shot("after_fill_password");
      await shot("before_click_button_unlock");
      await page.getByRole("button", {name: "Unlock"}).click();
      await expect(page.getByText("Logs & Reports", {exact: true}).first()).toBeVisible();
      await shot("after_click_button_unlock");

      const logs = page.getByText("Logs & Reports", {exact: true}).first();
      await shot("before_click_link_logs_reports");
      await logs.click();
      await expect(page.getByText("Live logs", {exact: true})).toBeVisible();
      await shot("after_click_link_logs_reports");

      const account = page.getByRole("button", {name: "Account", exact: true});
      await shot("before_click_button_account");
      await account.click();
      const authority = page.getByTestId("account-authority-state");
      await expect(authority.getByText(status, {exact: true})).toBeVisible();
      await expect(page.getByTestId("account-wallet-balance").getByText(wallet, {exact: true})).toBeVisible();
      if (scenario === "fresh") {
        await expect.poll(() => page.evaluate(() => ({
          wallet: NTStore.account.total,
          margin: NTStore.account.marginBalance,
          available: NTStore.account.free,
          unrealized: NTStore.account.unrealizedPnl,
        }))).toEqual({
          wallet: "421.123456789012345678",
          margin: "425.987654321098765432",
          available: "389.250000000000000001",
          unrealized: "4.500000000000000001",
        });
      }
      await shot("after_click_button_account");
      expect(fs.readdirSync(shots).filter(name => name.includes("_error_"))).toEqual([]);
    } catch (error) {
      await shot(`error_${String(error.message || "failure").replace(/[^A-Za-z0-9_-]+/g, "_").slice(0, 60)}`);
      throw error;
    }
  });
}

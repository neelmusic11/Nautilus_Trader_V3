module.exports = {
  testDir: __dirname,
  testMatch: ["identity_repair*_manager.spec.js", "accounting_*.spec.js", "v4_dashboard.spec.js"],
  timeout: 30000,
  fullyParallel: false,
  workers: 1,
  reporter: "line",
  use: {
    browserName: "chromium",
    channel: "chrome",
    headless: true,
    viewport: {width: 1440, height: 1000},
    colorScheme: "dark",
  },
};

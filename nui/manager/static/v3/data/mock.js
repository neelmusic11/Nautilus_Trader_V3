// Mock data for the Nautilus Trader UI prototype.
// All numbers are synthesized but consistent across screens.

window.MOCK = (() => {
  const now = Date.now();

  // ----- Strategies (matches repo: S6 / S1 / S1v1.2 / S11 / S7) -----
  const strategies = [
    {
      id: "s6",
      code: "S6",
      name: "AdaptiveTrend V11 HO",
      venue: "Binance",
      mode: "Demo",
      container: "at-v11-ho-binance-demo",
      status: "running",
      uptimeHrs: 412,
      memMb: 1024,
      cpuPct: 14,
      equity: 29529.12,
      initEquity: 10000,
      peakEquity: 30210.44,
      pnlToday: 428.71,
      pnlTodayPct: 1.47,
      pnlRealisedToday: 210.44,
      pnlUnrealised: 218.27,
      pnl7d: 1842.30,
      pnl7dPct: 6.65,
      pnlMtd: 3210.11,
      sharpe: 0.931,
      mdd: -15.94,
      calmar: 1.222,
      trades: 420,
      openPositions: 8,
      maxLong: 10,
      maxShort: 5,
      lastSignal: now - 1000 * 60 * 11,
      description: "Momentum + regime + CWM carry gate. Top-K long / bottom-K short, 6h bars.",
      color: "emerald",
    },
    {
      id: "s1",
      code: "S1",
      name: "VisionDonchian V1C",
      venue: "Binance",
      mode: "Demo",
      container: "s1-vd-binance-demo",
      status: "running",
      uptimeHrs: 389,
      memMb: 1536,
      cpuPct: 22,
      equity: 12840.55,
      initEquity: 10000,
      peakEquity: 13102.90,
      pnlToday: -88.14,
      pnlTodayPct: -0.68,
      pnlRealisedToday: -49.00,
      pnlUnrealised: -39.14,
      pnl7d: 312.77,
      pnl7dPct: 2.49,
      pnlMtd: 840.11,
      sharpe: 1.12,
      mdd: -9.22,
      calmar: 1.44,
      trades: 142,
      openPositions: 3,
      maxLong: 6,
      maxShort: 4,
      lastSignal: now - 1000 * 60 * 27,
      description: "Donchian breakout + vision filter, directional (long-only V1C).",
      color: "sky",
    },
    {
      id: "s1v12",
      code: "S1·v1.2",
      name: "VisionDonchian Bidir",
      venue: "Binance",
      mode: "Demo",
      container: "s1-vd-v12-bidir-binance-demo",
      status: "running",
      uptimeHrs: 389,
      memMb: 1536,
      cpuPct: 19,
      equity: 11420.88,
      initEquity: 10000,
      peakEquity: 11890.04,
      pnlToday: 124.44,
      pnlTodayPct: 1.10,
      pnlRealisedToday: 71.04,
      pnlUnrealised: 53.40,
      pnl7d: 410.02,
      pnl7dPct: 3.72,
      pnlMtd: 910.40,
      sharpe: 1.08,
      mdd: -11.10,
      calmar: 1.02,
      trades: 98,
      openPositions: 4,
      maxLong: 5,
      maxShort: 5,
      lastSignal: now - 1000 * 60 * 4,
      description: "Bidirectional Donchian with asymmetric stops. Market regime aware.",
      color: "violet",
    },
    {
      id: "s11",
      code: "S11",
      name: "ns4dca CTL",
      venue: "Binance Spot",
      mode: "Demo",
      container: "ns4dca-ctl-binance-demo",
      status: "stopped_entries",
      uptimeHrs: 412,
      memMb: 2048,
      cpuPct: 31,
      equity: 18240.22,
      initEquity: 15000,
      peakEquity: 18990.15,
      pnlToday: 0,
      pnlTodayPct: 0,
      pnlRealisedToday: 0,
      pnlUnrealised: 504.04,
      pnl7d: 240.18,
      pnl7dPct: 1.33,
      pnlMtd: 1104.00,
      sharpe: 0.88,
      mdd: -12.40,
      calmar: 0.79,
      trades: 302,
      openPositions: 6,
      maxLong: 12,
      maxShort: 0,
      lastSignal: now - 1000 * 60 * 62,
      description: "Spot DCA, CTL variant. Entries paused by operator at 08:12.",
      color: "amber",
    },
    {
      id: "s7",
      code: "S7",
      name: "FundingCarry P1",
      venue: "Binance",
      mode: "Dry-run",
      container: "fra-cnc-p1-dry",
      status: "paper",
      uptimeHrs: 210,
      memMb: 768,
      cpuPct: 8,
      equity: 10420.11,
      initEquity: 10000,
      peakEquity: 10482.00,
      pnlToday: 14.22,
      pnlTodayPct: 0.14,
      pnlRealisedToday: 10.22,
      pnlUnrealised: 44.00,
      pnl7d: 88.70,
      pnl7dPct: 0.86,
      pnlMtd: 312.40,
      sharpe: 8.16,
      mdd: -0.75,
      calmar: 29.31,
      trades: 1275,
      openPositions: 2,
      maxLong: 16,
      maxShort: 16,
      lastSignal: now - 1000 * 60 * 3,
      description: "Cash-and-carry funding arb. 16 assets, binary size, Phase 1.",
      color: "teal",
    },
  ];

  // ----- Failed entries needing retry (these are attempts that errored) -----
  const failedEntries = [
    { id: "err-1", strat: "S6",  sym: "ATOMUSDT", side: "buy",  qty: 95, px: 8.12,  t: now - 1000 * 60 * 2,  err: "INSUFFICIENT_MARGIN", hint: "Account margin buffer below stake requirement. Retry with reduced size or skip.", leg: 1 },
    { id: "err-2", strat: "S7",  sym: "ADA c&c",  side: "spot-leg", qty: 600, px: 0.42, t: now - 1000 * 60 * 7,  err: "SPOT_LEG_TIMEOUT", hint: "Perp leg filled, spot leg timed out. Retry spot leg now or abort and close perp.", leg: 2 },
    { id: "err-3", strat: "S1",  sym: "INJUSDT",  side: "buy",  qty: 26, px: 28.4,  t: now - 1000 * 60 * 19, err: "EXCHANGE_RATE_LIMIT", hint: "-1003 from Binance. Relay suggested 30s backoff.", leg: 1 },
  ];

  // ----- Open positions (across strategies) -----
  // Fields: sym, strat, dir, qty, entry, ltp (live ticker price), pnl (abs $), pnlPct,
  //         stop (SL px or null), atr (Wilder 14 in quote units), liq (liquidation px or null for spot),
  //         recon ("confirmed"|"pending"|"conflict"|"unmanaged"), tif, age
  const positions = [
    { sym: "BTCUSDT",  strat: "S6", dir: "long",  qty: 0.184, entry: 67410, ltp: 68120,  pnl: 130.56, pnlPct: 1.05,  stop: 65800,  atr: 612.40, liq: 52310,  recon: "confirmed", tif: "GTC", age: "2d 14h" },
    { sym: "ETHUSDT",  strat: "S6", dir: "long",  qty: 2.81,  entry: 3420,  ltp: 3468,   pnl: 134.88, pnlPct: 1.40,  stop: 3280,   atr: 48.20,  liq: 2740,   recon: "confirmed", tif: "GTC", age: "3d 01h" },
    { sym: "SOLUSDT",  strat: "S6", dir: "long",  qty: 42.1,  entry: 148.20,ltp: 152.14, pnl: 165.87, pnlPct: 2.66,  stop: 140.50, atr: 3.12,   liq: 118.90, recon: "confirmed", tif: "GTC", age: "1d 06h" },
    { sym: "LINKUSDT", strat: "S6", dir: "long",  qty: 180.0, entry: 14.80, ltp: 14.42,  pnl: -68.40, pnlPct: -2.57, stop: 13.90,  atr: 0.32,   liq: 11.60,  recon: "pending",   tif: "GTC", age: "0d 18h" },
    { sym: "DOGEUSDT", strat: "S6", dir: "short", qty: 12000, entry: 0.152, ltp: 0.149,  pnl: 36.00,  pnlPct: 1.97,  stop: 0.161,  atr: 0.0021, liq: 0.181,  recon: "confirmed", tif: "GTC", age: "2d 09h" },
    { sym: "AVAXUSDT", strat: "S6", dir: "short", qty: 38.0,  entry: 41.20, ltp: 40.88,  pnl: 12.16,  pnlPct: 0.77,  stop: 43.40,  atr: 0.78,   liq: 48.10,  recon: "confirmed", tif: "GTC", age: "1d 11h" },
    { sym: "TRXUSDT",  strat: "S6", dir: "long",  qty: 6200,  entry: 0.124, ltp: 0.125,  pnl: 6.20,   pnlPct: 0.80,  stop: 0.118,  atr: 0.0014, liq: 0.098,  recon: "confirmed", tif: "GTC", age: "4d 02h" },
    { sym: "XRPUSDT",  strat: "S6", dir: "long",  qty: 980,   entry: 0.61,  ltp: 0.618,  pnl: 7.84,   pnlPct: 1.31,  stop: 0.58,   atr: 0.008,  liq: 0.492,  recon: "confirmed", tif: "GTC", age: "0d 09h" },

    { sym: "BTCUSDT",  strat: "S1", dir: "long",  qty: 0.08,  entry: 67820, ltp: 68120,  pnl: 24.00,  pnlPct: 0.44,  stop: 66100,  atr: 612.40, liq: 54200,  recon: "confirmed", tif: "GTC", age: "0d 22h" },
    { sym: "ARBUSDT",  strat: "S1", dir: "long",  qty: 1200,  entry: 0.88,  ltp: 0.904,  pnl: 28.80,  pnlPct: 2.72,  stop: 0.82,   atr: 0.018,  liq: 0.704,  recon: "confirmed", tif: "GTC", age: "1d 03h" },
    { sym: "INJUSDT",  strat: "S1", dir: "long",  qty: 26,    entry: 28.4,  ltp: 27.9,   pnl: -13.00, pnlPct: -1.76, stop: 26.8,   atr: 0.62,   liq: 22.70,  recon: "conflict",  tif: "GTC", age: "0d 14h" },

    { sym: "ETHUSDT",  strat: "S1·v1.2", dir: "short", qty: 0.6,  entry: 3480,  ltp: 3468,   pnl: 7.20,  pnlPct: 0.34, stop: 3540,   atr: 48.20, liq: 4060, recon: "confirmed", tif: "GTC", age: "0d 05h" },
    { sym: "SOLUSDT",  strat: "S1·v1.2", dir: "long",  qty: 12.0, entry: 149.0, ltp: 152.14, pnl: 37.68, pnlPct: 2.11, stop: 142.0,  atr: 3.12,  liq: 119.20, recon: "confirmed", tif: "GTC", age: "0d 11h" },
    { sym: "LTCUSDT",  strat: "S1·v1.2", dir: "long",  qty: 6.0,  entry: 72.10, ltp: 73.02,  pnl: 5.52,  pnlPct: 1.28, stop: 69.40,  atr: 1.14,  liq: 57.80,  recon: "confirmed", tif: "GTC", age: "0d 19h" },
    { sym: "BNBUSDT",  strat: "S1·v1.2", dir: "short", qty: 0.9,  entry: 612,   ltp: 608,    pnl: 3.60,  pnlPct: 0.65, stop: 626,    atr: 8.20,  liq: 718, recon: "confirmed", tif: "GTC", age: "0d 04h" },

    { sym: "BTC-spot",   strat: "S11", dir: "long", qty: 0.06, entry: 66100, ltp: 68120, pnl: 121.20, pnlPct: 3.05,  stop: null, atr: 612.40, liq: null, recon: "confirmed", tif: "—", age: "14d" },
    { sym: "ETH-spot",   strat: "S11", dir: "long", qty: 1.2,  entry: 3280,  ltp: 3468,  pnl: 225.60, pnlPct: 5.73,  stop: null, atr: 48.20,  liq: null, recon: "confirmed", tif: "—", age: "18d" },
    { sym: "SOL-spot",   strat: "S11", dir: "long", qty: 8.0,  entry: 135,   ltp: 152.14,pnl: 137.12, pnlPct: 12.70, stop: null, atr: 3.12,   liq: null, recon: "confirmed", tif: "—", age: "22d" },
    { sym: "MATIC-spot", strat: "S11", dir: "long", qty: 800,  entry: 0.72,  ltp: 0.70,  pnl: -16.00, pnlPct: -2.78, stop: null, atr: 0.018,  liq: null, recon: "unmanaged", tif: "—", age: "11d" },
    { sym: "AVAX-spot",  strat: "S11", dir: "long", qty: 14,   entry: 39.2,  ltp: 40.88, pnl: 23.52,  pnlPct: 4.29,  stop: null, atr: 0.78,   liq: null, recon: "confirmed", tif: "—", age: "9d" },
    { sym: "DOT-spot",   strat: "S11", dir: "long", qty: 90,   entry: 6.90,  ltp: 7.04,  pnl: 12.60,  pnlPct: 2.03,  stop: null, atr: 0.14,   liq: null, recon: "confirmed", tif: "—", age: "16d" },

    { sym: "BTC c&c",  strat: "S7", dir: "long", qty: 0.04, entry: 67200, ltp: 68120, pnl: 36.80, pnlPct: 1.37, stop: null, atr: 612.40, liq: null, recon: "confirmed", tif: "—", age: "0d 08h" },
    { sym: "XRP c&c",  strat: "S7", dir: "long", qty: 400,  entry: 0.60,  ltp: 0.618, pnl: 7.20,  pnlPct: 3.00, stop: null, atr: 0.008,  liq: null, recon: "pending",   tif: "—", age: "0d 14h" },
  ];

  // ----- Regime (4-state BTC classifier) -----
  const regime = {
    state: "A",
    stateLabel: "Bull + Stable",
    btcPrice: 68120.44,
    btcSma200: 62400.12,
    atrRank: 0.28,
    volThreshold: 0.40,
    longMult: 1.0,
    shortMult: 1.0,
    asOf: now - 1000 * 60 * 2,
    history: [
      { t: 0, state: "C" }, { t: 1, state: "C" }, { t: 2, state: "D" },
      { t: 3, state: "C" }, { t: 4, state: "C" }, { t: 5, state: "A" },
      { t: 6, state: "A" }, { t: 7, state: "B" }, { t: 8, state: "A" },
      { t: 9, state: "A" }, { t: 10, state: "A" }, { t: 11, state: "A" },
    ],
  };

  // ----- Equity curve (aggregate + per-strategy) 120 points, ~daily -----
  function genCurve(start, drift, vol, steps = 120) {
    const out = [];
    let v = start;
    for (let i = 0; i < steps; i++) {
      v = v * (1 + drift + (Math.sin(i * 0.3) + Math.cos(i * 0.17)) * vol * 0.3 + (Math.random() - 0.5) * vol);
      out.push(Math.max(v, start * 0.7));
    }
    return out;
  }
  const equity = {
    aggregate: genCurve(55000, 0.0018, 0.012),
    s6: genCurve(10000, 0.0026, 0.014),
    s1: genCurve(10000, 0.0012, 0.018),
    s1v12: genCurve(10000, 0.0008, 0.020),
    s11: genCurve(15000, 0.0014, 0.010),
    s7: genCurve(10000, 0.0005, 0.003),
  };

  // ----- Health / containers -----
  const containers = [
    { name: "at-v11-ho-binance-demo",   status: "healthy", cpu: 14, mem: 68, uptime: "17d 4h", img: "nautilus-runner:latest" },
    { name: "s1-vd-binance-demo",        status: "healthy", cpu: 22, mem: 71, uptime: "16d 5h", img: "nautilus-runner:latest" },
    { name: "s1-vd-v12-bidir-binance-demo", status: "healthy", cpu: 19, mem: 64, uptime: "16d 5h", img: "nautilus-runner:latest" },
    { name: "ns4dca-ctl-binance-demo",   status: "degraded", cpu: 31, mem: 82, uptime: "17d 4h", img: "nautilus-runner:latest" },
    { name: "fra-cnc-p1-dry",            status: "healthy", cpu: 8,  mem: 42, uptime: "8d 18h", img: "nautilus-runner:latest" },
    { name: "at-binance-data-updater",   status: "healthy", cpu: 4,  mem: 28, uptime: "17d 4h", img: "nautilus-data:latest" },
    { name: "nautilus-manager",          status: "healthy", cpu: 3,  mem: 31, uptime: "17d 4h", img: "nautilus-ui:v2.4" },
    { name: "nautilus-postgres",         status: "healthy", cpu: 6,  mem: 56, uptime: "21d 2h", img: "postgres:16" },
    { name: "nautilus-redis",            status: "healthy", cpu: 2,  mem: 18, uptime: "21d 2h", img: "redis:7" },
    { name: "nautilus-telegram-relay",   status: "healthy", cpu: 1,  mem: 12, uptime: "8d 12h", img: "nautilus-relay:latest" },
  ];

  // ----- Runbooks -----
  const runbooks = [
    { code: "RB-01", title: "Container restart loop", rto: "< 5 min", severity: "high" },
    { code: "RB-02", title: "Container unhealthy", rto: "< 3 min", severity: "high" },
    { code: "RB-03", title: "Stuck order (pending > 2h)", rto: "< 10 min", severity: "med" },
    { code: "RB-04", title: "Stale data (OHLCV/funding > 2h)", rto: "< 15 min", severity: "med" },
    { code: "RB-05", title: "Drawdown alert", rto: "< 5 min", severity: "high" },
    { code: "RB-06", title: "Funding rate spike", rto: "< 10 min", severity: "med" },
    { code: "RB-07", title: "Calibration failed", rto: "< 15 min", severity: "low" },
    { code: "RB-08", title: "Circuit breaker active", rto: "< 5 min", severity: "high" },
    { code: "RB-09", title: "Slippage anomaly (> 2%)", rto: "< 20 min", severity: "med" },
  ];

  // ----- Telegram log -----
  const telegram = [
    { t: now - 1000 * 30, dir: "in", from: "operator", text: "/status", kind: "cmd" },
    { t: now - 1000 * 28, dir: "out", from: "bot", text: "4 strategies running · agg PnL +$478.33 (today) · regime A", kind: "reply" },
    { t: now - 1000 * 60 * 5, dir: "in", from: "operator", text: "/positions", kind: "cmd" },
    { t: now - 1000 * 60 * 5 + 800, dir: "out", from: "bot", text: "23 open positions across S6/S1/S1·v1.2/S11/S7. See details…", kind: "reply" },
    { t: now - 1000 * 60 * 32, dir: "out", from: "bot", text: "ALERT: S11 funding spike on SOLUSDT (8h rate +0.12%). Runbook: RB-06", kind: "alert" },
    { t: now - 1000 * 60 * 54, dir: "in", from: "operator", text: "/stop_entries s11", kind: "cmd" },
    { t: now - 1000 * 60 * 53, dir: "out", from: "bot", text: "Confirm: pause entries for S11? [Yes] [No]", kind: "confirm" },
    { t: now - 1000 * 60 * 52, dir: "in", from: "operator", text: "Yes", kind: "cmd" },
    { t: now - 1000 * 60 * 52 + 400, dir: "out", from: "bot", text: "✓ Entries paused for S11. Cooldown: 1h.", kind: "reply" },
    { t: now - 1000 * 60 * 120, dir: "out", from: "bot", text: "Heartbeat OK · 4 containers healthy · 1 degraded", kind: "info" },
    { t: now - 1000 * 60 * 180, dir: "in", from: "operator", text: "/pnl 7d", kind: "cmd" },
    { t: now - 1000 * 60 * 180 + 500, dir: "out", from: "bot", text: "7d PnL · S6 +$1,842 · S1 +$312 · S1·v1.2 +$410 · S11 +$240 · S7 +$88", kind: "reply" },
  ];

  // ----- Data freshness -----
  const datafeeds = [
    { feed: "OHLCV 6h · Binance", lastFetch: now - 1000 * 60 * 37, interval: "6h", rows: 704, status: "fresh" },
    { feed: "Funding rates 8h",   lastFetch: now - 1000 * 60 * 22, interval: "8h", rows: 246, status: "fresh" },
    { feed: "Market caps · CoinGecko", lastFetch: now - 1000 * 60 * 60 * 5, interval: "24h", rows: 750, status: "fresh" },
    { feed: "Market caps · CMC",  lastFetch: now - 1000 * 60 * 60 * 7, interval: "24h", rows: 210, status: "fresh" },
    { feed: "BTC regime snapshot", lastFetch: now - 1000 * 60 * 2,  interval: "6h", rows: 1, status: "fresh" },
  ];

  // ----- Audit / fills -----
  const fills = [
    { t: now - 1000 * 60 * 3,  strat: "S7", sym: "BTC c&c",  side: "buy-spot/sell-perp", px: 67200, qty: 0.04, fee: 0.054, kind: "entry" },
    { t: now - 1000 * 60 * 11, strat: "S6", sym: "XRPUSDT",  side: "buy",  px: 0.61,  qty: 980,   fee: 0.003, kind: "entry" },
    { t: now - 1000 * 60 * 27, strat: "S1", sym: "INJUSDT",  side: "buy",  px: 28.4,  qty: 26,    fee: 0.074, kind: "entry" },
    { t: now - 1000 * 60 * 48, strat: "S6", sym: "AVAXUSDT", side: "sell", px: 41.2,  qty: 38,    fee: 0.157, kind: "entry" },
    { t: now - 1000 * 60 * 62, strat: "S11",sym: "SOL-spot", side: "buy",  px: 135,   qty: 8,     fee: 1.080, kind: "entry" },
    { t: now - 1000 * 60 * 74, strat: "S6", sym: "LINKUSDT", side: "buy",  px: 14.8,  qty: 180,   fee: 0.666, kind: "entry" },
    { t: now - 1000 * 60 * 92, strat: "S6", sym: "SOLUSDT",  side: "buy",  px: 148.2, qty: 42.1,  fee: 2.497, kind: "entry" },
    { t: now - 1000 * 60 * 110,strat: "S1", sym: "ARBUSDT",  side: "buy",  px: 0.88,  qty: 1200,  fee: 0.042, kind: "entry" },
    { t: now - 1000 * 60 * 140,strat: "S6", sym: "MATICUSDT",side: "sell", px: 0.78,  qty: 1500,  fee: 0.058, kind: "exit" },
    { t: now - 1000 * 60 * 180,strat: "S6", sym: "TRXUSDT",  side: "buy",  px: 0.124, qty: 6200,  fee: 0.029, kind: "entry" },
    { t: now - 1000 * 60 * 240,strat: "S11",sym: "DOT-spot", side: "buy",  px: 6.90,  qty: 90,    fee: 0.310, kind: "entry" },
    { t: now - 1000 * 60 * 300,strat: "S6", sym: "NEARUSDT", side: "sell", px: 5.21,  qty: 80,    fee: 0.104, kind: "stop" },
  ];

  // ----- Config / risk params (editable) -----
  const config = [
    { key: "max_long_trades",   value: 10,   type: "int",   scope: "S6", bounds: "1–20" },
    { key: "max_short_trades",  value: 5,    type: "int",   scope: "S6", bounds: "0–10" },
    { key: "stake_fraction",    value: 0.05, type: "float", scope: "global", bounds: "0.01–0.20" },
    { key: "max_drawdown_halt", value: -0.15,type: "float", scope: "global", bounds: "-0.30 to -0.05" },
    { key: "min_vol_usdt_6h",   value: 5_000_000, type: "int", scope: "S6", bounds: ">= 1M" },
    { key: "alpha_floor",       value: 2.5,  type: "float", scope: "S6", bounds: "1.0–5.0" },
    { key: "carry_lo",          value: 0.4,  type: "float", scope: "S6", bounds: "0–1" },
    { key: "carry_hi",          value: 0.8,  type: "float", scope: "S6", bounds: "0–1" },
    { key: "market_direction",  value: "even", type: "enum", scope: "global", bounds: "bullish|bearish|neutral|even" },
  ];

  // ----- Alerts -----
  const alerts = [
    { t: now - 1000 * 60 * 32,  level: "warn", title: "Funding spike on SOLUSDT", body: "8h rate 0.12% exceeds 0.08% band. Runbook RB-06.", strat: "S11" },
    { t: now - 1000 * 60 * 180, level: "info", title: "Heartbeat OK",             body: "All 10 containers reporting. 1 degraded.", strat: null },
    { t: now - 1000 * 60 * 420, level: "warn", title: "ns4dca-ctl memory 82%",    body: "Container ns4dca-ctl-binance-demo approaching mem_limit.", strat: "S11" },
    { t: now - 1000 * 60 * 60*6, level: "info", title: "Daily data refresh complete", body: "OHLCV, funding, mcap all updated. 750 symbols tracked.", strat: null },
  ];

  // ----- Ticker (live) -----
  const ticker = [
    { sym: "BTC",  px: 68120.44, dPct: +0.82 },
    { sym: "ETH",  px: 3468.10,  dPct: +1.12 },
    { sym: "SOL",  px: 152.14,   dPct: +2.66 },
    { sym: "BNB",  px: 608.20,   dPct: -0.32 },
    { sym: "XRP",  px: 0.6181,   dPct: +1.31 },
    { sym: "DOGE", px: 0.1490,   dPct: -1.97 },
    { sym: "AVAX", px: 40.88,    dPct: -0.78 },
    { sym: "LINK", px: 14.42,    dPct: -2.57 },
    { sym: "ARB",  px: 0.904,    dPct: +2.72 },
    { sym: "MATIC",px: 0.70,     dPct: -2.78 },
    { sym: "DOT",  px: 7.04,     dPct: +2.03 },
    { sym: "LTC",  px: 73.02,    dPct: +1.28 },
    { sym: "INJ",  px: 27.9,     dPct: -1.76 },
    { sym: "NEAR", px: 5.21,     dPct: -0.14 },
  ];

  // ----- Per-strategy heartbeat & reconciliation state -----
  // (heartbeatAgoS < 30 green, 30-60 amber, > 60 red)
  const strategyHealth = {
    s6:    { heartbeatAgoS: 12, reconcile: { state: "clean",    lastRunS: 42, confirmed: 8, pending: 0, conflict: 0, unmanaged: 0 } },
    s1:    { heartbeatAgoS: 18, reconcile: { state: "conflict", lastRunS: 52, confirmed: 2, pending: 0, conflict: 1, unmanaged: 0 } },
    s1v12: { heartbeatAgoS: 8,  reconcile: { state: "clean",    lastRunS: 30, confirmed: 4, pending: 0, conflict: 0, unmanaged: 0 } },
    s11:   { heartbeatAgoS: 48, reconcile: { state: "drift",    lastRunS: 62, confirmed: 5, pending: 0, conflict: 0, unmanaged: 1 } },
    s7:    { heartbeatAgoS: 110,reconcile: { state: "pending",  lastRunS: 600,confirmed: 1, pending: 1, conflict: 0, unmanaged: 0 } },
  };
  strategies.forEach(s => Object.assign(s, strategyHealth[s.id] || {}));

  // ----- Risk engine state (per-strategy limits + utilisation) -----
  const riskEngine = {
    perStrategy: [
      { strat: "S6",       maxNotional: 50000, curNotional: 32400, maxPosSize: 10, curPosSize: 8, maxOrdersMin: 12, curOrdersMin: 4,  circuit: "normal", haltThresh: -0.25, drawdownPct: -0.022 },
      { strat: "S1",       maxNotional: 20000, curNotional: 8200,  maxPosSize: 6,  curPosSize: 3, maxOrdersMin: 8,  curOrdersMin: 2,  circuit: "normal", haltThresh: -0.25, drawdownPct: -0.020 },
      { strat: "S1·v1.2",  maxNotional: 20000, curNotional: 15700, maxPosSize: 5,  curPosSize: 4, maxOrdersMin: 8,  curOrdersMin: 6,  circuit: "normal", haltThresh: -0.25, drawdownPct: -0.039 },
      { strat: "S11",      maxNotional: 40000, curNotional: 36200, maxPosSize: 12, curPosSize: 6, maxOrdersMin: 6,  curOrdersMin: 5,  circuit: "armed",  haltThresh: -0.25, drawdownPct: -0.039 },
      { strat: "S7",       maxNotional: 30000, curNotional: 2800,  maxPosSize: 16, curPosSize: 2, maxOrdersMin: 20, curOrdersMin: 1,  circuit: "normal", haltThresh: -0.10, drawdownPct: -0.006 },
    ],
    rejections: [
      { t: now - 1000 * 60 * 3,   strat: "S6",  sym: "ATOMUSDT", reason: "NOTIONAL_CAP",    detail: "$6,120 > $5,000 per-order cap" },
      { t: now - 1000 * 60 * 8,   strat: "S11", sym: "SOL-spot", reason: "MAX_POS_SIZE",    detail: "position 7 of 12 · within limit (retry)" },
      { t: now - 1000 * 60 * 14,  strat: "S1",  sym: "INJUSDT",  reason: "RATE_LIMIT",      detail: "Binance -1003 · 30s backoff" },
      { t: now - 1000 * 60 * 22,  strat: "S6",  sym: "DOGEUSDT", reason: "STALE_QUOTE",     detail: "bid/ask age 2.1s > 1.5s threshold" },
      { t: now - 1000 * 60 * 41,  strat: "S11", sym: "BTC-spot", reason: "INSUFFICIENT_BAL",detail: "free USDT 412 < required 1,840" },
      { t: now - 1000 * 60 * 70,  strat: "S6",  sym: "LINKUSDT", reason: "CIRCUIT_BREAKER", detail: "drawdown -12.3% ≥ halt threshold" },
      { t: now - 1000 * 60 * 84,  strat: "S1",  sym: "ARBUSDT",  reason: "NOTIONAL_CAP",    detail: "$5,240 > $5,000 per-order cap" },
      { t: now - 1000 * 60 * 120, strat: "S7",  sym: "XRP c&c",  reason: "SPOT_LEG_TIMEOUT",detail: "perp filled · spot 6s timeout" },
      { t: now - 1000 * 60 * 180, strat: "S6",  sym: "NEARUSDT", reason: "MIN_NOTIONAL",    detail: "$4.20 < exchange min $5.00" },
      { t: now - 1000 * 60 * 240, strat: "S11", sym: "MATIC-spot",reason:"PAIR_LOCKED",     detail: "locked until 14:20 by drawdown guard" },
    ],
  };

  // ----- System health (NT core, DB, Binance WS, SSE) -----
  const systemHealth = {
    ntCore:     { state: "running",  detail: "NUIBridgeActor · MessageBus 30s heartbeat · 42.1 msg/s" },
    pg:         { state: "running",  detail: "connections 18/100 · last write 0.4s ago",           lastWriteS: 0 },
    sqlite:     { state: "running",  detail: "nui_manager.db · last write 1.2s ago",               lastWriteS: 1 },
    binanceWS:  { state: "running",  detail: "fstream.binance.com · 1 reconnect in last 1h",       reconnects: 1 },
    binanceREST:{ state: "running",  detail: "weight 184/2400 · 30ms p50" },
    sse:        { state: "running",  detail: "3 clients connected · 4.2 evt/s",                    clients: 3 },
    recon:      { state: "clean",    detail: "all 5 strategies · 23 verified · 0 drift",           lastRunS: 42, symbolsChecked: 23, conflicts: 0 },
    manager:    { state: "running",  detail: "uptime 17d 4h · v2.4" },
  };

  const manager = {
    killSwitch: false,
    staleHeartbeats: [
      { strat: "S7", ageS: 110 },
    ],
  };

  const aggEquity = strategies.reduce((a, s) => a + s.equity, 0);
  const aggPnlToday = strategies.reduce((a, s) => a + s.pnlToday, 0);
  const aggPnl7d = strategies.reduce((a, s) => a + s.pnl7d, 0);
  const aggOpenPos = positions.length;

  return {
    strategies, positions, failedEntries, regime, equity, containers,
    runbooks, telegram, datafeeds, fills, config, alerts, ticker,
    riskEngine, systemHealth, manager,
    summary: { aggEquity, aggPnlToday, aggPnl7d, aggOpenPos }
  };
})();

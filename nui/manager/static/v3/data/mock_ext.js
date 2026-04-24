// Extended mock data: fills into window.MOCK with new fields aligned to the
// backend audit (Appendix B). Must load AFTER data/mock.js.
(() => {
  const M = window.MOCK;
  const now = Date.now();

  // ---------- Order events (state-transition stream per-order) ----------
  // Matches schema from `order_events` table. One logical order may span many rows.
  M.orderEvents = [
    { t: now -  60*1000, orderId:"b-9812-4412", strat:"S6",  sym:"XRPUSDT", side:"buy",  type:"market", state:"FILLED",    qty:980, px:0.618,  filled:980, avg:0.6181, fee:0.003 },
    { t: now -  70*1000, orderId:"b-9812-4412", strat:"S6",  sym:"XRPUSDT", side:"buy",  type:"market", state:"ACCEPTED",  qty:980, px:null,   filled:0,   avg:null,   fee:0 },
    { t: now - 180*1000, orderId:"b-9811-2212", strat:"S1",  sym:"INJUSDT", side:"buy",  type:"limit",  state:"FILLED",    qty:26,  px:28.4,   filled:26,  avg:28.39,  fee:0.074 },
    { t: now - 220*1000, orderId:"b-9811-2212", strat:"S1",  sym:"INJUSDT", side:"buy",  type:"limit",  state:"PARTIAL",   qty:26,  px:28.4,   filled:14,  avg:28.38,  fee:0.040 },
    { t: now - 260*1000, orderId:"b-9811-2212", strat:"S1",  sym:"INJUSDT", side:"buy",  type:"limit",  state:"ACCEPTED",  qty:26,  px:28.4,   filled:0,   avg:null,   fee:0 },
    { t: now - 260*1000, orderId:"b-9811-2212", strat:"S1",  sym:"INJUSDT", side:"buy",  type:"limit",  state:"SUBMITTED", qty:26,  px:28.4,   filled:0,   avg:null,   fee:0 },
    { t: now - 420*1000, orderId:"b-9810-9001", strat:"S11", sym:"SOL-spot",side:"buy",  type:"market", state:"FILLED",    qty:8,   px:135,    filled:8,   avg:135.01, fee:1.080 },
    { t: now - 620*1000, orderId:"b-9809-1122", strat:"S6",  sym:"ATOMUSDT",side:"buy",  type:"limit",  state:"REJECTED",  qty:95,  px:8.12,   filled:0,   avg:null,   fee:0, reason:"INSUFFICIENT_MARGIN" },
    { t: now - 720*1000, orderId:"b-9808-5512", strat:"S6",  sym:"NEARUSDT",side:"sell", type:"market", state:"FILLED",    qty:80,  px:5.21,   filled:80,  avg:5.208,  fee:0.104, kind:"stop" },
    { t: now - 820*1000, orderId:"b-9807-8081", strat:"S1",  sym:"ARBUSDT", side:"buy",  type:"limit",  state:"CANCELLED", qty:1200,px:0.875,  filled:0,   avg:null,   fee:0, reason:"REPLACED" },
    { t: now - 860*1000, orderId:"b-9807-8080", strat:"S1",  sym:"ARBUSDT", side:"buy",  type:"limit",  state:"FILLED",    qty:1200,px:0.88,   filled:1200,avg:0.8803, fee:0.042 },
  ];

  // ---------- Account snapshot (Binance balances) ----------
  M.account = {
    asOf: now - 12_000,
    total: 93180.44,
    free:  41220.12,
    used:  51960.32,
    marginRatio: 0.12,
    balances: [
      { asset:"USDT", total: 64120.00, free: 28220.12, used: 35899.88 },
      { asset:"BTC",  total:     0.184, free:     0.00, used:     0.184, usd: 12530.22 },
      { asset:"ETH",  total:     3.41,  free:     0.60, used:     2.81, usd:  11826.22 },
      { asset:"SOL",  total:    62.10,  free:    20.00, used:    42.10, usd:   9447.89 },
      { asset:"BNB",  total:     0.00,  free:     0.00, used:     0.00, usd:       0 },
    ],
    transfers: [
      { t: now - 86400e3*1,  asset:"USDT", dir:"in",  amt:  5000, note:"top-up from main" },
      { t: now - 86400e3*5,  asset:"USDT", dir:"out", amt:  1200, note:"withdrawal · bank" },
      { t: now - 86400e3*12, asset:"USDT", dir:"in",  amt: 15000, note:"top-up · initial S11" },
    ],
  };

  // ---------- Instrument status / locks ----------
  // "locks" mirrors `instrument_status` rows from the audit — per-symbol gates
  // that prevent new entries (drawdown guard, cooldown, manual lock, etc.).
  M.locks = [
    { sym:"MATIC-spot", strat:"S11",      state:"LOCKED",    reason:"drawdown_guard",   since: now - 86400e3*2,  until: now + 3600e3*6,  note:"position down 3.8% · cooldown 6h after exit" },
    { sym:"ATOMUSDT",   strat:"S6",       state:"LOCKED",    reason:"insufficient_mgn", since: now - 180e3,      until: now + 3600e3*1,  note:"retry blocked · waiting for margin top-up" },
    { sym:"SOLUSDT",    strat:"S11",      state:"WATCH",     reason:"funding_spike",    since: now - 1800e3,     until: now + 1800e3,    note:"8h funding +0.12% > 0.08% band · RB-06" },
    { sym:"INJUSDT",    strat:"S1",       state:"WATCH",     reason:"recon_conflict",   since: now - 900e3,      until: null,            note:"size drift 0.4% · pending manual recon" },
    { sym:"NEARUSDT",   strat:"S6",       state:"COOLDOWN",  reason:"stop_out",         since: now - 3600e3*3,   until: now + 3600e3*1,  note:"SL hit 3h ago · 4h cooldown before re-entry" },
    { sym:"DOGEUSDT",   strat:"S6",       state:"COOLDOWN",  reason:"stale_quote",      since: now - 1200e3,     until: now + 600e3,     note:"quote age exceeded 1.5s three times · 30m cooldown" },
  ];

  // ---------- PnL periods (daily / weekly / monthly) ----------
  // 30 days of per-strategy daily PnL; summed for weekly + monthly views.
  const _day = 86400e3;
  const _mkDays = (base, sig, n=30) => {
    const out = [];
    for (let i=n-1;i>=0;i--){
      const noise = (Math.sin(i*0.7)+Math.cos(i*0.31)) * sig * 0.6 + (Math.random()-0.5)*sig;
      out.push({ t: now - i*_day, v: base + noise });
    }
    return out;
  };
  M.pnlPeriods = {
    s6:    _mkDays(65,  180),
    s1:    _mkDays(11,  120),
    s1v12: _mkDays(30,  140),
    s11:   _mkDays(37,   90),
    s7:    _mkDays( 3,   18),
    agg:   _mkDays(146, 360),
  };

  // ---------- Execution quality (slippage, fill latency) ----------
  M.execQuality = [
    { strat:"S6",       symN:128, slippageBps: 1.8, slippageP95Bps: 6.4, fillLatMs: 184, fillLatP95Ms: 612, rejections:  3, avgSpreadBps: 1.1 },
    { strat:"S1",       symN: 54, slippageBps: 2.1, slippageP95Bps: 7.2, fillLatMs: 192, fillLatP95Ms: 540, rejections:  1, avgSpreadBps: 1.3 },
    { strat:"S1·v1.2",  symN: 48, slippageBps: 1.9, slippageP95Bps: 5.9, fillLatMs: 180, fillLatP95Ms: 498, rejections:  0, avgSpreadBps: 1.2 },
    { strat:"S11",      symN: 80, slippageBps: 3.4, slippageP95Bps:11.2, fillLatMs: 310, fillLatP95Ms: 980, rejections:  2, avgSpreadBps: 2.0 },
    { strat:"S7",       symN:312, slippageBps: 0.9, slippageP95Bps: 3.1, fillLatMs: 142, fillLatP95Ms: 412, rejections:  0, avgSpreadBps: 0.8 },
  ];

  // ---------- Notifications settings (per-event-type toggles) ----------
  M.notifSettings = {
    entry_fill:    { enabled: true,  chan:["telegram"],        desc:"Fire when any entry order fills" },
    exit_fill:     { enabled: true,  chan:["telegram"],        desc:"Fire when any exit / stop-loss fills" },
    stop_modified: { enabled: false, chan:[],                  desc:"Trailing-stop adjustment" },
    reject:        { enabled: true,  chan:["telegram"],        desc:"Risk engine rejection" },
    halt_tripped:  { enabled: true,  chan:["telegram","email"],desc:"Circuit breaker / drawdown halt" },
    recon_drift:   { enabled: true,  chan:["telegram"],        desc:"Reconciliation drift detected" },
    funding_spike: { enabled: true,  chan:["telegram"],        desc:"Funding rate outside band" },
    heartbeat_lag: { enabled: true,  chan:["telegram","email"],desc:"Strategy heartbeat > 60s stale" },
  };

  // ---------- Audit trail (operator actions) ----------
  M.audit = [
    { t: now -   90*1000, user:"ops@nautilus", action:"pause_entries",    target:"S11",       severity:"med",  ip:"10.0.1.42", note:"paused after funding spike on SOLUSDT" },
    { t: now -  480*1000, user:"ops@nautilus", action:"reload_config",    target:"S6",        severity:"med",  ip:"10.0.1.42", note:"hot-reload · 3 keys applied · 1 restart-required ignored" },
    { t: now - 1800*1000, user:"ops@nautilus", action:"force_exit_leg",   target:"S6 · NEARUSDT", severity:"high", ip:"10.0.1.42", note:"stop slippage · manual flat" },
    { t: now - 3600*1000, user:"ops@nautilus", action:"reconcile_run",    target:"all",       severity:"low",  ip:"10.0.1.42", note:"manual recon · 0 drift" },
    { t: now - 7200*1000, user:"svc-bot",      action:"heartbeat_cleared", target:"S7",       severity:"med",  ip:"container", note:"stale heartbeat auto-cleared after 15m" },
    { t: now -86400*1000, user:"ops@nautilus", action:"reset_halt",       target:"S11",       severity:"high", ip:"10.0.1.42", note:"drawdown halt reset · operator decision" },
    { t: now -90000*1000, user:"ops@nautilus", action:"modify_risk_cap",  target:"S6 · max_notional", severity:"high", ip:"10.0.1.42", note:"40000 → 50000" },
  ];

  // ---------- Data pipeline (SSE, uPnL, subscribers) ----------
  M.dataPipeline = {
    sseClients: [
      { id:"ui-a4b2", ip:"10.0.2.11", ua:"Firefox · macOS", connectedAt: now - 1800e3, sent: 12842 },
      { id:"ui-39c1", ip:"10.0.2.11", ua:"Chrome · iOS",    connectedAt: now - 240e3,  sent:  1204 },
      { id:"tg-01",   ip:"internal",  ua:"telegram-relay",  connectedAt: now - 86400e3*2, sent: 984203 },
    ],
    sseTopics: [
      { topic:"positions.*",  evtPerS: 1.8, lastEvt: now - 800,  clients: 3 },
      { topic:"pnl.*",        evtPerS: 0.9, lastEvt: now - 1100, clients: 3 },
      { topic:"orders.*",     evtPerS: 0.3, lastEvt: now - 18_000, clients: 3 },
      { topic:"health.*",     evtPerS: 0.1, lastEvt: now - 30_000, clients: 3 },
      { topic:"regime.*",     evtPerS: 0.0001, lastEvt: now - 60*1000*2, clients: 3 },
      { topic:"recon.*",      evtPerS: 0.02, lastEvt: now - 42_000, clients: 3 },
    ],
    upnlStream: { freshS: 0.4, inEvtS: 42.1, outEvtS: 4.2, lagP95Ms: 22, compStates: { running: 6, degraded: 1, stopped: 0 } },
    pgSubs: [
      { name:"live_trades_writer", state:"running", lastWriteS:  0, rowsPerMin: 142 },
      { name:"order_events_writer",state:"running", lastWriteS:  2, rowsPerMin:  38 },
      { name:"fills_writer",       state:"running", lastWriteS:  1, rowsPerMin:  22 },
      { name:"recon_log_writer",   state:"running", lastWriteS: 42, rowsPerMin:   8 },
      { name:"audit_writer",       state:"running", lastWriteS: 90, rowsPerMin:   0.4 },
    ],
    portfolioStats: { lastPublishS: 0.4, computeMs: 8, clientsReceiving: 3 },
  };

  // ---------- Notification feed (operator-visible) ----------
  // Richer than MOCK.alerts — also carries send state (for inline bell popover)
  M.notifFeed = [
    { t: now -   30*1000, kind:"funding_spike", strat:"S11", sym:"SOLUSDT", title:"Funding spike", body:"8h rate 0.12% exceeds 0.08% band · RB-06", sent:["telegram"], state:"delivered" },
    { t: now -   90*1000, kind:"pause_entries", strat:"S11", title:"Entries paused by operator", body:"reason: funding_spike · cooldown 1h", sent:["telegram"], state:"delivered" },
    { t: now -  780*1000, kind:"recon_drift",   strat:"S1",  sym:"INJUSDT", title:"Recon drift", body:"Size drift 0.4% on INJUSDT · inspecting", sent:["telegram"], state:"delivered" },
    { t: now - 1800*1000, kind:"reject",        strat:"S6",  sym:"ATOMUSDT", title:"Risk reject", body:"INSUFFICIENT_MARGIN · $6,120 notional", sent:["telegram"], state:"delivered" },
    { t: now - 3600*1000, kind:"entry_fill",    strat:"S11", sym:"SOL-spot", title:"Entry filled", body:"8 SOL @ 135.01 · $1,080 notional", sent:["telegram"], state:"delivered" },
    { t: now - 7200*1000, kind:"heartbeat_lag", strat:"S7",  title:"Heartbeat lag", body:"S7 heartbeat 110s stale · auto-cleared on next cycle", sent:["telegram","email"], state:"delivered" },
    { t: now -14400*1000, kind:"exit_fill",     strat:"S6",  sym:"NEARUSDT", title:"Stop-loss hit", body:"80 NEAR @ 5.21 · realised −$12.40", sent:["telegram"], state:"delivered" },
    { t: now -18000*1000, kind:"halt_tripped",  strat:"S11", title:"Drawdown warning", body:"S11 drawdown -3.9% · approaching 25% halt", sent:["telegram","email"], state:"delivered" },
    { t: now -21600*1000, kind:"stop_modified", strat:"S6",  sym:"BTCUSDT", title:"ATR stop trailed", body:"Stop 65,800 → 65,980 on BTCUSDT long", sent:[], state:"skipped" },
  ];

  // ---------- Regime per-strategy override (audit mentions per-strategy regime) ----------
  // ---------- Session (auth) ----------
  M.session = {
    user: "ops@nautilus",
    role: "operator",
    loginAt: now - 3600e3*2,
    lastActivity: now - 12_000,
    sessionTimeoutMin: 60 * 12,   // 12-hour long session (user requested)
    csrfOk: true,
    mfaOk: true,
  };

  // ---------- Metadata (nui_metadata key-value table) ----------
  M.nuiMetadata = [
    { k:"schema_version",        v:"22",            scope:"system",  updated: now - 86400e3*4,  editable:false },
    { k:"kill_switch",           v:"false",         scope:"system",  updated: now - 86400e3*7,  editable:true },
    { k:"market_direction",      v:"even",          scope:"global",  updated: now - 86400e3*1,  editable:true },
    { k:"maintenance_mode",      v:"false",         scope:"system",  updated: now - 86400e3*12, editable:true },
    { k:"telegram_enabled",      v:"true",          scope:"system",  updated: now - 86400e3*3,  editable:true },
    { k:"last_manual_recon",     v:"2026-04-24T06:41:20Z", scope:"system", updated: now - 3600e3,   editable:false },
    { k:"portfolio_stats_interval_s", v:"10",       scope:"system",  updated: now - 86400e3*20, editable:true },
    { k:"regime_classify_interval_h", v:"6",        scope:"system",  updated: now - 86400e3*20, editable:true },
  ];

  // ---------- Per-strategy extra metadata ----------
  M.strategies.forEach(s => {
    s.metadata = {
      class:        { s6:"AdaptiveTrendStrategy", s1:"VisionDonchianV1C", s1v12:"VisionDonchianV12Bidir", s11:"NS4DCA_CTL", s7:"FundingCarryP1" }[s.id],
      ymlHash:      "a1b2c"+s.id+"...",
      gitSha:       "7e3" + s.id.toUpperCase() + "4",
      deployedAt:   now - 86400e3*(s.id==="s7" ? 8 : 17),
      deployer:     "ops@nautilus",
      barPeriod:    s.id==="s11" ? "1d" : s.id==="s7" ? "1m" : "6h",
      universeSize: { s6:128, s1:54, s1v12:48, s11:80, s7:312 }[s.id],
      lastYmlChange: now - 86400e3*(s.id==="s6" ? 1 : 5),
    };
  });
})();

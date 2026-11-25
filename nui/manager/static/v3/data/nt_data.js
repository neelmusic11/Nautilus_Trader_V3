// ═══════════════════════════════════════════════════════════════════════════
// NautilusUI V3 — Live Data Layer
// ═══════════════════════════════════════════════════════════════════════════
// All data displayed in the UI originates exclusively from the backend API
// and SSE event stream. No synthetic or default data is used.
//
// Lifecycle:
//   1. window.NTStore initialised with clean empty defaults (this file, below)
//   2. Auto-login attempt on page load (existing session cookie?)
//   3. If fails → login overlay; user enters password → POST /api/v1/token/login
//   4. On success → hide overlay → fetchAllData() → show #root
//   5. connectSSE() subscribes to /api/v1/events for live updates
//   6. Periodic fetchAllData every 30 s keeps non-SSE data fresh
//
// NTStore field ownership:
//   strategies, positions, summary → /api/v1/portfolio
//   regime                         → /api/v1/regime
//   systemHealth                   → /api/v1/admin/health
//   account                        → /api/v1/account-state  (+ SSE account_state)
//   riskEngine                     → /api/v1/risk-status + /api/v1/risk/rejections
//                                  + /api/v1/risk/max-notionals + /api/v1/risk/rate-utilization
//   fills, locks, equity,          → per-strategy endpoints
//     pnlPeriods,
//     config
//   notifFeed, alerts              → /api/v1/notifications/feed
//   audit                          → /api/v1/audit
//   containers                     → /api/v1/admin/containers
//   datafeeds                      → /api/v1/admin/datafeeds
//   dataPipeline                   → /api/v1/admin/sse_clients + pg_subscribers
//                                  + upnl_stream_metrics (portfolioStats derived)
//   nuiMetadata                    → /api/v1/admin/nui_metadata
//   session, notifSettings         → /api/v1/admin/session + notifications/config
//   ticker                         → /api/v1/market-ticker (+ SSE quote_tick)
//   orderEvents                    → /api/v1/reports/order-events
//   failedEntries                  → /api/v1/reports/failed-entries
//   capitalSummary                 → /api/v1/reports/capital-summary
//   tradeJournal                   → /api/v1/reports/trade-journal
//   coreLogs                       → /api/v1/strategies/{sid}/core_logs
//   manager.killSwitch             → derived from nuiMetadata[kill_switch]
//   manager.staleHeartbeats        → derived from strategies heartbeatAgoS
//   runbooks                       → static operational reference (defined here)
// ═══════════════════════════════════════════════════════════════════════════

// ─── NTStore — live application data store (clean empty initial state) ────
// JSX components read exclusively from window.NTStore.
// fetchAllData() and SSE handlers overwrite these fields with real backend data.
// If a fetch fails the field stays at its empty default — never falls back to
// synthesized data.
window.NTStore = {
  // ── Core trading data ──────────────────────────────────────────────────
  strategies:    [],
  positions:     [],
  failedEntries: [],
  fills:         [],
  tradeJournal:  [],
  locks:         [],
  orderEvents:   [],
  ticker:        [],
  equity:        {},

  // ── Aggregates (derived from strategies on every fetchAllData cycle) ───
  summary: { aggEquity: 0, aggPnlToday: 0, aggPnl7d: 0, aggOpenPos: 0 },
  // Null means no capital-summary response object is retained. Initial and
  // in-flight state stays unknown; settled failure stores an explicit
  // unavailable object. Strategy-money cards never use legacy store fallback.
  capitalSummary: null,
  capitalSummaryLoading: true,
  capitalSummaryGeneration: 0,
  capitalSummaryReceivedAt: null,
  capitalSummaryUnavailableReason: "Capital summary has not loaded",
  portfolioPnl: {
    range: "All", period: "day", realized_only: true, currency: "USDT", conversion_applied: false,
    points: [],
    summary: { total_realized_pnl: 0, buckets: 0, unknown_buckets: 0, first_ts: null, last_ts: null },
  },

  // ── Regime classifier ─────────────────────────────────────────────────
  regime: {
    state: "—", stateLabel: "—", btcPrice: 0, btcSma200: 0,
    atrRank: 0, volThreshold: 0.4, longMult: 0, shortMult: 0,
    asOf: 0, history: [],
  },

  // ── Account ───────────────────────────────────────────────────────────
  account: {
    asOf: 0, total: 0, free: 0, used: 0, marginRatio: 0,
    balances: [], transfers: [], status: "missing", freshness: null,
    source: null, pool: null, epoch: null, marginBalance: null,
    realizedPnl: null, unrealizedPnl: null,
    sourceEventTime: null, fetchedAt: null, displayAuthoritative: false,
    authorityLabel: "legacy journal estimate — not account authority",
  },

  // ── Risk engine ───────────────────────────────────────────────────────
  riskEngine: { perStrategy: [], rejections: [] },

  // ── Nautilus core JSONL logs ──────────────────────────────────────────
  coreLogs: { rows: [], strategyId: "", logDir: "", filters: {}, loading: false, error: "" },

  // ── System health ─────────────────────────────────────────────────────
  systemHealth: {
    ntCore:      { state: "—", detail: "" },
    pg:          { state: "—", detail: "" },
    sqlite:      { state: "—", detail: "" },
    binanceWS:   { state: "—", detail: "" },
    binanceREST: { state: "—", detail: "" },
    sse:         { state: "—", detail: "", clients: 0 },
    recon:       { state: "—", detail: "", lastRunS: 0, symbolsChecked: 0, conflicts: 0 },
    manager:     { state: "—", detail: "" },
  },

  // ── Containers + infrastructure ───────────────────────────────────────
  containers: [],
  datafeeds:  [],

  // ── Data pipeline ─────────────────────────────────────────────────────
  dataPipeline: {
    sseClients:     [],
    sseTopics:      [],
    upnlStream:     { freshS: 0, inEvtS: 0, outEvtS: 0, lagP95Ms: 0, compStates: {} },
    pgSubs:         [],
    portfolioStats: { lastPublishS: 0, computeMs: 0, clientsReceiving: 0 },
  },

  // ── Notifications + audit ─────────────────────────────────────────────
  notifFeed:     [],
  alerts:        [],
  notifSettings: {},
  audit:         [],

  // ── Per-strategy analytics ────────────────────────────────────────────
  pnlPeriods:  {},
  // T-P2-07: execQuality store retired (/execution_quality endpoint + view dropped).
  config:      [],

  // ── Operator controls ─────────────────────────────────────────────────
  manager: { killSwitch: false, staleHeartbeats: [] },
  recovery: { actions: [], targets: [], activeOp: null, lastOps: [] },
  identityRepairs: {
    available: null, loading: true, error: "", autoEnqueueEnabled: false,
    total: 0, rows: [], detail: null,
  },
  accountingReconciliation: null,

  // ── Session + metadata ────────────────────────────────────────────────
  session: {
    user: "—", role: "operator", loginAt: 0, lastActivity: 0,
    sessionTimeoutMin: 60, csrfOk: false, mfaOk: false,
  },
  nuiMetadata: [],

  // ── Runbooks (P2-5: full V2 content ported to V3) ─────────────────────
  // Static operational reference — nine on-call playbooks. Displayed by
  // RunbooksPage under the Logs & Reports route.
  runbooks: [
    { code: "RB-01", title: "Container restart loop", rto: "< 5 min", severity: "high",
      symptoms: [
        "Container exits with non-zero status every <60s",
        "docker ps shows restart count climbing",
        "Health alerts in Telegram every minute",
      ],
      steps: [
        "Pull last 200 log lines: docker logs <name> --tail 200",
        "Identify import error / config parse error / missing secret",
        "If secret missing: verify /run/secrets/<name> exists",
        "If config parse: validate YAML with yq eval <file>",
        "Apply fix, rebuild image if needed, then start_stack.sh",
        "Confirm restart count = 0 after 5 minutes",
      ],
      escalate: "If loop persists after 2 restart fixes, trigger kill-switch for that strategy and page on-call." },
    { code: "RB-02", title: "Container unhealthy", rto: "< 3 min", severity: "high",
      symptoms: [
        "Healthcheck failing but container running",
        "/health endpoint returns non-200",
        "No heartbeat in NautilusUI for >2 min",
      ],
      steps: [
        "Check health-monitor feed in dashboard",
        "Inspect container logs for the last heartbeat emit",
        "If stuck event loop: docker restart <name>",
        "Verify PG + Redis reachability from the container",
        "If still failing, fall through to RB-01",
      ],
      escalate: "If multiple containers go degraded simultaneously, suspect network." },
    { code: "RB-03", title: "Stuck order (pending > 2h)", rto: "< 10 min", severity: "med",
      symptoms: [
        "Order rows in PG with state=PENDING > 2h",
        "Exchange shows no open order at same client_order_id",
      ],
      steps: [
        "SELECT * FROM orders WHERE state='PENDING' AND created_at < now() - '2 hour'",
        "Reconcile with exchange via /reconcile endpoint",
        "If exchange never saw it: mark order FAILED, re-queue as retry",
        "If exchange filled silently: mark FILLED, backfill fill row",
      ],
      escalate: "If reconciliation fails >3 orders, freeze entries for that strategy." },
    { code: "RB-04", title: "Stale data (OHLCV/funding > 2h)", rto: "< 15 min", severity: "med",
      symptoms: [
        "Data freshness card showing red/warn",
        "Strategy skipping signals: marketdata stale",
      ],
      steps: [
        "Check at-binance-data-updater container logs",
        "Verify Binance public API reachability",
        "Kick manual fetch: python fetch_ohlcv.py --force",
        "Validate row counts match expected universe size",
      ],
      escalate: "If CoinGecko + CMC both stale, switch to backup feed (Tier 2)." },
    { code: "RB-05", title: "Drawdown alert", rto: "< 5 min", severity: "high",
      symptoms: [
        "Per-strategy drawdown < -15%",
        "KILL_SWITCH_TRIGGERED fired in Telegram",
      ],
      steps: [
        "Do NOT resume immediately. Let 1h cooldown finish",
        "Confirm equity peak is legit (not stale, not 2x initial)",
        "Audit last 20 fills for outlier slippage",
        "If kill looks correct: page for strategy post-mortem",
        "If false trigger (case D drift): correct peak_seeded_at",
      ],
      escalate: "Do not override the 1h cooldown without second-operator sign-off." },
    { code: "RB-06", title: "Funding rate spike", rto: "< 10 min", severity: "med",
      symptoms: [ "Funding rate > 0.08% per 8h on any open pair" ],
      steps: [
        "Identify affected symbol via dashboard Alerts",
        "If S7 C&C: this is the trade — verify rho_ann > threshold",
        "If NOT S7: consider force-exit with /force_exit <sym>",
        "Watch next funding tick to confirm normalized",
      ],
      escalate: "If spike > 0.5% per 8h, auto force-exit via kill." },
    { code: "RB-07", title: "Calibration failed", rto: "< 15 min", severity: "low",
      symptoms: [
        "TRIGGER_CALIBRATION command no-ops",
        "Calibration metrics missing in last log",
      ],
      steps: [
        "Check _force_calibrate flag propagated from command bus",
        "Re-issue calibration via NautilusUI controls",
        "Inspect calibration output file for NaN / sentinel values",
      ],
      escalate: "If 2 consecutive calibrations fail, pause entries for that strategy." },
    { code: "RB-08", title: "Circuit breaker active", rto: "< 5 min", severity: "high",
      symptoms: [
        "_halted=True in strategy_state",
        "Entries silently rejected",
      ],
      steps: [
        "Open Controls for affected strategy",
        "Review trigger: drawdown, kill-switch, operator pause",
        "To resume: /resume via Telegram OR UI resume",
        "Capital truth source must match before resume",
      ],
      escalate: "Do not resume if equity_peak was reset in last 10min." },
    { code: "RB-09", title: "Slippage anomaly (> 2%)", rto: "< 20 min", severity: "med",
      symptoms: [
        "Fill slippage > 2% vs signal price",
        "Audit row flags slippage_anomaly=true",
      ],
      steps: [
        "Open Audit Trail, filter by strategy + last hour",
        "Compare mark price at signal-time vs fill price",
        "If liquidity thin: enable use_post_only=True for pair",
        "If exchange latency: check at-binance-data-updater lag",
      ],
      escalate: "If anomaly persists across multiple symbols, suspect exchange issue; freeze entries." },
  ],
};

// Exact fixed-point helpers for Binance-authoritative decimal strings. These
// never pass account money through IEEE-754; rounding happens only at the
// requested display precision.
window.NTDecimal = (function () {
  function parse(value) {
    if (value == null) return null;
    var raw = String(value).trim();
    var match = /^([+-]?)(\d+)(?:\.(\d+))?$/.exec(raw);
    if (!match) return null;
    return {
      raw: raw,
      negative: match[1] === "-",
      whole: match[2],
      fraction: match[3] || "",
    };
  }

  function rounded(value, dp) {
    var parsed = parse(value);
    if (!parsed) return null;
    var kept = parsed.fraction.slice(0, dp).padEnd(dp, "0");
    var digits = (parsed.whole + kept).replace(/^0+(?=\d)/, "") || "0";
    var scaled = BigInt(digits);
    if ((parsed.fraction.charAt(dp) || "0") >= "5") scaled += 1n;
    var divisor = 10n ** BigInt(dp);
    var whole = dp ? (scaled / divisor).toString() : scaled.toString();
    var fraction = dp ? (scaled % divisor).toString().padStart(dp, "0") : "";
    return {
      negative: parsed.negative && scaled !== 0n,
      whole: whole,
      fraction: fraction,
    };
  }

  function grouped(whole) {
    return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }

  function number(value, dp) {
    var valueParts = rounded(value, dp);
    if (!valueParts) return "—";
    return (valueParts.negative ? "-" : "") + grouped(valueParts.whole)
      + (dp ? "." + valueParts.fraction : "");
  }

  return {
    string: function (value) {
      var parsed = parse(value);
      return parsed ? parsed.raw : null;
    },
    isNegative: function (value) {
      var parsed = parse(value);
      return !!(parsed && parsed.negative && /[1-9]/.test(parsed.whole + parsed.fraction));
    },
    number: number,
    usd: function (value, dp) {
      var rendered = number(value, dp);
      if (rendered === "—") return rendered;
      return rendered.charAt(0) === "-" ? "-$" + rendered.slice(1) : "$" + rendered;
    },
  };
})();

(function () {
  "use strict";

  // ─── Login state + access token ───────────────────────────────────────────
  var _accessToken = null;
  var _refreshToken = null;
  var _identityRepairDetailSeq = 0;
  var _identityRepairDetailOwner = null;
  var _identityRepairListSeq = 0;
  // DP-10: monotonic counter; each fetchEquity call increments before fetch,
  // and only commits if the counter hasn't advanced by the time the response
  // arrives (drops stale responses from slow range switches).
  var _equitySeq = 0;

  function hideLoginOverlay() {
    var o = document.getElementById("login-overlay");
    if (o) { o.classList.add("hidden"); o.style.display = "none"; }
    var root = document.getElementById("root");
    if (root) root.style.display = "";
  }
  function showLoginOverlay(msg) {
    var o = document.getElementById("login-overlay");
    if (o) { o.classList.remove("hidden"); o.style.display = ""; }
    var root = document.getElementById("root");
    if (root) root.style.display = "none";
    var err = document.getElementById("login-err");
    if (err && msg !== undefined) err.textContent = msg || "";
  }

  function doLogin() {
    var pw = (document.getElementById("login-pw") || {}).value || "";
    var btn = document.getElementById("login-btn");
    if (btn) btn.disabled = true;
    showLoginOverlay("");
    fetch("/api/v1/token/login", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({password: pw}),
      credentials: "same-origin",
    }).then(function (r) {
      if (!r.ok) throw new Error(r.status === 401 ? "Wrong password" : ("HTTP " + r.status));
      return r.json();
    }).then(function (d) {
      _accessToken = d.access_token;
      _refreshToken = d.refresh_token;
      hideLoginOverlay();
      bootApp();
    }).catch(function (e) {
      showLoginOverlay(e.message || "Login failed");
    }).finally(function () {
      if (btn) btn.disabled = false;
    });
  }
  window.__nt_doLogin = doLogin;

  // Wire the login form once DOM is ready (script loads before <body> ends)
  function _wireLoginForm() {
    var btn = document.getElementById("login-btn");
    var pw = document.getElementById("login-pw");
    var toggle = document.getElementById("login-pw-toggle");
    var reset = document.getElementById("login-pw-reset");
    var forgot = document.getElementById("login-forgot");
    var help = document.getElementById("login-help");
    var helpClose = document.getElementById("login-help-close");

    if (btn) btn.addEventListener("click", doLogin);
    if (pw) pw.addEventListener("keydown", function (e) { if (e.key === "Enter") doLogin(); });

    // Eye icon: toggle password visibility
    if (toggle && pw) {
      toggle.addEventListener("click", function () {
        var showing = pw.type === "text";
        pw.type = showing ? "password" : "text";
        // Swap SVG icon (eye / eye-off)
        toggle.innerHTML = showing
          ? '<svg viewBox="0 0 24 24"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7-11-7-11-7z"/><circle cx="12" cy="12" r="3"/></svg>'
          : '<svg viewBox="0 0 24 24"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/><path d="M14.12 14.12a3 3 0 1 1-4.24-4.24"/><path d="M1 1l22 22"/></svg>';
        toggle.setAttribute("title", showing ? "Show password" : "Hide password");
        pw.focus();
      });
    }

    // Reset/clear button: wipe password field + error, refocus
    if (reset && pw) {
      reset.addEventListener("click", function () {
        pw.value = "";
        pw.type = "password";
        var err = document.getElementById("login-err");
        if (err) err.textContent = "";
        // Also re-enable submit if rate-limit-disabled
        if (btn) btn.disabled = false;
        pw.focus();
      });
    }

    // Forgot password → show help panel (no automated reset — requires operator)
    if (forgot && help) {
      forgot.addEventListener("click", function () { help.style.display = "flex"; });
    }
    if (helpClose && help) {
      helpClose.addEventListener("click", function () { help.style.display = "none"; });
    }
    if (help) {
      help.addEventListener("click", function (e) { if (e.target === help) help.style.display = "none"; });
    }
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", _wireLoginForm);
  } else {
    _wireLoginForm();
  }

  // ─── Authenticated fetch helper ───────────────────────────────────────────
  function apiFetch(url, opts) {
    opts = opts || {};
    opts.credentials = "same-origin";
    if (!opts.headers) opts.headers = {};
    if (_accessToken) opts.headers["Authorization"] = "Bearer " + _accessToken;
    if (opts.method && opts.method !== "GET") {
      var csrf = (document.cookie.match(/(?:^|;\s*)(?:nautilus_csrf|nt_csrf)=([^;]*)/) || [])[1];
      if (csrf) opts.headers["X-CSRF-Token"] = csrf;
    }

    // INT-015: per-fetch timeout via AbortController. Without this a single
    // hung backend endpoint (e.g. PG-pool-exhausted, partial-response) blocks
    // the whole fetchAllData cycle indefinitely, lastFetchTs never advances,
    // and the React tree never re-renders. Default 25 s; callers can override
    // with opts.timeout (e.g. NTBus actions that may take longer) or pass
    // opts.timeout=0 to disable.
    var timeoutMs = (typeof opts.timeout === "number") ? opts.timeout : 25000;
    var ctrl = null;
    var timer = null;
    if (timeoutMs > 0 && typeof AbortController !== "undefined" && !opts.signal) {
      ctrl = new AbortController();
      opts.signal = ctrl.signal;
      timer = setTimeout(function () {
        try { ctrl.abort(); } catch (_e) {}
      }, timeoutMs);
    }
    function _clearTimer() { if (timer) { clearTimeout(timer); timer = null; } }

    // INT-016: silent refresh on 401. The browser holds an HttpOnly
    // nautilus_refresh cookie (path=/api/v1/token, 30 d TTL) issued at login.
    // On 401 we attempt POST /api/v1/token/refresh ONCE, replay the original
    // request, and only surface the relogin overlay if the replay also 401s.
    // Concurrent 401s share a single in-flight refresh promise via
    // _refreshTokenOnce so we never fire 20 parallel refresh requests.
    return fetch(url, opts).then(function (r) {
      _clearTimer();
      if (r.status === 401 && !opts._isRefreshAttempt && !opts._isRetry) {
        return _refreshTokenOnce().then(function (ok) {
          if (!ok) {
            showLoginOverlay("Session expired");
            throw new Error("Session expired");
          }
          // Replay original request once. New cookies are already in place.
          var retryOpts = Object.assign({}, opts, {_isRetry: true});
          // Re-attach Authorization if access token was bumped by refresh
          if (_accessToken) {
            retryOpts.headers = Object.assign({}, opts.headers || {}, {
              "Authorization": "Bearer " + _accessToken,
            });
          }
          // INT-016-FOLLOWUP (I-2): annotate the error so callers can tell
          // a post-refresh failure from a fresh one in their .catch handlers.
          return apiFetch(url, retryOpts).catch(function (err) {
            try { err._wasReplay = true; } catch (_e) {}
            throw err;
          });
        });
      }
      if (r.status === 401) {
        showLoginOverlay("Session expired");
        throw new Error("Session expired");
      }
      // I-5: a 403 from the CSRF double-submit check (the nautilus_csrf cookie
      // expires with the 15-min access TTL while refresh only fired on 401, so
      // EVERY state-changing call — force_exit, dismiss/skip, reduce, locks —
      // bare-403'd "Invalid CSRF token" on a stale session). Treat a CSRF 403
      // like a 401: refresh (re-mints the cookie) + replay ONCE. A non-CSRF 403
      // (a real authz denial) falls through to the normal error path.
      if (r.status === 403 && !opts._isRefreshAttempt && !opts._isRetry) {
        return r.clone().text().then(function (t403) {
          if (!/csrf/i.test(t403 || "")) {
            // Non-CSRF 403 → surface the original detail (read the un-cloned body).
            return r.text().then(function (t) {
              var msg = "";
              try { var j = JSON.parse(t || "{}"); msg = (j && (j.detail || j.message)) ? String(j.detail || j.message) : String(t || ""); }
              catch (_e) { msg = String(t || ""); }
              throw new Error(msg || ("HTTP 403 " + (r.statusText || "")));
            });
          }
          return _refreshTokenOnce().then(function (ok) {
            // I-5 (R1/M2): refresh FAILED → behave like the 401 path (login
            // overlay), not a misleading "refreshed — retry" message.
            if (!ok) { showLoginOverlay("Session expired"); throw new Error("Session expired"); }
            var retryOpts = Object.assign({}, opts, {_isRetry: true});
            if (_accessToken) {
              retryOpts.headers = Object.assign({}, opts.headers || {}, {
                "Authorization": "Bearer " + _accessToken,
              });
            }
            return apiFetch(url, retryOpts).catch(function (err) {
              try { err._wasReplay = true; } catch (_e) {}
              throw err;
            });
          });
        });
      }
      if (!r.ok) {
        return r.text().then(function (t) {
          var msg = "";
          try { var j = JSON.parse(t || "{}"); msg = (j && (j.detail || j.message)) ? String(j.detail || j.message) : String(t || ""); }
          catch (_e) { msg = String(t || ""); }
          msg = msg || ("HTTP " + r.status + " " + (r.statusText || ""));
          var error = new Error(msg);
          error.status = r.status;
          throw error;
        });
      }
      return r;
    }, function (err) {
      // INT-015: AbortError surfaces here as DOMException name="AbortError";
      // re-throw with a recognizable message so caller .catch handlers log it.
      _clearTimer();
      var name = (err && err.name) || "";
      if (name === "AbortError") throw new Error("timeout " + timeoutMs + "ms: " + url);
      throw err;
    });
  }

  // INT-016: silent refresh singleton. Returns a Promise<boolean> — resolves
  // to true if the refresh succeeded (new cookies are now set), false on
  // failure (caller should fall back to the relogin overlay). Concurrent
  // calls share the same in-flight promise so a burst of 401s only fires
  // ONE refresh request.
  // INT-016-FOLLOWUP (C-2): wrap with AbortController + 10 s timeout so a
  // hung /api/v1/token/refresh cannot wedge every subsequent 401 forever.
  // Pre-fix: _refreshInflight = null was only set in the success-path .then,
  // so an indefinitely-pending refresh kept the singleton lock forever.
  var _refreshInflight = null;
  function _refreshTokenOnce() {
    if (_refreshInflight) return _refreshInflight;
    var ctrl = (typeof AbortController !== "undefined") ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () {
      try { ctrl.abort(); } catch (_e) {}
    }, 10000) : null;
    var clearTimer = function () { if (timer) { clearTimeout(timer); timer = null; } };
    var settle = function (ok) {
      clearTimer();
      _refreshInflight = null;          // ALWAYS release singleton
      return ok;
    };
    _refreshInflight = fetch("/api/v1/token/refresh", {
      method: "POST",
      credentials: "include",       // send the HttpOnly nautilus_refresh cookie
      signal: ctrl ? ctrl.signal : undefined,
    }).then(function (r) {
      if (!r.ok) return settle(false);
      return r.json().then(function (d) {
        if (d && d.access_token) {
          _accessToken = d.access_token;
          return settle(true);
        }
        return settle(false);
      }).catch(function () { return settle(false); });
    }, function (err) {
      // AbortError on timeout → false. Fall through to relogin overlay.
      return settle(false);
    });
    return _refreshInflight;
  }

  // ─── Utility helpers (mirror V2) ───────────────────────────────────────────
  function _num(v) {
    if (v == null) return null;
    var n = (typeof v === "number") ? v : Number(v);
    return Number.isFinite(n) ? n : null;
  }
  function _firstNum() {
    for (var i = 0; i < arguments.length; i++) {
      var n = _num(arguments[i]);
      if (n != null) return n;
    }
    return null;
  }
  function _parseTs(ts) {
    if (!ts) return null;
    if (typeof ts === "number") return ts > 1e12 ? ts : ts * 1000;
    var s = String(ts);
    if (s.indexOf("T") !== -1 && !s.endsWith("Z")) s += "Z";
    var n = Date.parse(s);
    return Number.isFinite(n) ? n : null;
  }
  function _periodTimestamp(row, period) {
    row = row || {};
    var raw = row.date || row.day || row.week || row.month || row.ts || row.timestamp;
    if (!raw) return null;
    if (period === "weekly" && row.week) {
      var m = String(row.week).match(/^(\d{4})-W(\d{2})$/);
      if (m) {
        var year = Number(m[1]);
        var week = Number(m[2]);
        var jan4 = new Date(Date.UTC(year, 0, 4));
        var jan4Dow = jan4.getUTCDay() || 7;
        var monday = new Date(jan4);
        monday.setUTCDate(jan4.getUTCDate() - jan4Dow + 1 + (week - 1) * 7);
        return monday.getTime();
      }
    }
    if (period === "monthly" && row.month && /^\d{4}-\d{2}$/.test(String(row.month))) {
      raw = String(row.month) + "-01";
    }
    return _parseTs(raw);
  }
  function _symRoot(v) {
    var s = String(v || "").toUpperCase();
    if (!s) return "";
    if (s.indexOf(".") !== -1) s = s.split(".")[0];
    if (s.indexOf("-") !== -1) s = s.split("-")[0];
    if (s.endsWith("USDT")) s = s.slice(0, -4);
    s = s.replace(/^1000/, "");
    return s;
  }
  function _normDir(v) {
    var d = String(v || "").toLowerCase();
    if (d === "buy") return "long";
    if (d === "sell") return "short";
    return d;
  }

  // ─── Status mapping (backend → NTStore color + status enum) ──────────────────
  //   backend: online | offline | paused | error | restarting
  //   NTStore:    running | paused | stopped | paper | stopped_entries
  function _mapStatus(backendStatus) {
    var s = String(backendStatus || "").toLowerCase();
    if (s === "online") return "running";
    if (s === "offline") return "stopped";
    if (s === "error") return "stopped";
    if (s === "restarting") return "stopped";
    if (s === "paused") return "paused";
    return s || "stopped";
  }

  // Map recon_status values → NTStore enum { confirmed, pending, conflict, unmanaged }
  function _mapRecon(s) {
    var v = String(s || "").toLowerCase();
    if (v === "confirmed" || v === "ok" || v === "clean") return "confirmed";
    if (v === "pending" || v === "probation") return "pending";
    if (v === "conflict" || v === "drift" || v === "mismatch") return "conflict";
    if (v === "unmanaged" || v === "orphan") return "unmanaged";
    return "confirmed";
  }

  // Humanize age from an ISO entry_time
  function _ageFromTs(iso) {
    var ms = _parseTs(iso);
    if (!ms) return "—";
    var s = Math.max(0, Math.round((Date.now() - ms) / 1000));
    var d = Math.floor(s / 86400);
    var h = Math.floor((s % 86400) / 3600);
    var m = Math.floor((s % 3600) / 60);
    if (d > 0) return d + "d " + (h < 10 ? "0" + h : h) + "h";
    if (h > 0) return h + "h " + (m < 10 ? "0" + m : m) + "m";
    return m + "m";
  }

  // Derive short strategy code (e.g., "S6") from a display_name or id
  function _deriveCode(displayName, id, idx) {
    var src = String(displayName || id || "").trim();
    // INT-020: prefer the most-specific token. "V1.2" → V12 (preserves the
    // ".2" minor version that distinguishes V1 from V1.2). Without this fix,
    // both s1_vd_binance_nt and s1_vd_v12_bidir_binance_nt collapse to "V1"
    // and PositionsReport / Logs filter chips dedup, dropping a strategy.
    var m = src.match(/\b(s\d{1,3})\b/i);
    if (m) return m[1].toUpperCase();
    // Match V followed by digits, optional dot+digits, optional letter
    m = src.match(/(V\d+(?:\.\d+)?[A-Z]?)/i);
    if (m) return m[1].toUpperCase().replace(".", "");   // V1.2 → V12
    // Fallback: first 3 chars of display, uppercase
    return (src.slice(0, 3) || ("S" + (idx + 1))).toUpperCase();
  }

  // INT-020: enforce uniqueness across the universe. If two strategies
  // derive the same code (e.g. naming both 'V1' is genuinely ambiguous),
  // suffix later collisions with _2, _3 etc. so chips/filters can
  // distinguish them. Order is portfolio response order (deterministic).
  function _ensureUniqueCodes(strategies) {
    var seen = {};
    return strategies.map(function (s) {
      var code = s.code;
      if (!seen[code]) { seen[code] = 1; return s; }
      seen[code] += 1;
      s.code = code + "_" + seen[code];
      return s;
    });
  }

  // Map backend strategy_id → short code for this session (memoized)
  var _sidToCode = {};
  function _codeForStrategy(sid) {
    return _sidToCode[sid] || sid;
  }

  // Item 46/48: normalize a PG nui_logs row {id, strategy_id, ts, level,
  // message} into the LogsTable shape {t, lv, strat, msg, _id}. Lowercase
  // level so the level chip filters work; map sid → short code so the
  // strategy filter and visible label match the rest of the UI.
  function _normalizeLogRow(row) {
    if (!row || typeof row !== "object") return null;
    var ts = row.ts || row.t;
    var tMs = (typeof ts === "number" && ts < 1e12) ? ts * 1000 : ts;
    var sid = row.strategy_id || row.strat || "sys";
    var lvl = String(row.level || row.lv || "info").toLowerCase();
    if (lvl === "warning") lvl = "warn";
    if (lvl === "error")   lvl = "err";
    if (lvl === "debug")   lvl = "dbg";
    return {
      _id:   row.id,
      t:     tMs,
      strat: _sidToCode[sid] || sid,
      lv:    lvl,
      msg:   row.message || row.msg || "",
    };
  }

  // ─── Transforms ─────────────────────────────────────────────────────────
  // Each transform reads from backend response shape and writes to NTStore shape,
  // mutating NTStore.* arrays in place so V3 components pick up new data.

  function _transformStrategies(portfolioResp) {
    var strategies = portfolioResp && portfolioResp.strategies || [];
    var equityMap = portfolioResp && portfolioResp.equity || {};
    _sidToCode = {};
    var out = strategies.map(function (s, idx) {
      var eq = equityMap[s.id] || {};
      var code = _deriveCode(s.display_name, s.id, idx);
      _sidToCode[s.id] = code;
      return {
        id:                 s.id,
        code:               code,
        name:               s.display_name || s.id,
        venue:              s.venue || "—",
        mode:               s.mode || "dry",
        container:          s.id,
        status:             _mapStatus(s.status),
        _backendStatus:     s.status,
        uptimeHrs:          0,
        memMb:              0,
        cpuPct:             0,
        equity:             _num(eq.equity) || 0,
        initEquity:         _num(s.initial_equity) || 0,
        peakEquity:         _num(s.equity_peak) || _num(eq.equity) || 0,
        pnlToday:           0,
        pnlTodayPct:        0,
        pnlRealisedToday:   0,
        pnlUnrealised:      _num(eq.open_pnl) || 0,
        pnl7d:              0,
        pnl7dPct:           0,
        pnlMtd:             0,
        sharpe:             0,
        mdd:                eq.drawdown_pct == null ? null : _num(eq.drawdown_pct),
        calmar:             0,
        trades:             0,
        openPositions:      0,
        maxLong:            0,
        maxShort:           0,
        // Item 47-B: surface capability flags so the UI can hide actions
        // the strategy hasn't implemented (modify_stop currently has no
        // handler in any V3 strategy — see CUTOVER_PORT_LOG item 52).
        caps:               (s.caps && typeof s.caps === "object") ? s.caps : {},
        lastSignal:         _parseTs(s.last_heartbeat ? s.last_heartbeat * 1000 : null) || Date.now(),
        // Item 44: backend-computed logic_summary (metadata override + catalogue
        // fallback in db._STRATEGY_LOGIC_DEFAULTS). Kept separate from the
        // version string so the Strategy Detail "Description" card can show the
        // actual algorithmic approach instead of just "v1.0.0".
        logic:              String(s.logic_summary || ""),
        description:        s.version ? ("v" + s.version) : "",
        color:              "emerald",
        metadata: {
          class:        s.id,
          gitSha:       String(s.version || "—"),
          ymlHash:      "—",
          deployedAt:   _parseTs(s.registered_at ? s.registered_at * 1000 : null) || Date.now(),
          deployer:     "—",
          barPeriod:    "—",
          universeSize: 0,
          lastYmlChange: null,
        },
        heartbeatAgoS: (function () {
          var hb = _parseTs(s.last_heartbeat ? s.last_heartbeat * 1000 : null);
          return hb ? Math.max(0, Math.round((Date.now() - hb) / 1000)) : 9999;
        })(),
        // INT-022: null defaults so "never reported" is distinguishable from
        // "ran cleanly". Post-pass (after positions arrive) sets concrete
        // values; until then the chip renders "—" not "CLEAN · 0s".
        reconcile: { state: null, lastRunS: null, confirmed: 0, pending: 0, conflict: 0, unmanaged: 0 },
      };
    });
    // INT-020: post-pass enforces unique codes; rebuild _sidToCode after
    // any suffix renames so trade/log/position filters track the new code.
    out = _ensureUniqueCodes(out);
    out.forEach(function (s) { _sidToCode[s.id] = s.code; });
    return out;
  }

  function _transformPositions(portfolioResp) {
    var trades = portfolioResp && portfolioResp.open_trades || [];
    var out = trades.map(function (t) {
      var entry = _firstNum(t.entry_price, t.open_rate, t.avg_px_open);
      var qty = _firstNum(t.amount, t.qty, t.quantity);
      var dir = _normDir(t.direction || t.trade_direction);
      var ltp = _firstNum(t.last_price, t.current_price);
      var pnl = _firstNum(t.unrealized_pnl, t.pnl_abs, t.profit_abs);
      var pnlPct = null;
      if (pnl != null && entry != null && qty != null && entry > 0 && qty > 0) {
        pnlPct = (pnl / (entry * qty)) * 100;
      }
      // Last-price freshness: parse ISO last_price_ts → epoch ms → seconds-old.
      // Used by positions table to render a small dot next to LTP indicating
      // whether the bridge actor's mark/trade tick pipeline is alive for this
      // symbol. null/missing → permanent stale (no data ever received).
      var lastPriceMs = null;
      if (t.last_price_ts) {
        var parsed = Date.parse(t.last_price_ts);
        if (!isNaN(parsed)) lastPriceMs = parsed;
      }
      var entryMs = _parseTs(t.entry_time);
      var ageSecs   = lastPriceMs != null ? (Date.now() - lastPriceMs) / 1000 : null;
      var staleSecs = (ageSecs == null || ageSecs < -5) ? null : Math.max(0, ageSecs);
      return {
        sym:   String(t.symbol || t.instrument_id || "—"),
        strat: _codeForStrategy(t.strategy_id),
        strategy_id: t.strategy_id,
        dir:   dir,
        qty:   qty || 0,
        entry: entry || 0,
        ltp:   ltp,
        pnl:   pnl,
        pnlPct: pnlPct,
        // Items 38 + 53: pg_trades.fetch_open_trades enriches each row with
        // stop_price/atr (from metadata.{SYM}_{dir}_{sl,atr}) and
        // notional_usd/slice_pct so SL · dist / ATR(14) / Capital blocked
        // columns render real values instead of "—".
        stop:  _firstNum(t.stop_price, t.sl_price, t.hard_floor_stop),
        atr:   _firstNum(t.atr, t.atr_value, t.metadata_atr),
        liq:   _firstNum(t.liq_price, t.liquidation_price),
        notional: _num(t.notional_usd) || 0,
        slicePct: _firstNum(t.slice_pct),
        recon: _mapRecon(t.recon_status),
        tif:   String(t.tif || "GTC"),
        age:   _ageFromTs(t.entry_time),
        entryMs: entryMs || 0,
        lastPriceMs: lastPriceMs,
        staleSecs:   staleSecs,
        _iid:  t.instrument_id || "",
        _nt_position_id: t.nt_position_id || "",
      };
    });
    return out;
  }

  function _transformRegime(r) {
    // Backend shape already matches NTStore shape mostly
    return {
      state:        r.state || "—",
      stateLabel:   r.stateLabel || r.state_label || "Unknown",
      btcPrice:     _num(r.btcPrice || r.btc_price) || 0,
      btcSma200:    _num(r.btcSma200 || r.btc_sma200) || 0,
      atrRank:      _num(r.atrRank || r.atr_rank) || 0,
      volThreshold: _num(r.volThreshold || r.vol_threshold) || 0.4,
      longMult:     _num(r.longMult || r.long_mult) || 0,
      shortMult:    _num(r.shortMult || r.short_mult) || 0,
      asOf:         _num(r.asOf || r.as_of) || Date.now(),
      history:      Array.isArray(r.history) ? r.history : [],
    };
  }

  function _transformAudit(rows) {
    // Backend rows: {id, ts, source, actor, strategy_id, action, payload, result, detail, command_id}
    // UI shape:     {t, user, action, target, severity, ip, note}
    if (!Array.isArray(rows)) return [];
    return rows.map(function (r) {
      var tsMs = _num(r.ts);
      if (tsMs && tsMs < 1e12) tsMs = tsMs * 1000;
      var sev = "low";
      var result = String(r.result || "").toLowerCase();
      if (result === "failed" || result === "denied") sev = "high";
      else if (result === "success") sev = "low";
      return {
        t:        tsMs || Date.now(),
        user:     String(r.actor || r.source || "system"),
        action:   String(r.action || "—"),
        target:   String(r.strategy_id || "system"),
        severity: sev,
        ip:       String(r.source || "—"),
        note:     String(r.detail || ""),
      };
    });
  }

  function _transformNotifFeed(rows) {
    // Backend: {id, strategy_id, event_type, payload (JSON), created_at, sent_at, status}
    // UI shape: {t, kind, strat, sym, title, body, sent, state, id}
    if (!Array.isArray(rows)) return [];
    return rows.map(function (r) {
      var payload = r.payload;
      if (typeof payload === "string") {
        try { payload = JSON.parse(payload); } catch (_e) { payload = {raw: payload}; }
      }
      payload = payload || {};
      var tsMs = _num(r.created_at);
      if (tsMs && tsMs < 1e12) tsMs = tsMs * 1000;
      var status = String(r.status || "").toLowerCase();
      return {
        id:    r.id,
        t:     tsMs || Date.now(),
        kind:  String(r.event_type || "info"),
        strat: r.strategy_id ? _codeForStrategy(r.strategy_id) : null,
        sym:   payload.symbol || payload.sym || null,
        title: payload.title || payload.subject || String(r.event_type || "Event"),
        body:  payload.body || payload.message || payload.detail || payload.text || "",
        sent:  status === "sent" ? ["telegram"] : (status === "failed" ? [] : []),
        state: status === "sent" ? "delivered" : (status === "failed" ? "failed" : "pending"),
      };
    });
  }

  function _transformAccount(resp) {
    // Handles two shapes:
    //   Poll shape (account-state endpoint):
    //     { strategies: { sid: { balance_total, balance_free, asset_balances: {USDT:0, BTC:0,...} } } }
    //   SSE shape (NT AccountState event):
    //     { balances: [{asset, total, free, used}], margins: [] }
    if (resp && resp.display_authoritative === true) {
      // Presence checks are deliberate: a valid authoritative zero must stay
      // zero and must never truthiness-fallback to a legacy runner sum.
      var wallet = NTDecimal.string(resp.wallet_balance);
      var margin = NTDecimal.string(resp.margin_balance);
      var available = NTDecimal.string(resp.available_balance);
      return {
        asOf: resp.fetched_at ? Date.parse(resp.fetched_at) : Date.now(),
        total: wallet,
        free: available,
        used: null,
        marginBalance: margin,
        marginRatio: null,
        balances: wallet != null ? [{asset: "USDT", total: wallet, free: available, used: null, usd: wallet}] : [],
        transfers: [],
        status: String(resp.status || "missing"),
        freshness: resp.freshness || null,
        source: resp.source || null,
        pool: resp.pool || null,
        epoch: resp.epoch || null,
        realizedPnl: NTDecimal.string(resp.realized_pnl),
        unrealizedPnl: NTDecimal.string(resp.unrealized_pnl),
        sourceEventTime: resp.source_event_time || null,
        fetchedAt: resp.fetched_at || null,
        displayAuthoritative: true,
        authorityLabel: "Binance signed account observation",
      };
    }

    var total = 0, free = 0;
    var pollUsed = null;
    var assetMap = {};   // asset → {total, free, used, usd}

    if (resp && resp.balances && Array.isArray(resp.balances)) {
      // SSE / NT AccountState shape
      resp.balances.forEach(function (b) {
        var t = _num(b.total) || 0, f = _num(b.free) || 0, u = _num(b.used) || _num(b.locked) || Math.max(0, t - f);
        total += t; free += f;
        var asset = String(b.asset || "").toUpperCase();
        if (asset) assetMap[asset] = {asset: asset, total: t, free: f, used: u, usd: _num(b.usd) || _num(b.value_usdt) || t};
      });
    } else {
      // Poll shape. Multiple futures strategies publish the same shared
      // Binance wallet under different strategy ids; dedupe by account source
      // and keep the freshest snapshot for each account.
      var strategies = (resp && resp.strategies) || {};
      var accounts = {};
      pollUsed = 0;
      Object.keys(strategies).forEach(function (sid) {
        var s = strategies[sid] || {};
        var key = String(s.account_type || "") + "|" + String(s.account_source || s.source || sid);
        var prev = accounts[key];
        if (!prev || ((_num(s._updated_at) || 0) >= (_num(prev._updated_at) || 0))) {
          accounts[key] = s;
        }
      });
      Object.keys(accounts).forEach(function (key) {
        var s = accounts[key] || {};
        var st = _num(s.balance_total) || _num(s.net_capital_usdt) || 0;
        var sf = _num(s.balance_free) || _num(s.available_capital_usdt) || 0;
        var su = _num(s.margin_used);
        if (su == null) su = _num(s.blocked_capital_usdt);
        if (su == null) su = Math.max(0, st - sf);
        total += st; free += sf; pollUsed += su;
        // Per-asset breakdown if provided
        var assetBals = s.asset_balances || {};
        Object.keys(assetBals).forEach(function (asset) {
          var ab = assetBals[asset] || {};
          var at = _num(ab.total) || 0, af = _num(ab.free) || at, au = Math.max(0, at - af);
          if (!assetMap[asset]) assetMap[asset] = {asset: asset, total: 0, free: 0, used: 0, usd: 0};
          assetMap[asset].total += at;
          assetMap[asset].free  += af;
          assetMap[asset].used  += au;
          assetMap[asset].usd   += _num(ab.usd) || at;
        });
      });
    }

    var used = pollUsed != null ? pollUsed : Math.max(0, total - free);
    // Build balances array — always show at least an aggregate USDT row
    var balances = Object.keys(assetMap).map(function (k) { return assetMap[k]; });
    if (!balances.length) {
      balances = [{asset: "USDT", total: total, free: free, used: used, usd: total}];
    }
    return {
      asOf:        Date.now(),
      total:       total,
      free:        free,
      used:        used,
      marginRatio: total > 0 ? (used / total) : 0,
      balances:    balances,
      transfers:   [],
      status:       String((resp && resp.status) || "missing"),
      freshness:    (resp && resp.freshness) || null,
      source:       (resp && resp.source) || null,
      pool:         (resp && resp.pool) || null,
      epoch:        (resp && resp.epoch) || null,
      marginBalance:null,
      realizedPnl:  null,
      unrealizedPnl:null,
      sourceEventTime: (resp && resp.source_event_time) || null,
      fetchedAt:    (resp && resp.fetched_at) || null,
      displayAuthoritative: false,
      authorityLabel: "legacy journal estimate — not account authority",
    };
  }

  function _transformSystemHealth(adminHealth) {
    // Backend: {ts, ok, subsystems: {sqlite, pg, pg_upnl, binance_ws, binance_rest, recon}}
    var sub = (adminHealth && adminHealth.subsystems) || {};
    function probe(s) {
      if (!s) return {state: "—", detail: "not reported"};
      return {state: s.ok ? "running" : "stopped", detail: String(s.detail || "")};
    }

    // Binance WS/REST: prefer subsystem data, then fall back to _wsHealthByComponent
    var wsHealth = sub.binance_ws;
    if (!wsHealth) {
      var wsComp = (NTData._wsHealthByComponent || {});
      var wsKey = Object.keys(wsComp).find(function (k) { return k.indexOf("binance") !== -1; });
      if (wsKey) wsHealth = {ok: wsComp[wsKey].connected !== false, detail: wsComp[wsKey].detail || ""};
    }
    var restHealth = sub.binance_rest;

    // Recon: prefer subsystem data, then _reconStatus aggregate
    var reconSub = sub.recon;
    var reconState = "—";
    var reconDetail = "not reported";
    var reconLastRunS = 0, reconSymbols = 0, reconConflicts = 0;
    if (reconSub) {
      reconState  = reconSub.ok ? "clean" : "drift";
      reconDetail = String(reconSub.detail || "");
    } else {
      var reconStatuses = Object.values(NTData._reconStatus || {});
      if (reconStatuses.length) {
        reconConflicts = reconStatuses.reduce(function (a, r) { return a + (r.conflicts || 0); }, 0);
        reconSymbols   = reconStatuses.reduce(function (a, r) { return a + (r.symbols_checked || 0); }, 0);
        reconLastRunS  = reconStatuses.reduce(function (a, r) { return Math.max(a, r.age_s || 0); }, 0);
        reconState     = reconConflicts > 0 ? "drift" : "clean";
        reconDetail    = reconConflicts + " conflicts · " + reconSymbols + " symbols";
      }
    }

    return {
      ntCore:      {state: adminHealth && adminHealth.ok ? "running" : "degraded", detail: "NUIBridgeActor · MessageBus"},
      pg:          probe(sub.pg),
      sqlite:      probe(sub.sqlite),
      binanceWS:   wsHealth   ? {state: wsHealth.ok   ? "running" : "stopped", detail: wsHealth.detail   || ""} : {state: "—", detail: "not reported"},
      binanceREST: restHealth ? {state: restHealth.ok ? "running" : "stopped", detail: restHealth.detail || ""} : {state: "—", detail: "not reported"},
      sse:         {state: NTData.sseConnected ? "running" : "stopped", detail: NTData.sseConnected ? "connected" : "disconnected", clients: 1},
      recon:       {state: reconState, detail: reconDetail, lastRunS: reconLastRunS, symbolsChecked: reconSymbols, conflicts: reconConflicts},
      manager:     probe(sub.manager) || {state: adminHealth && adminHealth.ok ? "running" : "—", detail: ""},
    };
  }

  // Merged risk engine limits (risk-status + max-notionals + rate-utilization)
  var _riskLimits   = {};   // sid → {maxNotional, maxPosSize, maxOrdersMin, haltThresh}
  var _riskRateUtil = {};   // sid → {curOrdersMin}
  var _riskRateRows = [];   // flat rows from /risk/rate-utilization for Health page

  // Shared circuit-state mapping — UI contract is {normal|armed|tripped}.
  function _circuitFromState(state) {
    var s = String(state || "").toLowerCase();
    if (s === "halted")   return "tripped";
    if (s === "reducing") return "armed";
    return "normal";
  }

  function _transformRiskEngine(riskResp, rejectionsResp) {
    var strategies = (riskResp && riskResp.strategies) || [];
    var perStrategy = strategies.map(function (r) {
      var sid = r.strategy_id;
      var code = _codeForStrategy(sid);
      var state = String(r.trading_state || "UNKNOWN").toLowerCase();
      var lim = _riskLimits[sid] || {};
      var util = _riskRateUtil[sid] || {};
      return {
        strat:        code,
        maxNotional:  _num(lim.max_notional)   || 0,
        curNotional:  _num(r.equity)            || 0,
        maxPosSize:   _num(lim.max_positions)   || 0,
        curPosSize:   _num(r.open_positions)    || 0,
        maxOrdersMin: _num(lim.max_orders_min)  || 0,
        curOrdersMin: _num(util.orders_min)     || 0,
        rateUtil:      util,
        circuit:      _circuitFromState(state),
        haltThresh:   _num(lim.halt_thresh)     || -0.25,
        drawdownPct:  r.drawdown_pct == null ? null : _num(r.drawdown_pct),
        drawdownBases:(r.drawdown_bases && typeof r.drawdown_bases === "object")
          ? r.drawdown_bases : {},
      };
    });
    var rejRows = (rejectionsResp && rejectionsResp.rejections) || [];
    var rejections = rejRows.map(function (x) {
      // Audit-FIX: ts_event is BIGINT nanoseconds in PG (NT-core convention),
      // not seconds. Pre-fix tsMs stayed at ~1.778e18 ns, so Date.now() - t
      // went massively negative and the UI clamped to "0s ago" for every
      // rejection. Handle the same way fills/order_events transforms do.
      var tsMs = _num(x.ts_event) || _num(x.created_at);
      if (tsMs && tsMs >= 1e15)      tsMs = Math.floor(tsMs / 1e6);   // ns → ms
      else if (tsMs && tsMs < 1e12)  tsMs = tsMs * 1000;              // s → ms
      else if (typeof x.ts_event === "string") tsMs = _parseTs(x.ts_event);
      else if (typeof x.created_at === "string") tsMs = _parseTs(x.created_at);
      return {
        t:      tsMs || Date.now(),
        strat:  _codeForStrategy(x.strategy_id),
        sym:    String(x.instrument_id || "—"),
        reason: String(x.reason || x.event_type || "REJECTED"),
        detail: String(x.detail || x.reason || ""),
      };
    });
    return {perStrategy: perStrategy, rejections: rejections, rateUtilization: _riskRateRows};
  }

  function _riskRateRowsFromResponse(d) {
    if (!d) return [];
    if (Array.isArray(d.utilization)) return d.utilization;
    if (Array.isArray(d.strategies)) return d.strategies;
    if (d.strategies && typeof d.strategies === "object") return Object.values(d.strategies || {});
    return Array.isArray(d) ? d : [];
  }

  function _applyRiskRateUtilization(d) {
    _riskRateRows = _riskRateRowsFromResponse(d).map(function (r) {
      var submit = (r && r.submit) || {};
      var modify = (r && r.modify) || {};
      var safety = (r && r.safety_backlog) || {};
      var sid = r.strategy_id;
      _riskRateUtil[sid] = {
        orders_min: _num(r.orders_per_min) || _num(r.cur_orders_min) || _num(submit.sent_count) || 0,
        submit_qsize: _num(submit.qsize) || 0,
        modify_qsize: _num(modify.qsize) || 0,
        submit_is_limiting: !!submit.is_limiting,
        modify_is_limiting: !!modify.is_limiting,
        submit_limit: _num(submit.limit),
        modify_limit: _num(modify.limit),
        safety_backlog: safety,
        max_order_submit_safety_rate: r.max_order_submit_safety_rate,
      };
      _riskLimits[sid] = _riskLimits[sid] || {};
      _riskLimits[sid].max_orders_min = _num(r.max_orders_per_min) || _num(r.max_orders_min) || _num(submit.limit);
      return {
        strategy_id: sid,
        strat: _codeForStrategy(sid),
        submit: submit,
        modify: modify,
        safety_backlog: safety,
        max_order_submit_safety_rate: r.max_order_submit_safety_rate,
        ts_calculated: r.ts_calculated,
      };
    }).filter(function (r) { return !!r.strategy_id; });
    if (window.NTStore.riskEngine) {
      window.NTStore.riskEngine.rateUtilization = _riskRateRows;
    }
  }

  function _transformLocks(locksResp, sid) {
    var rows = Array.isArray(locksResp) ? locksResp : (locksResp && locksResp.locks) || [];
    var code = _codeForStrategy(sid);
    return rows.filter(function (l) { return l.is_active !== 0; }).map(function (l) {
      return {
        sym:    String(l.pair || l.symbol || "—"),
        strat:  code,
        state:  "LOCKED",
        reason: String(l.reason || ""),
        since:  _parseTs(l.created_at) || Date.now(),
        until:  _parseTs(l.locked_until),
        note:   "side=" + (l.side || "both"),
        _id:    l.id,
        _sid:   sid,
      };
    });
  }

  function _transformFills(tradesResp, sid) {
    // Backend: {trades: [{entry_price, exit_price, entry_time, exit_time, pnl_abs,
    //   direction, reason, stake_amount, amount, symbol, peak_qty, duration_ns,
    //   avg_px_close, realized_return, commissions, ...}]}
    var rows = (tradesResp && tradesResp.trades) || [];
    var code = _codeForStrategy(sid);
    var out = [];
    rows.forEach(function (r) {
      var dir = _normDir(r.direction);
      var side = dir === "long" ? "buy" : "sell";
      var qty = _num(r.amount) || 0;
      var entryPx = _num(r.entry_price) || 0;
      var exitPx  = _num(r.exit_price)  || 0;
      var feePct  = _num(r.fee_pct)     || 0;
      // Extended fields from AL-P2-POS-001 / 19_precision_and_position_fields.sql
      var extended = {
        peakQty:         _num(r.peak_qty),
        durationNs:      _num(r.duration_ns),
        avgPxClose:      _num(r.avg_px_close),
        realizedReturn:  _num(r.realized_return),
        commissions:     r.commissions || null,
      };
      var entryTs = _parseTs(r.entry_time);
      var exitTs  = _parseTs(r.exit_time);
      if (entryTs != null) {
        out.push(Object.assign({
          t: entryTs, strat: code, sym: String(r.symbol || "—"),
          side: side, px: entryPx, qty: qty,
          fee: feePct * entryPx * qty,
          kind: "entry",
        }, extended));
      }
      if (exitTs != null) {
        // Prefer avg_px_close (VWAP) over exit_price (last fill) when available.
        var closePx = extended.avgPxClose != null ? extended.avgPxClose : exitPx;
        out.push(Object.assign({
          t: exitTs, strat: code, sym: String(r.symbol || "—"),
          side: side === "buy" ? "sell" : "buy", px: closePx, qty: qty,
          fee: feePct * closePx * qty,
          kind: String(r.reason || "exit").indexOf("stop") !== -1 ? "stop" : "exit",
        }, extended));
      }
    });
    return out;
  }

  // DP-33: __NUI namespace — single non-enumerable property; shims for
  // backwards-compatible access to the old window._ntForceUpdate pattern.
  Object.defineProperty(window, "__NUI", {
    value: {},
    writable: false, configurable: false, enumerable: false,
  });

  // ─── Global store ──────────────────────────────────────────────────────────
  window.NTData = {
    loading:        true,
    sseConnected:   false,
    lastFetchTs:    0,
    _sidToCode:     {},   // exposed for debugging
    _killSwitch:    null,
    _componentAlerts: [],
    _fundingRates:  [],
    _wsHealthByComponent: {},
    _instrumentAlerts: [],
    _reconAlerts:   [],
    _reconStatus:   {},
    _riskState:     {},
    _queueAlerts:   [],
    _posCheckDisc:  [],
    _heartbeatStale: [],
    _heartbeatRecovered: [],
    _signalEvents:  [],
    _cacheIntegrityFails: [],
    _externalOrders: [],
    _statsCalc:     {},
    _indexPrices:   {},
    _upnlStreamMetrics: {},
    _commandMetrics: {},
    _componentHealth: {components: []},
    _quotes:        {quotes: []},
    _marketTicker:  {tickers: []},
    _accountState:  {strategies: {}},
    _runnerAccountState: null,
    _sysinfo:       {},
    _systemStats:   {},   // /api/v1/admin/system-stats
    _dbStats:       {},   // /api/v1/admin/db-stats
    _adapterConfig: {},   // /api/v1/adapter-config
    _portfolioStatsAll: {}, // /api/v1/stats (per-strategy 19+ stat_names)
    _configMeta:         {},   // sid → {key: {type, runtime_safe, bounds, description}} (INT-009)
    _perStrategyFills:   {},   // sid → fills
    _perStrategyLocks:   {},   // sid → locks
    _stratFunding:       {},   // code → [{ts_event,instrument_id,pnl_change,adjustment_type}]
  };

  // ─── Toast bus ─────────────────────────────────────────────────────────────
  function _toast(title, body, tone, ttlMs) {
    var host = document.getElementById("nt-toasts");
    if (!host) return;
    var el = document.createElement("div");
    el.className = "toast " + (tone || "info");
    el.innerHTML = '<div class="t-title"></div><div class="t-body"></div>';
    el.querySelector(".t-title").textContent = title || "";
    el.querySelector(".t-body").textContent = body || "";
    host.appendChild(el);
    setTimeout(function () {
      el.style.transition = "opacity 200ms, transform 200ms";
      el.style.opacity = "0";
      el.style.transform = "translateY(6px)";
      setTimeout(function () { el.remove(); }, 220);
    }, ttlMs || 4500);
  }

  function _queryString(params) {
    var qs = new URLSearchParams();
    Object.keys(params || {}).forEach(function (k) {
      var v = params[k];
      if (v == null || v === "" || v === "all") return;
      qs.set(k, v);
    });
    return qs.toString();
  }

  function _applyMarketTicker(d) {
    var rows = (d && Array.isArray(d.tickers)) ? d.tickers : [];
    NTData._marketTicker = d || {tickers: []};
    if (!rows.length) return [];
    var out = rows.map(function (q) {
      return {
        sym:    _symRoot(q.sym || q.symbol || q.instrument_id),
        px:     _num(q.px || q.price || q.last_price) || 0,
        dPct:   _num(q.dPct || q.d_pct || q.priceChangePercent) || 0,
        source: String(q.source || ""),
        asOf:   _num(q.asOf || q.as_of) || 0,
        ageS:   _num(q.ageS || q.age_s),
        stale:  q.stale === true,
      };
    }).filter(function (q) { return q.sym; });
    if (out.length) window.NTStore.ticker = out;
    return out;
  }

  function fetchMarketTicker() {
    return apiFetch("/api/v1/market-ticker?symbols=BTC,ETH,SOL")
      .then(function (r) { return r.json(); })
      .then(function (d) {
        _applyMarketTicker(d);
        if (window._ntForceUpdate) window._ntForceUpdate();
        return d;
      })
      .catch(function (e) { console.warn("[NTData] market-ticker:", e.message); });
  }

  function _identityRepairDetailIsOwned(owner) {
    return !!owner && _identityRepairDetailOwner === owner &&
      owner.epoch === _identityRepairDetailSeq;
  }

  function _revokeIdentityRepairDetail(notify) {
    _identityRepairDetailSeq += 1;
    _identityRepairDetailOwner = null;
    if (window.NTStore && window.NTStore.identityRepairs) {
      window.NTStore.identityRepairs.detail = null;
    }
    if (notify !== false && window._ntForceUpdate) window._ntForceUpdate();
  }

  // ─── NTBus: command + lifecycle helpers for components ────────────────────
  // This is what action buttons call. Every write operation goes through here.
  window.NTBus = {
    toast: _toast,
    apiFetch: apiFetch,
    forceUpdate: function () { if (window._ntForceUpdate) window._ntForceUpdate(); },

    refreshAccountState: function () {
      return apiFetch("/api/v1/account-state").then(function (r) { return r.json(); })
        .then(function (d) {
          NTData._accountState = d;
          window.NTStore.account = _transformAccount(d);
          if (window._ntForceUpdate) window._ntForceUpdate();
          return d;
        });
    },

    refreshAccountingReconciliation: function (poolId) {
      if (!poolId) return Promise.resolve(null);
      return apiFetch("/api/v1/accounting/pools/" + encodeURIComponent(poolId) + "/reconciliation")
        .then(function (r) { return r.json(); })
        .then(function (data) {
          window.NTStore.accountingReconciliation = data;
          if (window._ntForceUpdate) window._ntForceUpdate();
          return data;
        });
    },

    previewAccountingReset: function (poolId, reason) {
      return apiFetch("/api/v1/accounting/pools/" + encodeURIComponent(poolId) + "/reset/preview", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({reason: reason}),
      }).then(function (r) { return r.json(); });
    },

    executeAccountingReset: function (action) {
      var poolId = action && action._accountingPoolId;
      var preview = action && action._accountingPreview;
      if (!poolId || !preview) return Promise.reject(new Error("Accounting reset preview is missing"));
      return apiFetch("/api/v1/accounting/pools/" + encodeURIComponent(poolId) + "/reset", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          preview_id: preview.preview_id,
          preview_token: preview.preview_token,
          payload_hash: preview.payload_hash,
          source_hash: preview.source_hash,
        }),
      }).then(function (r) { return r.json(); }).then(function (result) {
        _toast("Accounting reset complete", "New epoch is active with entries blocked", "info", 30000);
        var tolerateRefreshFailure = function (error) {
          _toast("Accounting view refresh failed", String(error && error.message || error), "warn");
          return null;
        };
        return Promise.all([
          window.NTBus.refreshAccountState().catch(tolerateRefreshFailure),
          window.NTBus.refreshAccountingReconciliation(poolId).catch(tolerateRefreshFailure),
        ]).then(function () { return result; });
      });
    },

    previewCapitalAdjustment: function (poolId, reason, targets) {
      return apiFetch("/api/v1/accounting/pools/" + encodeURIComponent(poolId) + "/capital-adjustments/preview", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({reason: reason, targets: targets}),
      }).then(function (r) { return r.json(); });
    },

    executeCapitalAdjustment: function (action) {
      var poolId = action && action._accountingPoolId;
      var preview = action && action._capitalAdjustmentPreview;
      if (!poolId || !preview) return Promise.reject(new Error("Capital adjustment preview is missing"));
      return apiFetch("/api/v1/accounting/pools/" + encodeURIComponent(poolId) + "/capital-adjustments/execute", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          preview_id: preview.preview_id,
          preview_token: preview.preview_token,
          reason: action._capitalAdjustmentReason,
          targets: action._capitalAdjustmentTargets,
        }),
      }).then(function (r) { return r.json(); }).then(function (result) {
        _toast("Capital adjustment complete", "Fixed-capital transfer recorded; HOUSE and strategy basis refreshed", "info", 30000);
        return fetchAllData().then(function () { return result; });
      });
    },

    recoverCapitalReservation: function (poolId, reservationId, reason) {
      return apiFetch("/api/v1/accounting/pools/" + encodeURIComponent(poolId) +
        "/reservations/" + encodeURIComponent(reservationId) + "/recover", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({reason: reason}),
      }).then(function (r) { return r.json(); }).then(function (result) {
        _toast("Reservation recovered", "Proven orphan released with an atomic audit record", "info", 30000);
        return fetchAllData().then(function () { return result; });
      });
    },

    // Strategy lifecycle
    startStrategy: function (sid)  { return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/start",  {method: "POST"}).then(_afterCmd(sid, "start")); },
    stopStrategy:  function (sid)  { return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/stop",   {method: "POST"}).then(_afterCmd(sid, "stop")); },
    pauseStrategy: function (sid)  { return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/pause",  {method: "POST"}).then(_afterCmd(sid, "pause")); },
    resumeStrategy: function (sid) { return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/resume", {method: "POST"}).then(_afterCmd(sid, "resume")); },
    reloadConfig:  function (sid)  { return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/reload_config", {method: "POST"}).then(_afterCmd(sid, "reload")); },
    resetHalt:     function (sid)  { return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/reset_halt",    {method: "POST"}).then(_afterCmd(sid, "reset halt")); },

    forceExit: function (sid, tradeId, orderType, symbol) {
      // Backend uses Freqtrade-compatible field names (no underscore):
      // tradeid (int|"all"), ordertype. See manager.py:1058-1061.
      // 3G-A: forward the symbol when closing a single leg so the endpoint can
      // resolve/validate the position even when tradeId is the nt_position_id
      // string (the live_trades PK wasn't on the position object).
      var payload = {tradeid: tradeId || "all", ordertype: orderType || "market"};
      if (symbol) payload.symbol = symbol;
      return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/forceexit", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload),
      }).then(_afterCmd(sid, "force exit")).catch(function (err) {
        // I-3 (R1/C1): the endpoint returns 200 "queued" on success; the close
        // then completes ASYNC and the position vanishes — which previously
        // surfaced as a scary "error" (the GRASS false-failure). BUT a force_exit
        // reject is a pre-enqueue failure (nothing closed), and the per-position
        // 404 ("could not be found — refresh the page and retry") can ALSO mean
        // the targeting lookup MISSED a STILL-OPEN position (post-restart
        // re-adoption under the venue PositionId). So NEVER claim "closed" — on
        // exactly that 404, show a NEUTRAL verify prompt + refresh so the operator
        // confirms via the live Positions list. Any OTHER error propagates.
        var m = String((err && err.message) || err || "");
        if (/could not be found.*refresh the page and retry/i.test(m)) {
          _toast("force exit · " + _codeForStrategy(sid),
                 "exit submitted — refresh Positions to confirm it closed", "warn");
          fetchAllData();
          return;  // neutral: makes no false success/failure claim
        }
        throw err;
      });
    },

    // DP-14: atomic kill switch — single POST to /api/v1/kill-switch replaces
    // per-strategy fan-out. Backend applies halt transactionally and returns
    // {halted_count}. Optional mode param: "halt" (default) or "halt_flat".
    killSwitch: function (mode) {
      return apiFetch("/api/v1/kill-switch", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({mode: mode || "halt"}),
      }).then(function (r) { return r.json(); })
        .then(function (d) {
          var n = (d && d.halted_count) || "?";
          if (d && d.mode === "halt_flat") {
            // M-CL5: halt_flat sets REDUCING + market-closes all open positions
            // (a HALTED RiskEngine would deny the close). Strategies end in
            // REDUCING; the operator issues a plain Halt afterward to reach
            // HALTED once every strategy is flat.
            _toast("Kill switch — flattening",
              n + " strategies → REDUCING; closing all open positions. " +
              (d.next_step || "Issue Halt once every strategy is flat to fully HALT."),
              "neg", 12000);
          } else {
            _toast("Kill switch armed", n + " strategies → HALTED", "neg");
          }
          fetchAllData();
        })
        .catch(function (e) {
          console.error("[kill] atomic kill-switch failed:", e);
          _toast("Kill switch FAILED", String(e && e.message || e), "neg", 10000);
        });
    },

    addLock: function (sid, pair, hours, reason) {
      var until = new Date(Date.now() + (hours || 1) * 3600e3).toISOString();
      return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/locks", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({pair: pair, locked_until: until, reason: reason || "manual", side: "both"}),
      }).then(function () { _toast("Lock added", pair + " · " + (reason || "manual"), "info"); fetchAllData(); });
    },
    deleteLock: function (sid, lockId) {
      return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/locks/" + encodeURIComponent(lockId), {method: "DELETE"})
        .then(function () { _toast("Lock cleared", "ID " + lockId, "info"); fetchAllData(); });
    },

    // Backend expects a flat {event_type: bool} dict. Each key becomes a
    // metadata row 'notify_<event_type>' internally. See manager.py:1781.
    setNotifConfig: function (key, enabled) {
      var body = {};
      body[key] = !!enabled;
      return apiFetch("/api/v1/notifications/config", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(body),
      }).then(function () { _toast("Notification · " + key, enabled ? "enabled" : "disabled", "info"); });
    },

    // DP-14: flat+halt in one atomic backend call (mode="halt_flat").
    killSwitchFlat: function () {
      return NTBus.killSwitch("halt_flat");
    },

    // Reset kill switch — move every strategy back to ACTIVE risk state.
    resetKillSwitch: function () {
      var sids = ((window.NTStore && NTStore.strategies) || []).map(function (s) { return s.id; });
      return Promise.all(sids.map(function (sid) {
        return apiFetch("/api/v1/risk/set-state", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({strategy_id: sid, state: "ACTIVE"}),
        }).catch(function (e) { console.warn("[reset-kill] " + sid, e); });
      })).then(function () {
        _toast("Kill switch reset", sids.length + " strategies → ACTIVE", "info");
        if (window.NTStore && NTStore.manager) NTStore.manager.killSwitch = false;
        fetchAllData();
      });
    },

    // Show container logs in a modal (used by Health page "Logs" button).
    // Backend response shape: {container, lines: [{stream:"stdout|stderr", line:"..."}], count}
    // Each entry is an object — must extract .line and strip the leading Docker
    // RFC3339 timestamp that socket-proxy prepends (we already have ts from the
    // strategy-side logger, so the outer one is noise).
    showContainerLogs: function (containerName) {
      if (!containerName) { _toast("View logs", "Missing container name", "warn"); return; }
      var host = document.getElementById("nt-logs-modal");
      if (!host) {
        host = document.createElement("div");
        host.id = "nt-logs-modal";
        host.style.cssText = "position:fixed;inset:0;z-index:250;background:rgba(0,0,0,0.72);display:flex;align-items:center;justify-content:center;padding:16px;";
        host.addEventListener("click", function (e) { if (e.target === host) host.remove(); });
        document.body.appendChild(host);
      } else {
        host.innerHTML = "";
      }
      host.innerHTML =
        '<div style="width:min(1100px,100%);max-height:85vh;background:var(--bg-2);border:1px solid var(--line);border-radius:var(--radius);display:flex;flex-direction:column;">' +
        '<div style="padding:12px 16px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:10px;">' +
          '<div style="flex:1;"><div id="nt-logs-title" style="font-weight:600;font-size:13px;">Container logs</div>' +
            '<div class="dim" style="font-size:11px;font-family:var(--font-mono);" id="nt-logs-sub">Loading last <span id="nt-logs-tail">500</span> lines…</div>' +
          '</div>' +
          '<label style="display:inline-flex;align-items:center;gap:4px;font-size:11px;color:var(--text-2);cursor:pointer;">' +
            '<input id="nt-logs-stderr" type="checkbox" checked style="margin:0;"/> stderr' +
          '</label>' +
          '<div class="view-seg" style="display:inline-flex;">' +
            '<button class="on" data-tail="200" id="nt-logs-200">200</button>' +
            '<button data-tail="500" id="nt-logs-500">500</button>' +
            '<button data-tail="2000" id="nt-logs-2000">2000</button>' +
          '</div>' +
          '<button id="nt-logs-refresh" class="ibtn">↻</button>' +
          '<button id="nt-logs-close" class="ibtn">Close</button>' +
        '</div>' +
        '<pre id="nt-logs-body" style="flex:1;margin:0;padding:14px 16px;overflow:auto;font-family:var(--font-mono);font-size:11.5px;line-height:1.55;color:var(--text-2);white-space:pre-wrap;word-break:break-word;min-height:300px;">Loading…</pre>' +
        '</div>';
      var titleEl = document.getElementById("nt-logs-title");
      if (titleEl) titleEl.textContent = "Container logs · " + containerName;

      var state = {tail: 500, stderr: true};
      function _fetch() {
        var body = document.getElementById("nt-logs-body");
        body.textContent = "Loading…";
        var tailEl = document.getElementById("nt-logs-tail");
        if (tailEl) tailEl.textContent = String(state.tail);
        var url = "/api/v1/admin/container-logs?container=" + encodeURIComponent(containerName)
                + "&lines=" + state.tail + "&stderr=" + (state.stderr ? "true" : "false");
        apiFetch(url).then(function (r) { return r.json(); }).then(function (d) {
          var arr = Array.isArray(d && d.lines) ? d.lines : [];
          if (!arr.length) { body.textContent = "(no output in last " + state.tail + " lines)"; return; }
          // Strip ANSI escape codes + Docker's leading RFC3339 timestamp.
          var ansi = /\x1b\[[0-9;]*[A-Za-z]/g;
          var isoLead = /^\S+Z\s+/;
          var out = arr.map(function (row) {
            if (row && typeof row === "object") {
              var txt = String(row.line || "");
              txt = txt.replace(ansi, "").replace(isoLead, "");
              return (row.stream === "stderr" ? "! " : "  ") + txt;
            }
            return String(row || "");
          }).join("\n");
          body.textContent = out;
          body.scrollTop = body.scrollHeight;
          var sub = document.getElementById("nt-logs-sub");
          if (sub) sub.textContent = arr.length + " lines · last update " + new Date().toLocaleTimeString();
        }).catch(function (e) {
          body.textContent = "Error fetching logs: " + (e && e.message || String(e));
        });
      }

      document.getElementById("nt-logs-close").addEventListener("click", function () { host.remove(); });
      document.getElementById("nt-logs-refresh").addEventListener("click", _fetch);
      document.getElementById("nt-logs-stderr").addEventListener("change", function (e) {
        state.stderr = e.target.checked; _fetch();
      });
      ["200", "500", "2000"].forEach(function (n) {
        var b = document.getElementById("nt-logs-" + n);
        if (b) b.addEventListener("click", function () {
          state.tail = parseInt(n, 10);
          ["200","500","2000"].forEach(function (m) {
            var bb = document.getElementById("nt-logs-" + m);
            if (bb) bb.classList.toggle("on", m === n);
          });
          _fetch();
        });
      });
      _fetch();
    },

    logout: function () {
      _accessToken = null;
      _refreshToken = null;
      document.cookie = "nautilus_session=; Max-Age=0; Path=/";
      document.cookie = "nautilus_csrf=; Max-Age=0; Path=/";
      showLoginOverlay("Logged out");
    },

    refreshData: function () { return fetchAllData(); },
    refreshMarketTicker: function () { return fetchMarketTicker(); },

    revokeIdentityRepairDetail: function () {
      _revokeIdentityRepairDetail(true);
    },

    fetchIdentityRepairDetail: function (repairId, candidateVersion) {
      var owner = {
        repairId: repairId,
        candidateVersion: candidateVersion,
        epoch: ++_identityRepairDetailSeq,
      };
      _identityRepairDetailOwner = owner;
      if (window.NTStore && window.NTStore.identityRepairs) {
        window.NTStore.identityRepairs.detail = null;
      }
      if (window._ntForceUpdate) window._ntForceUpdate();
      return apiFetch("/api/v1/identity-repairs/" + encodeURIComponent(repairId))
        .then(function (r) { return r.json(); })
        .then(function (d) {
          if (!_identityRepairDetailIsOwned(owner) ||
              !d || !d.repair ||
              d.repair.repair_id !== owner.repairId ||
              d.repair.candidate_version !== owner.candidateVersion) {
            return null;
          }
          window.NTStore.identityRepairs.detail = d || null;
          if (window._ntForceUpdate) window._ntForceUpdate();
          return d;
        })
        .catch(function (error) {
          if (!_identityRepairDetailIsOwned(owner)) return null;
          throw error;
        });
    },

    queueIdentityRepair: function (repairId, candidateVersion) {
      return apiFetch("/api/v1/identity-repairs/commands", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          repair_id: repairId,
          expected_candidate_version: candidateVersion,
        }),
      }).then(function (r) { return r.json(); })
        .then(function (d) {
          _toast(
            "Identity repair queued",
            "Fresh venue proof and post-commit verification are still required.",
            "warn",
            9000
          );
          return fetchAllData().then(function () { return d; });
        });
    },

    fetchPortfolioPnl: function (range, period) {
      range = range || "All";
      period = period || "day";
      var url = "/api/v1/reports/portfolio-realized-pnl?range=" +
                encodeURIComponent(range) + "&period=" + encodeURIComponent(period);
      return apiFetch(url)
        .then(function (r) { return r.json(); })
        .then(function (d) {
          var out = d || {};
          out.points = Array.isArray(out.points) ? out.points : [];
          out.summary = out.summary || { total_realized_pnl: 0, buckets: 0, first_ts: null, last_ts: null };
          window.NTStore.portfolioPnl = out;
          if (window._ntForceUpdate) window._ntForceUpdate();
          return out;
        });
    },

    fetchTradeJournal: function (params) {
      var qs = _queryString(params || {});
      var url = "/api/v1/reports/trade-journal" + (qs ? "?" + qs : "");
      return apiFetch(url)
        .then(function (r) { return r.json(); })
        .then(function (d) {
          window.NTStore.tradeJournal = (d && Array.isArray(d.journal)) ? d.journal : [];
          if (window._ntForceUpdate) window._ntForceUpdate();
          return d || {journal: [], total: 0};
        });
    },

    downloadTradeJournalCsv: function (params) {
      var qs = _queryString(params || {});
      var url = "/api/v1/reports/trade-journal.csv" + (qs ? "?" + qs : "");
      return apiFetch(url)
        .then(function (r) { return r.blob(); })
        .then(function (blob) {
          var objectUrl = URL.createObjectURL(blob);
          var a = document.createElement("a");
          var suffix = (params && params.strategy) ? params.strategy : "all";
          a.href = objectUrl;
          a.download = "trade_journal_" + suffix + ".csv";
          document.body.appendChild(a);
          a.click();
          setTimeout(function () { URL.revokeObjectURL(objectUrl); a.remove(); }, 100);
          _toast("Trade journal", "CSV download started", "info");
        });
    },

    // DP-10: on-demand equity detail fetch for the drill-down chart.
    // Returns a promise resolving to {values, timestamps, isHourly} or null.
    // _equitySeq guards against stale responses from slow range changes.
    fetchEquity: function (sid, range) {
      var seq = ++_equitySeq;
      range = range || "All";
      var limit = range === "1D" ? 96 : range === "1W" ? 168 : range === "1M" ? 360 : 500;
      var isHourly = (range === "1D");
      var url = "/api/v1/strategies/" + encodeURIComponent(sid) +
                "/equity?limit=" + limit + "&range=" + encodeURIComponent(range);
      return apiFetch(url)
        .then(function (r) { return r.json(); })
        .then(function (d) {
          if (seq !== _equitySeq) return null;
          var arr = (d && Array.isArray(d.snapshots)) ? d.snapshots
                  : Array.isArray(d) ? d : [];
          if (!arr.length) return null;
          var values = arr.map(function (x) { return _num(x.equity) || 0; });
          var timestamps = arr.map(function (x) { return x.ts || x.timestamp || null; });
          window.NTStore.equity = window.NTStore.equity || {};
          window.NTStore.equity[sid] = values;
          return { values: values, timestamps: timestamps, isHourly: isHourly };
        })
        .catch(function () { return null; });
    },

    // Item 46/48: re-seed the live-logs buffer (e.g. on Logs page mount).
    refreshLogs: function () { return _seedLogBuffer(); },

    // Nautilus core JSON/JSONL logs. Keep this separate from the existing
    // Postgres/SSE nui_logs Live logs buffer so operators can distinguish UI
    // events from durable Nautilus engine/component logs.
    fetchCoreLogs: function (sid, filters) {
      filters = filters || {};
      if (!sid) return Promise.resolve({logs: [], log_count: 0, log_dir: ""});
      var params = Object.assign({limit: 200, max_bytes: 1048576}, filters);
      var qs = _queryString(params);
      var url = "/api/v1/strategies/" + encodeURIComponent(sid) + "/core_logs" + (qs ? "?" + qs : "");
      window.NTStore.coreLogs = window.NTStore.coreLogs || {};
      window.NTStore.coreLogs.loading = true;
      window.NTStore.coreLogs.error = "";
      window.NTStore.coreLogs.strategyId = sid;
      window.NTStore.coreLogs.filters = filters;
      if (window._ntForceUpdate) window._ntForceUpdate();
      return apiFetch(url)
        .then(function (r) { return r.json(); })
        .then(function (d) {
          var rows = (d && Array.isArray(d.logs)) ? d.logs : [];
          window.NTStore.coreLogs = {
            rows: rows,
            strategyId: sid,
            logDir: (d && d.log_dir) || "",
            filters: filters,
            loading: false,
            error: "",
          };
          if (window._ntForceUpdate) window._ntForceUpdate();
          return d || {logs: [], log_count: 0, log_dir: ""};
        })
        .catch(function (e) {
          window.NTStore.coreLogs = {
            rows: [],
            strategyId: sid,
            logDir: "",
            filters: filters,
            loading: false,
            error: String(e && e.message || e),
          };
          if (window._ntForceUpdate) window._ntForceUpdate();
          throw e;
        });
    },

    // Item 40: server-side durable dismissal for the Failed Entries panel.
    // body shapes: {row_ids:[...]}, {strategy, symbol}, or {all:true}.
    dismissFailedEntries: function (body) {
      return apiFetch("/api/v1/reports/failed-entries/dismiss", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(body || {}),
      })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          if (NTBus.refreshFailedEntries) return NTBus.refreshFailedEntries().then(function () { return d; });
          return d;
        });
    },

    // ── Per-position: modify stop / reduce / resubmit ────────────────────
    modifyStop: function (sid, tradeId, newSl) {
      return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) +
                      "/trades/" + encodeURIComponent(tradeId) + "/modify_stop", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({new_sl: newSl}),
      }).then(_afterCmd(sid, "modify stop @" + newSl));
    },
    reducePosition: function (sid, tradeId, reducePct, reduceQty) {
      var body = {};
      if (reducePct != null) body.reduce_pct = reducePct;
      else if (reduceQty != null) body.reduce_qty = reduceQty;
      return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) +
                      "/trades/" + encodeURIComponent(tradeId) + "/reduce", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify(body),
      }).then(_afterCmd(sid, "reduce " + (reducePct ? reducePct + "%" : reduceQty)));
    },
    resubmitOrder: function (sid, params) {
      return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/orders/resubmit", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify(params || {}),
      }).then(_afterCmd(sid, "resubmit order"));
    },

    // ── Reconciliation ────────────────────────────────────────────────────
    reconcileAll: function () {
      return apiFetch("/api/v1/admin/reconcile", {method: "POST"})
        .then(function (r) { return r.json(); })
        .then(function (d) {
          _toast("Reconcile all", (d.count || 0) + " strategies queued", "info");
          fetchAllData();
        });
    },
    reconcileStrategy: function (sid) {
      return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/reconcile",
                      {method: "POST"}).then(_afterCmd(sid, "reconcile"));
    },
    reconAdopt: function (sid, params) {
      return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/recon/adopt", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify(params || {}),
      }).then(_afterCmd(sid, "adopt " + (params && params.symbol)));
    },
    reconAccept: function (sid, params) {
      return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/recon/accept", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify(params || {}),
      }).then(_afterCmd(sid, "accept " + (params && params.symbol)));
    },

    // ── Orphan control (P3-4) ─────────────────────────────────────────────
    listOrphans: function (staleHours) {
      var h = staleHours || 24;
      return apiFetch("/api/v1/admin/orphans?stale_hours=" + encodeURIComponent(h))
        .then(function (r) { return r.json(); });
    },
    markOrphansClosed: function (ids) {
      return apiFetch("/api/v1/admin/orphans/mark-closed", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ids: ids}),
      }).then(function (r) { return r.json(); })
        .then(function (d) { _toast("Orphans closed", d.updated + " rows", "info"); return d; });
    },
    purgeOrphans: function (ids) {
      return apiFetch("/api/v1/admin/orphans/purge", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ids: ids, confirm: true}),
      }).then(function (r) { return r.json(); })
        .then(function (d) { _toast("Orphans purged", d.deleted + " rows deleted", "warn"); return d; });
    },

    // ── Container ops ─────────────────────────────────────────────────────
    listContainers: function () {
      return apiFetch("/api/v1/admin/containers").then(function (r) { return r.json(); });
    },
    restartContainer: function (name) {
      return apiFetch("/api/v1/admin/container/" + encodeURIComponent(name) + "/restart",
                      {method: "POST"})
        .then(function () { _toast("Container restart", name + " restarted", "info"); fetchAllData(); });
    },
    stopContainer: function (name) {
      return apiFetch("/api/v1/admin/container/" + encodeURIComponent(name) + "/stop",
                      {method: "POST"})
        .then(function () { _toast("Container stop", name + " stopped", "warn"); fetchAllData(); });
    },

    // ── Manual recovery actions ─────────────────────────────────────────
    listRecoveryActions: function () {
      return apiFetch("/api/v1/admin/recovery/actions")
        .then(function (r) { return r.json(); })
        .then(function (d) {
          window.NTStore.recovery = window.NTStore.recovery || {};
          window.NTStore.recovery.actions = (d && d.actions) || [];
          if (window._ntForceUpdate) window._ntForceUpdate();
          return d || {actions: []};
        });
    },
    listRecoveryTargets: function () {
      return apiFetch("/api/v1/admin/recovery/targets")
        .then(function (r) { return r.json(); })
        .then(function (d) {
          window.NTStore.recovery = window.NTStore.recovery || {};
          window.NTStore.recovery.targets = (d && d.targets) || [];
          if (window._ntForceUpdate) window._ntForceUpdate();
          return d || {targets: []};
        });
    },
    getRecoveryOp: function (opId) {
      return apiFetch("/api/v1/admin/recovery/ops/" + encodeURIComponent(opId))
        .then(function (r) { return r.json(); })
        .then(function (d) {
          window.NTStore.recovery = window.NTStore.recovery || {};
          window.NTStore.recovery.activeOp = d;
          window.NTStore.recovery.lastOps = [d].concat(window.NTStore.recovery.lastOps || [])
            .filter(function (op, idx, arr) {
              return op && op.op_id && arr.findIndex(function (x) { return x && x.op_id === op.op_id; }) === idx;
            }).slice(0, 8);
          if (window._ntForceUpdate) window._ntForceUpdate();
          return d;
        });
    },
    pollRecoveryOp: function (opId) {
      if (!opId) return Promise.resolve(null);
      return NTBus.getRecoveryOp(opId).then(function (op) {
        var status = String((op && op.status) || "");
        if (status === "queued" || status === "running") {
          return new Promise(function (resolve) {
            setTimeout(function () { resolve(NTBus.pollRecoveryOp(opId)); }, 2000);
          });
        }
        if (status === "completed") {
          _toast("Recovery completed", op.action_id || opId, "info", 7000);
          fetchAllData();
        } else if (status === "partial_failed") {
          _toast("Recovery partially failed", op.action_id || opId, "warn", 9000);
          fetchAllData();
        } else if (status === "failed") {
          _toast("Recovery failed", (op && op.error) || opId, "neg", 10000);
        }
        return op;
      });
    },
    runRecoveryAction: function (actionId, payload) {
      return apiFetch("/api/v1/admin/recovery/actions/" + encodeURIComponent(actionId), {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload || {}),
        timeout: 60000,
      }).then(function (r) { return r.json(); })
        .then(function (d) {
          window.NTStore.recovery = window.NTStore.recovery || {};
          window.NTStore.recovery.activeOp = d;
          window.NTStore.recovery.lastOps = [d].concat(window.NTStore.recovery.lastOps || []).slice(0, 8);
          _toast("Recovery started", actionId, "warn", 7000);
          if (window._ntForceUpdate) window._ntForceUpdate();
          return NTBus.pollRecoveryOp(d.op_id);
        });
    },

    // ── Admin / system ────────────────────────────────────────────────────
    clearStaleHeartbeats: function () {
      return apiFetch("/api/v1/admin/heartbeats/clear", {method: "POST"})
        .then(function (r) { return r.json(); })
        .then(function (d) {
          _toast("Heartbeats cleared", (d.count || 0) + " strategies marked offline", "info");
          fetchAllData();
        });
    },
    restartManager: function () {
      return apiFetch("/api/v1/admin/manager/restart", {method: "POST"})
        .then(function () { _toast("Manager restart", "Queued — reconnecting in ~3s", "warn", 6000); });
    },
    pgVacuum: function () {
      return apiFetch("/api/v1/admin/pg/vacuum", {method: "POST"})
        .then(function (r) { return r.json(); })
        .then(function (d) { _toast("PG vacuum", (d.vacuumed || []).join(", ") || "done", "info"); });
    },
    pgBackup: function () {
      return apiFetch("/api/v1/admin/pg/backup", {method: "POST"})
        .then(function (r) { return r.json(); })
        .then(function (d) { _toast("PG backup", d.filename + " · " + (d.size/1024/1024).toFixed(1) + " MB", "info"); });
    },
    pgMigrate: function () {
      return apiFetch("/api/v1/admin/pg/migrate", {method: "POST"})
        .then(function (r) { return r.json(); })
        .then(function (d) { _toast("Migrations", (d.applied || []).join(", ") || "already current", "info"); });
    },
    downloadLogArchive: function (hours) {
      var url = "/api/v1/admin/logs/archive?hours=" + (hours || 24);
      // Server streams tar.gz with Content-Disposition — let the browser
      // handle it. Open in a new window to trigger download.
      var a = document.createElement("a");
      a.href = url; a.download = "";
      document.body.appendChild(a); a.click();
      setTimeout(function () { a.remove(); }, 100);
      _toast("Log archive", "Download started (last " + (hours || 24) + "h)", "info");
    },

    // Failed-entries report → replace NTStore.failedEntries when real rows present.
    // Filters out IDs already dismissed by the operator (Skip button writes these
    // to localStorage key 'v3.failed.dismissed').
    refreshFailedEntries: function () {
      return apiFetch("/api/v1/reports/failed-entries?limit=50").then(function (r) { return r.json(); })
        .then(function (d) {
          var dismissed = new Set();
          try { dismissed = new Set(JSON.parse(localStorage.getItem("v3.failed.dismissed") || "[]")); } catch (_e) {}
          if (d && Array.isArray(d.entries) && d.entries.length) {
            window.NTStore.failedEntries = d.entries
              .filter(function (e) { return !dismissed.has(e.id); })
              .map(function (e) {
                return {
                  id:   e.id,
                  // Item 40: row_id is the order_events PK, threaded through
                  // so Skip can call /reports/failed-entries/dismiss.
                  _row_id: e.row_id,
                  strat: e.strat ? (window.NTData && NTData._sidToCode && NTData._sidToCode[e.strat]) || e.strat : "—",
                  sym:  e.sym || "—",
                  side: e.side || "—",
                  qty:  e.qty || 0,
                  px:   e.px || 0,
                  t:    e.t || Date.now(),
                  err:  e.err,
                  hint: e.hint || "",
                  leg:  e.leg || 1,
                  _strategyId: e.strat,
                  _event_type: e.event_type,
                  _order_type: e.order_type,
                  _is_safety: !!e.is_safety,  // I-4: denied protective STOP, not a failed entry
                };
              });
          } else {
            // No rejections in window — show empty, not stale mock
            window.NTStore.failedEntries = [];
          }
          if (window._ntForceUpdate) window._ntForceUpdate();
        });
    },

    // Generic CSV exporter — downloads the filtered rows as a file.
    exportCsv: function (rows, filename) {
      if (!rows || !rows.length) { _toast("Export CSV", "No rows to export", "warn"); return; }
      var cols = Object.keys(rows[0]);
      var esc = function (v) {
        if (v == null) return "";
        var s = String(v);
        if (/[",\n]/.test(s)) s = '"' + s.replace(/"/g, '""') + '"';
        return s;
      };
      var csv = cols.join(",") + "\n" +
        rows.map(function (r) { return cols.map(function (c) { return esc(r[c]); }).join(","); }).join("\n");
      var blob = new Blob([csv], {type: "text/csv;charset=utf-8"});
      var url = URL.createObjectURL(blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = filename || ("nautilus_" + Date.now() + ".csv");
      document.body.appendChild(a);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 100);
      _toast("Export CSV", rows.length + " rows · " + (filename || "export.csv"), "info");
    },
  };

  function _afterCmd(sid, label) {
    return function () {
      _toast(label + " · " + _codeForStrategy(sid), "command queued", "info");
      // Refresh strategy list + positions; SSE will update further as strategy ack'd
      fetchAllData();
    };
  }

  // ─── Apply transforms to NTStore ─────────────────────────────────────────────
  function _applyPortfolio(portfolio) {
    if (!portfolio) return;
    var strategies = _transformStrategies(portfolio);
    var positions = _transformPositions(portfolio);
    // Preserve per-strategy fields populated by separate fetches
    // (/profit, /equity, /execution_quality, /daily). _transformStrategies
    // resets these to 0 because /portfolio doesn't carry them, but they're
    // hydrated 50-200ms later by the perStratJobs loop. Without this merge,
    // every 30s fetchAllData tick wipes pnl7d/pnlMtd/sharpe/calmar to 0
    // until the per-strategy refetch lands — the UI flickered between $0
    // and the real $472 once per cycle (Apr 27 2026 report).
    var prev = (window.NTStore.strategies || []).reduce(function (m, s) {
      m[s.id] = s; return m;
    }, {});
    var preservedKeys = [
      "pnlToday", "pnlTodayPct", "pnlRealisedToday",
      "pnl7d", "pnl7dPct", "pnlMtd",
      "sharpe", "mdd", "calmar", "trades",
    ];
    strategies.forEach(function (s) {
      var p = prev[s.id];
      if (!p) return;
      preservedKeys.forEach(function (k) {
        if ((s[k] == null || s[k] === 0) && p[k]) s[k] = p[k];
      });
    });
    window.NTStore.strategies = strategies;
    window.NTStore.positions = positions;
    // Summary aggregates
    var aggEq = strategies.reduce(function (a, s) { return a + (s.equity || 0); }, 0);
    // Derive the header PnL aggregates from the per-strategy values (which the
    // preserve-merge above carries across /portfolio ticks — pnlToday/pnl7d are
    // in preservedKeys). Previously these were hard-coded to 0 here and only
    // recomputed by the full fetchAllData loop after the per-strategy /profit
    // fetches settle; every SSE portfolio-slice (_fetchPortfolioSlice ->
    // _applyPortfolio -> _ntForceUpdate) therefore reset the header "PnL today"
    // / "PnL 7d" KPIs to $0.00 until the next 30s full fetch healed them — the
    // transient-zero flicker operators saw. Computing them from the already-
    // merged per-strategy values keeps them stable across slice refreshes. The
    // fetchAllData recompute (post-/profit) still runs and remains the source of
    // truth once fresh per-strategy PnL lands. Same rationale as the Apr-27
    // per-strategy preserve-merge above (which fixed the identical flicker for
    // pnl7d/pnlMtd/sharpe but did not cover these summary aggregates).
    window.NTStore.summary = {
      aggEquity:    aggEq,
      aggPnlToday:  strategies.reduce(function (a, s) { return a + (s.pnlToday || 0); }, 0),
      aggPnl7d:     strategies.reduce(function (a, s) { return a + (s.pnl7d || 0); }, 0),
      aggOpenPos:   positions.length,
    };
  }

  // DP-32: targeted slice fetches — used by SSE event handlers to refresh only
  // the data that changed, avoiding a full 30-endpoint fetchAllData on every event.
  function _fetchPortfolioSlice() {
    return Promise.all([
      apiFetch("/api/v1/portfolio").then(function (r) { return r.json(); }).then(_applyPortfolio).catch(function () {}),
      apiFetch("/api/v1/positions").then(function (r) { return r.json(); })
        .then(function (d) { if (d && Array.isArray(d.positions)) window.NTStore.positions = d.positions.map(_transformPosition); })
        .catch(function () {}),
    ]).then(function () { if (window._ntForceUpdate) window._ntForceUpdate(); });
  }

  function _fetchRiskSlice() {
    return Promise.all([
      apiFetch("/api/v1/risk-status").then(function (r) { return r.json(); }).catch(function () { return {}; }),
      apiFetch("/api/v1/risk/rejections?limit=50").then(function (r) { return r.json(); }).catch(function () { return {}; }),
      apiFetch("/api/v1/risk/rate-utilization").then(function (r) { return r.json(); }).catch(function () { return {}; }),
    ]).then(function (arr) {
      _applyRiskRateUtilization(arr[2]);
      window.NTStore.riskEngine = _transformRiskEngine(arr[0], arr[1]);
      if (window._ntForceUpdate) window._ntForceUpdate();
    }).catch(function () {});
  }

  var _capitalSummaryRequestGeneration = 0;
  var _capitalSummaryExpiryTimer = null;

  function _clearCapitalSummaryExpiryTimer() {
    if (_capitalSummaryExpiryTimer) {
      clearTimeout(_capitalSummaryExpiryTimer);
      _capitalSummaryExpiryTimer = null;
    }
  }

  function _capitalSummaryIsFresh(capitalSummary, nowMs) {
    var accounting = capitalSummary && capitalSummary.strategy_accounting;
    if (!accounting || accounting.authoritative !== true || accounting.display_ready !== true) return false;
    if (String(accounting.mode || "").toLowerCase() !== "display" ||
        String(accounting.status || "").toLowerCase() !== "available") return false;
    var asOfMs = Date.parse(accounting.projection_as_of || "");
    var maxAgeSeconds = Number(accounting.display_max_age_seconds);
    if (!Number.isFinite(asOfMs) || !Number.isInteger(maxAgeSeconds) || maxAgeSeconds < 1 || maxAgeSeconds > 30) return false;
    var ageMs = (nowMs == null ? Date.now() : nowMs) - asOfMs;
    return ageMs >= -1000 && ageMs <= maxAgeSeconds * 1000;
  }
  NTData._capitalSummaryIsFresh = _capitalSummaryIsFresh;

  function _armCapitalSummaryExpiryTimer(capitalSummary, requestGeneration) {
    _clearCapitalSummaryExpiryTimer();
    var accounting = capitalSummary && capitalSummary.strategy_accounting;
    var asOfMs = Date.parse(accounting && accounting.projection_as_of || "");
    var maxAgeSeconds = Number(accounting && accounting.display_max_age_seconds);
    if (window.NTStore.capitalSummaryGeneration !== requestGeneration ||
        window.NTStore.capitalSummary !== capitalSummary ||
        !Number.isFinite(asOfMs) || !Number.isInteger(maxAgeSeconds) ||
        maxAgeSeconds < 1 || maxAgeSeconds > 30) return;
    var delayMs = Math.max(0, asOfMs + maxAgeSeconds * 1000 - Date.now() + 1);
    _capitalSummaryExpiryTimer = setTimeout(function () {
      _capitalSummaryExpiryTimer = null;
      if (window.NTStore.capitalSummaryGeneration !== requestGeneration ||
          window.NTStore.capitalSummary !== capitalSummary) return;
      if (_capitalSummaryIsFresh(capitalSummary)) {
        _armCapitalSummaryExpiryTimer(capitalSummary, requestGeneration);
        return;
      }
      _markCapitalSummaryUnavailable(
        "Strategy accounting projection aged past its display threshold",
        requestGeneration,
        capitalSummary
      );
    }, delayMs);
  }

  function _markCapitalSummaryUnavailable(reason, requestGeneration, acceptedCapitalSummary) {
    var expiringAccepted = acceptedCapitalSummary != null;
    if (expiringAccepted) {
      if (window.NTStore.capitalSummaryGeneration !== requestGeneration ||
          window.NTStore.capitalSummary !== acceptedCapitalSummary) return;
    } else if (requestGeneration !== _capitalSummaryRequestGeneration) return;
    _clearCapitalSummaryExpiryTimer();
    var preserveLoading = expiringAccepted && window.NTStore.capitalSummaryLoading === true;
    var previous = window.NTStore.capitalSummary || {};
    var previousAccounting = previous.strategy_accounting || {};
    window.NTStore.capitalSummary = {
      strategies: [],
      strategy_accounting: {
        mode: previousAccounting.mode || "off",
        status: "unavailable",
        reason: reason,
        display_ready: false,
        authoritative: false,
        pool: previousAccounting.pool || null,
        epoch: previousAccounting.epoch || null,
        coverage_status: "unavailable",
        projection_as_of: null,
        display_max_age_seconds: previousAccounting.display_max_age_seconds || 30,
        reservation_health: null,
      },
      legacy_diagnostics: previous.legacy_diagnostics || null,
    };
    window.NTStore.capitalSummaryLoading = preserveLoading;
    window.NTStore.capitalSummaryGeneration = requestGeneration;
    window.NTStore.capitalSummaryReceivedAt = null;
    window.NTStore.capitalSummaryUnavailableReason = reason;
    NTData._capitalSummaryByStrategy = [];
    if (window._ntForceUpdate) window._ntForceUpdate();
  }

  function _fetchCapitalSummaryPayload(timeoutMs) {
    var ctrl = (typeof AbortController !== "undefined") ? new AbortController() : null;
    var timer = null;
    var timeout = new Promise(function (_resolve, reject) {
      timer = setTimeout(function () {
        reject(new Error("timeout " + timeoutMs + "ms: /api/v1/reports/capital-summary"));
        if (ctrl) { try { ctrl.abort(); } catch (_e) {} }
      }, timeoutMs);
    });
    var request = apiFetch("/api/v1/reports/capital-summary", {
      timeout: 0,
      signal: ctrl ? ctrl.signal : undefined,
    }).then(function (r) { return r.json(); });
    return Promise.race([request, timeout]).finally(function () {
      if (timer) { clearTimeout(timer); timer = null; }
    });
  }

  function _fetchCapitalSummary() {
    var requestGeneration = ++_capitalSummaryRequestGeneration;
    window.NTStore.capitalSummaryLoading = true;
    if (window._ntForceUpdate) window._ntForceUpdate();
    return _fetchCapitalSummaryPayload(10000)
      .then(function (d) {
        if (requestGeneration !== _capitalSummaryRequestGeneration) return null;
        if (!d) {
          _markCapitalSummaryUnavailable("Capital summary response is empty", requestGeneration);
          return null;
        }
        var summary = d.summary || {};
        var strategies = Array.isArray(d.strategies) ? d.strategies : [];
        var strategyAccounting = d.strategy_accounting || {
          mode: "off", status: "off", reason: "strategy accounting is off",
          display_ready: false, authoritative: false, pool: null, epoch: null,
          coverage_status: "unavailable", unattributed_balance: null,
          rounding_balance: null, projection_as_of: null,
          display_max_age_seconds: 30, reservation_health: null,
        };
        window.NTStore.capitalSummary = Object.assign({}, summary, {
          strategies: strategies,
          strategy_accounting: strategyAccounting,
          legacy_diagnostics: d.legacy_diagnostics || null,
        });
        window.NTStore.capitalSummaryLoading = false;
        window.NTStore.capitalSummaryGeneration = requestGeneration;
        window.NTStore.capitalSummaryReceivedAt = Date.now();
        window.NTStore.capitalSummaryUnavailableReason = _capitalSummaryIsFresh(window.NTStore.capitalSummary)
          ? null
          : String(strategyAccounting.reason || "Strategy accounting projection is unavailable or stale");
        NTData._capitalSummaryByStrategy = strategies;
        _armCapitalSummaryExpiryTimer(window.NTStore.capitalSummary, requestGeneration);
        if (window._ntForceUpdate) window._ntForceUpdate();
        return d;
      })
      .catch(function (e) {
        if (requestGeneration !== _capitalSummaryRequestGeneration) return null;
        _markCapitalSummaryUnavailable(
          "Capital summary request failed: " + String(e && e.message || "unavailable"),
          requestGeneration
        );
        console.warn("[NTData] capital-summary:", e.message);
        return null;
      });
  }

  window.addEventListener("pagehide", _clearCapitalSummaryExpiryTimer);

  // ─── Fetch all data from backend ──────────────────────────────────────────
  function fetchAllData() {
    var identityRepairListSeq = ++_identityRepairListSeq;
    if (window.NTStore.capitalSummary != null &&
        !_capitalSummaryIsFresh(window.NTStore.capitalSummary)) {
      window.NTStore.capitalSummaryUnavailableReason = "Strategy accounting projection aged past its display threshold";
    }
    var capitalSummaryJob = _fetchCapitalSummary();
    var jobs = [
      apiFetch("/api/v1/portfolio").then(function (r) { return r.json(); })
        .then(_applyPortfolio)
        .catch(function (e) { console.warn("[NTData] portfolio:", e.message); }),

      apiFetch("/api/v1/regime").then(function (r) { return r.json(); })
        .then(function (d) { window.NTStore.regime = _transformRegime(d || {}); })
        .catch(function (e) { console.warn("[NTData] regime:", e.message); }),

      apiFetch("/api/v1/admin/health").then(function (r) { return r.json(); })
        .then(function (d) { NTData._adminHealth = d; window.NTStore.systemHealth = _transformSystemHealth(d); })
        .catch(function (e) { console.warn("[NTData] admin/health:", e.message); }),

      apiFetch("/api/v1/identity-repairs?limit=50&offset=0").then(function (r) { return r.json(); })
        .then(function (d) {
          if (identityRepairListSeq !== _identityRepairListSeq) return;
          var nextRows = d && Array.isArray(d.repairs) ? d.repairs : [];
          if (_identityRepairDetailOwner && !nextRows.some(function (row) {
            return row.repair_id === _identityRepairDetailOwner.repairId &&
                   row.candidate_version === _identityRepairDetailOwner.candidateVersion;
          })) {
            _revokeIdentityRepairDetail(false);
          }
          var previousDetail = window.NTStore.identityRepairs.detail;
          var detailRepair = previousDetail && previousDetail.repair;
          var keepDetail = detailRepair && nextRows.some(function (row) {
            return row.repair_id === detailRepair.repair_id &&
                   row.candidate_version === detailRepair.candidate_version;
          });
          window.NTStore.identityRepairs = {
            available: true,
            loading: false,
            error: "",
            autoEnqueueEnabled: d && d.auto_enqueue_enabled === true,
            total: d && Number.isInteger(d.total) ? d.total : 0,
            rows: nextRows,
            detail: keepDetail ? previousDetail : null,
          };
        })
        .catch(function (e) {
          if (identityRepairListSeq !== _identityRepairListSeq) return;
          _revokeIdentityRepairDetail(false);
          window.NTStore.identityRepairs = {
            available: false,
            loading: false,
            error: (e && e.message) || "unavailable",
            autoEnqueueEnabled: false,
            total: 0,
            rows: [],
            detail: null,
          };
          console.warn("[NTData] identity-repairs:", e.message);
        }),

      apiFetch("/api/v1/audit?limit=100").then(function (r) { return r.json(); })
        .then(function (d) { window.NTStore.audit = _transformAudit(d); })
        .catch(function (e) { console.warn("[NTData] audit:", e.message); }),

      apiFetch("/api/v1/notifications/feed?limit=50").then(function (r) { return r.json(); })
        .then(function (d) {
          window.NTStore.notifFeed = _transformNotifFeed(d);
          // Keep NTStore.alerts in sync (alert banner reads it)
          window.NTStore.alerts = window.NTStore.notifFeed.slice(0, 4).map(function (n) {
            return {t: n.t, level: (String(n.kind).indexOf("halt") !== -1 || n.kind === "reject") ? "warn" : "info",
                    title: n.title, body: n.body, strat: n.strat || null};
          });
        })
        .catch(function (e) { console.warn("[NTData] notif/feed:", e.message); }),

      NTBus.refreshAccountState()
        .catch(function (e) { console.warn("[NTData] account-state:", e.message); }),

      capitalSummaryJob,

      apiFetch("/api/v1/reports/portfolio-realized-pnl?range=All&period=day").then(function (r) { return r.json(); })
        .then(function (d) {
          if (!d) return;
          d.points = Array.isArray(d.points) ? d.points : [];
          d.summary = d.summary || { total_realized_pnl: 0, buckets: 0, first_ts: null, last_ts: null };
          window.NTStore.portfolioPnl = d;
        })
        .catch(function (e) { console.warn("[NTData] portfolio-realized-pnl:", e.message); }),

      Promise.all([
        apiFetch("/api/v1/risk-status").then(function (r) { return r.json(); }).catch(function () { return {strategies: []}; }),
        apiFetch("/api/v1/risk/rejections?limit=50").then(function (r) { return r.json(); }).catch(function () { return {rejections: []}; }),
        apiFetch("/api/v1/risk/rate-utilization").then(function (r) { return r.json(); }).catch(function () { return {}; }),
      ]).then(function (arr) {
        _applyRiskRateUtilization(arr[2]);
        window.NTStore.riskEngine = _transformRiskEngine(arr[0], arr[1]);
      }).catch(function (e) { console.warn("[NTData] risk:", e.message); }),

      // ── Risk limits (maxNotional, maxPosSize, maxOrdersMin per strategy) ─
      apiFetch("/api/v1/risk/max-notionals").then(function (r) { return r.json(); })
        .then(function (d) {
          var rows = (d && (d.limits || d.strategies)) || (Array.isArray(d) ? d : []);
          rows.forEach(function (r) {
            _riskLimits[r.strategy_id] = _riskLimits[r.strategy_id] || {};
            Object.assign(_riskLimits[r.strategy_id], {
              max_notional:  _num(r.max_notional),
              max_positions: _num(r.max_positions) || _num(r.max_pos_size),
              halt_thresh:   _num(r.halt_drawdown) || _num(r.halt_thresh),
            });
          });
        }).catch(function () {}),

      apiFetch("/api/v1/component-health").then(function (r) { return r.json(); })
        .then(function (d) { NTData._componentHealth = d || {components: []}; })
        .catch(function (e) { console.warn("[NTData] component-health:", e.message); }),

      apiFetch("/api/v1/admin/upnl_stream_metrics").then(function (r) { return r.json(); })
        .then(function (d) {
          NTData._upnlStreamMetrics = d || {};
          var dp = window.NTStore.dataPipeline;
          if (dp && d) {
            dp.upnlStream.freshS       = _num(d.last_sent_age_s) || 0;
            dp.upnlStream.inEvtS       = _num(d.in_evt_s)  || 0;
            dp.upnlStream.outEvtS      = _num(d.out_evt_s) || 0;
            // portfolioStats — derived from the same stream metrics
            dp.portfolioStats.lastPublishS    = _num(d.last_sent_age_s) || 0;
            dp.portfolioStats.computeMs       = _num(d.compute_ms)      || 0;
            dp.portfolioStats.clientsReceiving = _num(d.client_count)   || 0;
          }
        })
        .catch(function (e) { console.warn("[NTData] upnl_metrics:", e.message); }),

      // ── Session info (real user, not NTStore.session) ──────────────────
      apiFetch("/api/v1/admin/session").then(function (r) { return r.json(); })
        .then(function (d) {
          if (!d) return;
          window.NTStore.session = {
            user:                d.user + "@nautilus",
            role:                d.role || "operator",
            loginAt:             d.login_at_ms || Date.now(),
            lastActivity:        d.last_activity_ms || Date.now(),
            sessionTimeoutMin:   Math.round((d.access_ttl_s || 900) / 60),
            csrfOk:              !!d.csrf_ok,
            mfaOk:               !!d.mfa_ok,
          };
        }).catch(function (e) { console.warn("[NTData] session:", e.message); }),

      // ── Notification settings (real, not NTStore.notifSettings) ────────
      apiFetch("/api/v1/notifications/config").then(function (r) { return r.json(); })
        .then(function (d) {
          // Backend returns flat {event_type: "true"/"false"} map
          var keys = Object.keys(d || {});
          if (!keys.length) return;
          var existing = window.NTStore.notifSettings || {};
          var out = {};
          keys.forEach(function (k) {
            var enabled = String(d[k]).toLowerCase() === "true";
            out[k] = {
              enabled: enabled,
              chan:    (existing[k] && existing[k].chan) || ["telegram"],
              desc:    (existing[k] && existing[k].desc) || k,
            };
          });
          // Preserve any event types the backend didn't return yet
          Object.keys(existing).forEach(function (k) { if (!(k in out)) out[k] = existing[k]; });
          window.NTStore.notifSettings = out;
        }).catch(function (e) { console.warn("[NTData] notif/config:", e.message); }),

      // DP-30: command metrics — exposes stuck_commands list to the Admin panel
      apiFetch("/api/v1/admin/command_metrics").then(function (r) { return r.json(); })
        .then(function (d) {
          if (!d) return;
          window.NTStore.commandMetrics = d;
          window.NTStore.stuckCommands = (d && d.commands && d.commands.stuck_commands) || [];
        }).catch(function () { window.NTStore.stuckCommands = []; }),

      // ── nui_metadata (real, not NTStore.nuiMetadata) ───────────────────
      apiFetch("/api/v1/admin/nui_metadata").then(function (r) { return r.json(); })
        .then(function (d) {
          var rows = (d && d.metadata) || [];
          if (!rows.length) return;
          window.NTStore.nuiMetadata = rows;
        }).catch(function (e) { console.warn("[NTData] nui_metadata:", e.message); }),

      // ── Datafeeds freshness (real, not NTStore.datafeeds) ──────────────
      apiFetch("/api/v1/admin/datafeeds").then(function (r) { return r.json(); })
        .then(function (d) {
          var feeds = (d && d.feeds) || [];
          if (!feeds.length) return;
          window.NTStore.datafeeds = feeds.map(function (f) {
            return {
              feed:      f.feed,
              lastFetch: f.lastFetchMs,
              interval:  f.interval,
              rows:      f.rows || 0,
              status:    f.status,
              ageS:      f.ageS || 0,
            };
          });
        }).catch(function (e) { console.warn("[NTData] datafeeds:", e.message); }),

      // ── Manual recovery actions/targets (allowlisted backend controls) ─
      apiFetch("/api/v1/admin/recovery/actions").then(function (r) { return r.json(); })
        .then(function (d) {
          window.NTStore.recovery = window.NTStore.recovery || {};
          window.NTStore.recovery.actions = (d && d.actions) || [];
        }).catch(function (e) { console.warn("[NTData] recovery/actions:", e.message); }),

      apiFetch("/api/v1/admin/recovery/targets").then(function (r) { return r.json(); })
        .then(function (d) {
          window.NTStore.recovery = window.NTStore.recovery || {};
          window.NTStore.recovery.targets = (d && d.targets) || [];
        }).catch(function (e) { console.warn("[NTData] recovery/targets:", e.message); }),

      // ── Data pipeline: SSE clients + topics + PG subscribers ────────
      apiFetch("/api/v1/admin/sse_clients").then(function (r) { return r.json(); })
        .then(function (d) {
          if (!d) return;
          var dp = window.NTStore.dataPipeline || {};
          if (d.clients && d.clients.length) {
            dp.sseClients = d.clients.map(function (c) {
              return {id: c.id, ip: c.ip || "", ua: c.ua || "",
                      connectedAt: c.connected_at || 0, sent: c.sent || 0};
            });
          }
          if (d.topics && d.topics.length) {
            dp.sseTopics = d.topics.map(function (t) {
              return {topic: t.topic, evtPerS: t.evt_per_s,
                      lastEvt: t.last_evt, clients: t.clients};
            });
          }
          window.NTStore.dataPipeline = dp;
        }).catch(function (e) { console.warn("[NTData] sse_clients:", e.message); }),

      apiFetch("/api/v1/admin/pg_subscribers").then(function (r) { return r.json(); })
        .then(function (d) {
          if (!d || !d.subscribers || !d.subscribers.length) return;
          var dp = window.NTStore.dataPipeline || {};
          dp.pgSubs = d.subscribers.map(function (s) {
            return {name: s.name, state: s.state,
                    lastWriteS: s.last_write_s, rowsPerMin: s.rows_per_min};
          });
          window.NTStore.dataPipeline = dp;
        }).catch(function (e) { console.warn("[NTData] pg_subs:", e.message); }),

      // ── Recent fills (REAL — every FILLED order_event, includes today's
      // operator reduces / partial closes that never reach the closed-trade
      // journal). NTStore.fills is consumed by the Orders & Fills tab and
      // the per-strategy view; per-strategy closed-trade data still flows
      // into NTData._perStrategyFills below for legacy code paths.
      apiFetch("/api/v1/reports/fills?limit=200").then(function (r) { return r.json(); })
        .then(function (d) {
          var rows = (d && d.fills) || [];
          var codeMap = (window.NTData && NTData._sidToCode) || {};
          // Wave-4 follow-up: /reports/fills returns strategy_id as the
          // NT-core class id (e.g. "Newstrategy4dcaCTL_NTStrategy-000"),
          // NOT the YAML id ("ns4dca_ctl_binance_nt"). codeMap is keyed by
          // YAML id, so the lookup fails and the UI shows the raw class
          // name. Build a heuristic resolver that maps class id → code.
          var resolveCode = function (sidOrClass) {
            if (codeMap[sidOrClass]) return codeMap[sidOrClass];
            // strip "-000" suffix (NT-core component instance counter)
            var classKey = String(sidOrClass).replace(/-\d+$/, "").toLowerCase();
            // Known class fragment → strategy id substrings
            var hints = [
              {frag: "newstrategy4dca",  contains: "ns4dca"},
              {frag: "adaptivetrend",    contains: "at_v11"},
              {frag: "visiondonchianv1bidir", contains: "v12_bidir"},
              {frag: "visiondonchianv12bidir", contains: "v12_bidir"},
              {frag: "visiondonchianv1",  contains: "s1_vd"},
            ];
            for (var i = 0; i < hints.length; i++) {
              if (classKey.indexOf(hints[i].frag) !== -1) {
                var match = (window.NTStore.strategies || []).find(function (s) {
                  return s.id.indexOf(hints[i].contains) !== -1;
                });
                if (match) return match.code;
              }
            }
            return sidOrClass;
          };
          window.NTStore.fills = rows.map(function (f) {
            var tsMs = _num(f.ts_event);
            if (tsMs && tsMs >= 1e15) tsMs = Math.floor(tsMs / 1e6);
            else if (tsMs && tsMs < 1e12) tsMs = tsMs * 1000;
            else if (typeof f.ts_event === "string") tsMs = _parseTs(f.ts_event);
            var px  = _num(f.last_px) || _num(f.avg_px) || 0;
            var qty = _num(f.last_qty) || _num(f.cum_qty) || 0;
            var sideRaw = String(f.side || "").toUpperCase();
            // PG stores side as text 'BUY'/'SELL' OR enum int '1'/'2'.
            var side = (sideRaw === "BUY" || sideRaw === "1" || sideRaw === "1.0")
              ? "buy"
              : (sideRaw === "SELL" || sideRaw === "2" || sideRaw === "2.0") ? "sell" : sideRaw.toLowerCase();
            return {
              t:    tsMs || 0,
              // Wave-4 follow-up wired in resolveCode but the call site was
              // never updated; "Newstrategy4dcaCTL_NTStrategy-000" still
              // leaked through. Fixed here to use the heuristic resolver.
              strat: resolveCode(f.strategy_id),
              sym:  String(f.instrument_id || "").split(".")[0],
              side: side,
              px:   px,
              qty:  qty,
              fee:  _num(f.commission) || 0,
              // Map fill type from liquidity side: maker/taker is more useful
              // than entry/exit (which we can't infer from a single fill row).
              // The existing filter chips (entry/exit/stop) lose meaning for
              // the raw-fills view, but "all" still shows everything and the
              // operator can search/sort by symbol or strategy.
              kind: String(f.liquidity_side || "fill").toLowerCase(),
              orderId: f.client_order_id || f.venue_order_id || "",
            };
          }).sort(function (a, b) { return b.t - a.t; });
        }).catch(function (e) { console.warn("[NTData] reports/fills:", e.message); }),

      // ── Order events (real, not NTStore.orderEvents) ───────────────────
      apiFetch("/api/v1/reports/order-events?limit=200").then(function (r) { return r.json(); })
        .then(function (d) {
          var evts = (d && d.events) || [];
          if (!evts.length) return;
          var codeMap = (window.NTData && NTData._sidToCode) || {};
          window.NTStore.orderEvents = evts.map(function (e) {
            // ts_event is BIGINT nanoseconds in PG (~1.7e18 in 2026), but
            // the frontend renders milliseconds. Detect and convert:
            //   < 1e12 → seconds (legacy)              → *1000 → ms
            //   1e12..1e15 → already ms                → unchanged
            //   >= 1e15 → nanoseconds (PG default)     → /1e6 → ms
            var tsMs = _num(e.ts_event);
            if (tsMs && tsMs >= 1e15) tsMs = Math.floor(tsMs / 1e6);
            else if (tsMs && tsMs < 1e12) tsMs = tsMs * 1000;
            else if (typeof e.ts_event === "string") tsMs = _parseTs(e.ts_event);
            return {
              t:        tsMs || 0,
              orderId:  String(e.client_order_id || e.venue_order_id || ""),
              strat:    codeMap[e.strategy_id] || e.strategy_id,
              sym:      String(e.instrument_id || ""),
              side:     String(e.side || "").toLowerCase(),
              type:     String(e.order_type || "").toLowerCase(),
              state:    String(e.event_type || ""),
              qty:      _num(e.quantity) || 0,
              filled:   _num(e.cum_qty) || 0,
              avg:      _num(e.avg_px),
              reason:   e.reason || "",
            };
          });
        }).catch(function (e) { console.warn("[NTData] order_events:", e.message); }),

      // Containers list (populates NTStore.containers with real Docker state)
      apiFetch("/api/v1/admin/containers").then(function (r) { return r.json(); })
        .then(function (d) {
          var rows = (d && d.containers) || [];
          if (!rows.length) return;
          window.NTStore.containers = rows.map(function (c) {
            var uptime = (c.uptime_s >= 86400)
              ? (Math.floor(c.uptime_s / 86400) + "d " + Math.floor((c.uptime_s % 86400) / 3600) + "h")
              : (c.uptime_s >= 3600)
                ? (Math.floor(c.uptime_s / 3600) + "h " + Math.floor((c.uptime_s % 3600) / 60) + "m")
                : (Math.floor(c.uptime_s / 60) + "m");
            var st = (c.status === "running") ? "healthy"
                   : (c.status === "exited" || c.status === "dead") ? "stopped"
                   : "degraded";
            // INT-030: preserve null for unknown stats (do NOT coalesce to 0).
            return {name: c.name, status: st,
                    cpu: (c.cpu_pct == null) ? null : c.cpu_pct,
                    mem: (c.ram_mb  == null) ? null : c.ram_mb,
                    uptime: uptime, img: c.image, uptime_s: c.uptime_s || 0};
          });
          // INT-027: per-strategy container metrics. The strategy id maps to
          // a container by sid → "nt-v3-{slug}" where slug is the YAML
          // service name (ns4dca-ctl, at-v11-ho, s1-vd, s1-vd-v12-bidir).
          // We try multiple slug derivations because the mapping isn't 1:1
          // canonical — falls back to a strategy_id-prefix match.
          var containerByName = {};
          rows.forEach(function (c) { containerByName[c.name] = c; });
          // INT-027-FOLLOWUP (C-4): heuristic sid→container slug derivation.
          // NOTE: this whole pass should move server-side — the manager has
          // the strategy registry + the docker compose project label, and
          // can return canonical container_name in /api/v1/portfolio. Until
          // then, the prefix fallback is restricted to UNAMBIGUOUS matches
          // (exactly 1 container starts with the prefix) so two strategies
          // sharing a first id-token (s1_vd_* siblings) cannot silently
          // mis-attribute metrics.
          (window.NTStore.strategies || []).forEach(function (s) {
            var slug = String(s.id || "")
              .replace(/_binance_nt$/, "")
              .replace(/_ctl_/, "-ctl-")
              .replace(/_v12_bidir/, "-v12-bidir")
              .replace(/_/g, "-");
            var match = containerByName["nt-v3-" + slug] || null;
            // Fallback: prefix match — only when EXACTLY one container has
            // a name starting with `nt-v3-{first-token}`. Two-or-more
            // matches → leave match=null so the UI shows "—" rather than
            // mis-attributing one strategy's CPU to another's row.
            if (!match) {
              var prefix = "nt-v3-" + (slug.split("-")[0] || "");
              var prefixMatches = [];
              for (var k in containerByName) {
                if (k.indexOf(prefix) === 0) prefixMatches.push(containerByName[k]);
                if (prefixMatches.length > 1) break;
              }
              if (prefixMatches.length === 1) match = prefixMatches[0];
            }
            if (match) {
              s.uptimeHrs = Math.round((match.uptime_s || 0) / 3600);
              // INT-030: cpu_pct / ram_mb are now null when stats unavailable
              // (stopped container, slow daemon, timeout). Preserve null so
              // the header renders "—" instead of "0% cpu".
              s.cpuPct = (match.cpu_pct == null) ? null : Math.round(match.cpu_pct);
              s.memMb  = (match.ram_mb == null)  ? null : Math.round(match.ram_mb);
            }
          });
        })
        .catch(function (e) { console.warn("[NTData] containers:", e.message); }),

      // Failed entries (REJECTED/DENIED order events)
      NTBus.refreshFailedEntries().catch(function () {}),

      fetchMarketTicker(),

      apiFetch("/api/v1/quotes").then(function (r) { return r.json(); })
        .then(function (d) {
          NTData._quotes = d || {quotes: []};
          // Keep generic quote snapshots as a fallback only. The operator
          // billboard uses /market-ticker because /quotes is strategy-driven
          // and can omit BTC/ETH/SOL or carry stale inactive instruments.
          if ((window.NTStore.ticker || []).length) return;
          var quotes = (d && d.quotes) || [];
          if (quotes.length) {
            window.NTStore.ticker = quotes.slice(0, 16).map(function (q) {
              var bid = _num(q.bid_price || q.bid);
              var ask = _num(q.ask_price || q.ask);
              var mid = (bid != null && ask != null) ? (bid + ask) / 2 : (_num(q.last_price) || 0);
              return {sym: _symRoot(q.instrument_id || q.symbol), px: mid, dPct: 0, source: "quote_snapshots"};
            });
          }
        })
        .catch(function (e) { console.warn("[NTData] quotes:", e.message); }),

      // ── P2-1: Host resource stats ──────────────────────────────────────
      apiFetch("/api/v1/admin/system-stats").then(function (r) { return r.json(); })
        .then(function (d) { NTData._systemStats = d || {}; })
        .catch(function (e) { console.warn("[NTData] system-stats:", e.message); }),

      // ── P2-2: PostgreSQL DB stats ──────────────────────────────────────
      apiFetch("/api/v1/admin/db-stats").then(function (r) { return r.json(); })
        .then(function (d) { NTData._dbStats = d || {}; })
        .catch(function (e) { console.warn("[NTData] db-stats:", e.message); }),

      // ── P2-13: Adapter config (exchange + venue settings per strategy) ─
      apiFetch("/api/v1/adapter-config").then(function (r) { return r.json(); })
        .then(function (d) { NTData._adapterConfig = d || {}; })
        .catch(function (e) { console.warn("[NTData] adapter-config:", e.message); }),

      // Portfolio-wide stats: all 19+ stat_names from portfolio_stats table.
      // Consumed by PerformanceTab extended statistics block.
      apiFetch("/api/v1/stats").then(function (r) { return r.json(); })
        .then(function (d) { NTData._portfolioStatsAll = (d && d.strategies) || {}; })
        .catch(function (e) { console.warn("[NTData] stats:", e.message); }),
    ];

    // INT-015: Promise.allSettled (not Promise.all) so a single rejected
    // job — even one whose .catch was bypassed — never aborts the cycle.
    return Promise.allSettled(jobs).then(function () {
      // Per-strategy fetches (run in parallel, best effort)
      var sids = (window.NTStore.strategies || []).map(function (s) { return s.id; });
      var perStratJobs = [];
      sids.forEach(function (sid) {
        perStratJobs.push(
          apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/profit")
            .then(function (r) { return r.json(); })
            .then(function (p) {
              var s = (window.NTStore.strategies || []).find(function (x) { return x.id === sid; });
              if (!s) return;
              s.pnlToday       = _num(p.profit_today) || _num(p.pnl_today) || 0;
              s.pnlTodayPct    = _num(p.profit_today_pct) || 0;
              s.pnlRealisedToday = _num(p.profit_today_realized) || 0;
              s.pnl7d          = _num(p.profit_7d) || _num(p.pnl_7d) || 0;
              s.pnl7dPct       = _num(p.profit_7d_pct) || 0;
              s.pnlMtd         = _num(p.profit_mtd) || _num(p.pnl_mtd) || 0;
              s.trades         = _num(p.trade_count) || _num(p.total_trades) || 0;
              // DP-08: read sharpe/mdd/calmar from /profit (correct endpoint)
              s.sharpe         = _num(p.sharpe) || 0;
              s.mdd            = p.max_drawdown == null ? null : _num(p.max_drawdown);
              s.calmar         = _num(p.calmar) || 0;
            })
            .catch(function () {})
        );
        // DP-08: /stats perStratJob removed — /stats returns exit_reasons only,
        // never contained sharpe/mdd/calmar. Those now come from /profit above.
        perStratJobs.push(
          apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/trades?status=closed&limit=50")
            .then(function (r) { return r.json(); })
            .then(function (p) {
              NTData._perStrategyFills[sid] = _transformFills(p, sid);
              // NOTE: NTStore.fills is sourced from /api/v1/reports/fills
              // (every FILLED order_event), not the closed-trade journal —
              // partial reduces and operator force-exits never appear in
              // closed-trades until the position fully exits. Closed-trade
              // entry/exit pairs remain available in NTData._perStrategyFills
              // for any legacy consumer that wants the trade-pair view.
            })
            .catch(function () {})
        );
        perStratJobs.push(
          apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/locks")
            .then(function (r) { return r.json(); })
            .then(function (p) {
              NTData._perStrategyLocks[sid] = _transformLocks(p, sid);
              var all = [];
              Object.keys(NTData._perStrategyLocks).forEach(function (k) {
                all = all.concat(NTData._perStrategyLocks[k] || []);
              });
              window.NTStore.locks = all;
            })
            .catch(function () {})
        );

        // ── Equity sparkline (same realized-equity history as Strategy Overview) ──
        // DP-10: backend now returns {"snapshots":[...]} shape. Write to
        // equityRaw (sparkline) only; detail chart uses fetchEquity() below.
        perStratJobs.push(
          apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/equity?limit=500&range=All")
            .then(function (r) { return r.json(); })
            .then(function (d) {
              var arr = (d && Array.isArray(d.snapshots)) ? d.snapshots
                      : Array.isArray(d) ? d : [];
              if (!arr.length) return;
              var values = arr.map(function (x) { return _num(x.equity) || 0; });
              window.NTStore.equityRaw = window.NTStore.equityRaw || {};
              window.NTStore.equityRaw[sid] = values;
              var code = _sidToCode[sid];
              if (code) window.NTStore.equityRaw[code] = values;
            }).catch(function () {})
        );

        // ── PnL periods (daily + weekly + monthly) — feeds Performance tab ──
        ["daily","weekly","monthly"].forEach(function (period) {
          var url = "/api/v1/strategies/" + encodeURIComponent(sid) + "/" + period +
                    (period === "daily" ? "?timescale=60" : "");
          var storeKey = period === "daily" ? "pnlPeriods" :
                         period === "weekly" ? "pnlWeekly" : "pnlMonthly";
          perStratJobs.push(
            apiFetch(url).then(function (r) { return r.json(); }).then(function (d) {
              var rows = (d && d.data) || [];
              if (!rows.length) return;
              window.NTStore[storeKey] = window.NTStore[storeKey] || {};
              window.NTStore[storeKey][sid] = rows.map(function (x) {
                var ts = _periodTimestamp(x, period);
                var pnlValue = _firstNum(x.pnl_abs, x.profit_abs);
                var knownCount = _num(x.known_count) || 0;
                var unknownCount = _num(x.unknown_count) || 0;
                var tradeCount = _num(x.trade_count) || 0;
                // A known subtotal beside unknown closed rows is incomplete, not
                // a graph value that can safely masquerade as an exact PnL bar.
                var pnlUnknown = unknownCount > 0;
                return {
                  t: ts,
                  v: pnlUnknown ? null : pnlValue,
                  pnl_unknown: pnlUnknown,
                  label: x.date || x.day || x.week || x.month || "",
                  trade_count: tradeCount,
                  unknown_count: unknownCount,
                  coverage_known: knownCount,
                  coverage_total: tradeCount,
                  coverage_degraded: !!(unknownCount > 0)
                };
              }).sort(function (a, b) { return (a.t || 0) - (b.t || 0); });
            }).catch(function () {})
          );
        });

        // T-P2-07: the /execution_quality fetch was removed — the endpoint + the
        // execution_quality view over the dead order_attempts table were dropped
        // (Q-P2i). NTStore.execQuality is retired; the Performance-tab panel and the
        // peer-comparison slippage/latency/rejects columns that read it were removed.

        // ── Metadata schema (INT-009: source of truth for runtime_safe / type / bounds) ──
        // Strategies declare their config schema at startup via
        // NautilusUIClient.declare_metadata_schema(); the manager exposes it
        // here. nt_data.js merges schema + values; UI renders real runtime_safe
        // flag from schema.runtime_safe. Strategies that haven't migrated yet
        // return {} → UI shows "—" (honest empty state).
        perStratJobs.push(
          apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/metadata_schema")
            .then(function (r) { return r.json(); })
            .then(function (d) {
              NTData._configMeta = NTData._configMeta || {};
              NTData._configMeta[sid] = (d && typeof d === "object") ? d : {};
            }).catch(function () {
              // No schema endpoint or strategy hasn't declared — leave empty
              NTData._configMeta = NTData._configMeta || {};
              NTData._configMeta[sid] = NTData._configMeta[sid] || {};
            })
        );

        // ── Show config (Config + Risk tabs) ────────────────────────────
        perStratJobs.push(
          apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/show_config")
            .then(function (r) { return r.json(); })
            .then(function (d) {
              if (!d || typeof d !== "object") return;
              var code = _sidToCode[sid] || sid;
              var entries = Object.keys(d).map(function (k) {
                var v = d[k];
                var type = "string";
                if (typeof v === "number") type = Number.isInteger(v) ? "int" : "float";
                else if (typeof v === "boolean") type = "bool";
                else if (!isNaN(Number(v)) && v !== "") type = (String(v).indexOf(".") !== -1 ? "float" : "int");
                return {
                  key:    String(k).replace(/^config_/, ""),
                  value:  typeof v === "object" ? JSON.stringify(v) : v,
                  type:   type,
                  scope:  code,
                  bounds: "",
                };
              });
              // Drop & replace this strategy's rows in NTStore.config; preserve others
              var existing = (window.NTStore.config || []).filter(function (c) {
                return c.scope !== code && c.scope !== "global";
              });
              window.NTStore.config = existing.concat(entries);
            }).catch(function () {})
        );

        // ── Funding adjustments (Risk tab — 24h) ───────────────────────
        perStratJobs.push(
          apiFetch("/api/v1/risk/funding?strategy=" + encodeURIComponent(sid) + "&days=1")
            .then(function (r) { return r.json(); })
            .then(function (d) {
              if (!d || !Array.isArray(d.adjustments)) return;
              var code = _sidToCode[sid] || sid;
              NTData._stratFunding[code] = d.adjustments.filter(function (a) {
                return a.adjustment_type === 2;  // type 2 = funding payment
              });
            }).catch(function () {})
        );
      });
      // INT-015: allSettled here too — same rationale.
      return Promise.allSettled(perStratJobs);
    }).then(function () {
      // DP-07: Recompute summary PnL after per-strategy /profit fetches settle
      var _sum = window.NTStore.summary || {};
      _sum.aggPnlToday = (window.NTStore.strategies || [])
        .reduce(function (a, x) { return a + (x.pnlToday || 0); }, 0);
      _sum.aggPnl7d = (window.NTStore.strategies || [])
        .reduce(function (a, x) { return a + (x.pnl7d || 0); }, 0);
      window.NTStore.summary = _sum;

      // ── Recompute per-strategy open-position counts + reconcile counts ─────
      // REAL data: derived from NTStore.positions (populated from /portfolio.open_trades).
      // This removes the hard-coded zero recon counts from the transform.
      var countsBySid = {};
      (window.NTStore.positions || []).forEach(function (p) {
        var sid = p.strategy_id || p.strat;
        if (!sid) return;
        var c = countsBySid[sid] = countsBySid[sid] || {
          confirmed: 0, pending: 0, conflict: 0, unmanaged: 0, total: 0,
        };
        var st = String(p.recon || "confirmed").toLowerCase();
        if (st in c) c[st] += 1; else c.confirmed += 1;
        c.total += 1;
      });
      // INT-026: source of truth for "has open positions" is the SCALAR
      // s.openPositions from /portfolio.strategies (already populated above
      // when /portfolio responded). NTStore.positions is the row-level view
      // and may legitimately be empty when a strategy has positions but the
      // open_trades joiner returned [] (e.g. PG hiccup). Only OVERWRITE the
      // scalar when we have positions data to derive from.
      var hasPositionsData = (window.NTStore.positions || []).length > 0
                             || Object.keys(countsBySid).length > 0;
      // INT-022: only assign a non-null reconcile.state when we have actual
      // recon data (positions joiner ran with results, OR a reconciliation
      // SSE event already populated NTData._reconStatus). Until then leave
      // reconcile = {state:null,…} from _transformStrategies so the chip
      // renders the awaiting-state instead of a misleading CLEAN.
      var hasReconSse = (NTData._reconStatus && Object.keys(NTData._reconStatus).length > 0);
      (window.NTStore.strategies || []).forEach(function (s) {
        var c = countsBySid[s.id] || {confirmed:0,pending:0,conflict:0,unmanaged:0,total:0};
        if (hasPositionsData) {
          s.openPositions = c.total;
        }
        // INT-022: leave nulls in place when we genuinely don't know.
        if (!hasPositionsData && !hasReconSse) {
          // Keep the {state:null, lastRunS:null, ...0} default from transform.
          return;
        }
        var state = "clean";
        if (c.conflict > 0) state = "conflict";
        else if (c.pending > 0 || c.unmanaged > 0) state = "pending";
        // lastRunS: prefer SSE-reported timestamp if we have it; otherwise
        // null (NOT heartbeatAgoS — recon and heartbeat are independent).
        var sseStatus = (NTData._reconStatus || {})[s.id];
        var lastRunS = (sseStatus && Number.isFinite(sseStatus.last_run_age_s))
          ? sseStatus.last_run_age_s : null;
        s.reconcile = {
          state:      state,
          lastRunS:   lastRunS,
          confirmed:  c.confirmed,
          pending:    c.pending,
          conflict:   c.conflict,
          unmanaged:  c.unmanaged,
        };
      });

      // ── Stale heartbeats list (real) ──────────────────────────────────
      // A strategy is "stale" when last_heartbeat age > 2× its poll_interval_s.
      var stale = [];
      (window.NTStore.strategies || []).forEach(function (s) {
        var age = _num(s.heartbeatAgoS);
        // INT-021: align with the per-row Heartbeat chip thresholds. A row
        // shown red (>HB_THRESHOLDS.amber) MUST also count as stale at the
        // header level — previously the header used 120 s while rows used
        // 60 s, producing the "all green · 1 hb 3m" inconsistency.
        var amber = (window.HB_THRESHOLDS && window.HB_THRESHOLDS.amber) || 60;
        if (age != null && age > amber) {
          stale.push({strat: s.code || s.id, ageS: age});
        }
      });
      window.NTStore.manager = window.NTStore.manager || {};
      window.NTStore.manager.staleHeartbeats = stale;

      // Kill switch flag from real nui_metadata
      var ksRow = (window.NTStore.nuiMetadata || []).find(function (m) { return m.k === "kill_switch"; });
      if (ksRow) window.NTStore.manager.killSwitch = String(ksRow.v).toLowerCase() === "true";

      // ── Action queue (real): unmanaged + conflict + pending positions ─────
      var queue = [];
      (window.NTStore.positions || []).forEach(function (p) {
        var st = String(p.recon || "confirmed").toLowerCase();
        if (st === "unmanaged" || st === "conflict" || st === "pending") {
          queue.push({
            state:   st === "unmanaged" ? "UNMG" : st === "conflict" ? "CONF" : "PEND",
            sym:     p.sym,
            strat:   p.strat,
            strategy_id: p.strategy_id,
            note:    st === "unmanaged" ? "exchange position not tracked" :
                     st === "conflict"  ? "size/direction drift vs exchange" :
                                          "reconciliation pending",
            qty:     p.qty,
            entry:   p.entry,
            dir:     p.dir,
            _recon:  st,
          });
        }
      });
      // Merge in any recent SSE recon_alerts that aren't already represented
      (NTData._reconAlerts || []).slice(0, 10).forEach(function (a) {
        var sym = a.instrument_id || a.symbol || "";
        if (!sym) return;
        if (queue.some(function (q) { return q.sym === sym; })) return;
        queue.push({
          state:   "ALERT",
          sym:     sym,
          strat:   _sidToCode[a.strategy_id] || a.strategy_id || "—",
          strategy_id: a.strategy_id,
          note:    a.reason || a.detail || "reconciliation alert",
          qty:     null, entry: null, dir: null,
          _recon:  "alert",
        });
      });
      NTData._actionQueue = queue;
    }).catch(function (e) {
      // INT-015: defensive — any throw in the recompute chain must NOT prevent
      // lastFetchTs from advancing. Log + swallow; the .finally below runs.
      console.warn("[NTData] fetchAllData finalize:", (e && e.message) || e);
    }).finally(function () {
      // INT-015: ALWAYS advance the React render counter, even if every job
      // failed. The App-level useEffect([_tick]) hook fires on forceUpdate so
      // the tree re-renders with whatever NTStore has (even if mostly empty
      // defaults). Pre-INT-015, this block lived inside a .then that never
      // ran when Promise.all rejected, leaving lastFetchTs at 0 and the UI
      // stuck on "Loading…" forever.
      NTData.loading = false;
      NTData.lastFetchTs = Date.now();
      NTData._sidToCode = _sidToCode;
      if (window._ntForceUpdate) window._ntForceUpdate();
    });
  }

  // ─── SSE connection ──────────────────────────────────────────────────────
  var _sseSource = null;
  function connectSSE() {
    if (_sseSource) { try { _sseSource.close(); } catch (_e) {} _sseSource = null; }
    _sseSource = new EventSource("/api/v1/events", {withCredentials: true});

    _sseSource.onopen = function () {
      NTData.sseConnected = true;
      if (window._ntForceUpdate) window._ntForceUpdate();
    };
    _sseSource.onerror = function () {
      NTData.sseConnected = false;
      if (window._ntForceUpdate) window._ntForceUpdate();
    };

    function _apply(iid, px) {
      var root = _symRoot(iid);
      var touched = 0;
      (window.NTStore.positions || []).forEach(function (p) {
        if (_symRoot(p.sym) === root) {
          p.ltp = px;
          var entry = _num(p.entry), qty = _num(p.qty);
          if (entry && qty) {
            var pnl = (p.dir === "short") ? (entry - px) * qty : (px - entry) * qty;
            if (Number.isFinite(pnl)) {
              p.pnl = pnl;
              p.pnlPct = (entry > 0 && qty > 0) ? (pnl / (entry * qty)) * 100 : 0;
            }
          }
          touched++;
        }
      });
      return touched;
    }

    _sseSource.addEventListener("upnl_tick", function (e) {
      try {
        var d = JSON.parse(e.data);
        if (Array.isArray(d.positions)) {
          d.positions.forEach(function (up) {
            var existing = (window.NTStore.positions || []).find(function (p) {
              if (p.strategy_id && d.strategy_id && p.strategy_id !== d.strategy_id) return false;
              var upPid = String(up.position_id || "").trim();
              var pPid = String(p._nt_position_id || "").trim();
              if (upPid && pPid && upPid === pPid) return true;
              return _symRoot(p.sym) === _symRoot(up.instrument_id || d.instrument_id);
            });
            if (!existing) return;
            var px = _firstNum(up.last_price, d.mark_price);
            if (px != null) existing.ltp = px;
            var upnl = _num(up.unrealized_pnl);
            if (upnl != null) {
              existing.pnl = upnl;
              if (existing.entry > 0 && existing.qty > 0) {
                existing.pnlPct = (upnl / (existing.entry * existing.qty)) * 100;
              }
            }
          });
        } else if (d.instrument_id) {
          var mark = _num(d.mark_price);
          if (mark != null) _apply(d.instrument_id, mark);
        }
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });

    _sseSource.addEventListener("quote_tick", function (e) {
      try {
        var d = JSON.parse(e.data);
        var bid = _firstNum(d.bid_price, d.bid);
        var ask = _firstNum(d.ask_price, d.ask);
        var mid = (bid != null && ask != null) ? ((bid + ask) / 2) : null;
        var sym = _symRoot(d.instrument_id);
        if (sym && mid != null) {
          // Update ticker tape
          var t = (window.NTStore.ticker || []).find(function (x) { return x.sym === sym; });
          if (t) {
            t.px = mid;
            t.source = "quote_tick";
            t.asOf = Date.now();
            t.ageS = 0;
            t.stale = false;
          } else {
            window.NTStore.ticker.push({sym: sym, px: mid, dPct: 0, source: "quote_tick", asOf: Date.now(), ageS: 0, stale: false});
          }
          _apply(d.instrument_id, mid);
        }
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });

    _sseSource.addEventListener("trade_tick", function (e) {
      try {
        var d = JSON.parse(e.data);
        var px = _firstNum(d.price, d.last_price);
        if (d.instrument_id && px != null) _apply(d.instrument_id, px);
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });

    // DP-32: targeted slice fetches on position/trade events — avoids full
    // fetchAllData (30+ endpoints) on every SSE tick.
    _sseSource.addEventListener("order_event",        function () { _fetchPortfolioSlice(); });
    _sseSource.addEventListener("position_changed",   function () { _fetchPortfolioSlice(); });
    _sseSource.addEventListener("position_adjusted",  function () { _fetchPortfolioSlice(); });
    _sseSource.addEventListener("trade_update",       function () { _fetchPortfolioSlice(); });
    _sseSource.addEventListener("trade_entry",        function () { _fetchPortfolioSlice(); });
    _sseSource.addEventListener("trade_exit",         function () { _fetchPortfolioSlice(); });
    _sseSource.addEventListener("equity_update",      function () { _fetchPortfolioSlice(); });

    // Component state
    _sseSource.addEventListener("component_state", function (e) {
      try {
        var d = JSON.parse(e.data);
        var s = (window.NTStore.strategies || []).find(function (x) { return x.id === d.strategy_id; });
        if (s && d.state) { s._backendStatus = d.state; s.status = _mapStatus(d.state); }
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });

    // Strategy update (heartbeat-driven)
    _sseSource.addEventListener("strategy_update", function (e) {
      try {
        var d = JSON.parse(e.data);
        var s = (window.NTStore.strategies || []).find(function (x) { return x.id === d.id; });
        if (s && d.status) { s._backendStatus = d.status; s.status = _mapStatus(d.status); }
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });

    // Kill switch
    _sseSource.addEventListener("kill_switch", function (e) {
      try {
        var d = JSON.parse(e.data);
        NTData._killSwitch = d;
        if (window.NTStore.manager) window.NTStore.manager.killSwitch = true;
        _toast("KILL SWITCH", String(d.reason || "Emergency halt"), "neg", 10000);
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });
    _sseSource.addEventListener("kill_switch_ack", function () { _fetchRiskSlice(); });
    _sseSource.addEventListener("force_exit_ack",  function () { _fetchPortfolioSlice(); });

    // Account + funding + index
    _sseSource.addEventListener("account_state", function (e) {
      try {
        var d = JSON.parse(e.data);
        // Runner AccountState remains diagnostic and can never replace the
        // canonical state/provenance, including stale or non-display states.
        NTData._runnerAccountState = d;
        NTBus.refreshAccountState().catch(function () {});
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });
    _sseSource.addEventListener("funding_rate", function (e) {
      try {
        var d = JSON.parse(e.data);
        NTData._fundingRates.unshift(d);
        if (NTData._fundingRates.length > 100) NTData._fundingRates.length = 100;
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });
    _sseSource.addEventListener("index_price", function (e) {
      try { var d = JSON.parse(e.data); NTData._indexPrices[d.instrument_id] = d; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });

    // Component + WS health + instrument alerts
    _sseSource.addEventListener("component_alert", function (e) {
      try { var d = JSON.parse(e.data); NTData._componentAlerts.unshift(d); if (NTData._componentAlerts.length > 100) NTData._componentAlerts.length = 100; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });
    _sseSource.addEventListener("ws_health", function (e) {
      try {
        var d = JSON.parse(e.data);
        var key = d.component_id || (d.component_type || "unknown");
        NTData._wsHealthByComponent[key] = d;
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });
    _sseSource.addEventListener("instrument_status", function (e) {
      try { var d = JSON.parse(e.data); NTData._instrumentAlerts.unshift(d); if (NTData._instrumentAlerts.length > 100) NTData._instrumentAlerts.length = 100; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });
    _sseSource.addEventListener("instrument_alert", function (e) {
      try { var d = JSON.parse(e.data); NTData._instrumentAlerts.unshift(d); if (NTData._instrumentAlerts.length > 100) NTData._instrumentAlerts.length = 100; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });

    // Reconciliation
    _sseSource.addEventListener("reconciliation_log", function () { fetchAllData(); });
    _sseSource.addEventListener("reconciliation_alert", function (e) {
      try {
        var d = JSON.parse(e.data);
        NTData._reconAlerts.unshift(d);
        if (NTData._reconAlerts.length > 100) NTData._reconAlerts.length = 100;
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });
    _sseSource.addEventListener("reconciliation_status", function (e) {
      try { var d = JSON.parse(e.data); NTData._reconStatus[d.strategy_id || "default"] = d; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });
    _sseSource.addEventListener("recon_order_event", function (e) {
      try { var d = JSON.parse(e.data); NTData._reconOrderEvents = NTData._reconOrderEvents || []; NTData._reconOrderEvents.unshift(d); if (NTData._reconOrderEvents.length > 100) NTData._reconOrderEvents.length = 100; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });

    // Risk + queue + pos check
    _sseSource.addEventListener("risk_state_change", function (e) {
      try {
        var d = JSON.parse(e.data);
        NTData._riskState[d.strategy_id || "default"] = d;
        // In-place update circuit so UI reflects the change before next 30s poll
        var code = _codeForStrategy(d.strategy_id || "");
        var circuit = _circuitFromState(d.state || d.trading_state);
        var ps = (window.NTStore.riskEngine && window.NTStore.riskEngine.perStrategy) || [];
        ps.forEach(function (row) { if (row.strat === code) row.circuit = circuit; });
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });
    _sseSource.addEventListener("queue_alert", function (e) {
      try { var d = JSON.parse(e.data); NTData._queueAlerts.unshift(d); if (NTData._queueAlerts.length > 100) NTData._queueAlerts.length = 100; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });
    _sseSource.addEventListener("position_check_discrepancy", function (e) {
      try { var d = JSON.parse(e.data); NTData._posCheckDisc.unshift(d); if (NTData._posCheckDisc.length > 20) NTData._posCheckDisc.length = 20; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });

    // INT-014: PG subscriber self-watchdog signals
    _sseSource.addEventListener("subscriber_stale", function (e) {
      try {
        var d = JSON.parse(e.data);
        var alerts = window.NTStore.alerts || (window.NTStore.alerts = []);
        alerts.unshift({ t: Date.now(), level: "warn", title: "PG subscriber stale",
          body: (d.subsystem || "pg_upnl") + " silent " + Math.round(d.last_event_age_s || 0) + "s — reconnect requested", strat: "system" });
        if (alerts.length > 100) alerts.length = 100;
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });
    _sseSource.addEventListener("subscriber_recovered", function (e) {
      try {
        var d = JSON.parse(e.data);
        var alerts = window.NTStore.alerts || (window.NTStore.alerts = []);
        alerts.unshift({ t: Date.now(), level: "info", title: "PG subscriber recovered",
          body: (d.subsystem || "pg_upnl") + " events resumed", strat: "system" });
        if (alerts.length > 100) alerts.length = 100;
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });
    // INT-013F: pool watchdog SSE alerts
    _sseSource.addEventListener("pool_alert", function (e) {
      try {
        var d = JSON.parse(e.data);
        var alerts = window.NTStore.alerts || (window.NTStore.alerts = []);
        alerts.unshift({ t: Date.now(), level: "error", title: "PG pool saturated",
          body: (d.in_use || 0) + "/" + (d.max || 0) + " in use ("
            + Math.round((d.saturation || 0) * 100) + "%) for " + (d.streak_ticks || 0) + " checks",
          strat: "system" });
        if (alerts.length > 100) alerts.length = 100;
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });
    _sseSource.addEventListener("pool_recovered", function () {
      try {
        var alerts = window.NTStore.alerts || (window.NTStore.alerts = []);
        alerts.unshift({ t: Date.now(), level: "info", title: "PG pool recovered",
          body: "saturation back below threshold", strat: "system" });
        if (alerts.length > 100) alerts.length = 100;
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });
    _sseSource.addEventListener("pool_recreated", function (e) {
      try {
        var d = JSON.parse(e.data || "{}");
        var alerts = window.NTStore.alerts || (window.NTStore.alerts = []);
        alerts.unshift({ t: Date.now(), level: "warn", title: "PG pool recreated",
          body: d.reason || "watchdog auto-recreate", strat: "system" });
        if (alerts.length > 100) alerts.length = 100;
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });

    // Heartbeat + cache + signals + external
    _sseSource.addEventListener("heartbeat_stale", function (e) {
      try { var d = JSON.parse(e.data); NTData._heartbeatStale = [d].concat(NTData._heartbeatStale || []); if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });
    _sseSource.addEventListener("heartbeat_recovered", function (e) {
      try { var d = JSON.parse(e.data); NTData._heartbeatRecovered = [d].concat(NTData._heartbeatRecovered || []); if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });
    _sseSource.addEventListener("cache_integrity_fail", function (e) {
      try { var d = JSON.parse(e.data); NTData._cacheIntegrityFails.unshift(d); if (NTData._cacheIntegrityFails.length > 20) NTData._cacheIntegrityFails.length = 20; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });
    _sseSource.addEventListener("signal_event", function (e) {
      try { var d = JSON.parse(e.data); NTData._signalEvents.unshift(d); if (NTData._signalEvents.length > 20) NTData._signalEvents.length = 20; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });
    _sseSource.addEventListener("external_order", function (e) {
      try { var d = JSON.parse(e.data); NTData._externalOrders.unshift(d); if (NTData._externalOrders.length > 20) NTData._externalOrders.length = 20; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });

    // Log events (append to last-200 rolling buffer).
    // Item 46/48: PG row shape is {id, strategy_id, ts, level, message}; the
    // LogsTable component reads {t, lv, strat, msg}. Without this mapping
    // every log push crashed the render (.toUpperCase on undefined), which
    // is why the panel rendered empty until refresh and looked like it
    // crashed on back-navigation.
    _sseSource.addEventListener("log", function (e) {
      try {
        var d = JSON.parse(e.data);
        NTData._logBuffer = NTData._logBuffer || [];
        NTData._logBuffer.unshift(_normalizeLogRow(d));
        if (NTData._logBuffer.length > 200) NTData._logBuffer.length = 200;
        if (window._ntForceUpdate) window._ntForceUpdate();
      } catch (_e) {}
    });

    // MessageBus diagnostic (debug only)
    _sseSource.addEventListener("msgbus_diagnostic", function (e) {
      try { var d = JSON.parse(e.data); NTData._msgbusDiag = d; if (window._ntForceUpdate) window._ntForceUpdate(); } catch (_e) {}
    });

    // Stats recalculated by NUIBridgeActor → refetch /api/v1/stats
    _sseSource.addEventListener("stats_calculated", function () {
      apiFetch("/api/v1/stats").then(function (r) { return r.json(); })
        .then(function (d) { NTData._portfolioStatsAll = (d && d.strategies) || {}; if (window._ntForceUpdate) window._ntForceUpdate(); })
        .catch(function () {});
    });

    // Venue position snapshot → triggers a full data refresh (positions may have changed)
    _sseSource.addEventListener("venue_positions_snapshot", function () { fetchAllData(); });
  }

  // Item 46/48: seed _logBuffer with historical rows so the Live logs
  // panel has content immediately on first paint AND after route nav,
  // not only after the next SSE log push.
  function _seedLogBuffer() {
    return apiFetch("/api/v1/logs?limit=5000").then(function (r) { return r.json(); })
      .then(function (d) {
        var rows = (d && d.logs) || [];
        // /api/v1/logs returns most-recent-first; LogsTable also expects
        // newest-first (it unshift()s on each SSE push) so we keep order.
        NTData._logBuffer = rows.map(_normalizeLogRow).filter(Boolean);
        if (window._ntForceUpdate) window._ntForceUpdate();
      })
      .catch(function (_e) { /* non-fatal: SSE will populate */ });
  }
  // Expose for components to call on mount.
  window.NTBus = window.NTBus || {};
  // (NTBus is fully initialised below; we just stash the helper now and
  //  re-export it properly in the main NTBus block to keep it in sync.)

  // DP-15: store timer handle so callers can clear it (e.g. visibilitychange).
  NTData._fetchTimer = null;
  NTData._tickerTimer = null;

  // ─── Boot ──────────────────────────────────────────────────────────────────
  function bootApp() {
    fetchAllData().then(function () {
      connectSSE();
      _seedLogBuffer();
      if (NTData._fetchTimer) clearInterval(NTData._fetchTimer);
      NTData._fetchTimer = setInterval(fetchAllData, 30000);
      if (NTData._tickerTimer) clearInterval(NTData._tickerTimer);
      NTData._tickerTimer = setInterval(fetchMarketTicker, 5000);
    });
    // DP-21: pause poll when tab is backgrounded; resume + immediate fetch on focus.
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "hidden") {
        if (NTData._fetchTimer) { clearInterval(NTData._fetchTimer); NTData._fetchTimer = null; }
        if (NTData._tickerTimer) { clearInterval(NTData._tickerTimer); NTData._tickerTimer = null; }
      } else {
        fetchAllData();
        fetchMarketTicker();
        if (NTData._fetchTimer) clearInterval(NTData._fetchTimer);
        NTData._fetchTimer = setInterval(fetchAllData, 30000);
        if (NTData._tickerTimer) clearInterval(NTData._tickerTimer);
        NTData._tickerTimer = setInterval(fetchMarketTicker, 5000);
      }
    });
  }

  // ─── Auto-login: try existing session cookie ─────────────────────────────
  (function autoLogin() {
    fetch("/api/v1/ping", {credentials: "same-origin"}).then(function (r) {
      if (!r.ok) throw new Error("ping failed");
      // Test actual auth by hitting a gated endpoint
      return apiFetch("/api/v1/strategies");
    }).then(function (r) {
      if (r && r.ok) { hideLoginOverlay(); bootApp(); }
    }).catch(function () {
      // Not authed — overlay stays visible, user must log in
      showLoginOverlay("");
    });
  })();

})();

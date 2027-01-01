// V3 extensions: new tabs + sections that augment v2_app.jsx without
// rewriting it. Loaded AFTER v2_app.jsx so `window` has its components.
// Exports onto `window.V3` for use from the root app shim.
(() => {
  const { useState, useEffect, useMemo, useRef } = React;
  if (!window.NUITableSort) {
    function _tableSortValue(v) {
      if (v == null || v === "") return null;
      if (Array.isArray(v)) return v.map(_tableSortValue);
      var n = Number(v);
      if (typeof v !== "boolean" && isFinite(n) && String(v).trim() !== "") return n;
      return String(v).toLowerCase();
    }
    function _compareTableValues(a, b) {
      a = _tableSortValue(a);
      b = _tableSortValue(b);
      if (Array.isArray(a) || Array.isArray(b)) {
        a = Array.isArray(a) ? a : [a];
        b = Array.isArray(b) ? b : [b];
        var n = Math.max(a.length, b.length);
        for (var i = 0; i < n; i++) {
          var c = _compareTableValues(a[i], b[i]);
          if (c !== 0) return c;
        }
        return 0;
      }
      if (a == null && b == null) return 0;
      if (a == null) return 1;
      if (b == null) return -1;
      if (typeof a === "number" && typeof b === "number") return a === b ? 0 : a < b ? -1 : 1;
      return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
    }
    function _ntSortRows(rows, sort, getters) {
      var arr = Array.isArray(rows) ? rows : [];
      var key = sort && sort.key;
      var dir = sort && sort.dir === "desc" ? -1 : 1;
      var getter = getters && getters[key];
      if (!getter) return arr.slice();
      return arr.map(function (row, idx) {return { row: row, idx: idx };}).
      sort(function (a, b) {
        var cmp = _compareTableValues(getter(a.row), getter(b.row));
        return cmp ? cmp * dir : a.idx - b.idx;
      }).
      map(function (x) {return x.row;});
    }
    function _ntUseTableSort(defaultKey, defaultDir) {
      const [sort, setSort] = React.useState({ key: defaultKey, dir: defaultDir || "asc" });
      const onSort = React.useCallback(function (key) {
        setSort(function (prev) {
          if (prev.key !== key) return { key: key, dir: "asc" };
          return { key: key, dir: prev.dir === "asc" ? "desc" : "asc" };
        });
      }, []);
      return [sort, onSort];
    }
    function _ntSortHeader({ id, label, sort, onSort, className, title }) {
      const active = sort && sort.key === id;
      const dir = active ? sort.dir : "";
      return (/*#__PURE__*/
        React.createElement("th", { className: className || "", "aria-sort": active ? dir === "asc" ? "ascending" : "descending" : "none", title: title || "Sort column" }, /*#__PURE__*/
        React.createElement("button", { type: "button", onClick: () => onSort(id), className: "sort-hdr" }, /*#__PURE__*/
        React.createElement("span", null, label), /*#__PURE__*/
        React.createElement("span", { className: "sort-mark" + (active ? " on" : "") }, active ? dir === "asc" ? "ASC" : "DESC" : "SORT")
        )
        ));

    }
    window.NUITableSort = { SortHeader: _ntSortHeader, sortRows: _ntSortRows, useTableSort: _ntUseTableSort };
  }
  const SortHeader = window.NUITableSort && window.NUITableSort.SortHeader;
  const sortRows = window.NUITableSort && window.NUITableSort.sortRows;
  const useTableSort = window.NUITableSort && window.NUITableSort.useTableSort;

  // ===== Unified system-status chip (one indicator, popover lists every service) =====
  function SystemStatus() {
    const [open, setOpen] = useState(false);
    const ref = useRef(null);
    useEffect(() => {
      const h = (e) => {if (ref.current && !ref.current.contains(e.target)) setOpen(false);};
      document.addEventListener("mousedown", h);
      return () => document.removeEventListener("mousedown", h);
    }, []);
    const dp = NTStore.dataPipeline;
    const fresh = dp.upnlStream.freshS;
    // INT-029: /component-health returns {components: [{component_id, state,
    // severity, …}]} — an ARRAY, not the {name: {state, note}} shape the
    // OLD code assumed. Map to the chip-friendly shape; severity-derived
    // tone respects RUNNING/DEGRADED/STOPPED states.
    const ch = NTData._componentHealth || {};
    const componentRows = Array.isArray(ch.components) ? ch.components : [];
    const liveServices = componentRows.map((c) => {
      const st = String(c.state || "").toUpperCase();
      const norm = st === "RUNNING" ? "running" : st === "DEGRADED" ? "degraded" : st === "STOPPED" || st === "ERROR" ? "stopped" : "unknown";
      return {
        k: c.component_type ? c.component_type.replace(/_NTStrategy$/, "") : c.component_id,
        state: norm,
        note: (c.trader_id || "") + (c.severity ? " · " + c.severity : "")
      };
    });
    // INT-029: also surface the three /admin/health subsystems (sqlite, pg,
    // pg_upnl) so the operator's "ALL SYSTEMS N/M" tally reflects the
    // backend-reported subsystem count, not just the SSE-stream pseudo-row.
    const adminH = NTData._adminHealth && NTData._adminHealth.subsystems || {};
    const subsystemRows = ["sqlite", "pg", "pg_upnl"].map((k) => {
      const s = adminH[k];
      if (!s || !s.configured) return null;
      const norm = s.ok ? "running" : "stopped";
      return { k, state: norm, note: s.reason ? String(s.reason).slice(0, 80) : "ok" };
    }).filter(Boolean);
    const services = [
    { k: "SSE / uPnL stream", state: fresh < 1 ? "running" : fresh < 5 ? "degraded" : "stopped",
      note: "fresh " + fresh.toFixed(1) + "s · " + dp.sseClients.length + " client(s)" + (
      liveServices.length ? " · " + dp.upnlStream.inEvtS.toFixed(1) + " evt/s" : "") },
    ...subsystemRows,
    ...liveServices];

    const degraded = services.filter((s) => s.state === "degraded").length;
    const down = services.filter((s) => s.state === "stopped").length;
    const tone = down > 0 ? "error" : degraded > 0 ? "paused" : "running";
    const label = down > 0 ? "ISSUES" : degraded > 0 ? "DEGRADED" : "ALL SYSTEMS";
    const okCount = services.filter((s) => s.state === "running").length;
    return (/*#__PURE__*/
      React.createElement("div", { ref: ref, style: { position: "relative" } }, /*#__PURE__*/
      React.createElement("button", {
        className: "chip",
        onClick: () => setOpen((v) => !v),
        title: "Live system status \xB7 click for details",
        style: { fontSize: 10, padding: "4px 10px", display: "inline-flex", alignItems: "center", gap: 8, cursor: "pointer", background: "var(--bg-3)", border: "1px solid var(--line)", height: 30 } }, /*#__PURE__*/

      React.createElement("span", { className: "s-dot " + tone, style: { width: 6, height: 6 } }), /*#__PURE__*/
      React.createElement("span", { className: "mono", style: { letterSpacing: "0.06em", fontWeight: 500 } }, label), /*#__PURE__*/
      React.createElement("span", { className: "dim", style: { fontFamily: "var(--font-mono)", fontSize: 10 } }, okCount, "/", services.length)
      ),
      open && /*#__PURE__*/
      React.createElement("div", { style: { position: "absolute", right: 0, top: "calc(100% + 8px)", width: 320, background: "var(--bg-2)", border: "1px solid var(--line-2)", borderRadius: "var(--radius)", padding: "10px 0", zIndex: 120, boxShadow: "0 12px 32px rgba(0,0,0,0.22)" } }, /*#__PURE__*/
      React.createElement("div", { style: { padding: "4px 14px 10px", display: "flex", alignItems: "center", justifyContent: "space-between", borderBottom: "1px solid var(--line)" } }, /*#__PURE__*/
      React.createElement("div", null, /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 12, fontWeight: 600 } }, "System status"), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 11, fontFamily: "var(--font-mono)", marginTop: 2 } },
      okCount, " ok \xB7 ", degraded, " degraded \xB7 ", down, " down"
      )
      ), /*#__PURE__*/
      React.createElement("span", { className: "chip", style: { fontSize: 9, padding: "2px 6px" } }, "LIVE \xB7 Binance Demo")
      ), /*#__PURE__*/
      React.createElement("div", { style: { maxHeight: 360, overflow: "auto" } },
      services.map((svc, i) => /*#__PURE__*/
      React.createElement("div", { key: i, style: { display: "flex", alignItems: "flex-start", gap: 10, padding: "8px 14px", borderBottom: i < services.length - 1 ? "1px dashed color-mix(in oklab, var(--line) 60%, transparent)" : "none" } }, /*#__PURE__*/
      React.createElement("span", { className: "s-dot " + (svc.state === "running" ? "running" : svc.state === "degraded" ? "paused" : "error"), style: { width: 6, height: 6, flexShrink: 0, marginTop: 5 } }), /*#__PURE__*/
      React.createElement("div", { style: { flex: 1, minWidth: 0 } }, /*#__PURE__*/
      React.createElement("div", { className: "mono", style: { fontSize: 12, fontWeight: 500 } }, svc.k), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 10.5, marginTop: 1, lineHeight: 1.4 } }, svc.note)
      ), /*#__PURE__*/
      React.createElement("span", { className: "mono", style: { fontSize: 10, color: svc.state === "running" ? "var(--pos)" : svc.state === "degraded" ? "var(--warn)" : "var(--neg)", textTransform: "uppercase", letterSpacing: "0.04em", flexShrink: 0, marginTop: 1 } }, svc.state === "running" ? "ok" : svc.state)
      )
      )
      )
      )

      ));

  }

  // ===== SSE status dot (global freshness indicator) =====
  function SSEDot() {
    const dp = NTStore.dataPipeline;
    const fresh = dp.upnlStream.freshS;
    const tone = fresh < 1 ? "pos" : fresh < 5 ? "warn" : "neg";
    const comp = dp.upnlStream.compStates;
    const label = tone === "pos" ? "LIVE" : tone === "warn" ? "LAG" : "STALE";
    return (/*#__PURE__*/
      React.createElement("span", {
        className: "chip",
        title: `SSE clients ${dp.sseClients.length} · uPnL stream fresh ${fresh.toFixed(1)}s ago · components ${comp.running}/${comp.running + comp.degraded + comp.stopped} running`,
        style: { fontSize: 10, padding: "2px 7px", display: "inline-flex", alignItems: "center", gap: 6, cursor: "help" } }, /*#__PURE__*/

      React.createElement("span", { className: "s-dot " + (tone === "pos" ? "running" : tone === "warn" ? "paused" : "error") }), /*#__PURE__*/
      React.createElement("span", { className: "mono", style: { letterSpacing: "0.06em" } }, label), /*#__PURE__*/
      React.createElement("span", { className: "dim", style: { fontFamily: "var(--font-mono)" } }, "\xB7 ", dp.sseClients.length, " cli")
      ));

  }

  // ===== Component states chip strip (condensed summary + popover on click) =====
  function CompStatesChips() {
    const [open, setOpen] = useState(false);
    const ref = useRef(null);
    const liveHealth = NTData._componentHealth || {};
    const states = Object.keys(liveHealth).length > 0 ? liveHealth : {
      NUIBridge: { state: "unknown", note: "awaiting data…" },
      ExecEngine: { state: "unknown", note: "awaiting data…" },
      RiskEngine: { state: "unknown", note: "awaiting data…" },
      DataEngine: { state: "unknown", note: "awaiting data…" },
      MessageBus: { state: "unknown", note: "awaiting data…" }
    };
    useEffect(() => {
      const h = (e) => {if (ref.current && !ref.current.contains(e.target)) setOpen(false);};
      document.addEventListener("mousedown", h);
      return () => document.removeEventListener("mousedown", h);
    }, []);
    const entries = Object.entries(states);
    const degraded = entries.filter(([, v]) => v.state === "degraded").length;
    const running = entries.filter(([, v]) => v.state === "running").length;
    const tone = degraded > 0 ? "paused" : "running";
    return (/*#__PURE__*/
      React.createElement("div", { ref: ref, style: { position: "relative" } }, /*#__PURE__*/
      React.createElement("button", {
        className: "chip",
        title: "NT components \xB7 click for details",
        onClick: () => setOpen((v) => !v),
        style: { fontSize: 10, padding: "2px 8px", display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer", background: "var(--bg-3)", border: "1px solid var(--line)" } }, /*#__PURE__*/

      React.createElement("span", { className: "s-dot " + tone, style: { width: 5, height: 5 } }), /*#__PURE__*/
      React.createElement("span", { className: "mono", style: { letterSpacing: "0.04em" } }, running, "/", entries.length, " comp")
      ),
      open && /*#__PURE__*/
      React.createElement("div", { style: { position: "absolute", right: 0, top: "calc(100% + 6px)", width: 260, background: "var(--bg-2)", border: "1px solid var(--line-2)", borderRadius: "var(--radius)", padding: 10, zIndex: 120, boxShadow: "0 8px 28px rgba(0,0,0,0.20)" } }, /*#__PURE__*/
      React.createElement("div", { className: "uc dim mb", style: { fontSize: 10, marginBottom: 8 } }, "NT components"),
      entries.map(([k, v]) => /*#__PURE__*/
      React.createElement("div", { key: k, style: { display: "flex", alignItems: "center", gap: 8, padding: "5px 0", borderBottom: "1px dashed color-mix(in oklab, var(--line) 50%, transparent)" } }, /*#__PURE__*/
      React.createElement("span", { className: "s-dot " + (v.state === "running" ? "running" : v.state === "degraded" ? "paused" : "error"), style: { width: 6, height: 6, flexShrink: 0 } }), /*#__PURE__*/
      React.createElement("span", { className: "mono", style: { fontSize: 11, fontWeight: 500, minWidth: 80 } }, k), /*#__PURE__*/
      React.createElement("span", { className: "dim", style: { fontSize: 10, fontFamily: "var(--font-mono)" } }, v.note)
      )
      )
      )

      ));

  }

  // ===== Performance tab (merges Profit · Stats · PnL periods) =====
  // (T-P2-07: the Execution quality sub-panel was removed — endpoint + view dropped.)
  // Combined per the user direction: "combine where necessary".
  // Audit-FIX: paginated + searchable extended-stats block. The /stats
  // endpoint returns up to thousands of per-symbol stat names; rendering
  // them all at once dragged the browser. This block paginates 50 at a
  // time with a search filter; no behaviour change for strategies with
  // <50 stats.
  function ExtendedStatsBlock({ s }) {
    const [q, setQ] = useState("");
    const [limit, setLimit] = useState(50);
    const all = window.NTData && NTData._portfolioStatsAll || {};
    const bucket = all[s.id] || all[s.code] || null;
    if (!bucket) return null;
    const rs = bucket.returns_stats || {};
    const ps = bucket.pnl_stats || {};
    const allRows = [...Object.entries(rs), ...Object.entries(ps)].
    sort((a, b) => a[0].localeCompare(b[0]));
    if (!allRows.length) return null;
    const ql = q.trim().toLowerCase();
    const filtered = ql ?
    allRows.filter(([name]) => name.toLowerCase().includes(ql)) :
    allRows;
    const visible = filtered.slice(0, limit);
    const hidden = filtered.length - visible.length;
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "sect", style: { display: "flex", alignItems: "baseline", justifyContent: "space-between", flexWrap: "wrap", gap: 8 } }, /*#__PURE__*/
    React.createElement("span", null, "Statistics \xB7 portfolio_stats table", /*#__PURE__*/
    React.createElement("span", { className: "dim", style: { fontWeight: 400, fontSize: 11, marginLeft: 8, textTransform: "none", letterSpacing: 0 } },
    visible.length, " of ", filtered.length, filtered.length !== allRows.length ? ` (filtered from ${allRows.length})` : ""
    )
    ), /*#__PURE__*/
    React.createElement("input", { className: "input search", placeholder: "search statistic\u2026",
      value: q, onChange: (e) => {setQ(e.target.value);setLimit(50);},
      style: { maxWidth: 240, fontSize: 11 } })
    ), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto", maxHeight: 320 } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Statistic"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Value"), /*#__PURE__*/React.createElement("th", null, "Calculated at"))), /*#__PURE__*/
    React.createElement("tbody", null,
    visible.map(([name, row]) => /*#__PURE__*/
    React.createElement("tr", { key: name }, /*#__PURE__*/
    React.createElement("td", { className: "mono", style: { fontSize: 11 } }, name), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, Number.isFinite(+row.value) ? (+row.value).toFixed(4) : String(row.value)), /*#__PURE__*/
    React.createElement("td", { className: "mono dim", style: { fontSize: 10 } }, row.calculated_at)
    )
    )
    )
    )
    ),
    hidden > 0 && /*#__PURE__*/
    React.createElement("div", { style: { marginTop: 6, fontSize: 11 } }, /*#__PURE__*/
    React.createElement("button", { className: "ibtn", onClick: () => setLimit((l) => l + 200), style: { fontSize: 11 } }, "Show ",
    Math.min(200, hidden), " more"
    ), /*#__PURE__*/
    React.createElement("span", { className: "dim", style: { marginLeft: 10 } }, hidden, " more \u2014 type to filter or click to load")
    )

    );
  }

  function PerformanceTab({ s }) {
    const [period, setPeriod] = useState("daily"); // daily | weekly | monthly
    const daily = NTStore.pnlPeriods[s.id] || [];
    const weekly = NTStore.pnlWeekly[s.id] || [];
    const monthly = NTStore.pnlMonthly[s.id] || [];
    const aggregated = useMemo(() => {
      if (period === "daily") return daily;
      if (period === "weekly") return weekly;
      if (period === "monthly") return monthly;
      return [];
    }, [daily, weekly, monthly, period]);
    const knownDaily = daily.filter((d) => Number.isFinite(Number(d.v)));
    const winN = knownDaily.filter((d) => d.v > 0).length;
    const lossN = knownDaily.filter((d) => d.v <= 0).length;
    const winRate = winN / Math.max(1, knownDaily.length);
    const avgWin = knownDaily.filter((d) => d.v > 0).reduce((a, x) => a + x.v, 0) / Math.max(1, winN);
    const avgLoss = knownDaily.filter((d) => d.v <= 0).reduce((a, x) => a + x.v, 0) / Math.max(1, lossN);
    // T-P2-07: the "Execution quality" panel + its execQuality helpers were removed.
    // The /execution_quality endpoint + the execution_quality view over the dead
    // order_attempts table were dropped (Q-P2i); the source had never carried data.

    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/

    React.createElement("div", { className: "kpi-strip", style: { gridTemplateColumns: "repeat(6, 1fr)" } }, /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Sharpe \xB7 30d"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, Number.isFinite(+s.sharpe) ? (+s.sharpe).toFixed(2) : "—"), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "calmar ", Number.isFinite(+s.calmar) ? (+s.calmar).toFixed(2) : "—")), /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Max drawdown"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum", style: { color: "var(--neg)" } }, Number.isFinite(s.mdd) ? s.mdd.toFixed(2) + "%" : "Unavailable"), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "from peak ", $fmt.usd(s.peakEquity, 0))), /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Win rate \xB7 daily"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, (winRate * 100).toFixed(0), "%"), /*#__PURE__*/React.createElement("div", { className: "k-s" }, winN, " up \xB7 ", lossN, " down")), /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Avg win / loss"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum", style: { fontSize: 17 } }, /*#__PURE__*/React.createElement("span", { style: { color: "var(--pos)" } }, $fmt.signedUsd(avgWin, 0)), " / ", /*#__PURE__*/React.createElement("span", { style: { color: "var(--neg)" } }, $fmt.signedUsd(avgLoss, 0))), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "payoff ", (Math.abs(avgWin / avgLoss) || 0).toFixed(2), "\xD7")), /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Trades"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, Number.isFinite(+s.trades) ? s.trades : "—"), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "since deploy")), /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "MTD"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum", style: { color: +s.pnlMtd >= 0 ? "var(--pos)" : "var(--neg)" } }, $fmt.signedUsd(s.pnlMtd, 0)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "pct ", Number.isFinite(+s.pnlMtd / +s.initEquity) ? (+s.pnlMtd / +s.initEquity * 100).toFixed(2) + "%" : "—"))
    ), /*#__PURE__*/


    React.createElement("div", { className: "sect", style: { display: "flex", alignItems: "baseline", justifyContent: "space-between" } }, /*#__PURE__*/
    React.createElement("span", null, "PnL by period"), /*#__PURE__*/
    React.createElement("div", { className: "view-seg" },
    ["daily", "weekly", "monthly"].map((p) => /*#__PURE__*/
    React.createElement("button", { key: p, className: period === p ? "on" : "", onClick: () => setPeriod(p) }, p[0].toUpperCase() + p.slice(1))
    )
    )
    ), /*#__PURE__*/
    React.createElement(PnlBars, { rows: aggregated, period: period }), /*#__PURE__*/









    React.createElement(ExtendedStatsBlock, { s: s }), /*#__PURE__*/


    React.createElement("div", { className: "sect" }, "Peer comparison \xB7 all strategies"), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/


    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Sharpe"), /*#__PURE__*/React.createElement("th", { className: "r" }, "MDD"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Calmar"))), /*#__PURE__*/
    React.createElement("tbody", null,
    NTStore.strategies.map((x) => {
      const hilite = x.code === s.code ? { background: "var(--bg-3)" } : {};
      return (/*#__PURE__*/
        React.createElement("tr", { key: x.id, style: hilite }, /*#__PURE__*/
        React.createElement("td", { className: "mono", style: { fontWeight: 500, fontSize: 12 } }, x.code, " ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 11, fontWeight: 400 } }, "\xB7 ", x.name)), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, x.sharpe.toFixed(2)), /*#__PURE__*/
        React.createElement("td", { className: "r mono", style: { color: "var(--neg)" } }, Number.isFinite(x.mdd) ? x.mdd.toFixed(1) + "%" : "Unavailable"), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, x.calmar.toFixed(2))
        ));

    })
    )
    )
    )
    );
  }

  function PnlBars({ rows, period }) {
    const w = 900,h = 140,pad = 4;
    if (!rows || rows.length === 0) return /*#__PURE__*/React.createElement("div", { className: "dim", style: { padding: 20 } }, "No data.");
    const fmtDate = (t) => {
      if (!t) return "unknown";
      const d = new Date(t);
      return Number.isFinite(d.getTime()) ? d.toISOString().slice(0, 10) : "unknown";
    };
    const vals = rows.map((r) => Number(r.v)).filter(Number.isFinite);
    const max = Math.max(...vals, 1),min = Math.min(...vals, -1);
    const range = max - min;
    const barW = (w - pad * 2) / rows.length - 1.5;
    const zeroY = pad + max / range * (h - pad * 2);
    return (/*#__PURE__*/
      React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", padding: "14px 16px" } }, /*#__PURE__*/
      React.createElement("svg", { width: w, height: h, viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "none", style: { display: "block", width: "100%", height: h } }, /*#__PURE__*/
      React.createElement("line", { x1: pad, x2: w - pad, y1: zeroY, y2: zeroY, stroke: "var(--line-2)", strokeWidth: "0.5" }),
      rows.map((r, i) => {
        const x = pad + i * ((w - pad * 2) / rows.length) + 1;
        const value = Number(r.v);
        if (!Number.isFinite(value)) {
          return /*#__PURE__*/React.createElement("g", { key: i }, /*#__PURE__*/
          React.createElement("line", { x1: x + Math.max(1, barW) / 2, x2: x + Math.max(1, barW) / 2, y1: pad, y2: h - pad, stroke: "var(--warn)", strokeWidth: "1.2", strokeDasharray: "3 3" }), /*#__PURE__*/
          React.createElement("circle", { cx: x + Math.max(1, barW) / 2, cy: zeroY, r: "3", fill: "var(--bg-2)", stroke: "var(--warn)", strokeWidth: "1.4" }), /*#__PURE__*/
          React.createElement("title", null, r.label || fmtDate(r.t), " \xB7 Unknown bucket \xB7 closed coverage ", r.coverage_known || 0, "/", r.coverage_total || 0, " \xB7 not plotted as zero")
          );
        }
        const valFromZero = value;
        const barH = Math.abs(valFromZero / range) * (h - pad * 2);
        const y = value >= 0 ? zeroY - barH : zeroY;
        const color = value >= 0 ? "var(--pos)" : "var(--neg)";
        return /*#__PURE__*/React.createElement("rect", { key: i, x: x, y: y, width: Math.max(1, barW), height: Math.max(1, barH), fill: color, opacity: 0.85 }, /*#__PURE__*/
        React.createElement("title", null, r.label || fmtDate(r.t), " \xB7 ", value >= 0 ? "+" : "", value.toFixed(0), " \xB7 ", r.trade_count || 0, " trades")
        );
      })
      ), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 11, fontFamily: "var(--font-mono)", display: "flex", justifyContent: "space-between", marginTop: 6 } }, /*#__PURE__*/
      React.createElement("span", null, rows[0].label || fmtDate(rows[0].t)), /*#__PURE__*/
      React.createElement("span", null, rows.length, " ", period === "daily" ? "days" : period === "weekly" ? "weeks" : "months", " \xB7 \u03A3 ", $fmt.signedUsd(rows.reduce((a, x) => Number.isFinite(Number(x.v)) ? a + Number(x.v) : a, 0), 0)), /*#__PURE__*/
      React.createElement("span", null, rows[rows.length - 1].label || fmtDate(rows[rows.length - 1].t))
      )
      ));

  }

  // ===== Commands tab (expanded action surface — all 9 controls + Locks embed) =====
  function CommandsTab({ s, onAction }) {
    const locks = NTStore.locks.filter((l) => l.strat === s.code);
    const A = (opts) => () => onAction(opts);
    const controls = [
    { k: "start", label: "Start strategy", desc: "Boot the container if it isn't running. State → RUNNING.",
      tone: "", btn: "Start", sev: "med", scope: s.code,
      eff: ["docker start " + s.container, "Actor reconnects to MessageBus", "State rehydrated from PG"],
      enabled: s.status === "stopped" },
    { k: "stop", label: "Stop strategy", desc: "Stop the container. Positions remain on Binance.",
      tone: "neg", btn: "Stop", sev: "high", scope: s.code,
      eff: ["docker stop " + s.container, "Strategy process killed", "Open positions NOT closed"],
      confirmWord: "STOP", enabled: s.status !== "stopped" },
    { k: "pause", label: "Pause entries", desc: "Block new entries; existing legs keep running.",
      tone: "warn", btn: "Pause", sev: "med", scope: s.code,
      eff: ["New signals → rejected", "Exits + stops → still active"],
      enabled: s.status === "running" },
    { k: "resume", label: "Resume entries", desc: "Re-enable new signals.",
      tone: "", btn: "Resume", sev: "med", scope: s.code,
      eff: ["New signals accepted", "Strategy state → RUNNING"],
      enabled: s.status !== "running" },
    { k: "force-exit", label: "Force-exit all", desc: "Flatten every open leg on this strategy. Choose market or limit — unfilled limit legs escalate to market after 30s.",
      tone: "neg", btn: "Force exit", sev: "high", scope: s.code + " · " + s.openPositions + " legs",
      eff: (v) => [s.openPositions + " positions → " + (v.orderType === "limit" ? "post at mark (30s timeout)" : "market-close"), "Unrealised " + $fmt.signedUsd(s.pnlUnrealised) + " realised", "Entries paused after"],
      inputs: [{
        key: "orderType", kind: "radio", label: "Order type", default: "market",
        options: [{ value: "market", label: "Market · all legs" }, { value: "limit", label: "Limit @ mark · 30s" }],
        hint: (v) => v === "limit" ? "Each leg posts at its own LTP. Unfilled legs escalate to market after 30s." : "All " + s.openPositions + " legs hit market simultaneously."
      }],
      confirmWord: "EXIT " + s.code, enabled: s.openPositions > 0 },
    { k: "kill", label: "Kill strategy", desc: "Emergency halt — force-exit (market, all legs) + pause + flag.",
      tone: "neg", btn: "Kill", sev: "high", scope: s.code,
      eff: ["Force-exit all legs at MARKET", "Entries halted", "kill flag set in nui_metadata", "No container restart"],
      confirmWord: "KILL " + s.code },
    { k: "reset-halt", label: "Reset drawdown halt", desc: "Clear a tripped drawdown halt. Entries resume after cooldown.",
      tone: "warn", btn: "Reset halt", sev: "high", scope: s.code,
      eff: ["halt_tripped flag → false", "Cooldown timer starts (15m)", "Audit entry written"],
      confirmWord: "RESET" },
    { k: "reload", label: "Reload config (hot)", desc: "Re-read strategy YAML; apply runtime-safe keys only.",
      tone: "", btn: "Reload", sev: "med", scope: s.code,
      eff: ["YAML reparsed", "Hot-reload keys applied", "Restart-required keys ignored with warning"] },
    { k: "reconcile", label: "Force reconciliation", desc: "Run a reconciliation cycle against Binance positionRisk now.",
      tone: "", btn: "Reconcile", sev: "low", scope: s.code,
      eff: ["Fetch positions from Binance", "Compare vs PG live_trades", "Drift → reconciliation_log"] }];

    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "sect", style: { marginTop: 0 } }, "Controls ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, fontSize: 11, marginLeft: 8, textTransform: "none", letterSpacing: 0 } }, "9 actions \xB7 severity-gated \xB7 every click lands in the audit log")), /*#__PURE__*/
    React.createElement("div", { className: "ctl-grid" }, /*#__PURE__*/
    React.createElement("div", { className: "ctl-card" }, /*#__PURE__*/
    React.createElement("h4", null, "Runtime"),
    controls.slice(0, 4).map((c) => /*#__PURE__*/
    React.createElement("div", { key: c.k, className: "ctl-row" }, /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, c.label), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, c.desc)), /*#__PURE__*/
    React.createElement("button", { className: "ibtn " + c.tone, disabled: c.enabled === false,
      onClick: A({ title: c.label, scope: c.scope, severity: c.sev, description: c.desc, effects: c.eff, confirmWord: c.confirmWord, confirmLabel: c.btn, inputs: c.inputs }) }, c.btn)
    )
    )
    ), /*#__PURE__*/
    React.createElement("div", { className: "ctl-card" }, /*#__PURE__*/
    React.createElement("h4", null, "Recovery & emergency"),
    controls.slice(4, 7).map((c) => /*#__PURE__*/
    React.createElement("div", { key: c.k, className: "ctl-row" }, /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, c.label), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, c.desc)), /*#__PURE__*/
    React.createElement("button", { className: "ibtn " + c.tone, disabled: c.enabled === false,
      onClick: A({ title: c.label, scope: c.scope, severity: c.sev, description: c.desc, effects: c.eff, confirmWord: c.confirmWord, confirmLabel: c.btn, inputs: c.inputs }) }, c.btn)
    )
    )
    ), /*#__PURE__*/
    React.createElement("div", { className: "ctl-card", style: { gridColumn: "1 / -1" } }, /*#__PURE__*/
    React.createElement("h4", null, "Configuration"),
    controls.slice(7).map((c) => /*#__PURE__*/
    React.createElement("div", { key: c.k, className: "ctl-row" }, /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, c.label), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, c.desc)), /*#__PURE__*/
    React.createElement("button", { className: "ibtn " + c.tone,
      onClick: A({ title: c.label, scope: c.scope, severity: c.sev, description: c.desc, effects: c.eff, confirmWord: c.confirmWord, confirmLabel: c.btn, inputs: c.inputs }) }, c.btn)
    )
    )
    )
    ), /*#__PURE__*/


    React.createElement("div", { className: "sect" }, "Instrument locks & cooldowns ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, fontSize: 11, marginLeft: 8, textTransform: "none", letterSpacing: 0 } }, locks.length, " symbol", locks.length === 1 ? "" : "s", " currently gated for this strategy")), /*#__PURE__*/
    React.createElement(LocksTable, { rows: locks, onAction: onAction })
    );
  }

  // ===== Locks table (per-symbol gates) =====
  function LocksTable({ rows, onAction, showStrat = false }) {
    if (!rows || rows.length === 0) {
      return /*#__PURE__*/React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", padding: 24, textAlign: "center", color: "var(--text-3)" } }, "No active locks \xB7 all symbols tradeable.");
    }
    const stateMap = {
      LOCKED: { cls: "neg", tip: "Entries blocked" },
      WATCH: { cls: "warn", tip: "Flagged · entries still allowed" },
      COOLDOWN: { cls: "info", tip: "Auto-clears when timer expires" }
    };
    return (/*#__PURE__*/
      React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
      React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
      React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/
      React.createElement("th", null, "Symbol"), showStrat && /*#__PURE__*/React.createElement("th", null, "Strategy"), /*#__PURE__*/
      React.createElement("th", null, "State"), /*#__PURE__*/React.createElement("th", null, "Reason"), /*#__PURE__*/React.createElement("th", null, "Since"), /*#__PURE__*/React.createElement("th", null, "Until"), /*#__PURE__*/React.createElement("th", null, "Note"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Action")
      )), /*#__PURE__*/
      React.createElement("tbody", null,
      rows.map((l, i) => {
        const sm = stateMap[l.state] || stateMap.WATCH;
        const untilMs = l.until ? l.until - Date.now() : null;
        return (/*#__PURE__*/
          React.createElement("tr", { key: i }, /*#__PURE__*/
          React.createElement("td", { className: "mono", style: { fontWeight: 500 } }, l.sym),
          showStrat && /*#__PURE__*/React.createElement("td", { className: "mono", style: { fontSize: 12 } }, l.strat), /*#__PURE__*/
          React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + sm.cls, style: { fontSize: 10 }, title: sm.tip }, l.state)), /*#__PURE__*/
          React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, l.reason), /*#__PURE__*/
          React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(l.since)), /*#__PURE__*/
          React.createElement("td", { className: "mono dim", style: { fontSize: 11 } },
          untilMs == null ? /*#__PURE__*/React.createElement("span", null, "manual") : untilMs < 0 ? /*#__PURE__*/React.createElement("span", { className: "pos" }, "clearing\u2026") : fmtDur(untilMs)
          ), /*#__PURE__*/
          React.createElement("td", { className: "dim", style: { fontSize: 12 } }, l.note), /*#__PURE__*/
          React.createElement("td", { className: "r" }, /*#__PURE__*/
          React.createElement("div", { className: "ibtn-row", style: { justifyContent: "flex-end" } }, /*#__PURE__*/
          React.createElement("button", { className: "ibtn warn", onClick: () => onAction && onAction({ title: "Clear lock", scope: l.strat + " · " + l.sym, severity: "med", description: "Manually clear this lock and allow entries immediately.", effects: ["Lock " + l.state + " → cleared", "Next signal on " + l.sym + " will be accepted", "Audit entry written"], confirmLabel: "Clear" }) }, "Clear"),
          l.state !== "LOCKED" && /*#__PURE__*/React.createElement("button", { className: "ibtn", title: "Force-lock this symbol" }, "Lock")
          )
          )
          ));

      })
      )
      )
      ));

  }
  function fmtDur(ms) {
    const s = Math.round(ms / 1000);
    if (s < 60) return s + "s";
    if (s < 3600) return Math.round(s / 60) + "m";
    if (s < 86400) return Math.round(s / 3600) + "h " + Math.round(s % 3600 / 60) + "m";
    return Math.round(s / 86400) + "d";
  }

  // ===== Metadata tab =====
  function MetadataTab({ s }) {
    const md = s.metadata || {};
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "sect", style: { marginTop: 0 } }, "Strategy metadata"), /*#__PURE__*/
    React.createElement("div", { className: "hl-grid" }, /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Class"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontFamily: "var(--font-mono)", fontSize: 14 } }, md.class), /*#__PURE__*/React.createElement("div", { className: "h-s" }, s.container)), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Git SHA"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontFamily: "var(--font-mono)", fontSize: 14 } }, md.gitSha), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "YAML hash ", md.ymlHash)), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Deployed"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, $fmt.ago(md.deployedAt)), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "by ", md.deployer)), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Bar period"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, md.barPeriod), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "universe ", md.universeSize, " sym"))
    ), /*#__PURE__*/

    React.createElement("div", { className: "sect" }, "nui_metadata (system-wide k-v)"), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Key"), /*#__PURE__*/React.createElement("th", null, "Value"), /*#__PURE__*/React.createElement("th", null, "Scope"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Updated"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Edit"))), /*#__PURE__*/
    React.createElement("tbody", null,
    NTStore.nuiMetadata.map((m, i) => /*#__PURE__*/
    React.createElement("tr", { key: i }, /*#__PURE__*/
    React.createElement("td", { className: "mono", style: { fontWeight: 500, fontSize: 12 } }, m.k), /*#__PURE__*/
    React.createElement("td", { className: "mono" }, m.v), /*#__PURE__*/
    React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip", style: { fontSize: 10 } }, m.scope)), /*#__PURE__*/
    React.createElement("td", { className: "r mono dim", style: { fontSize: 11 } }, $fmt.ago(m.updated)), /*#__PURE__*/
    React.createElement("td", { className: "r" }, m.editable ? /*#__PURE__*/React.createElement("button", { className: "ibtn" }, "Edit") : /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 11, fontFamily: "var(--font-mono)" } }, "read-only"))
    )
    )
    )
    )
    )
    );
  }

  // ===== Orders tab (extends original — adds order_events stream) =====
  function OrdersTab({ s }) {
    const myFills = NTStore.fills.filter((f) => f.strat === s.code);
    const myEvents = NTStore.orderEvents.filter((e) => e.strat === s.code);
    const [view, setView] = useState("fills"); // fills | events
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { style: { display: "flex", alignItems: "baseline", justifyContent: "space-between", marginBottom: 10 } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim" }, "Order activity"), /*#__PURE__*/
    React.createElement("div", { className: "view-seg" }, /*#__PURE__*/
    React.createElement("button", { className: view === "fills" ? "on" : "", onClick: () => setView("fills") }, "Fills"), /*#__PURE__*/
    React.createElement("button", { className: view === "events" ? "on" : "", onClick: () => setView("events") }, "Event stream")
    )
    ),
    view === "fills" && /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "When"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/React.createElement("th", null, "Side"), /*#__PURE__*/React.createElement("th", null, "Kind"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Px"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Qty"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Fee"), /*#__PURE__*/React.createElement("th", null, "Status"))), /*#__PURE__*/
    React.createElement("tbody", null,
    myFills.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "8", style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, "No recent fills.")),
    myFills.map((f, i) => /*#__PURE__*/
    React.createElement("tr", { key: i }, /*#__PURE__*/
    React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(f.t)), /*#__PURE__*/
    React.createElement("td", { className: "mono", style: { fontWeight: 500 } }, f.sym), /*#__PURE__*/
    React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (f.side.includes("sell") ? "neg" : "pos"), style: { fontSize: 10 } }, f.side)), /*#__PURE__*/
    React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, f.kind), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, $fmt.qty(f.px)), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, $fmt.qty(f.qty)), /*#__PURE__*/
    React.createElement("td", { className: "r mono dim" }, f.fee.toFixed(3)), /*#__PURE__*/
    React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip pos", style: { fontSize: 10 } }, "FILLED"))
    )
    )
    )
    )
    ),

    view === "events" && /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "When"), /*#__PURE__*/React.createElement("th", null, "Order id"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/React.createElement("th", null, "Side"), /*#__PURE__*/React.createElement("th", null, "Type"), /*#__PURE__*/React.createElement("th", null, "State"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Qty"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Filled"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Avg px"), /*#__PURE__*/React.createElement("th", null, "Note"))), /*#__PURE__*/
    React.createElement("tbody", null,
    myEvents.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "10", style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, "No events.")),
    myEvents.map((e, i) => {
      const stTone = e.state === "FILLED" ? "pos" : e.state === "REJECTED" || e.state === "CANCELLED" ? "neg" : e.state === "PARTIAL" ? "warn" : "info";
      return (/*#__PURE__*/
        React.createElement("tr", { key: i }, /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(e.t)), /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, e.orderId), /*#__PURE__*/
        React.createElement("td", { className: "mono" }, e.sym), /*#__PURE__*/
        React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (e.side === "buy" ? "pos" : "neg"), style: { fontSize: 10 } }, e.side)), /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, e.type), /*#__PURE__*/
        React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + stTone, style: { fontSize: 10 } }, e.state)), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, $fmt.qty(e.qty)), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, $fmt.qty(e.filled), e.filled > 0 && /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 10 } }, " \xB7 ", Math.round(e.filled / e.qty * 100), "%")), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, e.avg != null ? $fmt.qty(e.avg) : /*#__PURE__*/React.createElement("span", { className: "dim" }, "\u2014")), /*#__PURE__*/
        React.createElement("td", { className: "dim", style: { fontSize: 11, fontFamily: "var(--font-mono)" } }, e.reason || (e.kind === "stop" ? "SL" : ""))
        ));

    })
    )
    )
    )

    );
  }

  // ===== Data pipeline section (folded into Health) =====
  function DataPipelineSection() {
    const dp = NTStore.dataPipeline;
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "sect" }, "Data pipeline \xB7 SSE / uPnL / PG subscribers"), /*#__PURE__*/
    React.createElement("div", { className: "hl-grid" }, /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "uPnL stream freshness"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { color: dp.upnlStream.freshS < 1 ? "var(--pos)" : "var(--warn)" } }, dp.upnlStream.freshS.toFixed(1), /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 12 } }, " s")), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "p95 lag ", dp.upnlStream.lagP95Ms, "ms")), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Event throughput"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, Number.isFinite(dp.upnlStream.inEvtS) ? dp.upnlStream.inEvtS.toFixed(1) : "—", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 12 } }, " /s in")), /*#__PURE__*/React.createElement("div", { className: "h-s" }, Number.isFinite(dp.upnlStream.outEvtS) ? dp.upnlStream.outEvtS.toFixed(1) : "—", " /s out \xB7 fan-out ", dp.upnlStream.inEvtS > 0 ? (dp.upnlStream.outEvtS / dp.upnlStream.inEvtS).toFixed(2) + "×" : "—")), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "SSE clients"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, dp.sseClients.length), /*#__PURE__*/React.createElement("div", { className: "h-s" }, dp.sseClients.map((c) => c.id).join(" · "))), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Portfolio stats"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, dp.portfolioStats.lastPublishS.toFixed(1), /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 12 } }, " s")), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "compute ", dp.portfolioStats.computeMs, "ms \xB7 ", dp.portfolioStats.clientsReceiving, " rx"))
    ), /*#__PURE__*/

    React.createElement("div", { style: { display: "grid", gridTemplateColumns: "1.2fr 1fr", gap: 0, border: "1px solid var(--line)", background: "var(--bg-2)", marginTop: 14 } }, /*#__PURE__*/
    React.createElement("div", { style: { padding: 14, borderRight: "1px solid var(--line)" } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim mb" }, "SSE topics"), /*#__PURE__*/
    React.createElement("table", { className: "row-tbl", style: { marginTop: 4 } }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Topic"), /*#__PURE__*/React.createElement("th", { className: "r" }, "evt/s"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Last"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Clients"))), /*#__PURE__*/
    React.createElement("tbody", null,
    dp.sseTopics.map((t, i) => /*#__PURE__*/
    React.createElement("tr", { key: i }, /*#__PURE__*/
    React.createElement("td", { className: "mono", style: { fontSize: 12, fontWeight: 500 } }, t.topic), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, t.evtPerS.toFixed(2)), /*#__PURE__*/
    React.createElement("td", { className: "r mono dim", style: { fontSize: 11 } }, $fmt.ago(t.lastEvt)), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, t.clients)
    )
    )
    )
    )
    ), /*#__PURE__*/
    React.createElement("div", { style: { padding: 14 } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim mb" }, "PostgreSQL subscribers"), /*#__PURE__*/
    React.createElement("table", { className: "row-tbl", style: { marginTop: 4 } }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Writer"), /*#__PURE__*/React.createElement("th", null, "State"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Last write"), /*#__PURE__*/React.createElement("th", { className: "r" }, "rows/min"))), /*#__PURE__*/
    React.createElement("tbody", null,
    dp.pgSubs.map((p, i) => /*#__PURE__*/
    React.createElement("tr", { key: i }, /*#__PURE__*/
    React.createElement("td", { className: "mono", style: { fontSize: 12, fontWeight: 500 } }, p.name), /*#__PURE__*/
    React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip pos", style: { fontSize: 10 } }, p.state.toUpperCase())), /*#__PURE__*/
    React.createElement("td", { className: "r mono dim", style: { fontSize: 11 } }, p.lastWriteS, "s ago"), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, p.rowsPerMin)
    )
    )
    )
    )
    )
    )
    );
  }

  // ===== Recon panel (expanded) =====
  function ReconPanel({ onAction }) {
    const recon = NTStore.systemHealth.recon;
    const accountingPool = NTStore.account && NTStore.account.pool;
    const accountingResetPoolId = accountingPool && accountingPool.id;
    const accountingRecon = NTStore.accountingReconciliation;
    const capitalSummary = NTStore.capitalSummary || {};
    const strategyAccounting = capitalSummary.strategy_accounting || {};
    const reservationHealth = strategyAccounting.reservation_health || null;
    const capitalPoolId = reservationHealth && reservationHealth.pool_id;
    const capitalPanelPoolId = capitalPoolId || accountingResetPoolId ||
    strategyAccounting.pool && strategyAccounting.pool.key;
    const reservationMode = ["off", "observe", "enforce"].includes(String(strategyAccounting.reservation_mode || "off").toLowerCase()) ?
    String(strategyAccounting.reservation_mode || "off").toLowerCase() : "off";
    const accountingFresh = !!(window.NTData && NTData._capitalSummaryIsFresh &&
    NTData._capitalSummaryIsFresh(capitalSummary));
    const reservationHealthAsOf = Date.parse(reservationHealth && reservationHealth.source_fresh_at || "");
    const reservationMaxAgeSeconds = Number(strategyAccounting.display_max_age_seconds);
    const reservationHealthAgeMs = Date.now() - reservationHealthAsOf;
    const reservationStrategiesValid = !!reservationHealth &&
    Array.isArray(reservationHealth.strategies);
    const reservationHealthFresh = !!reservationHealth &&
    reservationStrategiesValid &&
    Number.isFinite(reservationHealthAsOf) &&
    Number.isInteger(reservationMaxAgeSeconds) &&
    reservationMaxAgeSeconds >= 1 && reservationMaxAgeSeconds <= 30 &&
    reservationHealthAgeMs >= -1000 &&
    reservationHealthAgeMs <= reservationMaxAgeSeconds * 1000;
    const capitalRows = reservationStrategiesValid ?
    reservationHealth.strategies : [];
    const exactMaxDeployable = (value) => /^(0|[1-9][0-9]*)(?:\.[0-9]+)?$/.test(
      String(value == null ? "" : value)
    );
    const canonicalStrategyId = (value) => /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(
      String(value == null ? "" : value)
    );
    const fixed3 = (value) => {
      const match = /^(0|[1-9][0-9]*)(?:\.([0-9]+))?$/.exec(String(value == null ? "" : value));
      if (!match) return "";
      const fraction = (match[2] || "").padEnd(3, "0");
      if (/[^0]/.test(fraction.slice(3))) return "";
      return match[1] + "." + fraction.slice(0, 3);
    };
    const capitalRowsReady = capitalRows.length > 0 && capitalRows.every((row) =>
    row && row.block_reason == null && exactMaxDeployable(row.max_deployable)
    );
    const capitalOperationsReady = accountingFresh &&
    !!capitalPoolId &&
    reservationHealthFresh &&
    !reservationHealth.block_reason &&
    capitalRowsReady;
    const resetStrategyIds = capitalRows.map((row) => row && row.strategy_id).sort();
    const resetRowsReady = capitalRows.length > 0 &&
    new Set(resetStrategyIds).size === capitalRows.length &&
    capitalRows.every((row) => row && canonicalStrategyId(row.strategy_id) &&
    exactMaxDeployable(row.realized_wallet));
    const accountingResetReady = String(strategyAccounting.mode || "").toLowerCase() === "display" &&
    reservationHealthFresh &&
    reservationHealth.epoch_state === "ACTIVE" &&
    reservationHealth.pool_eligibility === "ELIGIBLE" &&
    capitalPoolId === accountingResetPoolId &&
    !!accountingRecon &&
    typeof reservationHealth.epoch_id === "string" &&
    reservationHealth.epoch_id.length > 0 &&
    reservationHealth.epoch_id === accountingRecon.epoch_id &&
    resetRowsReady;
    const recoveryActionsReady = capitalOperationsReady && reservationMode === "enforce";
    const reservationRows = capitalRows.reduce((rows, strategy) => rows.concat(
      (Array.isArray(strategy.reservations) ? strategy.reservations : []).map((reservation) =>
      Object.assign({ strategy_id: strategy.strategy_id }, reservation)
      )
    ), []);
    useEffect(() => {
      if (!accountingResetPoolId || !window.NTBus || !NTBus.refreshAccountingReconciliation) return;
      NTBus.refreshAccountingReconciliation(accountingResetPoolId).catch(function (error) {
        NTBus.toast("Accounting reconciliation unavailable", String(error && error.message || error), "warn");
      });
    }, [accountingResetPoolId]);
    const perStrat = NTStore.strategies.map((s) => ({
      code: s.code, name: s.name, r: s.reconcile
    }));
    const stateTone = (st) => ({ clean: "pos", pending: "warn", drift: "warn", conflict: "neg" })[st] || "info";
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "sect" }, "Reconciliation \xB7 Binance as source of truth"), /*#__PURE__*/
    React.createElement("div", { className: "hl-grid" }, /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Last cycle"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, recon.lastRunS, /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 12 } }, " s ago")), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "next in ", Math.max(0, 60 - recon.lastRunS), "s \xB7 every 60s")), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Symbols checked"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, recon.symbolsChecked), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "across ", (NTStore.strategies || []).length, " strategies")), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Conflicts"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { color: recon.conflicts > 0 ? "var(--warn)" : "var(--pos)" } }, recon.conflicts), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "drift > tolerance")), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "State"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { textTransform: "capitalize" } }, recon.state), /*#__PURE__*/React.createElement("div", { className: "h-s" }, recon.detail))
    ),

    accountingResetPoolId && /*#__PURE__*/React.createElement("div", { "data-testid": "accounting-reset-controls", style: { border: "1px solid var(--line)", background: "var(--bg-2)", marginTop: 14, padding: 14 } }, /*#__PURE__*/
    React.createElement("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" } }, /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/
    React.createElement("div", { className: "uc dim mb" }, "Accounting pool reset \xB7 explicit signed proof"), /*#__PURE__*/
    React.createElement("div", { style: { display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" } }, /*#__PURE__*/
    React.createElement("span", { className: "chip info" }, accountingRecon ? accountingRecon.status : "LOADING"),
    accountingRecon && accountingRecon.epoch_state && /*#__PURE__*/React.createElement("span", { className: "chip pos" }, accountingRecon.epoch_state), /*#__PURE__*/
    React.createElement("span", { className: "mono dim", style: { fontSize: 11 } }, accountingResetPoolId)
    ), /*#__PURE__*/
    React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 6 } },
    accountingRecon && accountingRecon.entry_authorization_enabled ?
    "Entry authorization enabled" :
    "Entries remain blocked until an independent authorization step"
    )
    ), /*#__PURE__*/
    React.createElement("button", { className: "btn danger", disabled: !accountingResetReady, onClick: () => onAction({
        title: "Fetch signed reset preview",
        scope: "Accounting pool · " + accountingResetPoolId,
        severity: "med",
        description: "Fetch fresh signed Binance evidence and bind one complete absolute target-realized-wallet vector. This step does not mutate an epoch.",
        inputs: [{
          key: "reason", kind: "text", label: "Required reason", default: "operator-requested reset", required: true, mono: false,
          placeholder: "Operational reason for this accounting reset"
        }].concat(capitalRows.map((row) => ({
          key: "target:" + row.strategy_id, kind: "text", label: row.strategy_id + " target realized wallet",
          testId: "accounting-reset-target-" + row.strategy_id,
          default: fixed3(row.realized_wallet), required: true, pattern: "^(?:0|[1-9][0-9]*)\\.[0-9]{3}$",
          placeholder: "0.000"
        }))),
        effects: ["Require fresh, flat, orderless signed evidence", "Bind the complete sorted strategy target vector", "Create a short-lived immutable preview", "Write an operator audit record"],
        confirmLabel: "Fetch signed preview",
        _accountingAction: "preview",
        _accountingPoolId: accountingResetPoolId,
        _accountingStrategyIds: resetStrategyIds
      }) }, "Preview accounting reset")
    ),
    !accountingResetReady && /*#__PURE__*/React.createElement("div", { className: "chip neg", style: { marginTop: 10 } }, "Reset target authority unavailable")
    ),

    capitalPanelPoolId && /*#__PURE__*/React.createElement("div", { "data-testid": "capital-adjustment-controls", style: { border: "1px solid var(--line)", background: "var(--bg-2)", marginTop: 14, padding: 14 } }, /*#__PURE__*/
    React.createElement("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" } }, /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/
    React.createElement("div", { className: "uc dim mb" }, "Fixed-capital operations \xB7 complete absolute targets"), /*#__PURE__*/
    React.createElement("div", { className: "dim", style: { fontSize: 11, maxWidth: 760 } }, "Deposits and withdrawals remain HOUSE cash movements. A strategy reduction can Prepare HOUSE capital; the actual manual external withdrawal appears only after signed venue ingestion."

    )
    ), /*#__PURE__*/
    React.createElement("div", { style: { display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" } }, /*#__PURE__*/
    React.createElement("span", { className: "chip " + (reservationMode === "enforce" ? "pos" : "info") }, "RESERVATION ", reservationMode.toUpperCase()), /*#__PURE__*/
    React.createElement("button", { className: "btn primary", disabled: !capitalOperationsReady, onClick: () => onAction({
        title: "Preview fixed-capital adjustment",
        scope: "Accounting pool · " + capitalPanelPoolId,
        severity: "med",
        description: "Submit one complete absolute target-realized-wallet vector. This preview is immutable, short-lived, and does not write capital transfers.",
        inputs: [{
          key: "reason", kind: "text", label: "Required reason", default: "", required: true, mono: false,
          placeholder: "Operational reason for this capital adjustment"
        }].concat(capitalRows.map((row) => ({
          key: "target:" + row.strategy_id, kind: "text", label: row.strategy_id + " target realized wallet",
          testId: "capital-target-" + row.strategy_id,
          default: fixed3(row.realized_wallet), required: true, pattern: "^(?:0|[1-9][0-9]*)\\.[0-9]{3}$",
          placeholder: "0.000"
        }))),
        effects: ["Validate the complete sorted strategy vector", "Preview exact deltas and resulting HOUSE capital", "No raw delta write or external withdrawal"],
        confirmLabel: "Create preview",
        _capitalAdjustmentAction: "preview",
        _accountingPoolId: capitalPoolId,
        _capitalAdjustmentStrategyIds: capitalRows.map((row) => row.strategy_id).sort()
      }) }, "Preview capital targets")
    )
    ),
    !reservationHealthFresh && /*#__PURE__*/React.createElement("div", { className: "chip neg", style: { marginTop: 10 } }, "Reservation health unavailable"),
    reservationHealth && reservationHealth.block_reason && /*#__PURE__*/React.createElement("div", { className: "chip neg", style: { marginTop: 10 } }, "BLOCKED \xB7 ", reservationHealth.block_reason), /*#__PURE__*/
    React.createElement("div", { style: { overflow: "auto", marginTop: 12 } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Fixed opening"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Net contributed"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Trading contribution"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Realized wallet"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Downside uPnL"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Held"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Committed"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Max deployable"))), /*#__PURE__*/
    React.createElement("tbody", null, capitalRows.length ? capitalRows.map((row) => /*#__PURE__*/React.createElement("tr", { key: row.strategy_id }, /*#__PURE__*/
    React.createElement("td", { className: "mono" }, row.strategy_id), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, row.opening_allocation == null ? "—" : row.opening_allocation), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, row.net_contributed_capital == null ? "—" : row.net_contributed_capital), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, row.trading_contribution == null ? "—" : row.trading_contribution), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, row.realized_wallet == null ? "—" : row.realized_wallet), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, row.downside_unrealized_pnl == null ? "—" : row.downside_unrealized_pnl), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, row.held == null ? "—" : row.held), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, row.committed == null ? "—" : row.committed), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, row.max_deployable == null ? "—" : row.max_deployable)
    )) : /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "9", className: "dim", style: { padding: 12 } }, "Bounded reservation health is unavailable.")))
    )
    ), /*#__PURE__*/
    React.createElement("div", { "data-testid": "reservation-health", style: { marginTop: 12 } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim mb" }, "Reservation health"),
    reservationRows.length ? reservationRows.map((reservation) => /*#__PURE__*/React.createElement("div", { key: reservation.reservation_id, style: { borderTop: "1px solid var(--line)", padding: "8px 0", display: "flex", justifyContent: "space-between", gap: 10, alignItems: "center", flexWrap: "wrap" } }, /*#__PURE__*/
    React.createElement("div", { className: "mono", style: { fontSize: 11 } }, reservation.strategy_id, " \xB7 ", reservation.reservation_id, " \xB7 ", reservation.state || "UNKNOWN"),
    reservation.orphan_recovery_candidate === true && recoveryActionsReady ? /*#__PURE__*/
    React.createElement("button", { className: "ibtn warn", onClick: () => onAction({
        title: "Recover proven orphan reservation", scope: reservation.strategy_id + " · " + reservation.reservation_id, severity: "high",
        description: "The database will re-prove terminal/no-fill orphan state under locks and append the audit record atomically.",
        inputs: [{ key: "reason", kind: "text", label: "Required recovery reason", default: "", required: true, mono: false }],
        effects: ["Re-prove the orphan invariant", "Release only this reservation", "Append one atomic audit event"],
        confirmWord: "RECOVER", confirmLabel: "Recover reservation",
        _reservationRecoveryAction: true, _accountingPoolId: capitalPoolId, _capitalReservationId: reservation.reservation_id
      }) }, "Recover proven orphan") : /*#__PURE__*/
    React.createElement("span", { className: "chip info" }, reservation.orphan_recovery_candidate === true && reservationMode !== "enforce" ? "RECOVERY REQUIRES ENFORCE" : "RECOVERY BLOCKED")
    )) : /*#__PURE__*/React.createElement("div", { className: "dim", style: { fontSize: 11 } }, "No active or recoverable reservations.")
    )
    ), /*#__PURE__*/

    React.createElement("div", { style: { display: "grid", gridTemplateColumns: "2fr 1fr", gap: 0, border: "1px solid var(--line)", background: "var(--bg-2)", marginTop: 14 } }, /*#__PURE__*/
    React.createElement("div", { style: { padding: 0, borderRight: "1px solid var(--line)" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", null, "State"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Confirmed"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Pending"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Conflict"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Unmanaged"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Last run"))), /*#__PURE__*/
    React.createElement("tbody", null,
    perStrat.map((x, i) => {
      if (!x.r) return null;
      // INT-022 follow-up: state may be null when reconciliation
      // has not reported yet (post-INT-022, awaiting first cycle).
      // Render the same "RECON · awaiting" semantics here as
      // ReconChip; same goes for lastRunS = null.
      const stateUpper = x.r.state ? String(x.r.state).toUpperCase() : "AWAITING";
      const lastRunDisplay = x.r.lastRunS != null && Number.isFinite(x.r.lastRunS) ?
      x.r.lastRunS + "s ago" : "—";
      return (/*#__PURE__*/
        React.createElement("tr", { key: i }, /*#__PURE__*/
        React.createElement("td", { className: "mono", style: { fontWeight: 500, fontSize: 12 } }, x.code), /*#__PURE__*/
        React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (x.r.state ? stateTone(x.r.state) : ""), style: { fontSize: 10, opacity: x.r.state ? 1 : 0.6 } }, stateUpper)), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, x.r.confirmed), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, x.r.pending > 0 ? /*#__PURE__*/React.createElement("span", { className: "warn" }, x.r.pending) : x.r.pending), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, x.r.conflict > 0 ? /*#__PURE__*/React.createElement("span", { className: "neg" }, x.r.conflict) : x.r.conflict), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, x.r.unmanaged > 0 ? /*#__PURE__*/React.createElement("span", { className: "warn" }, x.r.unmanaged) : x.r.unmanaged), /*#__PURE__*/
        React.createElement("td", { className: "r mono dim", style: { fontSize: 11 } }, lastRunDisplay)
        ));

    })
    )
    )
    ), /*#__PURE__*/
    React.createElement("div", { style: { padding: 14 } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim mb", style: { display: "flex", alignItems: "baseline", justifyContent: "space-between" } }, /*#__PURE__*/
    React.createElement("span", null, "Action queue"), /*#__PURE__*/
    React.createElement("span", { className: "mono dim", style: { fontSize: 10, textTransform: "none", letterSpacing: 0 } },
    (window.NTData && NTData._actionQueue || []).length, " items"
    )
    ), /*#__PURE__*/
    React.createElement("div", { style: { fontSize: 12, lineHeight: 1.6, marginTop: 4 } },
    (window.NTData && NTData._actionQueue || []).length === 0 && /*#__PURE__*/
    React.createElement("div", { className: "dim", style: { padding: "14px 4px", textAlign: "center", fontSize: 12 } }, "No reconciliation actions pending \xB7 all positions confirmed"

    ),

    (window.NTData && NTData._actionQueue || []).map((q, i, arr) => {
      const toneCls = q.state === "UNMG" ? "warn" :
      q.state === "CONF" ? "neg" :
      q.state === "ALERT" ? "neg" : "warn";
      const actionLabel = q._recon === "unmanaged" ? "Adopt" :
      q._recon === "conflict" ? "Accept" :
      q._recon === "pending" ? "Inspect" :
      "Inspect";
      const actionTitle = q._recon === "unmanaged" ? "Adopt unmanaged position" :
      q._recon === "conflict" ? "Accept exchange size" :
      "Inspect recon diff";
      return (/*#__PURE__*/
        React.createElement("div", { key: q.sym + "|" + (q.strat || "") + "|" + i,
          style: { display: "flex", alignItems: "center", gap: 8, padding: "6px 0",
            borderBottom: i < arr.length - 1 ? "1px dashed var(--line)" : "none" } }, /*#__PURE__*/
        React.createElement("span", { className: "chip " + toneCls, style: { fontSize: 10 } }, q.state), /*#__PURE__*/
        React.createElement("span", { className: "mono" }, q.sym), /*#__PURE__*/
        React.createElement("span", { className: "dim", style: { fontSize: 11 } }, q.strat, " \xB7 ", q.note), /*#__PURE__*/
        React.createElement("button", { className: "ibtn", style: { marginLeft: "auto" }, onClick: () => onAction({
            title: actionTitle,
            scope: q.strat + " · " + q.sym,
            severity: q._recon === "conflict" ? "high" : "med",
            _strategyId: q.strategy_id,
            _symbol: q.sym,
            _direction: q.dir,
            _qty: q.qty,
            _entry: q.entry,
            description: actionTitle + " for " + q.sym + " on " + q.strat + ".",
            effects: q._recon === "unmanaged" ?
            ["Position added to live_trades", "Recon state → CONFIRMED", "Strategy begins managing exits"] :
            q._recon === "conflict" ?
            ["PG live_trades updated to match exchange", "Recon state → CONFIRMED"] :
            ["Show the full diff: exchange vs PG vs expected"],
            confirmLabel: actionLabel,
            inputs: q._recon === "unmanaged" ? [
            { key: "qty", kind: "number", label: "Quantity", step: 0.000001, default: q.qty || 0 },
            { key: "entry_price", kind: "number", label: "Entry price", step: 0.01, default: q.entry || 0 }] :
            q._recon === "conflict" ? [
            { key: "qty", kind: "number", label: "Exchange quantity (accept)", step: 0.000001, default: q.qty || 0 }] :
            null
          }) }, actionLabel)
        ));

    })
    ), /*#__PURE__*/
    React.createElement("button", { className: "ibtn", style: { marginTop: 14, width: "100%" }, onClick: () => onAction({ title: "Reconcile all strategies", scope: (NTStore.strategies || []).length + " strategies · " + (NTStore.positions || []).length + " legs", severity: "low", description: "Run an on-demand reconciliation cycle across every strategy against Binance.", effects: ["Fetch all positions", "Diff vs PG", "Write any drift to reconciliation_log"], confirmLabel: "Run reconciliation" }) }, "Run reconciliation now")
    )
    ),

    (() => {
      const extOrders = window.NTData && NTData._externalOrders || [];
      if (!extOrders.length) return null;
      return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
      React.createElement("div", { className: "sect", style: { marginTop: 14 } }, "External orders detected ", /*#__PURE__*/React.createElement("span", { className: "chip neg", style: { fontSize: 10, marginLeft: 6 } }, extOrders.length)), /*#__PURE__*/
      React.createElement("div", { style: { border: "1px solid var(--neg)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
      React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
      React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "When"), /*#__PURE__*/React.createElement("th", null, "Instrument"), /*#__PURE__*/React.createElement("th", null, "Side"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Qty"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Price"), /*#__PURE__*/React.createElement("th", null, "Strategy"))), /*#__PURE__*/
      React.createElement("tbody", null,
      extOrders.slice(0, 10).map((o, i) => {
        const tsMs = o.ts_event ? Math.floor(o.ts_event / 1e6) : o.ts ? o.ts : Date.now();
        const agoS = Math.max(0, (Date.now() - tsMs) / 1000);
        const agoStr = agoS < 3600 ? Math.floor(agoS / 60) + "m ago" : Math.floor(agoS / 3600) + "h ago";
        const sym = (o.instrument_id || o.symbol || "—").replace(/\..*$/, "");
        return (/*#__PURE__*/
          React.createElement("tr", { key: i, style: { background: "color-mix(in oklab,var(--neg) 5%,transparent)" } }, /*#__PURE__*/
          React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, agoStr), /*#__PURE__*/
          React.createElement("td", { className: "mono" }, sym), /*#__PURE__*/
          React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (o.side === "buy" || o.side === "SELL" ? "pos" : "neg"), style: { fontSize: 9 } }, (o.side || "—").toUpperCase())), /*#__PURE__*/
          React.createElement("td", { className: "r mono" }, o.quantity || o.qty || "—"), /*#__PURE__*/
          React.createElement("td", { className: "r mono" }, o.price ? "$" + Number(o.price).toFixed(2) : "—"), /*#__PURE__*/
          React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, o.strategy_id || "unknown")
          ));

      })
      )
      )
      )
      );
    })()
    );
  }

  // ===== Bell popover (notifications inline) =====
  function BellPopover({ open, onClose, setRoute, readIds, onMarkRead, onMarkAllRead }) {
    const [tab, setTab] = useState("feed"); // feed | config
    const [enabled, setEnabled] = useState(() => {
      const o = {};
      Object.entries(NTStore.notifSettings).forEach(([k, v]) => {o[k] = v.enabled;});
      return o;
    });
    const handleClick = (n) => {
      onMarkRead(n.id || n.t);
      if (n.strat && setRoute) {setRoute("strategy:" + n.strat);onClose && onClose();}
    };
    const toggle = (k) => setEnabled((v) => {
      const next = !v[k];
      if (window.NTBus && NTBus.setNotifConfig) {
        NTBus.setNotifConfig(k, next).catch((e) => console.warn("[notif-config]", e));
      }
      return { ...v, [k]: next };
    });
    if (!open) return null;
    const unread = NTStore.notifFeed.filter((n) => !readIds.has(n.id || n.t)).length;
    return (/*#__PURE__*/
      React.createElement("div", { style: { position: "fixed", inset: 0, zIndex: 200 }, onClick: onClose }, /*#__PURE__*/
      React.createElement("div", { style: { position: "absolute", right: 14, top: 60, width: 400, maxWidth: "calc(100vw - 24px)", maxHeight: "calc(100vh - 80px)", background: "var(--bg-2)", border: "1px solid var(--line)", borderRadius: "var(--radius)", display: "flex", flexDirection: "column", boxShadow: "0 14px 40px rgba(0,0,0,0.24)" }, onClick: (e) => e.stopPropagation() }, /*#__PURE__*/
      React.createElement("div", { style: { padding: "10px 14px", borderBottom: "1px solid var(--line)", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 } }, /*#__PURE__*/
      React.createElement("div", { style: { fontWeight: 600, fontSize: 13, display: "flex", alignItems: "center", gap: 8 } }, "Notifications",

      unread > 0 && /*#__PURE__*/React.createElement("span", { className: "chip warn", style: { fontSize: 9, padding: "1px 6px", fontFamily: "var(--font-mono)" } }, unread, " new")
      ), /*#__PURE__*/
      React.createElement("div", { style: { display: "flex", alignItems: "center", gap: 8 } },
      tab === "feed" && unread > 0 && /*#__PURE__*/React.createElement("button", { className: "ibtn", onClick: onMarkAllRead, style: { height: 24, fontSize: 10, padding: "0 8px" } }, "Mark all read"), /*#__PURE__*/
      React.createElement("div", { className: "view-seg" }, /*#__PURE__*/
      React.createElement("button", { className: tab === "feed" ? "on" : "", onClick: () => setTab("feed") }, "Feed"), /*#__PURE__*/
      React.createElement("button", { className: tab === "config" ? "on" : "", onClick: () => setTab("config") }, "Config")
      )
      )
      ), /*#__PURE__*/
      React.createElement("div", { style: { flex: 1, overflow: "auto", padding: tab === "feed" ? "4px 0" : "10px 14px" } },
      tab === "feed" && NTStore.notifFeed.map((n, i) => {
        const isRead = readIds.has(n.id || n.t);
        const isClickable = !!n.strat;
        return (/*#__PURE__*/
          React.createElement("div", {
            key: i,
            onClick: isClickable ? () => handleClick(n) : undefined,
            style: { padding: "10px 14px", borderBottom: "1px solid var(--line)", cursor: isClickable ? "pointer" : "default", position: "relative", opacity: isRead ? 0.62 : 1, transition: "opacity 120ms, background 120ms" },
            onMouseEnter: (e) => {if (isClickable) e.currentTarget.style.background = "var(--bg-3)";},
            onMouseLeave: (e) => {if (isClickable) e.currentTarget.style.background = "transparent";} },

          !isRead && /*#__PURE__*/React.createElement("span", { style: { position: "absolute", left: 5, top: 16, width: 4, height: 4, borderRadius: "50%", background: "var(--info)" } }), /*#__PURE__*/
          React.createElement("div", { style: { display: "flex", alignItems: "center", gap: 8, marginBottom: 3, flexWrap: "wrap" } }, /*#__PURE__*/
          React.createElement("span", { className: "chip " + (n.kind.includes("halt") || n.kind === "reject" ? "warn" : n.kind.includes("fill") ? "pos" : "info"), style: { fontSize: 10, fontFamily: "var(--font-mono)" } }, n.kind),
          n.strat && /*#__PURE__*/React.createElement("span", { className: "mono", style: { fontSize: 11, color: "var(--text-2)" } }, n.strat),
          n.sym && /*#__PURE__*/React.createElement("span", { className: "mono", style: { fontSize: 11, color: "var(--text-2)" } }, "\xB7 ", n.sym), /*#__PURE__*/
          React.createElement("span", { className: "mono dim", style: { fontSize: 10, marginLeft: "auto" } }, $fmt.ago(n.t))
          ), /*#__PURE__*/
          React.createElement("div", { style: { fontSize: 12.5, fontWeight: 500 } }, n.title), /*#__PURE__*/
          React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 2 } }, n.body), /*#__PURE__*/
          React.createElement("div", { style: { display: "flex", gap: 6, marginTop: 5, alignItems: "center" } },
          n.sent.map((c) => /*#__PURE__*/React.createElement("span", { key: c, className: "chip", style: { fontSize: 9, padding: "1px 5px" } }, c)),
          n.sent.length === 0 && /*#__PURE__*/React.createElement("span", { className: "chip dim", style: { fontSize: 9, padding: "1px 5px" } }, "skipped"),
          isClickable && /*#__PURE__*/React.createElement("span", { className: "mono dim", style: { fontSize: 10, marginLeft: "auto" } }, "open \u2192")
          )
          ));

      }),
      tab === "config" && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 11, marginBottom: 10, lineHeight: 1.5 } }, "Per-event-type toggles. Changes apply immediately to the Telegram relay."),
      Object.entries(NTStore.notifSettings).map(([k, v]) => /*#__PURE__*/
      React.createElement("div", { key: k, style: { display: "flex", alignItems: "center", gap: 10, padding: "8px 0", borderBottom: "1px solid color-mix(in oklab, var(--line) 60%, transparent)" } }, /*#__PURE__*/
      React.createElement("label", { style: { position: "relative", width: 32, height: 18, flexShrink: 0, cursor: "pointer" } }, /*#__PURE__*/
      React.createElement("input", { type: "checkbox", checked: !!enabled[k], onChange: () => toggle(k), style: { position: "absolute", inset: 0, opacity: 0, cursor: "pointer", margin: 0 } }), /*#__PURE__*/
      React.createElement("span", { style: { position: "absolute", inset: 0, background: enabled[k] ? "var(--pos)" : "var(--bg-4)", borderRadius: 9, border: "1px solid var(--line-2)", transition: "background 120ms" } }), /*#__PURE__*/
      React.createElement("span", { style: { position: "absolute", top: 2, left: enabled[k] ? 16 : 2, width: 12, height: 12, background: "var(--bg)", borderRadius: "50%", transition: "left 120ms" } })
      ), /*#__PURE__*/
      React.createElement("div", { style: { flex: 1 } }, /*#__PURE__*/
      React.createElement("div", { className: "mono", style: { fontSize: 12, fontWeight: 500 } }, k), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 11 } }, v.desc)
      ), /*#__PURE__*/
      React.createElement("div", { style: { display: "flex", gap: 4 } },
      v.chan.map((c) => /*#__PURE__*/React.createElement("span", { key: c, className: "chip", style: { fontSize: 9, padding: "1px 5px" } }, c))
      )
      )
      )
      )
      ), /*#__PURE__*/
      React.createElement("div", { style: { padding: "8px 14px", borderTop: "1px solid var(--line)", display: "flex", justifyContent: "space-between", alignItems: "center" } }, /*#__PURE__*/
      React.createElement("span", { className: "mono dim", style: { fontSize: 10 } }, NTStore.notifFeed.length, " recent \xB7 ", NTStore.notifFeed.filter((n) => n.state === "delivered").length, " delivered"), /*#__PURE__*/
      React.createElement("button", { className: "ibtn", onClick: onClose }, "Close")
      )
      )
      ));

  }

  // ===== Session chip (user + timeout) =====
  function SessionChip() {
    const [open, setOpen] = useState(false);
    const ref = useRef(null);
    useEffect(() => {
      const h = (e) => {if (ref.current && !ref.current.contains(e.target)) setOpen(false);};
      document.addEventListener("mousedown", h);
      return () => document.removeEventListener("mousedown", h);
    }, []);
    const s = NTStore.session;
    const timeoutH = Math.round(s.sessionTimeoutMin / 60);
    const sessionExpires = Date.now() + s.sessionTimeoutMin * 60_000 - (Date.now() - s.lastActivity);
    return (/*#__PURE__*/
      React.createElement("div", { ref: ref, style: { position: "relative" } }, /*#__PURE__*/
      React.createElement("button", { className: "ibtn", onClick: () => setOpen((v) => !v), style: { height: 30, padding: "0 10px", display: "inline-flex", alignItems: "center", gap: 6 }, title: s.user + " · role " + s.role }, /*#__PURE__*/
      React.createElement("span", { className: "s-dot running", style: { width: 5, height: 5 } }), /*#__PURE__*/
      React.createElement("span", { className: "mono", style: { fontSize: 10, textTransform: "none", letterSpacing: 0 } }, s.user.split("@")[0])
      ),
      open && /*#__PURE__*/
      React.createElement("div", { style: { position: "absolute", right: 0, top: "calc(100% + 6px)", width: 280, background: "var(--bg-2)", border: "1px solid var(--line)", borderRadius: "var(--radius)", padding: 14, zIndex: 100, boxShadow: "0 8px 32px rgba(0,0,0,0.18)" } }, /*#__PURE__*/
      React.createElement("div", { style: { display: "flex", alignItems: "center", gap: 10, marginBottom: 12 } }, /*#__PURE__*/
      React.createElement("div", { style: { width: 36, height: 36, background: "var(--bg-3)", border: "1px solid var(--line-2)", display: "grid", placeItems: "center", fontFamily: "var(--font-display)", fontSize: 14, fontWeight: 600 } }, "O"), /*#__PURE__*/
      React.createElement("div", { style: { flex: 1 } }, /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 13, fontWeight: 500 } }, s.user), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 11, fontFamily: "var(--font-mono)" } }, "role \xB7 ", s.role)
      )
      ), /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 11, color: "var(--text-2)", fontFamily: "var(--font-mono)", lineHeight: 1.7 } }, /*#__PURE__*/
      React.createElement("div", null, "logged in ", /*#__PURE__*/React.createElement("span", { className: "dim" }, $fmt.ago(s.loginAt))), /*#__PURE__*/
      React.createElement("div", null, "last active ", /*#__PURE__*/React.createElement("span", { className: "dim" }, $fmt.ago(s.lastActivity))), /*#__PURE__*/
      React.createElement("div", null, "timeout ", /*#__PURE__*/React.createElement("span", { className: "dim" }, timeoutH, "h (long session)")), /*#__PURE__*/
      React.createElement("div", null, "session expires ", /*#__PURE__*/React.createElement("span", { className: "dim" }, Math.round(sessionExpires / 3600_000), "h ", Math.round(sessionExpires % 3600_000 / 60_000), "m from now")), /*#__PURE__*/
      React.createElement("div", { style: { display: "flex", gap: 10, marginTop: 4 } }, /*#__PURE__*/
      React.createElement("span", { className: s.csrfOk ? "pos" : "neg" }, "\u25CF csrf ", s.csrfOk ? "ok" : "fail"), /*#__PURE__*/
      React.createElement("span", { className: s.mfaOk ? "pos" : "neg" }, "\u25CF mfa ", s.mfaOk ? "ok" : "—")
      )
      ), /*#__PURE__*/
      React.createElement("div", { style: { display: "flex", gap: 6, marginTop: 14 } }, /*#__PURE__*/
      React.createElement("button", { className: "ibtn", style: { flex: 1 }, onClick: () => {
          if (window.NTBus && NTBus.refreshData) NTBus.refreshData();
          if (window.NTBus && NTBus.toast) NTBus.toast("Session refreshed", "Token will auto-renew on activity", "info");
          setOpen(false);
        } }, "Extend session"), /*#__PURE__*/
      React.createElement("button", { className: "ibtn warn", style: { flex: 1 }, onClick: () => {
          if (window.NTBus && NTBus.logout) NTBus.logout();
          setOpen(false);
        } }, "Log out")
      )
      )

      ));

  }

  // ===== Audit log table =====
  function AuditLog() {
    const [q, setQ] = useState("");
    const [sev, setSev] = useState("all");
    const rows = useMemo(() => NTStore.audit.filter((a) =>
    (sev === "all" || a.severity === sev) && (
    !q || a.user.includes(q) || a.action.includes(q) || a.target.toLowerCase().includes(q.toLowerCase()))
    ), [sev, q, NTStore.audit]);
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "filter-bar" }, /*#__PURE__*/
    React.createElement("span", { className: "lbl" }, "severity"),
    ["all", "low", "med", "high"].map((x) => /*#__PURE__*/
    React.createElement("button", { key: x, className: "chipf" + (sev === x ? " on" : ""), onClick: () => setSev(x) }, x)
    ), /*#__PURE__*/
    React.createElement("input", { className: "input search", placeholder: "user / action / target\u2026", value: q, onChange: (e) => setQ(e.target.value) }), /*#__PURE__*/
    React.createElement("button", { className: "ibtn" }, "Export CSV")
    ), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "When"), /*#__PURE__*/React.createElement("th", null, "User"), /*#__PURE__*/React.createElement("th", null, "IP"), /*#__PURE__*/React.createElement("th", null, "Action"), /*#__PURE__*/React.createElement("th", null, "Target"), /*#__PURE__*/React.createElement("th", null, "Severity"), /*#__PURE__*/React.createElement("th", null, "Note"))), /*#__PURE__*/
    React.createElement("tbody", null,
    rows.map((a, i) => /*#__PURE__*/
    React.createElement("tr", { key: i }, /*#__PURE__*/
    React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(a.t)), /*#__PURE__*/
    React.createElement("td", { className: "mono", style: { fontSize: 12 } }, a.user), /*#__PURE__*/
    React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, a.ip), /*#__PURE__*/
    React.createElement("td", { className: "mono", style: { fontSize: 12, fontWeight: 500 } }, a.action), /*#__PURE__*/
    React.createElement("td", { className: "mono", style: { fontSize: 12 } }, a.target), /*#__PURE__*/
    React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (a.severity === "high" ? "neg" : a.severity === "med" ? "warn" : "info"), style: { fontSize: 10 } }, a.severity.toUpperCase())), /*#__PURE__*/
    React.createElement("td", { className: "dim", style: { fontSize: 12 } }, a.note)
    )
    ),
    rows.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "7", style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, "No audit entries match."))
    )
    )
    )
    );
  }

  // ===== Positions table (for Reports merge) =====
  function shouldHideDustPosition(p, hideDust) {
    return hideDust && Number.isFinite(p.notional) && p.notional > 0 && p.notional < 1;
  }

  function PositionsReport({ onJump }) {
    const [strat, setStrat] = useState("all");
    const [q, setQ] = useState("");
    const [hideDust, setHideDust] = useState(true);
    const [expanded, setExpanded] = useState(null); // key = `${strat}|${sym}`
    const [positionSort, setPositionSort] = useTableSort("default", "asc");
    // NTStore.positions is reassigned to a new array on every fetchAllData
    // (see nt_data._applyPortfolio), so including it in deps invalidates the
    // memo on data refresh. Without the dep the table body stays frozen at
    // whatever it filtered on first mount (typically the empty initial array).
    const rows = useMemo(() => NTStore.positions.filter((p) =>
    (strat === "all" || p.strat === strat) && (
    !q || p.sym.toLowerCase().includes(q.toLowerCase())) &&
    !shouldHideDustPosition(p, hideDust)
    ), [strat, q, hideDust, NTStore.positions]);
    const positionRows = useMemo(function () {
      return sortRows(rows, positionSort, {
        default: function (p) {return [p.strat, p.sym, p.dir, p.entryMs, p._nt_position_id];},
        symbol: function (p) {return [p.sym, p.strat, p.dir];},
        strategy: function (p) {return [p.strat, p.sym, p.dir];},
        dir: function (p) {return [p.dir, p.strat, p.sym];},
        qty: function (p) {return p.qty;},
        entry: function (p) {return p.entry;},
        ltp: function (p) {return p.ltp;},
        pnl: function (p) {return p.pnl;},
        notional: function (p) {return p.notional;},
        recon: function (p) {return [p.recon, p.strat, p.sym];},
        age: function (p) {return p.entryMs || 0;}
      });
    }, [rows, positionSort.key, positionSort.dir]);
    const clickable = typeof onJump === "function";
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "filter-bar" }, /*#__PURE__*/
    React.createElement("span", { className: "lbl" }, "strategy"),
    [{ id: "all", code: "all" }, ...(NTStore.strategies || []).map((s) => ({ id: s.id, code: s.code }))].map((x) => /*#__PURE__*/
    React.createElement("button", { key: x.id, className: "chipf" + (strat === x.code ? " on" : ""), onClick: () => setStrat(x.code) }, x.code)
    ), /*#__PURE__*/
    React.createElement("input", { className: "input search", placeholder: "symbol\u2026", value: q, onChange: (e) => setQ(e.target.value) }), /*#__PURE__*/
    React.createElement("label", { style: { display: "inline-flex", alignItems: "center", gap: 6, fontSize: 11, color: "var(--text-2)", cursor: "pointer" } }, /*#__PURE__*/
    React.createElement("input", { type: "checkbox", checked: hideDust, onChange: (e) => setHideDust(e.target.checked), style: { margin: 0 } }),
    "Hide < $1"
    ), /*#__PURE__*/
    React.createElement("button", { className: "ibtn" }, "Export CSV")
    ), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" }, "aria-live": "polite", "aria-atomic": "false" }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/
    React.createElement("th", { style: { width: 1 } }), /*#__PURE__*/
    React.createElement(SortHeader, { id: "symbol", label: "Symbol", sort: positionSort, onSort: setPositionSort }), /*#__PURE__*/
    React.createElement(SortHeader, { id: "strategy", label: "Strategy", sort: positionSort, onSort: setPositionSort }), /*#__PURE__*/
    React.createElement(SortHeader, { id: "dir", label: "Dir", sort: positionSort, onSort: setPositionSort }), /*#__PURE__*/
    React.createElement(SortHeader, { id: "qty", label: "Qty", sort: positionSort, onSort: setPositionSort, className: "r" }), /*#__PURE__*/
    React.createElement(SortHeader, { id: "entry", label: "Entry", sort: positionSort, onSort: setPositionSort, className: "r" }), /*#__PURE__*/
    React.createElement(SortHeader, { id: "ltp", label: "LTP", sort: positionSort, onSort: setPositionSort, className: "r" }), /*#__PURE__*/
    React.createElement(SortHeader, { id: "pnl", label: "PnL \xB7 %", sort: positionSort, onSort: setPositionSort, className: "r" }), /*#__PURE__*/

    React.createElement(SortHeader, { id: "notional", label: "Capital \xB7 slice", sort: positionSort, onSort: setPositionSort, className: "r", title: "Notional locked in this leg (qty x LTP) and percent of strategy slice" }), /*#__PURE__*/
    React.createElement(SortHeader, { id: "recon", label: "Recon", sort: positionSort, onSort: setPositionSort }), /*#__PURE__*/
    React.createElement(SortHeader, { id: "age", label: "Age", sort: positionSort, onSort: setPositionSort }),
    clickable && /*#__PURE__*/React.createElement("th", { className: "r", style: { width: 1 } })
    )), /*#__PURE__*/
    React.createElement("tbody", null,
    positionRows.map((p, i) => {
      const rowKey = p._nt_position_id || p.strat + "|" + p.sym + "|" + p.dir;
      const isExp = expanded === rowKey;
      const fills = isExp ?
      (NTStore.orderEvents || []).filter((e) =>
      e.sym && p._iid && e.sym.indexOf(p._iid) !== -1 && e.strat === p.strat
      ).slice(0, 20) :
      [];
      return /*#__PURE__*/React.createElement(React.Fragment, { key: rowKey }, /*#__PURE__*/
      React.createElement("tr", {
        className: clickable ? "clickable" : "",
        title: clickable ? "Open " + p.strat + " with " + p.sym + " highlighted" : "",
        onClick: clickable ? () => onJump(p.strat, p.sym) : undefined }, /*#__PURE__*/
      React.createElement("td", { style: { width: 1 } }, /*#__PURE__*/
      React.createElement("button", { className: "ibtn", "aria-label": isExp ? "Collapse fills" : "Expand fills",
        style: { fontSize: 10, padding: "0 6px", height: 20 },
        onClick: (e) => {e.stopPropagation();setExpanded(isExp ? null : rowKey);} }, isExp ? "▾" : "▸")
      ), /*#__PURE__*/
      React.createElement("td", { "data-label": "Symbol", className: "mono", style: { fontWeight: 500 } },
      p.sym,
      (() => {
        const sym = (p.sym || "").replace("-", "").toUpperCase();
        const al = (window.NTData && NTData._instrumentAlerts || []).find((a) =>
        (a.instrument_id || "").toUpperCase().includes(sym)
        );
        if (!al) return null;
        const st = (al.status || al.trading_state || "").toUpperCase();
        if (st === "HALT" || st === "HALTED") return /*#__PURE__*/React.createElement("span", { className: "chip neg", style: { fontSize: 9, marginLeft: 4 } }, "HALT");
        if (st === "SUSPEND" || st === "PRE_DELIVERING") return /*#__PURE__*/React.createElement("span", { className: "chip warn", style: { fontSize: 9, marginLeft: 4 } }, "SUSPEND");
        return null;
      })()
      ), /*#__PURE__*/
      React.createElement("td", { "data-label": "Strategy", className: "mono", style: { fontSize: 12 } }, p.strat), /*#__PURE__*/
      React.createElement("td", { "data-label": "Dir" }, /*#__PURE__*/React.createElement("span", { className: "chip " + (p.dir === "long" ? "pos" : "neg"), style: { fontSize: 10 } }, p.dir.toUpperCase())), /*#__PURE__*/
      React.createElement("td", { "data-label": "Qty", className: "r mono" }, $fmt.qty(p.qty)), /*#__PURE__*/
      React.createElement("td", { "data-label": "Entry", className: "r mono" }, $fmt.qty(p.entry), /*#__PURE__*/React.createElement("div", { className: "dim", style: { fontSize: 10 } }, "stop ", p.stop != null ? $fmt.qty(p.stop) : "—")), /*#__PURE__*/
      React.createElement("td", { "data-label": "LTP", className: "r mono" },
      (() => {
        // Staleness dot (synced with StrategyOverview): green ≤30s,
        // amber 30–120s, red >120s, grey if no price ever received.
        // Source: live_trades.last_price_ts from NUIBridgeActor's
        // on_mark_price / on_trade_tick handlers.
        const ss = p.staleSecs;
        let cls = "neg",tip = "No price ever received";
        if (ss != null) {
          if (ss <= 30) {cls = "pos";tip = `Fresh · ${ss.toFixed(0)}s ago`;} else
          if (ss <= 120) {cls = "warn";tip = `Slow · ${ss.toFixed(0)}s ago`;} else
          {cls = "neg";tip = `Stale · ${(ss / 60).toFixed(0)} min ago`;}
        }
        return /*#__PURE__*/React.createElement("span", { className: "chip " + cls, title: tip,
          style: { display: "inline-block", width: 6, height: 6, borderRadius: "50%", marginRight: 6, padding: 0, verticalAlign: "middle" } });
      })(),
      p.ltp == null ? /*#__PURE__*/React.createElement("span", { className: "dim" }, "unknown") : $fmt.qty(p.ltp), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 10 } }, "atr ", p.atr != null ? $fmt.qty(p.atr) : "—")
      ), /*#__PURE__*/
      React.createElement("td", { "data-label": "PnL \xB7 %", className: "r mono", style: { color: p.pnl == null ? "var(--text-2)" : p.pnl >= 0 ? "var(--pos)" : "var(--neg)" } },
      p.pnl == null ? /*#__PURE__*/React.createElement("span", { className: "dim" }, "unknown") : $fmt.signedUsd(p.pnl), " ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 10 } }, p.pnl == null ? "mark missing" : $fmt.pct(p.pnlPct))
      ), /*#__PURE__*/
      React.createElement("td", { "data-label": "Capital \xB7 slice", className: "r mono" },
      p.notional > 0 ? /*#__PURE__*/React.createElement(React.Fragment, null,


      $fmt.usdSmart(p.notional), /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 10, fontFamily: "var(--font-mono)", opacity: .75,
          color: p.slicePct != null && p.slicePct > 50 ? "var(--warn)" : "inherit" },
        title: p.slicePct != null ? `${p.slicePct.toFixed(4)}% of strategy slice` : "Slice % unavailable" },
      p.slicePct != null ? $fmt.pctSmart(p.slicePct) : "—"
      )
      ) : /*#__PURE__*/React.createElement("span", { className: "dim" }, "\u2014")
      ), /*#__PURE__*/
      React.createElement("td", { "data-label": "Recon" }, /*#__PURE__*/React.createElement("span", { className: "chip " + { confirmed: "pos", pending: "warn", conflict: "neg", unmanaged: "info" }[p.recon], style: { fontSize: 10 } }, p.recon.toUpperCase())), /*#__PURE__*/
      React.createElement("td", { "data-label": "Age", className: "mono dim", style: { fontSize: 11 } }, p.age),
      clickable && /*#__PURE__*/React.createElement("td", { className: "r dim", style: { fontSize: 14, width: 1, whiteSpace: "nowrap" } }, "\u2192")
      ),
      isExp && /*#__PURE__*/
      React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: clickable ? 12 : 11, style: { background: "var(--bg)", padding: "8px 14px" } }, /*#__PURE__*/
      React.createElement("div", { className: "uc dim mb", style: { fontSize: 10 } }, "Fills \xB7 ", fills.length, " order event", fills.length === 1 ? "" : "s", " matched"),
      fills.length === 0 ? /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 11, padding: 4 } }, "No matching order events in the current 200-event window.") : /*#__PURE__*/
      React.createElement("table", { className: "row-tbl", style: { fontSize: 11 } }, /*#__PURE__*/
      React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "When"), /*#__PURE__*/React.createElement("th", null, "State"), /*#__PURE__*/React.createElement("th", null, "Side"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Qty"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Filled"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Avg px"), /*#__PURE__*/React.createElement("th", null, "Order id"))), /*#__PURE__*/
      React.createElement("tbody", null,
      fills.map((f, j) => /*#__PURE__*/
      React.createElement("tr", { key: j }, /*#__PURE__*/
      React.createElement("td", { className: "mono dim" }, $fmt.ago(f.t)), /*#__PURE__*/
      React.createElement("td", { className: "mono" }, f.state), /*#__PURE__*/
      React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (f.side === "buy" ? "pos" : "neg"), style: { fontSize: 9 } }, f.side.toUpperCase())), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, $fmt.qty(f.qty)), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, $fmt.qty(f.filled)), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, f.avg != null ? $fmt.qty(f.avg) : "—"), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 10 } }, f.orderId.slice(0, 12), "\u2026")
      )
      )
      )
      )
      ))

      );
    })
    )
    )
    )
    );
  }

  // ===== Account report (balances) =====
  function AccountReport() {
    const a = NTStore.account;
    const authoritative = a.displayAuthoritative === true;
    const state = String(a.status || "missing");
    const states = {
      fresh: { label: "FRESH", tone: "pos", detail: "Binance signed account observation" },
      stale: { label: "STALE", tone: "warn", detail: "Last observation exceeded the freshness limit" },
      reconstructing: { label: "RECONSTRUCTING", tone: "warn", detail: "Active epoch is rebuilding from venue evidence" },
      missing: { label: "MISSING", tone: "neg", detail: "No signed account observation is available" },
      invalid_mode: { label: "INVALID MODE", tone: "neg", detail: "Futures Single-Asset Mode could not be proven" }
    };
    const stateView = states[state] || states.missing;
    const money = (v) => v != null ? NTDecimal.usd(v, 2) : "—";
    const negative = (v) => v != null && NTDecimal.isNegative(v);
    const epoch = a.epoch || {};
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { "data-testid": "account-authority-state", style: { border: "1px solid var(--line)", background: "var(--bg-2)", padding: "10px 14px", marginBottom: 12, display: "flex", justifyContent: "space-between", gap: 16, alignItems: "center" } }, /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/
    React.createElement("span", { className: "chip " + stateView.tone, style: { marginRight: 8 } }, stateView.label), /*#__PURE__*/
    React.createElement("b", null, "Binance Futures USDT account"), /*#__PURE__*/
    React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 4 } }, stateView.detail)
    ), /*#__PURE__*/
    React.createElement("div", { className: "mono dim", style: { fontSize: 10, textAlign: "right" } }, /*#__PURE__*/
    React.createElement("div", null, "source ", a.source || "binance_futures_signed_account"), /*#__PURE__*/
    React.createElement("div", null, "epoch ", epoch.id || "none", " \xB7 event ", a.sourceEventTime ? $fmt.ago(Date.parse(a.sourceEventTime)) : "unknown", " \xB7 fetched ", a.fetchedAt ? $fmt.ago(Date.parse(a.fetchedAt)) : "unknown")
    )
    ), /*#__PURE__*/
    React.createElement("div", { className: "hl-grid" }, /*#__PURE__*/
    React.createElement("div", { className: "hl-cell", "data-testid": "account-wallet-balance" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Wallet balance"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, authoritative ? money(a.total) : "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, authoritative && a.asOf ? "as of " + $fmt.ago(a.asOf) : stateView.label.toLowerCase())), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Available"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, authoritative ? money(a.free) : "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, authoritative ? "signed account value" : "authoritative value unavailable")), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Realized \xB7 active epoch"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { color: authoritative && negative(a.realizedPnl) ? "var(--neg)" : "var(--text)" } }, authoritative ? money(a.realizedPnl) : "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "realized PnL + funding + commission")), /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Unrealized"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { color: authoritative && negative(a.unrealizedPnl) ? "var(--neg)" : "var(--text)" } }, authoritative ? money(a.unrealizedPnl) : "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "fresh signed observation only"))
    ), /*#__PURE__*/

    React.createElement("div", { className: "sect" }, authoritative ? "Authoritative asset balance" : "Diagnostic comparison"), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } },
    !authoritative && /*#__PURE__*/React.createElement("div", { className: "dim", style: { padding: "10px 14px", borderBottom: "1px solid var(--line)", fontSize: 11 } }, "legacy journal estimate \u2014 not account authority"

    ), /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Asset"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Total"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Free"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Used"), /*#__PURE__*/React.createElement("th", { className: "r" }, "USD value"))), /*#__PURE__*/
    React.createElement("tbody", null,
    a.balances.map((b, i) => /*#__PURE__*/
    React.createElement("tr", { key: i }, /*#__PURE__*/
    React.createElement("td", { className: "mono", style: { fontWeight: 600 } }, b.asset), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, b.total != null ? NTDecimal.number(b.total, 4) : "—"), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, b.free != null ? NTDecimal.number(b.free, 4) : "—"), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, b.used != null ? NTDecimal.number(b.used, 4) : "—"), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, NTDecimal.usd(b.usd != null ? b.usd : b.total, 0))
    )
    )
    )
    )
    ), /*#__PURE__*/





    React.createElement("div", { className: "sect" }, "Transfers \xB7 last 30d"), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", padding: "10px 14px", fontSize: 12, color: "var(--text-2)" } },
    a.transfers && a.transfers.length > 0 ? /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "When"), /*#__PURE__*/React.createElement("th", null, "Asset"), /*#__PURE__*/React.createElement("th", null, "Direction"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Amount"), /*#__PURE__*/React.createElement("th", null, "Note"))), /*#__PURE__*/
    React.createElement("tbody", null,
    a.transfers.map((x, i) => /*#__PURE__*/
    React.createElement("tr", { key: i }, /*#__PURE__*/
    React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(x.t)), /*#__PURE__*/
    React.createElement("td", { className: "mono", style: { fontWeight: 500 } }, x.asset), /*#__PURE__*/
    React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (x.dir === "in" ? "pos" : "neg"), style: { fontSize: 10 } }, x.dir.toUpperCase())), /*#__PURE__*/
    React.createElement("td", { className: "r mono" }, x.amt.toLocaleString()), /*#__PURE__*/
    React.createElement("td", { className: "dim", style: { fontSize: 12 } }, x.note)
    )
    )
    )
    ) : /*#__PURE__*/

    React.createElement("div", { className: "dim", style: { fontStyle: "italic" } }, "No deposit/withdrawal data wired yet. The /reports/transfers endpoint is on the roadmap (INT-018-FOLLOWUP); until then, check the venue UI for cash-flow history."


    )

    )
    );
  }

  // INT-005 (2026-04-25): V3TweaksPanel intentionally removed from deployment.
  // Operator decision: design-only feature, dropped permanently. The CSS rules
  // that read data-density/data-table-lines/data-kpi-accent/data-mono attrs
  // (defined in ui_assets.py inline <style>) are preserved but never trigger
  // since nothing sets those attrs anymore. See docs/INTEGRATION_CHECKLIST.md
  // INT-005 + nui/manager/static/v3/components/README.md.

  // ===== P3-4 · Orphan control panel (HealthPage) =====
  function OrphanPanel({ onAction }) {
    const [rows, setRows] = useState([]);
    const [picked, setPicked] = useState(new Set());
    const [busy, setBusy] = useState(false);
    const [stale, setStale] = useState(24);
    const refresh = () => {
      if (!window.NTBus || !NTBus.listOrphans) return;
      setBusy(true);
      NTBus.listOrphans(stale).then((d) => {
        setRows(d && d.orphans || []);
        setPicked(new Set());
      }).finally(() => setBusy(false));
    };
    useEffect(() => {refresh();}, [stale]);
    if (!rows.length && !busy) {
      return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
      React.createElement("div", { className: "sect" }, "Orphan live_trades \xB7 operator review"), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { padding: 14, border: "1px solid var(--line)", background: "var(--bg-2)", fontSize: 12 } }, "No orphan candidates. Clean state. ", /*#__PURE__*/
      React.createElement("button", { className: "ibtn", style: { marginLeft: 8 }, onClick: refresh }, "Refresh")
      )
      );
    }
    const pickedIds = Array.from(picked);
    const closedPicks = pickedIds.filter((id) =>
    (rows.find((r) => r.id === id) || {}).status === "closed_orphan");
    const openPicks = pickedIds.filter((id) =>
    (rows.find((r) => r.id === id) || {}).status === "open");
    const toggle = (id) => setPicked((p) => {
      const next = new Set(p);
      if (next.has(id)) next.delete(id);else next.add(id);
      return next;
    });
    const kindTone = (k) => k === "closed_orphan" ? "info" :
    k === "legacy_null" ? "warn" : "neg";
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "sect", style: { display: "flex", alignItems: "baseline", gap: 10 } }, /*#__PURE__*/
    React.createElement("span", null, "Orphan live_trades \xB7 operator review ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, fontSize: 11, marginLeft: 6, textTransform: "none", letterSpacing: 0 } }, rows.length, " candidate", rows.length === 1 ? "" : "s")), /*#__PURE__*/
    React.createElement("span", { style: { flex: 1 } }), /*#__PURE__*/
    React.createElement("span", { className: "dim", style: { fontSize: 11, textTransform: "none", letterSpacing: 0 } }, "stale threshold"),
    [6, 12, 24, 72].map((h) => /*#__PURE__*/
    React.createElement("button", { key: h, className: "chipf" + (stale === h ? " on" : ""), onClick: () => setStale(h) }, h, "h")
    ), /*#__PURE__*/
    React.createElement("button", { className: "ibtn", onClick: refresh, disabled: busy }, busy ? "…" : "Refresh")
    ), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/
    React.createElement("th", { style: { width: 1 } }), /*#__PURE__*/React.createElement("th", null, "Kind"), /*#__PURE__*/React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/
    React.createElement("th", null, "Dir"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Qty"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Entry"), /*#__PURE__*/
    React.createElement("th", null, "Entry ts"), /*#__PURE__*/React.createElement("th", null, "Exit ts"), /*#__PURE__*/React.createElement("th", null, "Status"), /*#__PURE__*/React.createElement("th", { className: "mono" }, "nt_position_id")
    )), /*#__PURE__*/
    React.createElement("tbody", null,
    rows.map((r) => {
      const on = picked.has(r.id);
      return (/*#__PURE__*/
        React.createElement("tr", { key: r.id }, /*#__PURE__*/
        React.createElement("td", null, /*#__PURE__*/React.createElement("input", { type: "checkbox", checked: on, onChange: () => toggle(r.id), "aria-label": "select row " + r.id })), /*#__PURE__*/
        React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + kindTone(r.orphan_kind), style: { fontSize: 9 } }, r.orphan_kind.replace("_", " ").toUpperCase())), /*#__PURE__*/
        React.createElement("td", { className: "mono", style: { fontSize: 12 } }, r.strategy_id), /*#__PURE__*/
        React.createElement("td", { className: "mono" }, r.symbol || "—"), /*#__PURE__*/
        React.createElement("td", { className: "mono dim" }, r.pos_dir || "—"), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, r.qty != null ? $fmt.qty(+r.qty) : "—"), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, r.entry_price != null ? $fmt.usd(+r.entry_price) : "—"), /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, r.entry_ts ? $fmt.ago(new Date(r.entry_ts).getTime()) : "—"), /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, r.exit_ts ? $fmt.ago(new Date(r.exit_ts).getTime()) : "—"), /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, r.status), /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 10 } }, (r.nt_position_id || "").slice(0, 16) || "null")
        ));

    })
    )
    )
    ), /*#__PURE__*/
    React.createElement("div", { style: { display: "flex", gap: 8, marginTop: 10, fontSize: 12 } }, /*#__PURE__*/
    React.createElement("span", { className: "dim", style: { alignSelf: "center" } }, picked.size, " selected \xB7 ", openPicks.length, " open \xB7 ", closedPicks.length, " closed_orphan"), /*#__PURE__*/
    React.createElement("span", { style: { flex: 1 } }), /*#__PURE__*/
    React.createElement("button", { className: "ibtn warn",
      disabled: !openPicks.length,
      onClick: () => onAction({
        title: "Mark orphans closed",
        scope: openPicks.length + " live_trades row(s)",
        severity: "med",
        description: "UPDATE live_trades SET status='closed_orphan', exit_ts=now() for the selected open rows.",
        effects: ["Rows marked closed_orphan", "exit_ts set to now()", "Reversible via DB UPDATE"],
        confirmLabel: "Mark closed",
        _orphanIds: openPicks,
        _orphanAction: "mark-closed"
      }) }, "Mark closed (",
    openPicks.length, ")"
    ), /*#__PURE__*/
    React.createElement("button", { className: "ibtn neg",
      disabled: !closedPicks.length,
      onClick: () => onAction({
        title: "Purge orphans",
        scope: closedPicks.length + " closed_orphan row(s)",
        severity: "high",
        description: "DELETE FROM live_trades WHERE id IN (...) AND status='closed_orphan'. Irreversible.",
        effects: ["Rows permanently removed", "No rollback", "Audit log entry written"],
        confirmWord: "PURGE",
        confirmLabel: "Purge forever",
        _orphanIds: closedPicks,
        _orphanAction: "purge"
      }) }, "Purge (",
    closedPicks.length, ")"
    )
    )
    );
  }

  // ===== Task 19 · Reconciliation identity repair (Health page) =====
  const IDENTITY_REPAIR_REQUIRED_CHECKS = Object.freeze([
  "native_readiness",
  "identity_mismatch",
  "position_mode_matches",
  "position_mode_source",
  "opening_order_matches",
  "direction_matches",
  "quantity_matches",
  "entry_price_matches",
  "no_conflicting_candidate",
  "freshness_validated_at_observation"]
  );
  const IDENTITY_REPAIR_REQUIRED_SCOPE = Object.freeze([
  "manager_strategy_id",
  "nt_strategy_id",
  "venue",
  "account_id",
  "position_mode",
  "journal_position_mode_source",
  "readiness_client_id",
  "instrument_id",
  "journal_cache_position_id",
  "cache_position_id",
  "reported_position_id",
  "opening_client_order_id",
  "direction"]
  );
  function identityRepairEvidenceReady(row, detail) {
    if (!row || !detail || !detail.repair ||
    detail.repair.repair_id !== row.repair_id ||
    detail.repair.candidate_version !== row.candidate_version) return false;
    if (row.command_eligible !== true || detail.repair.command_eligible !== true) return false;
    for (const key of IDENTITY_REPAIR_REQUIRED_SCOPE) {
      const detailValue = detail.repair[key];
      if (typeof detailValue !== "string" || !detailValue || detailValue.trim() !== detailValue ||
      detailValue !== row[key]) return false;
    }
    if (detail.repair.journal_position_mode_source !== "runner_config" ||
    !["HEDGING", "NETTING"].includes(detail.repair.position_mode) ||
    !["LONG", "SHORT"].includes(detail.repair.direction) ||
    detail.repair.cache_position_id !== detail.repair.reported_position_id ||
    detail.repair.journal_cache_position_id === detail.repair.cache_position_id) return false;
    const checks = detail.repair.evidence_checks;
    if (!checks || typeof checks !== "object" || Array.isArray(checks)) return false;
    const keys = Object.keys(checks);
    return keys.length === IDENTITY_REPAIR_REQUIRED_CHECKS.length &&
    IDENTITY_REPAIR_REQUIRED_CHECKS.every((key) =>
    Object.prototype.hasOwnProperty.call(checks, key) && checks[key] === true
    );
  }
  function IdentityRepairPanel({ onAction }) {
    const store = NTStore.identityRepairs || {};
    const rows = Array.isArray(store.rows) ? store.rows : [];
    const [selected, setSelected] = useState(null);
    const selectedId = selected ? selected.repairId : null;
    const selectedVersion = selected ? selected.candidateVersion : null;
    const revokeDetail = () => {
      if (window.NTBus && NTBus.revokeIdentityRepairDetail) {
        NTBus.revokeIdentityRepairDetail();
      }
    };
    const detail = store.detail && store.detail.repair &&
    store.detail.repair.repair_id === selectedId &&
    store.detail.repair.candidate_version === selectedVersion ? store.detail : null;
    const stateLabel = (row) => {
      if (row.automated_decision === "hard_block" || row.scope_complete === false) return "Hard blocked";
      if (row.command_status === "pending" || row.command_status === "processing") return "Fresh proof queued";
      if (row.lifecycle_state === "repairing") return "Fresh proof queued";
      if (row.verification_state === "manual_review_required") return "Manual review required";
      if (row.lifecycle_state === "pending_verification") return "Pending verification";
      if (row.lifecycle_state === "verification_failed") return "Verification failed";
      if (row.lifecycle_state === "operator_repaired") return "Operator repaired";
      if (row.lifecycle_state === "auto_repaired") return "Auto repaired";
      return row.command_eligible ? "Needs decision" : String(row.lifecycle_state || "Unavailable");
    };
    const stateTone = (label) => {
      if (label === "Operator repaired" || label === "Auto repaired") return "pos";
      if (label === "Hard blocked" || label === "Verification failed") return "neg";
      return "warn";
    };
    useEffect(() => () => revokeDetail(), []);
    useEffect(() => {
      if (selectedId === null) return;
      const row = rows.find((item) => item.repair_id === selectedId);
      if (!row) {
        revokeDetail();
        setSelected(null);
        return;
      }
      if (row.candidate_version !== selectedVersion) {
        setSelected({ repairId: row.repair_id, candidateVersion: row.candidate_version });
        if (window.NTBus && NTBus.fetchIdentityRepairDetail) {
          NTBus.fetchIdentityRepairDetail(row.repair_id, row.candidate_version).catch(function (e) {
            NTBus.toast("Identity repair detail", e && e.message || "Unavailable", "neg");
          });
        }
      }
    }, [rows, selectedId, selectedVersion]);
    const review = (row) => {
      const same = selectedId === row.repair_id && selectedVersion === row.candidate_version;
      if (same) {
        revokeDetail();
        setSelected(null);
        return;
      }
      setSelected({ repairId: row.repair_id, candidateVersion: row.candidate_version });
      if (window.NTBus && NTBus.fetchIdentityRepairDetail) {
        NTBus.fetchIdentityRepairDetail(row.repair_id, row.candidate_version).catch(function (e) {
          NTBus.toast("Identity repair detail", e && e.message || "Unavailable", "neg");
        });
      }
    };

    return (/*#__PURE__*/
      React.createElement("section", { "data-testid": "identity-repair-panel", style: { marginTop: 18 } }, /*#__PURE__*/
      React.createElement("div", { className: "sect", style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" } }, /*#__PURE__*/
      React.createElement("span", null, "Position identity repair ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, textTransform: "none", letterSpacing: 0, marginLeft: 8, fontSize: 11 } }, "exact account \xB7 mode \xB7 instrument \xB7 opening order")), /*#__PURE__*/
      React.createElement("span", { className: "chip " + (store.autoEnqueueEnabled ? "neg" : "pos"), style: { fontSize: 9 } },
      store.autoEnqueueEnabled ? "AUTO ENQUEUE ON · RELEASE BLOCKED" : "AUTO ENQUEUE OFF"
      )
      ),

      store.loading && /*#__PURE__*/React.createElement("div", { className: "dim", style: { padding: "16px 14px", border: "1px solid var(--line)" } }, "Loading identity-repair candidates\u2026"),
      store.available === false && /*#__PURE__*/React.createElement("div", { role: "alert", style: { padding: "14px", border: "1px solid var(--warn)", background: "var(--bg-2)" } }, /*#__PURE__*/
      React.createElement("div", { style: { fontWeight: 600 } }, "Identity-repair capability unavailable"), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 4 } }, "No repair action is possible. Check the dedicated manager secret, role, and migration before retrying.")
      ),
      store.available === true && rows.length === 0 && /*#__PURE__*/React.createElement("div", { className: "dim", style: { padding: "16px 14px", border: "1px solid var(--line)" } }, "No identity mismatches need review."),

      store.available === true && rows.length > 0 && /*#__PURE__*/React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflowX: "auto" } }, /*#__PURE__*/
      React.createElement("table", { className: "row-tbl", style: { fontSize: 11 } }, /*#__PURE__*/
      React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Scope"), /*#__PURE__*/React.createElement("th", null, "Journal \u2192 native identity"), /*#__PURE__*/React.createElement("th", null, "Evidence"), /*#__PURE__*/React.createElement("th", null, "Status"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Operator action"))), /*#__PURE__*/
      React.createElement("tbody", null,
      rows.map((row) => {
        const label = stateLabel(row);
        const reasons = Array.isArray(row.decision_reason_codes) ? row.decision_reason_codes : [];
        const open = selectedId === row.repair_id && selectedVersion === row.candidate_version;
        const evidenceReady = identityRepairEvidenceReady(row, detail);
        return /*#__PURE__*/React.createElement(React.Fragment, { key: row.repair_id }, /*#__PURE__*/
        React.createElement("tr", { "data-testid": "identity-repair-row-" + row.repair_id }, /*#__PURE__*/
        React.createElement("td", null, /*#__PURE__*/
        React.createElement("div", { style: { fontWeight: 600 } }, row.manager_strategy_id || "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono dim", style: { fontSize: 10 } }, [row.venue, row.account_id, row.position_mode].filter(Boolean).join(" · ")), /*#__PURE__*/
        React.createElement("div", { className: "mono dim", style: { fontSize: 10 } }, row.instrument_id || "—", " \xB7 ", row.direction || "—")
        ), /*#__PURE__*/
        React.createElement("td", { className: "mono", style: { fontSize: 10 } }, /*#__PURE__*/
        React.createElement("div", null, row.journal_cache_position_id || "—"), /*#__PURE__*/
        React.createElement("div", { style: { color: "var(--accent)" } }, "\u2192 ", row.reported_position_id || row.cache_position_id || "—"), /*#__PURE__*/
        React.createElement("div", { className: "dim" }, "opening ", row.opening_client_order_id || "—")
        ), /*#__PURE__*/
        React.createElement("td", null, /*#__PURE__*/
        React.createElement("div", null, "version ", /*#__PURE__*/React.createElement("span", { className: "mono" }, row.candidate_version), " \xB7 seen ", row.occurrence_count || 1, "\xD7"), /*#__PURE__*/
        React.createElement("div", { className: "dim" }, "qty ", row.cache_quantity || "—", " / ", row.reported_quantity || "—"), /*#__PURE__*/
        React.createElement("div", { style: { display: "flex", gap: 4, flexWrap: "wrap", marginTop: 4 } },
        reasons.map((reason) => /*#__PURE__*/React.createElement("span", { key: reason, className: "chip info", style: { fontSize: 8 } }, String(reason).replaceAll("_", " ")))
        )
        ), /*#__PURE__*/
        React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + stateTone(label), style: { fontSize: 9 } }, label)), /*#__PURE__*/
        React.createElement("td", { className: "r" }, /*#__PURE__*/
        React.createElement("div", { style: { display: "flex", gap: 6, justifyContent: "flex-end", flexWrap: "wrap" } }, /*#__PURE__*/
        React.createElement("button", { className: "ibtn", onClick: () => review(row) }, open ? "Hide" : "Review"), /*#__PURE__*/
        React.createElement("button", { "data-testid": "identity-repair-confirm", className: "ibtn warn",
          disabled: !row.command_eligible || store.autoEnqueueEnabled || !evidenceReady,
          onClick: () => onAction({
            title: "Queue identity repair",
            scope: "Repair #" + row.repair_id + " · candidate version " + row.candidate_version,
            severity: "high",
            description: "Approve this displayed candidate version and queue a fresh Core readiness proof. The database will still reject stale or changed ownership evidence.",
            effects: ["Record authenticated operator approval", "Queue one idempotent command for candidate version " + row.candidate_version, "Acquire fresh raw-native proof", "Commit only by database compare-and-swap", "Run separate post-commit verification", "This does not mark the position repaired"],
            confirmWord: "REPAIR " + row.repair_id,
            confirmLabel: "Queue fresh proof",
            _identityRepairId: row.repair_id,
            _identityRepairVersion: row.candidate_version
          }) }, "Queue fresh proof")
        )
        )
        ),
        open && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "5", style: { background: "var(--bg-3)", padding: 12 } },
        !detail && /*#__PURE__*/React.createElement("span", { className: "dim" }, "Loading exact evidence and audit timeline\u2026"),
        detail && /*#__PURE__*/React.createElement("div", { style: { display: "grid", gridTemplateColumns: "minmax(260px,1fr) minmax(260px,1fr)", gap: 14 } }, /*#__PURE__*/
        React.createElement("div", null, /*#__PURE__*/
        React.createElement("div", { className: "uc dim", style: { fontSize: 9, marginBottom: 6 } }, "immutable identity"), /*#__PURE__*/
        React.createElement("div", { className: "mono", style: { fontSize: 10 } }, "manager StrategyId ", detail.repair.manager_strategy_id || "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono", style: { fontSize: 10 } }, "NT StrategyId ", detail.repair.nt_strategy_id || "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono", style: { fontSize: 10 } }, "mode source ", detail.repair.journal_position_mode_source || "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono", style: { fontSize: 10, marginTop: 4 } }, "journal PositionId ", detail.repair.journal_cache_position_id || "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono", style: { fontSize: 10 } }, "current cache PositionId ", detail.repair.cache_position_id || "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono", style: { fontSize: 10, marginBottom: 10 } }, "native reported PositionId ", detail.repair.reported_position_id || "—"), /*#__PURE__*/
        React.createElement("div", { className: "uc dim", style: { fontSize: 9, marginBottom: 6 } }, "cache / native / journal"), /*#__PURE__*/
        React.createElement("div", { className: "mono", style: { fontSize: 10 } }, "qty ", detail.repair.cache_quantity || "—", " / ", detail.repair.reported_quantity || "—", " / ", detail.repair.journal_quantity || "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono", style: { fontSize: 10 } }, "entry price ", detail.repair.cache_entry_price || "—", " / ", detail.repair.reported_entry_price || "—", " / ", detail.repair.journal_entry_price || "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono dim", style: { fontSize: 10, marginTop: 4 } }, "native observed ", detail.repair.reported_observed_at || "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono dim", style: { fontSize: 10 } }, "receipt accepted ", detail.repair.readiness_evidence_received_at || "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono dim", style: { fontSize: 10, marginBottom: 10 } }, "fresh when recorded ", (detail.repair.evidence_checks || {}).freshness_validated_at_observation ? "pass" : "fail", " \xB7 journal revision ", detail.repair.journal_identity_revision || "—"), /*#__PURE__*/
        React.createElement("div", { className: "uc dim", style: { fontSize: 9, marginBottom: 6 } }, "Evidence checks"),
        Object.entries(detail.repair.evidence_checks || {}).map(([key, value]) => /*#__PURE__*/React.createElement("div", { key: key, style: { display: "flex", justifyContent: "space-between", gap: 12, borderBottom: "1px solid var(--line)", padding: "3px 0" } }, /*#__PURE__*/React.createElement("span", null, key.replaceAll("_", " ")), /*#__PURE__*/React.createElement("span", { className: value ? "pos" : "neg" }, value ? "pass" : "fail")))
        ), /*#__PURE__*/
        React.createElement("div", null, /*#__PURE__*/
        React.createElement("div", { className: "uc dim", style: { fontSize: 9, marginBottom: 6 } }, "Audit timeline"),
        (detail.audit || []).slice(0, 8).map((event) => /*#__PURE__*/React.createElement("div", { key: event.audit_id, style: { borderBottom: "1px solid var(--line)", padding: "4px 0" } }, /*#__PURE__*/React.createElement("span", { className: "mono" }, event.event_type), /*#__PURE__*/React.createElement("span", { className: "dim" }, " \xB7 ", event.actor || "system", " \xB7 v", event.candidate_version || "—"))),
        (!detail.audit || detail.audit.length === 0) && /*#__PURE__*/React.createElement("span", { className: "dim" }, "No audit events.")
        )
        )
        ))
        );
      })
      )
      )
      )
      ));

  }

  // ===== P2-5 · Runbooks page (Logs & Reports → Runbooks sub-tab) =====
  function RunbooksPage() {
    const [open, setOpen] = useState(null); // expanded RB code
    const rbs = NTStore.runbooks || [];
    const tone = (sev) => sev === "high" ? "neg" : sev === "med" ? "warn" : "info";
    if (!rbs.length) {
      return /*#__PURE__*/React.createElement("div", { className: "dim", style: { padding: 20 } }, "No runbooks loaded.");
    }
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "sect", style: { marginTop: 0 } }, "On-call runbooks ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, fontSize: 11, marginLeft: 8, textTransform: "none", letterSpacing: 0 } }, rbs.length, " playbooks \xB7 click to expand")), /*#__PURE__*/
    React.createElement("div", { style: { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: 10 } },
    rbs.map((rb) => {
      const isOpen = open === rb.code;
      return (/*#__PURE__*/
        React.createElement("div", { key: rb.code,
          style: { border: "1px solid var(--line)", background: "var(--bg-2)", padding: "12px 14px", cursor: "pointer" },
          onClick: () => setOpen(isOpen ? null : rb.code) }, /*#__PURE__*/
        React.createElement("div", { style: { display: "flex", alignItems: "baseline", gap: 8 } }, /*#__PURE__*/
        React.createElement("span", { className: "mono", style: { fontSize: 11, fontWeight: 600, color: "var(--text-2)" } }, rb.code), /*#__PURE__*/
        React.createElement("span", { style: { fontSize: 14, fontWeight: 500, flex: 1 } }, rb.title), /*#__PURE__*/
        React.createElement("span", { className: "chip " + tone(rb.severity), style: { fontSize: 9 } }, rb.severity.toUpperCase()), /*#__PURE__*/
        React.createElement("span", { className: "mono dim", style: { fontSize: 10 } }, rb.rto)
        ),
        isOpen && /*#__PURE__*/
        React.createElement("div", { style: { marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--line)", fontSize: 12, lineHeight: 1.6 } }, /*#__PURE__*/
        React.createElement("div", { className: "uc dim", style: { fontSize: 10, marginBottom: 4 } }, "Symptoms"), /*#__PURE__*/
        React.createElement("ul", { style: { margin: "0 0 10px 0", paddingLeft: 18 } },
        (rb.symptoms || []).map((s, i) => /*#__PURE__*/React.createElement("li", { key: i }, s))
        ), /*#__PURE__*/
        React.createElement("div", { className: "uc dim", style: { fontSize: 10, marginBottom: 4 } }, "Steps"), /*#__PURE__*/
        React.createElement("ol", { style: { margin: "0 0 10px 0", paddingLeft: 20 } },
        (rb.steps || []).map((s, i) => /*#__PURE__*/React.createElement("li", { key: i }, s))
        ),
        rb.escalate && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
        React.createElement("div", { className: "uc dim", style: { fontSize: 10, marginBottom: 4 } }, "Escalate"), /*#__PURE__*/
        React.createElement("div", { style: { color: "var(--warn)" } }, rb.escalate)
        )
        )

        ));

    })
    )
    );
  }

  // Export — V3TweaksPanel removed per INT-005 (operator decision)
  window.V3 = {
    SSEDot, CompStatesChips, SystemStatus,
    PerformanceTab, CommandsTab, MetadataTab, OrdersTab,
    DataPipelineSection, ReconPanel, OrphanPanel, IdentityRepairPanel,
    RunbooksPage,
    BellPopover, SessionChip,
    AuditLog, PositionsReport, AccountReport,
    LocksTable
  };
})();
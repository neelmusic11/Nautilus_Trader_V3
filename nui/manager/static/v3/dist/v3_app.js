// V2 App — locked IA: Portfolio · Strategy · Logs&Reports · Health
// Themes: Paper Dark · Paper Light · Sumi · Washi
const { useState, useEffect, useMemo, useRef } = React;

// INT-031: one-time migration of legacy "v2.*" localStorage keys to "v3.*".
// Runs at module-load. Idempotent — once a key is migrated, the old slot is
// removed; subsequent boots skip them entirely. Operators that downgrade
// to a pre-INT-031 build briefly lose persisted route/theme/sview, which
// is acceptable for a 6-month-old codebase reaching its v3 cutover.
(function _ls_migrate_v2_to_v3() {
  try {
    var renames = { "v2.theme": "v3.theme", "v2.route": "v3.route", "v2.sview": "v3.sview" };
    for (var oldK in renames) {
      var newK = renames[oldK];
      if (localStorage.getItem(newK) == null) {
        var v = localStorage.getItem(oldK);
        if (v != null) localStorage.setItem(newK, v);
      }
      localStorage.removeItem(oldK);
    }
  } catch (_e) {}
})();

// ===== Icons (inline) =====
const ic = (p, size = 14) => /*#__PURE__*/React.createElement("svg", { width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: "1.6", strokeLinecap: "round", strokeLinejoin: "round" }, p);
const I = {
  search: /*#__PURE__*/React.createElement(React.Fragment, null, ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("circle", { cx: "11", cy: "11", r: "8" }), /*#__PURE__*/React.createElement("path", { d: "M21 21l-4.3-4.3" })))),
  bell: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("path", { d: "M6 8a6 6 0 0112 0c0 7 3 9 3 9H3s3-2 3-9" }), /*#__PURE__*/React.createElement("path", { d: "M10 21a2 2 0 004 0" }))),
  chev: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("path", { d: "M9 18l6-6-6-6" }))),
  chevL: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("path", { d: "M15 18l-6-6 6-6" }))),
  up: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("path", { d: "M12 19V5M5 12l7-7 7 7" }))),
  down: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("path", { d: "M12 5v14M5 12l7 7 7-7" }))),
  play: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("path", { d: "M8 5v14l11-7z" }))),
  pause: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("rect", { x: "6", y: "5", width: "4", height: "14" }), /*#__PURE__*/React.createElement("rect", { x: "14", y: "5", width: "4", height: "14" }))),
  stop: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("rect", { x: "6", y: "6", width: "12", height: "12", rx: "1" }))),
  skull: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("circle", { cx: "12", cy: "9", r: "7" }), /*#__PURE__*/React.createElement("circle", { cx: "9", cy: "9", r: "1" }), /*#__PURE__*/React.createElement("circle", { cx: "15", cy: "9", r: "1" }), /*#__PURE__*/React.createElement("path", { d: "M9 17l1 3M15 17l-1 3" }))),
  ref: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("path", { d: "M21 12a9 9 0 11-3-6.7L21 8" }), /*#__PURE__*/React.createElement("path", { d: "M21 3v5h-5" }))),
  dot: ic(/*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("circle", { cx: "12", cy: "12", r: "10" })))
};

// ===== Simple live clock =====
function Clock() {
  const [t, setT] = useState(Date.now());
  useEffect(() => {const id = setInterval(() => setT(Date.now()), 1000);return () => clearInterval(id);}, []);
  return /*#__PURE__*/React.createElement("span", { className: "mono dim", style: { fontSize: 11, letterSpacing: .05 + "em" } }, $fmt.clock(t), " UTC");
}

// ===== Spark =====
function Spark({ values, w = 100, h = 22, color }) {
  if (!values || !values.length) return null;
  const d = $sparkPath(values, w, h);
  return /*#__PURE__*/React.createElement("svg", { width: w, height: h, style: { color: color || "var(--text-2)", display: "block" } }, /*#__PURE__*/React.createElement("path", { d: d, fill: "none", stroke: "currentColor", strokeWidth: "1.3", strokeLinecap: "round" }));
}

// ===== Confirm dialog =====
// Supports optional `inputs: [{key,kind,label,...}]` — kinds: "slider-pct", "radio", "number", "text"
// Inputs feed the confirmation; computed values are merged back into `action` on confirm.
function ConfirmDialog({ action, onConfirm, onCancel }) {
  const [typed, setTyped] = useState("");
  // Init input values from defaults
  const [vals, setVals] = useState(() => {
    const o = {};(action && action.inputs || []).forEach((inp) => {o[inp.key] = inp.default;});
    return o;
  });
  useEffect(() => {
    if (!action) return;
    const o = {};(action.inputs || []).forEach((inp) => {o[inp.key] = inp.default;});
    setVals(o);setTyped("");
  }, [action]);
  if (!action) return null;
  const needs = action.severity === "high";
  const word = action.confirmWord || "CONFIRM";
  // Order-type gate: if a radio named 'orderType' has value 'limit', require a limitPrice number input to exist
  const missingLimit = (action.inputs || []).some((inp) =>
  inp.kind === "number" && inp.key === "limitPrice" && vals.orderType === "limit" && (vals.limitPrice == null || vals.limitPrice === "" || isNaN(+vals.limitPrice))
  );
  const missingRequired = (action.inputs || []).some((inp) => {
    if (!inp.required) return false;
    const value = vals[inp.key];
    if (typeof value !== "string" || value.trim() === "") return true;
    return inp.pattern && !new RegExp(inp.pattern).test(value);
  });
  const disabled = needs && typed.trim().toUpperCase() !== word || missingLimit || missingRequired;
  const setV = (k, v) => setVals((p) => ({ ...p, [k]: v }));
  return (/*#__PURE__*/
    React.createElement("div", { style: { position: "fixed", inset: 0, background: "rgba(0,0,0,0.55)", zIndex: 300, display: "grid", placeItems: "center", padding: 16 }, onClick: onCancel }, /*#__PURE__*/
    React.createElement("div", { style: { maxWidth: 480, width: "100%", background: "var(--bg-2)", border: "1px solid var(--line)", borderRadius: "var(--radius)" }, onClick: (e) => e.stopPropagation() }, /*#__PURE__*/
    React.createElement("div", { style: { padding: "14px 18px", borderBottom: "1px solid var(--line)", display: "flex", alignItems: "center", justifyContent: "space-between" } }, /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/
    React.createElement("div", { style: { fontWeight: 600, fontSize: 13 } }, action.title), /*#__PURE__*/
    React.createElement("div", { className: "dim", style: { fontSize: 12, marginTop: 2 } }, action.scope)
    ), /*#__PURE__*/
    React.createElement("span", { className: "chip " + (action.severity === "high" ? "neg" : action.severity === "med" ? "warn" : "info") }, (action.severity || "low").toUpperCase())
    ), /*#__PURE__*/
    React.createElement("div", { style: { padding: 18 } }, /*#__PURE__*/
    React.createElement("div", { style: { fontSize: 13, marginBottom: 12, lineHeight: 1.5 } }, action.description),

    (action.inputs || []).map((inp) => {
      if (inp.kind === "slider-pct") {
        const v = vals[inp.key];
        const preview = inp.preview ? inp.preview(v, vals) : null;
        return (/*#__PURE__*/
          React.createElement("div", { key: inp.key, style: { padding: 12, background: "var(--bg-3)", border: "1px solid var(--line)", marginBottom: 10 } }, /*#__PURE__*/
          React.createElement("div", { style: { display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 8 } }, /*#__PURE__*/
          React.createElement("div", { className: "uc dim", style: { fontSize: 10 } }, inp.label), /*#__PURE__*/
          React.createElement("div", { className: "mono", style: { fontWeight: 600, fontSize: 14 } }, v, "%")
          ), /*#__PURE__*/
          React.createElement("input", { type: "range", min: inp.min || 5, max: inp.max || 100, step: inp.step || 5, value: v,
            onChange: (e) => setV(inp.key, +e.target.value),
            style: { width: "100%", accentColor: "var(--text)" } }), /*#__PURE__*/
          React.createElement("div", { className: "dim mono", style: { display: "flex", justifyContent: "space-between", fontSize: 10, marginTop: 4 } }, /*#__PURE__*/
          React.createElement("span", null, inp.min || 5, "%"), /*#__PURE__*/React.createElement("span", null, inp.max || 100, "%")
          ),
          preview && /*#__PURE__*/React.createElement("div", { className: "mono", style: { fontSize: 11, marginTop: 8, paddingTop: 8, borderTop: "1px dashed var(--line)", color: "var(--text-2)" } },
          preview
          ),
          inp.quickPicks && /*#__PURE__*/React.createElement("div", { style: { display: "flex", gap: 6, marginTop: 8, flexWrap: "wrap" } },
          inp.quickPicks.map((p) => /*#__PURE__*/
          React.createElement("button", { key: p, className: "ibtn " + (v === p ? "on" : ""), style: { fontSize: 10, padding: "3px 8px" }, onClick: () => setV(inp.key, p) }, p, "%")
          )
          )
          ));

      }
      if (inp.kind === "radio") {
        const v = vals[inp.key];
        return (/*#__PURE__*/
          React.createElement("div", { key: inp.key, style: { padding: 12, background: "var(--bg-3)", border: "1px solid var(--line)", marginBottom: 10 } }, /*#__PURE__*/
          React.createElement("div", { className: "uc dim mb", style: { fontSize: 10 } }, inp.label), /*#__PURE__*/
          React.createElement("div", { style: { display: "flex", gap: 6, flexWrap: "wrap" } },
          inp.options.map((o) => /*#__PURE__*/
          React.createElement("button", { key: o.value, className: "ibtn " + (v === o.value ? "on" : ""),
            style: { fontSize: 11, padding: "5px 10px", flex: "1 1 auto" },
            onClick: () => setV(inp.key, o.value) },
          o.label
          )
          )
          ),
          inp.hint && /*#__PURE__*/React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 6 } },
          typeof inp.hint === "function" ? inp.hint(v, vals) : inp.hint
          )
          ));

      }
      if (inp.kind === "number") {
        const show = inp.showIf ? inp.showIf(vals) : true;
        if (!show) return null;
        const v = vals[inp.key];
        return (/*#__PURE__*/
          React.createElement("div", { key: inp.key, style: { padding: 12, background: "var(--bg-3)", border: "1px solid var(--line)", marginBottom: 10 } }, /*#__PURE__*/
          React.createElement("div", { className: "uc dim mb", style: { fontSize: 10 } }, inp.label), /*#__PURE__*/
          React.createElement("input", { className: "input", type: "number", step: inp.step || 0.01,
            value: v == null ? "" : v, placeholder: inp.placeholder || "",
            onChange: (e) => setV(inp.key, e.target.value === "" ? null : +e.target.value),
            style: { width: "100%", fontFamily: "var(--font-mono)" } }),
          inp.hint && /*#__PURE__*/React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 6 } },
          typeof inp.hint === "function" ? inp.hint(v, vals) : inp.hint
          )
          ));

      }
      if (inp.kind === "text") {
        const v = vals[inp.key];
        return (/*#__PURE__*/
          React.createElement("div", { key: inp.key, style: { padding: 12, background: "var(--bg-3)", border: "1px solid var(--line)", marginBottom: 10 } }, /*#__PURE__*/
          React.createElement("div", { className: "uc dim mb", style: { fontSize: 10 } }, inp.label), /*#__PURE__*/
          React.createElement("input", { className: "input", type: "text", value: v == null ? "" : v,
            "data-testid": inp.testId || undefined,
            placeholder: inp.placeholder || "",
            onChange: (e) => setV(inp.key, e.target.value),
            style: { width: "100%", fontFamily: inp.mono === false ? "inherit" : "var(--font-mono)" } }),
          inp.hint && /*#__PURE__*/React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 6 } },
          typeof inp.hint === "function" ? inp.hint(v, vals) : inp.hint
          )
          ));

      }
      return null;
    }),

    action.effects && /*#__PURE__*/React.createElement("div", { style: { padding: 12, background: "var(--bg-3)", border: "1px solid var(--line)", marginBottom: 12, fontSize: 12 } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim mb" }, "This will"),
    (typeof action.effects === "function" ? action.effects(vals) : action.effects).map((e, i) => /*#__PURE__*/React.createElement("div", { key: i, style: { padding: "2px 0" } }, "\xB7 ", e))
    ),

    needs && /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/
    React.createElement("div", { className: "uc dim mb" }, "Type ", /*#__PURE__*/React.createElement("span", { className: "mono", style: { color: "var(--text)" } }, word), " to enable"), /*#__PURE__*/
    React.createElement("input", { className: "input", style: { width: "100%" }, value: typed, onChange: (e) => setTyped(e.target.value), placeholder: word, autoFocus: true })
    ), /*#__PURE__*/

    React.createElement("div", { style: { display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 16 } }, /*#__PURE__*/
    React.createElement("button", { className: "btn ghost", onClick: onCancel }, "Cancel"), /*#__PURE__*/
    React.createElement("button", { className: "btn " + (action.severity === "high" ? "danger" : "primary"), disabled: disabled, onClick: () => onConfirm({ ...action, values: vals }) }, action.confirmLabel || "Confirm")
    ), /*#__PURE__*/
    React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 10 } }, "Action is logged to the audit trail with operator + timestamp.")
    )
    )
    ));

}

// ===== Status helpers =====
const statusLabel = (s) => ({
  running: "Running",
  stopped_entries: "Entries paused",
  paper: "Dry-run",
  stopped: "Stopped",
  error: "Error"
})[s] || s;
const statusClass = (s) => ({
  running: "running", stopped_entries: "paused", paper: "paper",
  stopped: "stopped", error: "error"
})[s] || "stopped";

// ===== Heartbeat staleness indicator =====
// INT-021: thresholds shared with Portfolio header chip via helpers.js
function Heartbeat({ ageS, compact = false }) {
  if (ageS == null) return null;
  const cls = window.classifyHb ? window.classifyHb(ageS) : ageS < 30 ? "green" : ageS < 60 ? "amber" : "red";
  const tone = cls === "green" ? "pos" : cls === "amber" ? "warn" : "neg";
  const label = ageS < 60 ? `${ageS}s` : ageS < 3600 ? `${Math.round(ageS / 60)}m` : `${Math.round(ageS / 3600)}h`;
  const T = window.HB_THRESHOLDS || { green: 30, amber: 60 };
  return (/*#__PURE__*/
    React.createElement("span", { className: "hb " + tone, title: "Last heartbeat " + ageS + "s ago · green <" + T.green + "s · amber " + T.green + "-" + T.amber + "s · red >" + T.amber + "s" }, /*#__PURE__*/
    React.createElement("span", { className: "s-dot " + (tone === "pos" ? "running" : tone === "warn" ? "paused" : "error"), style: { width: 6, height: 6 } }),
    !compact && /*#__PURE__*/React.createElement("span", { style: { fontFamily: "var(--font-mono)", fontSize: 11 } }, "hb ", label)
    ));

}

// ===== Reconciliation state chip =====
const RECON_STATES = {
  clean: { cls: "pos", label: "RECON CLEAN", tip: "All legs confirmed vs exchange state" },
  pending: { cls: "warn", label: "RECON PENDING", tip: "Reconciliation cycle in progress" },
  drift: { cls: "warn", label: "RECON DRIFT", tip: "Minor size drift detected · within tolerance" },
  conflict: { cls: "neg", label: "RECON CONFLICT", tip: "Exchange state differs from PG · manual review needed" }
};
// INT-022: when state is null/undefined we return null → no chip rendered.
// The OLD default-to-clean produced "CLEAN · 0 ok / 0 pend / last 0s ago"
// for strategies that had never reconciled, which is misleading.
function ReconChip({ state, detail, compact = false }) {
  if (!state) {
    return (/*#__PURE__*/
      React.createElement("span", { className: "chip", title: detail || "Reconciliation has not reported yet", style: { fontSize: 10, whiteSpace: "nowrap", opacity: 0.6 } },
      compact ? "RECON —" : "RECON · awaiting"
      ));

  }
  const r = RECON_STATES[state] || RECON_STATES.clean;
  return (/*#__PURE__*/
    React.createElement("span", { className: "chip " + r.cls, title: detail || r.tip, style: { fontSize: 10, whiteSpace: "nowrap" } },
    compact ? r.label.replace("RECON ", "") : r.label
    ));

}

// ===== Stable sortable table headers =====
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

function sortRows(rows, sort, getters) {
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

function useTableSort(defaultKey, defaultDir) {
  const [sort, setSort] = React.useState({ key: defaultKey, dir: defaultDir || "asc" });
  const onSort = React.useCallback(function (key) {
    setSort(function (prev) {
      if (prev.key !== key) return { key: key, dir: "asc" };
      return { key: key, dir: prev.dir === "asc" ? "desc" : "asc" };
    });
  }, []);
  return [sort, onSort];
}

function SortHeader({ id, label, sort, onSort, className, title }) {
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

window.NUITableSort = { SortHeader, sortRows, useTableSort };


// ===== Topbar =====
function TopbarPortfolioPnl({ setRoute }) {
  const pnl = NTStore.portfolioPnl || {};
  const points = Array.isArray(pnl.points) ? pnl.points : [];
  const summary = pnl.summary || {};
  const coverageIncomplete = points.some((p) => p && (p.pnl_unknown || p.coverage_degraded || ((p.coverage || {}).unknown || 0) > 0));
  const values = coverageIncomplete ? [] : points.map((p) => Number.isFinite(Number(p.cumulative_pnl)) ? Number(p.cumulative_pnl) : null).filter((v) => v != null);
  const total = coverageIncomplete ? null : Number.isFinite(+summary.total_realized_pnl) ?
  +summary.total_realized_pnl :
  values.length ? values[values.length - 1] : 0;
  const tone = total == null ? "var(--warn)" : total >= 0 ? "var(--pos)" : "var(--neg)";
  return (/*#__PURE__*/
    React.createElement("button", {
      className: "ibtn v2-hide-md",
      title: coverageIncomplete ? "Open portfolio realized PnL graph — closed PnL coverage is incomplete; unknown is not zero" : "Open portfolio realized PnL graph",
      onClick: () => setRoute("portfolio-pnl"),
      style: { height: 30, padding: "0 9px", display: "inline-flex", alignItems: "center", gap: 8, borderColor: "var(--line-2)" } }, /*#__PURE__*/

    React.createElement("span", { className: "uc dim", style: { fontSize: 9, letterSpacing: "0.08em" } }, "Realized"), /*#__PURE__*/
    React.createElement("span", { className: "mono tnum", style: { fontSize: 11, color: tone } }, coverageIncomplete ? "Unknown / incomplete" : $fmt.signedUsd(total, 0)), /*#__PURE__*/
    React.createElement("span", { style: { width: 64, color: tone } },
    coverageIncomplete ? "!" : /*#__PURE__*/
    React.createElement(Spark, { values: values, w: 64, h: 16 })

    )
    ));

}

function Topbar({ route, setRoute, theme, setTheme, killArmed, onKill, onDisarm, onFlat, onNotif, mobileNav, setMobileNav, unreadCount }) {
  const tabs = [
  { id: "portfolio", label: "Portfolio" },
  { id: "logs", label: "Logs & Reports" },
  { id: "health", label: "Health" }];

  const root = route.split(":")[0];
  const isStrategy = root === "strategy";
  const isPortfolioChild = isStrategy || root === "portfolio-pnl";
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("header", { className: "v2-topbar" }, /*#__PURE__*/
  React.createElement("button", { className: "ibtn v2-mobile-only", onClick: () => setMobileNav((v) => !v), style: { height: 30, padding: "0 8px" }, "aria-label": "Menu" }, "\u2261"), /*#__PURE__*/
  React.createElement("div", { className: "brand" }, /*#__PURE__*/
  React.createElement("div", { className: "brand-glyph" }, "N"), /*#__PURE__*/
  React.createElement("div", { style: { fontSize: 13, fontWeight: 600, letterSpacing: "-0.01em" }, className: "v2-hide-sm" }, "Nautilus")
  ), /*#__PURE__*/
  React.createElement("div", { className: "v2-nav v2-hide-md", style: { marginLeft: 20 } },
  tabs.map((t) => /*#__PURE__*/
  React.createElement("a", { key: t.id, className: root === t.id || t.id === "portfolio" && isPortfolioChild ? "active" : "", onClick: () => setRoute(t.id) }, t.label)
  )
  ), /*#__PURE__*/
  React.createElement("div", { style: { flex: 1 } }), /*#__PURE__*/
  React.createElement(TopbarPortfolioPnl, { setRoute: setRoute }), /*#__PURE__*/
  React.createElement("span", { className: "v2-hide-md" }, /*#__PURE__*/React.createElement(V3.SystemStatus, null)), /*#__PURE__*/
  React.createElement("span", { className: "v2-hide-md" }, /*#__PURE__*/React.createElement(Clock, null)), /*#__PURE__*/
  React.createElement("span", { className: "v2-hide-md" }, /*#__PURE__*/React.createElement(V3.SessionChip, null)), /*#__PURE__*/
  React.createElement(ThemeMenu, { theme: theme, setTheme: setTheme }), /*#__PURE__*/
  React.createElement("button", { className: "ibtn neg", title: "Kill switch", onClick: onKill, style: { height: 30, padding: "0 10px" } }, "Kill all"), /*#__PURE__*/
  React.createElement("span", { className: "bell-wrap" }, /*#__PURE__*/
  React.createElement("button", { className: "btn ghost sm", onClick: onNotif, style: { position: "relative" }, title: unreadCount + " unread" },
  I.bell,
  unreadCount > 0 && /*#__PURE__*/React.createElement("span", { className: "bell-badge" }, unreadCount)
  )
  )
  ), /*#__PURE__*/
  React.createElement(AlertBanner, { onNotif: onNotif }),
  killArmed && /*#__PURE__*/
  React.createElement("div", { className: "kill-banner", role: "alert", "aria-live": "assertive" }, /*#__PURE__*/
  React.createElement("span", { className: "pill" }, "KILL ARMED"), /*#__PURE__*/
  React.createElement("span", null, "All entries paused across ", (NTStore.strategies || []).length, " strategies. Open positions retained. Flat-now requires second confirmation."), /*#__PURE__*/
  React.createElement("span", { style: { flex: 1 } }), /*#__PURE__*/
  React.createElement("button", { className: "btn sm ghost", onClick: onDisarm }, "Disarm"), /*#__PURE__*/
  React.createElement("button", { className: "btn sm danger", onClick: onFlat }, "Flat now")
  ),

  mobileNav && /*#__PURE__*/
  React.createElement("nav", { className: "v2-mobile-nav", onClick: () => setMobileNav(false) },
  tabs.map((t) => /*#__PURE__*/
  React.createElement("a", { key: t.id, className: root === t.id || t.id === "portfolio" && isPortfolioChild ? "active" : "", onClick: () => setRoute(t.id) }, t.label)
  )
  )

  );
}

// ===== Alert banner (sticky under topbar, all pages) =====
function AlertBanner({ onNotif }) {
  const [idx, setIdx] = useState(0);
  const [dismissed, setDismissed] = useState(false);
  const alerts = NTStore.alerts;
  useEffect(() => {
    if (dismissed || !alerts.length) return;
    const id = setInterval(() => setIdx((i) => (i + 1) % alerts.length), 6000);
    return () => clearInterval(id);
  }, [dismissed, alerts.length]);
  if (dismissed || !alerts.length) return null;
  const safeIdx = (Number.isFinite(idx) ? idx : 0) % alerts.length;
  const a = alerts[safeIdx];
  return (/*#__PURE__*/
    React.createElement("div", { className: "alert-banner " + a.level, role: "status", "aria-live": "polite" }, /*#__PURE__*/
    React.createElement("span", { className: "chip " + (a.level === "warn" ? "warn" : "info"), style: { fontSize: 10 } }, a.level.toUpperCase()),
    a.strat && /*#__PURE__*/React.createElement("span", { className: "mono", style: { fontSize: 11, color: "var(--text-2)" } }, a.strat), /*#__PURE__*/
    React.createElement("span", { style: { fontSize: 12.5, fontWeight: 500 } }, a.title), /*#__PURE__*/
    React.createElement("span", { className: "dim v2-hide-sm", style: { fontSize: 12 } }, "\xB7 ", a.body), /*#__PURE__*/
    React.createElement("span", { className: "mono dim v2-hide-sm", style: { fontSize: 11, marginLeft: "auto" } }, $fmt.ago(a.t)), /*#__PURE__*/
    React.createElement("span", { className: "v2-hide-md", style: { display: "flex", gap: 4, alignItems: "center" } },
    alerts.map((_, i) => /*#__PURE__*/React.createElement("span", { key: i, className: "dot-pg " + (i === safeIdx ? "on" : ""), onClick: () => setIdx(i) }))
    ), /*#__PURE__*/
    React.createElement("button", { className: "ibtn", style: { height: 24, padding: "0 8px", fontSize: 10 }, onClick: onNotif }, "View all \xB7 ", alerts.length), /*#__PURE__*/
    React.createElement("button", { className: "ibtn", style: { height: 24, padding: "0 6px", fontSize: 12, border: "none" }, onClick: () => setDismissed(true), title: "Dismiss" }, "\xD7")
    ));

}

// ===== Theme menu (item 49: cut to 3 — sakura-dusk, paper, paper-black) =====
// Operator dropped the rest 2026-04-26: maintenance overhead + bg issues
// on the half-finished light themes. The CSS for the dropped themes
// stays in styles.css as dead code (keeps git diff small) but isn't
// reachable from the picker. Stale localStorage values get coerced to
// paper-dark on next mount via the THEMES_VALID guard below.
const THEMES = [
{ group: "Themes", items: [
  { id: "paper-dark", label: "Paper Black", tone: "dark", sub: "editorial dark" },
  { id: "paper", label: "Paper", tone: "light", sub: "editorial light" },
  { id: "sakura", label: "Sakura Dusk", tone: "dark", sub: "charcoal · muted pink" }]
}];

const THEMES_VALID = new Set(THEMES.flatMap((g) => g.items.map((t) => t.id)));
function ThemeMenu({ theme, setTheme }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    const h = (e) => {if (ref.current && !ref.current.contains(e.target)) setOpen(false);};
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const all = THEMES.flatMap((g) => g.items);
  const cur = all.find((t) => t.id === theme) || all[0];
  return (/*#__PURE__*/
    React.createElement("div", { ref: ref, style: { position: "relative" } }, /*#__PURE__*/
    React.createElement("button", { className: "ibtn", onClick: () => setOpen((o) => !o), title: "Theme", style: { height: 30, padding: "0 10px", display: "inline-flex", alignItems: "center", gap: 8 } }, /*#__PURE__*/
    React.createElement("span", { style: { display: "inline-block", width: 8, height: 8, background: "var(--accent)", border: "1px solid var(--line-2)" } }), /*#__PURE__*/
    React.createElement("span", null, cur.label), /*#__PURE__*/
    React.createElement("span", { style: { opacity: .5, fontSize: 10 } }, "\u25BE")
    ),
    open && /*#__PURE__*/
    React.createElement("div", { style: { position: "absolute", right: 0, top: "calc(100% + 6px)", width: 260, background: "var(--bg-2)", border: "1px solid var(--line)", borderRadius: "var(--radius)", boxShadow: "0 8px 32px rgba(0,0,0,0.18)", zIndex: 100, padding: 6 } },
    THEMES.map((g) => /*#__PURE__*/
    React.createElement("div", { key: g.group, style: { padding: "6px 4px" } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim", style: { fontSize: 10, padding: "4px 10px 6px", letterSpacing: "0.1em" } }, g.group),
    g.items.map((t) => {
      const active = t.id === theme;
      return (/*#__PURE__*/
        React.createElement("button", { key: t.id, onClick: () => {setTheme(t.id);setOpen(false);}, style: { display: "flex", alignItems: "center", gap: 10, width: "100%", padding: "7px 10px", background: active ? "var(--bg-3)" : "transparent", border: "1px solid " + (active ? "var(--line-2)" : "transparent"), color: "var(--text)", cursor: "pointer", textAlign: "left", borderRadius: "var(--radius-sm)", marginBottom: 2 } }, /*#__PURE__*/
        React.createElement("span", { style: { display: "inline-block", width: 16, height: 16, background: t.tone === "dark" ? "#1a1a1a" : "#f0eee6", border: "1px solid var(--line-2)", flexShrink: 0, position: "relative" } }, /*#__PURE__*/
        React.createElement("span", { style: { position: "absolute", inset: 3, background: t.id === "kintsugi" ? "#c99a3a" : t.id === "sakura" ? "#d99eaf" : t.id === "aizome" ? "#d9a73c" : t.id === "shoji" ? "#8a5a2b" : t.id === "washi" ? "#8a6a2a" : t.id === "sumi" ? "#b89a6a" : t.id === "paper" ? "#2a2a2a" : "#cfa766" } })
        ), /*#__PURE__*/
        React.createElement("span", { style: { flex: 1 } }, /*#__PURE__*/
        React.createElement("div", { style: { fontSize: 12, fontWeight: active ? 600 : 500 } }, t.label),
        t.sub && /*#__PURE__*/React.createElement("div", { className: "dim", style: { fontSize: 10, marginTop: 1 } }, t.sub)
        ),
        active && /*#__PURE__*/React.createElement("span", { style: { fontSize: 11, color: "var(--accent)" } }, "\u25CF")
        ));

    })
    )
    )
    )

    ));

}

// ===== BTC regime panel (4-state classifier) =====
function BtcRegimePanel() {
  const r = NTStore.regime;
  const states = [
  { id: "A", label: "Bull + Stable", long: "1.0×", short: "1.0×", desc: "BTC > SMA200 · vol ≤ thr" },
  { id: "B", label: "Bull + Vol", long: "0.5×", short: "0.5×", desc: "BTC > SMA200 · vol > thr" },
  { id: "C", label: "Bear + Stable", long: "0.3×", short: "0.8×", desc: "BTC ≤ SMA200 · vol ≤ thr" },
  { id: "D", label: "Bear + Vol", long: "0.0×", short: "1.2×", desc: "BTC ≤ SMA200 · vol > thr" }];

  const trendPct = r.btcSma200 > 0 ? (r.btcPrice - r.btcSma200) / r.btcSma200 * 100 : null;
  return (/*#__PURE__*/
    React.createElement("div", { className: "sect", style: { marginTop: 20 } }, /*#__PURE__*/
    React.createElement("div", { style: { display: "flex", alignItems: "baseline", justifyContent: "space-between", flexWrap: "wrap", gap: 8 } }, /*#__PURE__*/
    React.createElement("div", null, "BTC regime \xB7 4-state classifier ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, fontSize: 11, marginLeft: 8, textTransform: "none", letterSpacing: 0 } }, "applied to every strategy's sizing")), /*#__PURE__*/
    React.createElement("div", { className: "mono dim", style: { fontSize: 11, textTransform: "none", letterSpacing: 0 } }, "as of ", $fmt.ago(r.asOf), " \xB7 next classify in 3h 58m")
    ), /*#__PURE__*/
    React.createElement("div", { style: { display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 0, border: "1px solid var(--line)", background: "var(--bg-2)", marginTop: 2 } },
    states.map((st) => {
      const active = st.id === r.state;
      return (/*#__PURE__*/
        React.createElement("div", { key: st.id, style: { padding: "14px 16px", borderRight: "1px solid var(--line)", borderLeft: active ? "2px solid var(--accent)" : "none", marginLeft: active ? -1 : 0, background: active ? "var(--bg-3)" : "transparent", position: "relative" } }, /*#__PURE__*/
        React.createElement("div", { style: { display: "flex", alignItems: "center", gap: 8, marginBottom: 6 } }, /*#__PURE__*/
        React.createElement("span", { className: "mono", style: { fontSize: 11, fontWeight: 600, padding: "2px 6px", background: active ? "var(--accent)" : "var(--bg-4)", color: active ? "var(--bg)" : "var(--text-2)" } }, "STATE ", st.id),
        active && /*#__PURE__*/React.createElement("span", { className: "chip pos", style: { fontSize: 10 } }, "ACTIVE")
        ), /*#__PURE__*/
        React.createElement("div", { style: { fontFamily: "var(--font-display)", fontSize: 16, fontWeight: 500, letterSpacing: "-0.01em" } }, st.label), /*#__PURE__*/
        React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 2, fontFamily: "var(--font-mono)" } }, st.desc), /*#__PURE__*/
        React.createElement("div", { style: { display: "flex", gap: 14, marginTop: 10, fontSize: 11, fontFamily: "var(--font-mono)" } }, /*#__PURE__*/
        React.createElement("span", null, /*#__PURE__*/React.createElement("span", { className: "dim" }, "long"), " ", /*#__PURE__*/React.createElement("span", { style: { color: active ? "var(--pos)" : "var(--text-2)" } }, st.long)), /*#__PURE__*/
        React.createElement("span", null, /*#__PURE__*/React.createElement("span", { className: "dim" }, "short"), " ", /*#__PURE__*/React.createElement("span", { style: { color: active ? "var(--neg)" : "var(--text-2)" } }, st.short))
        )
        ));

    })
    ), /*#__PURE__*/
    React.createElement("div", { style: { display: "grid", gridTemplateColumns: "repeat(5, 1fr)", gap: 0, border: "1px solid var(--line)", borderTop: "none", background: "var(--bg-2)" } }, /*#__PURE__*/
    React.createElement("div", { style: { padding: "10px 16px", borderRight: "1px solid var(--line)" } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim", style: { fontSize: 10 } }, "BTC price"), /*#__PURE__*/
    React.createElement("div", { className: "mono", style: { fontSize: 14, fontWeight: 500, marginTop: 2 } }, $fmt.usd(r.btcPrice, 2))
    ), /*#__PURE__*/
    React.createElement("div", { style: { padding: "10px 16px", borderRight: "1px solid var(--line)" } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim", style: { fontSize: 10 } }, "BTC vs SMA200"), /*#__PURE__*/
    React.createElement("div", { className: "mono", style: { fontSize: 14, fontWeight: 500, marginTop: 2, color: trendPct === null ? "var(--text-2)" : trendPct >= 0 ? "var(--pos)" : "var(--neg)" } }, trendPct === null ? "—" : (trendPct >= 0 ? "+" : "") + trendPct.toFixed(2) + "%")
    ), /*#__PURE__*/
    React.createElement("div", { style: { padding: "10px 16px", borderRight: "1px solid var(--line)" } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim", style: { fontSize: 10 } }, "ATR rank"), /*#__PURE__*/
    React.createElement("div", { className: "mono", style: { fontSize: 14, fontWeight: 500, marginTop: 2 } }, (r.atrRank * 100).toFixed(0), "% ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 11 } }, "\xB7 thr ", (r.volThreshold * 100).toFixed(0), "%"))
    ), /*#__PURE__*/
    React.createElement("div", { style: { padding: "10px 16px", borderRight: "1px solid var(--line)" } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim", style: { fontSize: 10 } }, "Multipliers"), /*#__PURE__*/
    React.createElement("div", { className: "mono", style: { fontSize: 14, fontWeight: 500, marginTop: 2 } }, /*#__PURE__*/React.createElement("span", { style: { color: "var(--pos)" } }, r.longMult.toFixed(1), "\xD7"), " ", /*#__PURE__*/React.createElement("span", { className: "dim" }, "long"), " \xB7 ", /*#__PURE__*/React.createElement("span", { style: { color: "var(--neg)" } }, r.shortMult.toFixed(1), "\xD7"), " ", /*#__PURE__*/React.createElement("span", { className: "dim" }, "short"))
    ), /*#__PURE__*/
    React.createElement("div", { style: { padding: "10px 16px" } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim", style: { fontSize: 10 } }, "Recent history \xB7 ", r.history.length, " cycle", r.history.length === 1 ? "" : "s"), /*#__PURE__*/
    React.createElement("div", { style: { display: "flex", gap: 2, marginTop: 4 } },
    r.history.map((h, i) => {
      const c = h.state === "A" ? "var(--pos)" : h.state === "B" ? "var(--warn)" : h.state === "C" ? "var(--info)" : "var(--neg)";
      return /*#__PURE__*/React.createElement("span", { key: i, title: "cycle " + h.t + " · " + h.state, style: { display: "inline-block", width: 10, height: 18, background: c, opacity: 0.85 } });
    })
    )
    )
    )
    ));

}

// ===== Aggregate KPI strip =====
function MarketTickerBillboard() {
  const tickers = NTStore.ticker || [];
  const lookup = (root) => tickers.find((t) => String(t.sym || "").toUpperCase() === root) || {};
  const btcQuote = lookup("BTC");
  const btcFallback = Number((NTStore.regime || {}).btcPrice) || 0;
  const ageLabel = (q) => {
    const age = Number(q.ageS);
    if (!Number.isFinite(age)) return q.source || "—";
    if (age < 2) return "live";
    if (age < 60) return Math.round(age) + "s";
    if (age < 3600) return Math.round(age / 60) + "m";
    return Math.round(age / 3600) + "h";
  };
  const rows = [
  { label: "BTC", name: "Bitcoin", q: { ...btcQuote, px: Number(btcQuote.px) || btcFallback } },
  { label: "ETH", name: "Ethereum", q: lookup("ETH") },
  { label: "SOL", name: "Solana", q: lookup("SOL") }];

  return (/*#__PURE__*/
    React.createElement("div", { style: { display: "grid", gridTemplateColumns: "repeat(3, minmax(180px, 1fr))", gap: 0, border: "1px solid var(--line)", borderBottom: "none", background: "var(--bg-2)", overflowX: "auto" } },
    rows.map((r, i) => {
      const px = Number(r.q.px) || 0;
      const dPct = Number(r.q.dPct) || 0;
      const stale = r.q.stale === true;
      const src = String(r.q.source || "market");
      return (/*#__PURE__*/
        React.createElement("div", { key: r.label, title: r.name + " quote · " + src + " · " + ageLabel(r.q), style: { padding: "10px 18px", borderRight: i < rows.length - 1 ? "1px solid var(--line)" : "none", display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 14, minWidth: 180 } }, /*#__PURE__*/
        React.createElement("div", { style: { display: "flex", alignItems: "baseline", gap: 8 } }, /*#__PURE__*/
        React.createElement("span", { className: "mono", style: { fontSize: 12, fontWeight: 700 } }, r.label), /*#__PURE__*/
        React.createElement("span", { className: "dim", style: { fontSize: 11 } }, r.name)
        ), /*#__PURE__*/
        React.createElement("div", { style: { textAlign: "right" } }, /*#__PURE__*/
        React.createElement("div", { className: "tnum", style: { fontFamily: "var(--font-display)", fontSize: 22, fontWeight: 500, color: stale ? "var(--warn)" : "var(--text)" } }, px > 0 ? $fmt.usd(px, 0) : "—"), /*#__PURE__*/
        React.createElement("div", { className: "mono", style: { fontSize: 11, color: dPct >= 0 ? "var(--pos)" : "var(--neg)" } }, Number.isFinite(dPct) ? $fmt.pct(dPct) : "—", " ", /*#__PURE__*/React.createElement("span", { className: "dim" }, "\xB7 ", ageLabel(r.q)))
        )
        ));

    })
    ));

}

function _capitalSummaryIsFresh(capitalSummary, nowMs = Date.now()) {
  const accounting = capitalSummary && capitalSummary.strategy_accounting;
  if (!accounting || accounting.authoritative !== true || accounting.display_ready !== true) return false;
  if (String(accounting.mode || "").toLowerCase() !== "display" ||
  String(accounting.status || "").toLowerCase() !== "available") return false;
  const projectionMs = Date.parse(accounting.projection_as_of || "");
  const maxAgeSeconds = Number(accounting.display_max_age_seconds);
  if (!Number.isFinite(projectionMs) || !Number.isInteger(maxAgeSeconds) ||
  maxAgeSeconds < 1 || maxAgeSeconds > 30) return false;
  const ageMs = nowMs - projectionMs;
  return ageMs >= -1000 && ageMs <= maxAgeSeconds * 1000;
}

function AggKpi({ compact = false }) {
  const agg = NTStore.summary;
  const hasCapitalSummary = NTStore.capitalSummary != null;
  const cap = hasCapitalSummary ? NTStore.capitalSummary : {};
  const strategyAccounting = cap.strategy_accounting || {};
  const selectedPool = strategyAccounting.pool || null;
  const selectedEpoch = strategyAccounting.epoch || null;
  const strategyCardsAvailable = _capitalSummaryIsFresh(cap) &&
  selectedEpoch && selectedEpoch.state === "ACTIVE" &&
  cap.pool_key === selectedPool.key &&
  cap.epoch_id === selectedEpoch.id &&
  String(strategyAccounting.coverage_status || "").toUpperCase() === "COMPLETE";
  const legacySummary = cap.legacy_diagnostics && cap.legacy_diagnostics.summary;
  const hasLegacySummary = legacySummary != null;
  const missingLegacySummary = hasCapitalSummary && !hasLegacySummary;
  // These cards remain the explicitly labelled legacy diagnostic surface.
  // Never coerce the authoritative strategy projection's Decimal strings to
  // Number; the exact wallet table below owns that display.
  const diagnosticCap = hasLegacySummary ? legacySummary : {};
  const diagnosticNum = (k) => diagnosticCap[k] != null && Number.isFinite(Number(diagnosticCap[k])) ? Number(diagnosticCap[k]) : null;
  const capNum = (k) => strategyCardsAvailable && cap[k] != null && Number.isFinite(Number(cap[k])) ? Number(cap[k]) : null;
  const signedMoneyOrDash = (value) => value == null ? "—" : $fmt.signedUsd(value, 0);
  const moneyOrDash = (value) => value == null ? "—" : $fmt.usd(value, 0);
  const capUnreal = capNum("unrealized_pnl");
  const capReal = capNum("realized_pnl");
  const capPnl7d = capNum("pnl_7d");
  const capNet = capNum("net_pnl");
  const candidateUnreal = capUnreal;
  const candidateReal = capReal;
  const candidatePnl7d = capPnl7d;
  const candidateNetPnl = capNet;
  const coverage = diagnosticCap.coverage || {};
  const coverageCountOrNull = (value) => {
    if (typeof value !== "number" && typeof value !== "string") return null;
    if (typeof value === "string" && !value.trim()) return null;
    const parsed = Number(value);
    return Number.isSafeInteger(parsed) && parsed >= 0 ? parsed : null;
  };
  const closedTotal = coverageCountOrNull(coverage.closed_total);
  const closedVerified = coverageCountOrNull(coverage.closed_verified);
  const closedUnknown = coverageCountOrNull(coverage.closed_unknown);
  const pnl7dUnknown = coverageCountOrNull(coverage.pnl_7d_unknown);
  const coverageCountsUnknown = [closedTotal, closedVerified, closedUnknown, pnl7dUnknown].some((value) => value == null);
  const coverageText = closedTotal == null || closedVerified == null ?
  "Closed PnL coverage unavailable" :
  `Closed PnL coverage ${closedVerified}/${closedTotal} verified/total`;
  const unknownText = closedUnknown == null ? "Unknown closed count unavailable" : `${closedUnknown} unknown closed`;
  const pnl7dUnknownText = pnl7dUnknown == null ? "Rolling 7d unknown count unavailable" : `${pnl7dUnknown} unknown in rolling 7d`;
  const diagnosticStatus = String(diagnosticCap.status || "").toLowerCase();
  const coverageStatus = String(diagnosticCap.coverage_status || "").toUpperCase();
  const attributionConflict = (diagnosticCap.consistency || {}).attribution_conflict === true;
  const unavailableReason = missingLegacySummary ?
  "Capital summary diagnostic payload is unavailable" :
  diagnosticCap.projection_unavailable_reason || null;
  const knownRealized = diagnosticNum("known_realized_pnl");
  const diagnosticUnavailable = missingLegacySummary || hasLegacySummary && (
  diagnosticStatus === "unavailable" || coverageStatus !== "COMPLETE" ||
  attributionConflict || unavailableReason != null || coverageCountsUnknown ||
  candidateReal == null || candidateUnreal == null ||
  candidatePnl7d == null || diagnosticNum("capital_deployed") == null ||
  diagnosticNum("capital_available") == null);

  const unreal = candidateUnreal;
  const real = candidateReal;
  const pnl7d = candidatePnl7d;
  const netPnl = candidateNetPnl;
  const diagnosticStatusLabel = diagnosticUnavailable ? "UNAVAILABLE" : "DEGRADED";
  const runningN = NTStore.strategies.filter((s) => s.status === "running").length;
  const openN = NTStore.positions.length;
  // CAPITAL-MODEL 2026-04-25: per-strategy capital is the slice assigned in
  // each strategy's YAML (initial_equity), NOT the Binance wallet. Multiple
  // strategies can share one wallet, so summing wallet balances across
  // strategies (the prior `acct.total` reading) inflated Total Equity by Nx.
  // Use the sum of per-strategy slices instead — that matches the operator's
  // mental model and reconciles to the wallet at the account-summary level.
  const capAllocated = capNum("allocated_capital");
  const allocatedCapital = capAllocated;
  // CAPITAL-MODEL 2026-04-26: compute Free/Used from actual position notional
  // per strategy so the three top tiles are internally consistent (Total =
  // Free + Used). Prior version mixed slice math (Total) with futures-wallet
  // truth (Free/Used), so $4,633 + $185 ≠ $7,593 — the operator caught it.
  // Per-strategy used = sum of |qty × ltp| for that strategy's open legs.
  // Per-strategy free = max(0, slice − used). Aggregated across strategies.
  const capUsed = capNum("capital_deployed");
  const capFree = capNum("capital_available");
  const allocUsed = capUsed;
  const allocFree = capFree;
  // Canonical venue values remain decimal strings. Do not derive a ratio via
  // IEEE-754; surface the exact signed margin balance instead.
  const account = NTStore.account || {};
  const walletAvailable = account.displayAuthoritative === true;
  const marginBalance = walletAvailable ? account.marginBalance : null;
  const marginTone = marginBalance != null && NTDecimal.isNegative(marginBalance) ? "var(--neg)" : "var(--text)";
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement(MarketTickerBillboard, null), /*#__PURE__*/
  React.createElement("div", { className: "dim", style: { border: "1px solid var(--line)", borderBottom: "none", background: "var(--bg-2)", padding: "5px 10px", fontSize: 10 } }, "Strategy capital and PnL cards below are a legacy journal estimate \u2014 not account authority. Binance account truth is shown in Logs & Reports \u2192 Account."

  ),
  diagnosticUnavailable && /*#__PURE__*/React.createElement("div", { "data-testid": "legacy-pnl-unavailable", style: { border: "1px solid var(--warn)", borderBottom: "none", background: "var(--bg-2)", padding: "8px 10px", fontSize: 11 } }, /*#__PURE__*/
  React.createElement("span", { className: "chip warn", style: { marginRight: 8 } }, diagnosticStatusLabel), /*#__PURE__*/
  React.createElement("span", null, unavailableReason || NTStore.capitalSummaryUnavailableReason || "Strategy-owned PnL coverage is incomplete"), /*#__PURE__*/
  React.createElement("span", { className: "dim" }, " \xB7 ", coverageText, " \xB7 ", unknownText, " \xB7 ", pnl7dUnknownText, " \xB7 Known realized subtotal ", signedMoneyOrDash(knownRealized))
  ), /*#__PURE__*/
  React.createElement("div", { className: "kpi-strip" + (compact ? " compact" : ""), style: { gridTemplateColumns: "repeat(7, minmax(118px, 1fr))", overflowX: "auto" }, "aria-live": "polite", "aria-atomic": "false" },





  (() => {
    const overLeveraged = allocUsed == null || allocatedCapital == null ? 0 : Math.max(0, allocUsed - allocatedCapital);
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/




    React.createElement("div", { className: "kpi", title: "Sum of per-strategy allocated equity from each YAML's initial_equity. This stays constant; PnL is shown in adjacent tiles." }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Allocated equity"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, moneyOrDash(allocatedCapital)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, (NTStore.strategies || []).length, " strategies \xB7 ", runningN, " running")), /*#__PURE__*/
    React.createElement("div", { className: "kpi", title: "Allocated equity available after known USDT PnL and active deployment. Reporting is USDT only · no conversion. For venue free balance, see Logs & Reports → Account." }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Allocated free"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, moneyOrDash(allocFree)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, allocFree != null && allocatedCapital > 0 ? (allocFree / allocatedCapital * 100).toFixed(0) + "% of total" : "—", " \xB7 USDT only \xB7 no conversion")), /*#__PURE__*/
    React.createElement("div", { className: "kpi", title: "Capital deployed: sum of |qty × LTP| across all open positions." }, /*#__PURE__*/
    React.createElement("div", { className: "k-l", style: { display: "flex", alignItems: "center", gap: 6 } }, "Capital deployed",

    overLeveraged > 0 && /*#__PURE__*/React.createElement("span", { className: "chip neg", style: { fontSize: 9, padding: "1px 5px", letterSpacing: "0.04em" },
      title: `Open notional exceeds allocated equity by ${$fmt.usd(overLeveraged, 0)}. One or more strategies are leveraged beyond their YAML slice — Allocated ≠ Free + In positions until rebalance.` },
    "OVER-LEV ", $fmt.usd(overLeveraged, 0))
    ), /*#__PURE__*/
    React.createElement("div", { className: "k-v tnum" }, moneyOrDash(allocUsed)), /*#__PURE__*/
    React.createElement("div", { className: "k-s" }, allocUsed != null && allocatedCapital > 0 ? (allocUsed / allocatedCapital * 100).toFixed(0) + "% of total" : "—", " \xB7 open notional")
    )
    );
  })(), /*#__PURE__*/
  React.createElement("div", { className: "kpi", title: "7d rolling PnL from closed live_trades in the last seven days. Reporting is USDT only · no conversion." }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "7d rolling PnL"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum", style: { color: pnl7d == null ? "var(--warn)" : pnl7d >= 0 ? "var(--pos)" : "var(--neg)" } }, signedMoneyOrDash(pnl7d)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "closed trades \xB7 rolling window \xB7 ", pnl7dUnknownText)), /*#__PURE__*/
  React.createElement("div", { className: "kpi", title: "Realized PnL from closed live_trades. Allocation remains unchanged by this value. " + coverageText + "; " + unknownText + ". Reporting is USDT only · no conversion." }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Realized PnL"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum", style: { color: real == null ? "var(--warn)" : real >= 0 ? "var(--pos)" : "var(--neg)" } }, signedMoneyOrDash(real)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, coverageText, " \xB7 ", unknownText)), /*#__PURE__*/
  React.createElement("div", { className: "kpi", title: "Unrealized PnL from open live_trades. Capital available includes known uPnL only. Reporting is USDT only · no conversion." }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Unrealized PnL"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum", style: { color: unreal == null ? "var(--warn)" : unreal >= 0 ? "var(--pos)" : "var(--neg)" } }, signedMoneyOrDash(unreal)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, openN, " open position", openN === 1 ? "" : "s")), /*#__PURE__*/
  React.createElement("div", { className: "kpi", title: "Exact Binance-authoritative total margin balance. For the full signed venue snapshot, see Logs & Reports → Account." }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Margin balance"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum", style: { color: marginTone } }, walletAvailable ? NTDecimal.usd(marginBalance, 2) : "—"), /*#__PURE__*/React.createElement("div", { className: "k-s" }, walletAvailable ? "authoritative signed account value" : "authoritative wallet unavailable"))
  )
  );

}

function StrategyWalletsPanel() {
  const cap = NTStore.capitalSummary || {};
  const accounting = cap.strategy_accounting || {};
  const rows = Array.isArray(cap.strategies) ? cap.strategies : [];
  const mode = String(accounting.mode || "off").toLowerCase();
  const status = String(accounting.status || "off").toLowerCase();
  const pool = accounting.pool || null;
  const epoch = accounting.epoch || null;
  const hasSelectedScope = typeof (pool && pool.key) === "string" && pool.key.trim() !== "" &&
  typeof (epoch && epoch.id) === "string" && epoch.id.trim() !== "";
  const selectionMatchesSummary = hasSelectedScope &&
  cap.pool_key === pool.key &&
  cap.epoch_id === epoch.id;
  const hasScopedRows = rows.length > 0 && rows.every((row) =>
  typeof row.pool_key === "string" && row.pool_key.trim() !== "" &&
  typeof row.epoch_id === "string" && row.epoch_id.trim() !== ""
  );
  const poolKeys = Array.from(new Set(rows.map((r) => r.pool_key).filter(Boolean)));
  const epochIds = Array.from(new Set(rows.map((r) => r.epoch_id).filter(Boolean)));
  const singlePool = poolKeys.length <= 1;
  const singleEpoch = epochIds.length <= 1;
  const selectedPoolMatches = !pool || !pool.key || poolKeys.length === 0 || poolKeys[0] === pool.key;
  const selectedEpochMatches = !epoch || !epoch.id || epochIds.length === 0 || epochIds[0] === epoch.id;
  const available = _capitalSummaryIsFresh(cap) &&
  mode === "display" &&
  accounting.authoritative === true &&
  accounting.display_ready === true &&
  status === "available" &&
  String(epoch && epoch.state || "").toUpperCase() === "ACTIVE" &&
  String(accounting.coverage_status || "").toUpperCase() === "COMPLETE" &&
  selectionMatchesSummary &&
  hasScopedRows &&
  singlePool &&
  selectedPoolMatches &&
  singleEpoch &&
  selectedEpochMatches;
  const statusTone = available ? "pos" : status === "shadow" ? "warn" : status === "off" ? "info" : "neg";
  const statusLabel = available ?
  "AVAILABLE" :
  status === "shadow" ? "SHADOW" :
  status === "off" ? "OFF" :
  "UNAVAILABLE";
  const reason = !_capitalSummaryIsFresh(cap) ?
  String(NTStore.capitalSummaryUnavailableReason || accounting.reason || "Strategy accounting projection is stale") :
  status === "available" && !hasSelectedScope ?
  "Strategy wallet display requires an explicit pool and epoch selection." :
  status === "available" && !selectionMatchesSummary ?
  "Selected pool and epoch do not match the top-level strategy summary." :
  status === "available" && !hasScopedRows ?
  "Strategy wallet rows are missing pool or epoch scope." :
  !singlePool || !selectedPoolMatches ?
  "Mixed or mismatched pool rows are not displayed without an explicit consolidated view." :
  !singleEpoch || !selectedEpochMatches ?
  "Mixed or mismatched epoch rows are not displayed in one loss-contribution ranking." :
  String(accounting.reason || "Strategy wallet display prerequisites are not satisfied.");
  const money = (value) => value == null ? "—" : NTDecimal.usd(value, 3);
  const pct = (value) => value == null ? "—" : NTDecimal.number(value, 3) + "%";
  const tone = (value) => value == null ? "var(--text-2)" : NTDecimal.isNegative(value) ? "var(--neg)" : "var(--text)";

  // Default-off is a strict compatibility contract: existing operators see
  // no new strategy-accounting surface until shadow/display is selected.
  if (mode === "off" || status === "off") return null;

  if (!available) {
    return (/*#__PURE__*/
      React.createElement("section", { "data-testid": "strategy-wallets-unavailable", "aria-labelledby": "strategy-wallets-title" }, /*#__PURE__*/
      React.createElement("div", { className: "sect", id: "strategy-wallets-title", style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" } }, /*#__PURE__*/
      React.createElement("span", null, "Strategy virtual wallets \xB7 loss contribution"), /*#__PURE__*/
      React.createElement("span", { className: "chip " + statusTone }, statusLabel || "UNAVAILABLE")
      ), /*#__PURE__*/
      React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", padding: "12px 14px" } }, /*#__PURE__*/
      React.createElement("div", { style: { fontWeight: 650 } }, "Authoritative strategy allocation display unavailable"), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 12, marginTop: 4 } }, reason), /*#__PURE__*/
      React.createElement("div", { className: "mono dim", style: { fontSize: 10, marginTop: 8 } }, "mode ",
      mode, " \xB7 pool ", pool && pool.key || "unselected", " \xB7 epoch ", epoch && epoch.id || "none", " \xB7 coverage ", accounting.coverage_status || "unavailable"
      ), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 8 } }, "Shadow diagnostics never authorize display, change submitted quantity, or replace the separate Binance account report."

      )
      )
      ));

  }

  return (/*#__PURE__*/
    React.createElement("section", { "data-testid": "strategy-wallets", "aria-labelledby": "strategy-wallets-title" }, /*#__PURE__*/
    React.createElement("div", { className: "sect", id: "strategy-wallets-title", style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" } }, /*#__PURE__*/
    React.createElement("span", null, "Strategy virtual wallets \xB7 loss contribution"), /*#__PURE__*/
    React.createElement("span", { className: "chip pos" }, "AUTHORITATIVE STRATEGY PROJECTION")
    ), /*#__PURE__*/
    React.createElement("div", { "data-testid": "strategy-wallets-scope", style: { border: "1px solid var(--line)", borderBottom: "none", background: "var(--bg-2)", padding: "9px 12px", display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" } }, /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/
    React.createElement("b", null, pool && pool.kind || "Strategy", " pool"), /*#__PURE__*/
    React.createElement("span", { className: "mono dim", style: { fontSize: 10, marginLeft: 8 } }, pool && pool.key || rows[0] && rows[0].pool_key || "—")
    ), /*#__PURE__*/
    React.createElement("div", { className: "mono dim", style: { fontSize: 10, textAlign: "right" } }, /*#__PURE__*/
    React.createElement("div", null, "epoch ", epoch && epoch.id || rows[0] && rows[0].epoch_id || "—", " \xB7 ", epoch && epoch.state || rows[0] && rows[0].epoch_state || "—", " \xB7 coverage ", accounting.coverage_status || "unknown"), /*#__PURE__*/
    React.createElement("div", null, "HOUSE unattributed ", money(accounting.unattributed_balance), " \xB7 rounding ", money(accounting.rounding_balance))
    )
    ), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/
    React.createElement("th", { className: "r" }, "Loss rank"), /*#__PURE__*/React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Opening"), /*#__PURE__*/
    React.createElement("th", { className: "r" }, "Net contributed"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Trading contribution"), /*#__PURE__*/
    React.createElement("th", { className: "r" }, "Realized wallet"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Downside uPnL"), /*#__PURE__*/
    React.createElement("th", { className: "r" }, "Held"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Committed"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Max deployable"), /*#__PURE__*/
    React.createElement("th", { className: "r" }, "Reservation health")
    )), /*#__PURE__*/
    React.createElement("tbody", null,
    rows.length === 0 ? /*#__PURE__*/
    React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "11", className: "dim", style: { padding: 14 } }, "No strategy allocations are available for the selected pool and epoch.")) :
    rows.map((row) => /*#__PURE__*/
    React.createElement("tr", { key: (row.pool_key || "") + "|" + (row.epoch_id || "") + "|" + row.strategy_id }, /*#__PURE__*/
    React.createElement("td", { "data-label": "Loss rank", className: "r mono" }, row.loss_contribution_rank == null ? "—" : "#" + row.loss_contribution_rank), /*#__PURE__*/
    React.createElement("td", { "data-label": "Strategy" }, /*#__PURE__*/
    React.createElement("div", { style: { fontWeight: 650 } }, row.strategy_name || row.strategy_id), /*#__PURE__*/
    React.createElement("div", { className: "mono dim", style: { fontSize: 10 } }, row.strategy_id), /*#__PURE__*/
    React.createElement("div", { "data-testid": "strategy-wallet-coverage", className: "mono dim", style: { fontSize: 9, marginTop: 3 } }, row.coverage_status || "unknown"),
    row.availability_reason && /*#__PURE__*/React.createElement("div", { className: "dim", style: { fontSize: 10, marginTop: 3 } }, row.availability_reason)
    ), /*#__PURE__*/
    React.createElement("td", { "data-label": "Opening", className: "r mono" }, money(row.opening_allocation)), /*#__PURE__*/
    React.createElement("td", { "data-label": "Net contributed", className: "r mono", style: { color: tone(row.net_contributed_capital) } }, money(row.net_contributed_capital)), /*#__PURE__*/
    React.createElement("td", { "data-label": "Trading contribution", className: "r mono", style: { color: tone(row.trading_contribution) } }, money(row.trading_contribution)), /*#__PURE__*/
    React.createElement("td", { "data-label": "Realized wallet", className: "r mono", style: { color: tone(row.realized_wallet) } }, money(row.realized_wallet)), /*#__PURE__*/
    React.createElement("td", { "data-label": "Downside uPnL", className: "r mono", style: { color: tone(row.downside_unrealized_pnl) } }, money(row.downside_unrealized_pnl)), /*#__PURE__*/
    React.createElement("td", { "data-label": "Held", className: "r mono" }, money(row.held_capital)), /*#__PURE__*/
    React.createElement("td", { "data-label": "Committed", className: "r mono" }, money(row.committed_capital)), /*#__PURE__*/
    React.createElement("td", { "data-label": "Max deployable", className: "r mono" }, money(row.max_deployable)), /*#__PURE__*/
    React.createElement("td", { "data-label": "Reservation health", "data-testid": "strategy-wallet-capital-state", className: "r mono", style: { fontSize: 10, lineHeight: 1.65 } },
    Array.isArray(row.reservation_health) && row.reservation_health.length ?
    row.reservation_health.map((item) => /*#__PURE__*/React.createElement("div", { key: item.reservation_id }, item.state || "UNKNOWN")) : /*#__PURE__*/
    React.createElement("span", { className: "dim" }, "none")
    )
    )
    )
    )
    )
    ), /*#__PURE__*/
    React.createElement("div", { className: "dim", style: { fontSize: 10, marginTop: 6 } }, "Strategy allocation truth only. Binance wallet, margin, and available balance remain in Logs & Reports \u2192 Account."

    )
    ));

}

function PortfolioPnlChart({ points, w = 920, h = 300 }) {
  points = Array.isArray(points) ? points : [];
  if (!points.length) {
    return /*#__PURE__*/React.createElement("div", { className: "dim", style: { padding: 24, border: "1px solid var(--line)", background: "var(--bg-2)" } }, "No realized PnL buckets yet.");
  }
  const padL = 62,padR = 18,padT = 14,padB = 34;
  const iw = w - padL - padR,ih = h - padT - padB;
  const finiteNumber = (v) => {
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  };
  const bucketIncomplete = (p) => p && (p.pnl_unknown || p.coverage_degraded || ((p.coverage || {}).unknown || 0) > 0);
  const cum = points.map((p) => bucketIncomplete(p) ? null : finiteNumber(p.cumulative_pnl));
  const deltas = points.map((p) => bucketIncomplete(p) ? null : finiteNumber(p.pnl));
  const finite = [0].concat(cum.filter((v) => v != null), deltas.filter((v) => v != null));
  const dataMin = Math.min(...finite),dataMax = Math.max(...finite);
  const rawSpan = dataMax - dataMin;
  const pad = rawSpan > 0 ? rawSpan * 0.10 : Math.max(Math.abs(dataMax) * 0.20, 1);
  const min = dataMin - pad,max = dataMax + pad,span = max - min || 1;
  const scaleY = (v) => padT + ih - (v - min) / span * ih;
  const scaleX = (i) => padL + i / (points.length - 1 || 1) * iw;
  const zeroY = scaleY(0);
  const barW = Math.max(2, Math.min(22, iw / points.length - 2));
  const lineSegments = [];
  let segment = [];
  cum.forEach((v, i) => {
    if (v == null) {
      if (segment.length) lineSegments.push(segment);
      segment = [];
      return;
    }
    segment.push({ v, i });
  });
  if (segment.length) lineSegments.push(segment);
  const yTicks = Array.from({ length: 5 }, (_, i) => {
    const v = min + i / 4 * span;
    return { v, y: scaleY(v) };
  });
  const fmtDate = (p) => {
    const ts = Number(p.ts);
    const d = Number.isFinite(ts) ? new Date(ts * 1000) : new Date(p.bucket || Date.now());
    const m = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][d.getUTCMonth()];
    return m + " " + d.getUTCDate();
  };
  const tickCount = Math.min(6, points.length);
  const xTicks = Array.from({ length: tickCount }, (_, k) => {
    const i = Math.round(k / (tickCount - 1 || 1) * (points.length - 1));
    return { i, x: scaleX(i), label: fmtDate(points[i]) };
  });
  return (/*#__PURE__*/
    React.createElement("svg", { width: w, height: h, viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "none", style: { display: "block", width: "100%", height: h, overflow: "visible" } }, /*#__PURE__*/
    React.createElement("rect", { x: padL, y: padT, width: iw, height: ih, fill: "none", stroke: "var(--line)", strokeWidth: "1" }),
    yTicks.map((t, i) => /*#__PURE__*/
    React.createElement("g", { key: i }, /*#__PURE__*/
    React.createElement("line", { x1: padL, x2: padL + iw, y1: t.y, y2: t.y, stroke: "var(--line)", strokeWidth: "0.5", strokeDasharray: i === 0 || i === 4 ? "0" : "2 3", opacity: i === 0 || i === 4 ? 1 : 0.55 }), /*#__PURE__*/
    React.createElement("text", { x: padL - 8, y: t.y + 3, textAnchor: "end", style: { fontSize: 10, fontFamily: "var(--font-mono)", fill: "var(--text-3)" } }, $fmt.signedUsd(t.v, 0))
    )
    ), /*#__PURE__*/
    React.createElement("line", { x1: padL, x2: padL + iw, y1: zeroY, y2: zeroY, stroke: "var(--line-2)", strokeWidth: "1" }),
    xTicks.map((t, i) => /*#__PURE__*/
    React.createElement("g", { key: i }, /*#__PURE__*/
    React.createElement("line", { x1: t.x, x2: t.x, y1: padT, y2: padT + ih, stroke: "var(--line)", strokeWidth: "0.5", strokeDasharray: "2 3", opacity: "0.35" }), /*#__PURE__*/
    React.createElement("text", { x: t.x, y: padT + ih + 18, textAnchor: "middle", style: { fontSize: 10, fontFamily: "var(--font-mono)", fill: "var(--text-3)" } }, t.label)
    )
    ),
    deltas.map((v, i) => {
      if (v == null) {
        const p = points[i] || {};
        const cov = p.coverage || {};
        const known = Number(cov.known != null ? cov.known : p.known_count) || 0;
        const total = Number(cov.total != null ? cov.total : p.trade_count) || 0;
        return (/*#__PURE__*/
          React.createElement("g", { key: i }, /*#__PURE__*/
          React.createElement("line", { x1: scaleX(i), x2: scaleX(i), y1: padT, y2: padT + ih, stroke: "var(--warn)", strokeWidth: "1.2", strokeDasharray: "3 3", opacity: "0.9" }), /*#__PURE__*/
          React.createElement("circle", { cx: scaleX(i), cy: zeroY, r: "3", fill: "var(--bg-2)", stroke: "var(--warn)", strokeWidth: "1.4" }), /*#__PURE__*/
          React.createElement("title", null, "Unknown bucket \xB7 closed coverage ", known, "/", total, " \xB7 not plotted as zero")
          ));

      }
      const y = scaleY(v),top = Math.min(y, zeroY),height = Math.max(1, Math.abs(zeroY - y));
      return /*#__PURE__*/React.createElement("rect", { key: i, x: scaleX(i) - barW / 2, y: top, width: barW, height: height, fill: v >= 0 ? "var(--pos)" : "var(--neg)", opacity: "0.32" });
    }),
    lineSegments.map((seg, idx) => /*#__PURE__*/
    React.createElement("path", { key: idx, d: seg.map((p, j) => (j === 0 ? "M" : "L") + scaleX(p.i) + " " + scaleY(p.v)).join(" "), fill: "none", stroke: "currentColor", strokeWidth: "1.8", strokeLinecap: "round", strokeLinejoin: "round" })
    ),
    (() => {
      for (let i = cum.length - 1; i >= 0; i--) {
        if (cum[i] != null) return /*#__PURE__*/React.createElement("circle", { cx: scaleX(i), cy: scaleY(cum[i]), r: "3", fill: "currentColor" });
      }
      return null;
    })()
    ));

}

function PortfolioPnlPage({ setRoute }) {
  const [range, setRange] = useState("All");
  const [period, setPeriod] = useState("day");
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    let cancelled = false;
    if (window.NTBus && NTBus.fetchPortfolioPnl) {
      setLoading(true);
      NTBus.fetchPortfolioPnl(range, period).finally(function () {
        if (!cancelled) setLoading(false);
      });
    }
    return function () {cancelled = true;};
  }, [range, period]);
  const pnl = NTStore.portfolioPnl || {};
  const points = Array.isArray(pnl.points) ? pnl.points : [];
  const summary = pnl.summary || {};
  const total = Number(summary.total_realized_pnl) || 0;
  const wins = points.filter((p) => (Number(p.pnl) || 0) > 0).length;
  const losses = points.filter((p) => (Number(p.pnl) || 0) < 0).length;
  const trades = points.reduce((a, p) => a + (Number(p.trade_count) || 0), 0);
  const unknownBuckets = Number(summary.unknown_buckets) || points.filter((p) => p.pnl_unknown || p.coverage_degraded || ((p.coverage || {}).unknown || 0) > 0).length;
  const coverageIncomplete = unknownBuckets > 0;
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "page-head" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/
  React.createElement("div", { className: "page-crumb" }, /*#__PURE__*/React.createElement("a", { onClick: () => setRoute("portfolio") }, "Portfolio"), " \xB7 PnL"), /*#__PURE__*/
  React.createElement("div", { className: "page-title" }, "Portfolio realized PnL"), /*#__PURE__*/
  React.createElement("div", { className: "dim", style: { fontSize: 12, marginTop: 4 } }, "USDT only \xB7 no conversion \xB7 unknown buckets stay distinct from zero")
  ), /*#__PURE__*/
  React.createElement("div", { style: { display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" } }, /*#__PURE__*/
  React.createElement("div", { className: "view-seg" },
  ["1W", "1M", "3M", "YTD", "All"].map((r) => /*#__PURE__*/React.createElement("button", { key: r, className: range === r ? "on" : "", onClick: () => setRange(r) }, r))
  ), /*#__PURE__*/
  React.createElement("div", { className: "view-seg" },
  ["day", "week", "month"].map((p) => /*#__PURE__*/React.createElement("button", { key: p, className: period === p ? "on" : "", onClick: () => setPeriod(p) }, p))
  ), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", disabled: loading, onClick: () => NTBus.fetchPortfolioPnl(range, period) }, loading ? "..." : "Refresh")
  )
  ), /*#__PURE__*/
  React.createElement("div", { className: "kpi-strip compact", style: { gridTemplateColumns: "repeat(4, minmax(150px, 1fr))", marginBottom: 16 } }, /*#__PURE__*/
  React.createElement("div", { className: "kpi", title: "Portfolio realized PnL is reported in USDT only · no conversion. Incomplete closed-PnL coverage is shown as unknown, not zero." }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Realized PnL"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum", style: { color: coverageIncomplete ? "var(--warn)" : total >= 0 ? "var(--pos)" : "var(--neg)" } }, coverageIncomplete ? "Unknown / incomplete" : $fmt.signedUsd(total, 0)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "closed/reconciled trades \xB7 USDT only")), /*#__PURE__*/
  React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Buckets"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, points.length), /*#__PURE__*/React.createElement("div", { className: "k-s" }, period, " \xB7 ", range)), /*#__PURE__*/
  React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Trades"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, trades), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "realized rows counted")), /*#__PURE__*/
  React.createElement("div", { className: "kpi", title: "Closed PnL coverage for graph buckets: known positive/negative plus unknown buckets. Unknown is not zero." }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Bucket split"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, /*#__PURE__*/React.createElement("span", { style: { color: "var(--pos)" } }, wins), /*#__PURE__*/React.createElement("span", { className: "dim" }, " / "), /*#__PURE__*/React.createElement("span", { style: { color: "var(--neg)" } }, losses), /*#__PURE__*/React.createElement("span", { className: "dim" }, " / "), /*#__PURE__*/React.createElement("span", null, unknownBuckets)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "positive / negative / unknown"))
  ), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", padding: 16, color: total >= 0 ? "var(--pos)" : "var(--neg)" } }, /*#__PURE__*/
  React.createElement(PortfolioPnlChart, { points: points }), /*#__PURE__*/
  React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 8, fontFamily: "var(--font-mono)", display: "flex", gap: 14, flexWrap: "wrap" } }, /*#__PURE__*/
  React.createElement("span", null, "realized only"), /*#__PURE__*/
  React.createElement("span", null, pnl.currency || "USDT", " only \xB7 no conversion"), /*#__PURE__*/
  React.createElement("span", null, "unknown buckets ", unknownBuckets), /*#__PURE__*/
  React.createElement("span", null, "first ", summary.first_ts ? new Date(summary.first_ts * 1000).toISOString().slice(0, 10) : "—"), /*#__PURE__*/
  React.createElement("span", null, "last ", summary.last_ts ? new Date(summary.last_ts * 1000).toISOString().slice(0, 10) : "—")
  )
  )
  );
}

// ===== Portfolio page =====
function PortfolioPage({ setRoute, onAction }) {
  const failedEntries = NTStore.failedEntries || [];
  // Dedup by (strategy, symbol) — same NOTIONAL_EXCEEDS_FREE_BALANCE
  // on AXSUSDT firing every poll cycle was spamming the panel with N copies
  // of the same row. Group, keep newest, expose occurrence count.
  const dedupedFailedEntries = useMemo(() => {
    const grouped = {};
    const order = [];
    failedEntries.forEach((e) => {
      // I-4 (R1/M1): include the safety/entry class in the dedup key so a denied
      // protective STOP and a denied ENTRY for the same (strat,sym) don't collapse
      // into one row (which would mask one behind the other's badge/actions).
      const k = (e.strat || "?") + "|" + (e.sym || "?") + "|" + (e._is_safety ? "S" : "E");
      if (!(k in grouped)) {
        grouped[k] = { ...e, _occurrences: 1 };
        order.push(k);
      } else {
        grouped[k]._occurrences += 1;
        if ((e.t || 0) > (grouped[k].t || 0)) {
          const prev_count = grouped[k]._occurrences;
          grouped[k] = { ...e, _occurrences: prev_count };
        }
      }
    });
    return order.map((k) => grouped[k]);
  }, [failedEntries]);
  // INT-008: derive heart-beat / recon chip from live NTStore (was hardcoded
  // "all heart-beats green · last recon 42s ago")
  // INT-022: distinguish "recon never reported" (lastRunS == null) from
  // "recon ran 0s ago" (the OLD default-to-zero made the chip a permanent lie).
  const staleN = (NTStore.manager && NTStore.manager.staleHeartbeats || []).length;
  const reconAgoS = NTStore.systemHealth && NTStore.systemHealth.recon && NTStore.systemHealth.recon.lastRunS;
  const hbDot = staleN === 0 ? "pos" : staleN <= 2 ? "warn" : "neg";
  const hbLabel = staleN === 0 ?
  "all heart-beats green" :
  `${staleN} stale heart-beat${staleN > 1 ? "s" : ""}`;
  const reconLabel = reconAgoS != null && Number.isFinite(reconAgoS) && reconAgoS > 0 ?
  `last recon ${reconAgoS}s ago` :
  "recon — awaiting first cycle";
  const [strategySort, setStrategySort] = useTableSort("code", "asc");
  const strategyRows = useMemo(function () {
    return sortRows(NTStore.strategies || [], strategySort, {
      code: function (s) {return [s.code, s.name];},
      status: function (s) {return [statusLabel(s.status), s.code];},
      equity: function (s) {return s.equity;},
      pnlToday: function (s) {return s.pnlToday;},
      pnlUnrealised: function (s) {return s.pnlUnrealised;},
      pnl7d: function (s) {return s.pnl7d;},
      openPositions: function (s) {return [s.openPositions, s.code];},
      trend: function (s) {return [s.pnl7d, s.code];}
    });
  }, [NTStore.strategies, strategySort.key, strategySort.dir]);
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "page-head" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/
  React.createElement("div", { className: "page-crumb" }, "Overview"), /*#__PURE__*/
  React.createElement("div", { className: "page-title" }, "Portfolio")
  ), /*#__PURE__*/
  React.createElement("div", { style: { display: "flex", gap: 8, alignItems: "center" } }, /*#__PURE__*/
  React.createElement("span", { className: "chip", title: staleN > 0 ? `${staleN} strategies missed heartbeat (>120s)` : "All strategies reporting healthy heartbeats" }, /*#__PURE__*/
  React.createElement("span", { className: "dot " + hbDot }), hbLabel, " \xB7 ", reconLabel
  )
  )
  ), /*#__PURE__*/
  React.createElement(AggKpi, null), /*#__PURE__*/

  React.createElement(StrategyWalletsPanel, null), /*#__PURE__*/

  React.createElement(BtcRegimePanel, null),






  dedupedFailedEntries.length > 0 && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "sect", style: { display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 } }, /*#__PURE__*/
  React.createElement("span", null, "Failed entries \xB7 action required ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, textTransform: "none", letterSpacing: 0, marginLeft: 8, fontSize: 11 } }, dedupedFailedEntries.length, " unique \xB7 ", failedEntries.length, " total occurrences \xB7 one-click retry, retry-with-modifications, or skip")), /*#__PURE__*/


  React.createElement("button", { className: "ibtn warn", style: { textTransform: "none", letterSpacing: 0, fontSize: 11 },
    onClick: () => onAction({
      title: "Clear failed-entries queue",
      scope: `${dedupedFailedEntries.length} unique · ${failedEntries.length} occurrences`,
      severity: "low",
      description: "Mark every visible rejection as dismissed. Use after the underlying cause (margin, whitelist, stale price) is resolved and the panel should reset.",
      effects: [`${failedEntries.length} order_events rows: dismissed_at = now()`, "Panel clears immediately", "Audit trail preserved (dismissed rows still in PG)", "No undo via UI"],
      confirmLabel: "Clear all"
    }) }, "Clear queue")
  ), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid color-mix(in oklab, var(--warn) 30%, var(--line))", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/
  React.createElement("th", null, "Last seen"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Count"), /*#__PURE__*/React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/React.createElement("th", null, "Side"), /*#__PURE__*/
  React.createElement("th", { className: "r" }, "Qty"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Px"), /*#__PURE__*/React.createElement("th", null, "Error"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Actions")
  )), /*#__PURE__*/
  React.createElement("tbody", null,
  dedupedFailedEntries.map((e) => /*#__PURE__*/
  React.createElement("tr", { key: e.id }, /*#__PURE__*/
  React.createElement("td", { "data-label": "Last seen", className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(e.t)), /*#__PURE__*/
  React.createElement("td", { "data-label": "Count", className: "r mono" }, /*#__PURE__*/React.createElement("span", { className: "chip " + (e._occurrences > 1 ? "warn" : "info"), style: { fontSize: 10 } }, e._occurrences, "\xD7")), /*#__PURE__*/
  React.createElement("td", { "data-label": "Strategy", className: "mono", style: { fontSize: 12 } }, e.strat), /*#__PURE__*/
  React.createElement("td", { "data-label": "Symbol", className: "mono" }, e.sym), /*#__PURE__*/
  React.createElement("td", { "data-label": "Side" }, /*#__PURE__*/React.createElement("span", { className: "chip " + (String(e.side || "").includes("sell") ? "neg" : "pos"), style: { fontSize: 10 } }, e.side || "—")), /*#__PURE__*/
  React.createElement("td", { "data-label": "Qty", className: "r mono" }, $fmt.qty(e.qty)), /*#__PURE__*/
  React.createElement("td", { "data-label": "Px", className: "r mono" }, $fmt.qty(e.px)), /*#__PURE__*/
  React.createElement("td", { "data-label": "Error" }, e._is_safety && /*#__PURE__*/React.createElement("div", { style: { fontSize: 10, fontWeight: 700, color: "var(--neg)", marginBottom: 2 } }, "\u26A0 SAFETY ORDER \u2014 not an entry; re-arm stop or close position"), /*#__PURE__*/React.createElement("div", { style: { fontSize: 12, color: "var(--warn)", fontFamily: "var(--font-mono)" } }, e.err), /*#__PURE__*/React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 2 } }, e.hint)), /*#__PURE__*/
  React.createElement("td", { "data-label": "Actions", className: "r" }, /*#__PURE__*/
  React.createElement("div", { className: "ibtn-row", style: { justifyContent: "flex-end" } }, /*#__PURE__*/





  React.createElement("button", { className: "ibtn",
    disabled: e._is_safety || !e.side || e.side === "—" || !e.qty,
    title: e._is_safety ?
    "Denied protective STOP — not a failed entry. Re-arm the stop or close the position; Retry/Modify don't apply." :
    !e.side || e.side === "—" || !e.qty ?
    "Original side/qty unavailable (RiskEngine denial). Use Modify… to set them." :
    "Resubmit the exact order",
    onClick: () => onAction({
      title: "Retry failed entry",
      scope: e.strat + " · " + e.sym + " · " + e.side + " " + e.qty,
      severity: "med",
      _strategyId: e._strategyId,
      _symbol: e.sym, _side: e.side, _qty: e.qty, _id: e.id,
      description: "Resubmit the exact order that failed. Pre-trade risk checks run again — if the original cause (margin, price, whitelist) hasn't changed it will fail again. Use Modify instead to tweak parameters.",
      effects: ["Same " + e.side + " order: " + e.qty + " " + e.sym + " @ " + e.px, "Risk engine re-validates", "Audit entry written"],
      confirmLabel: "Retry order"
    }) }, "Retry"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", disabled: e._is_safety,
    title: e._is_safety ? "Denied protective STOP — re-arm the stop or close the position instead." : "Retry with modified params",
    onClick: () => onAction({
      title: "Retry with modifications",
      scope: e.strat + " · " + e.sym,
      severity: "med",
      _strategyId: e._strategyId,
      _symbol: e.sym, _side: e.side, _qty: e.qty, _id: e.id,
      description: "Adjust side / size / price before resubmitting. RiskEngine denials don't carry the original side/qty so you may need to set them here.",
      inputs: [
      // RiskEngine denials persist with side=NULL — operator
      // sets it explicitly here. Default to whatever shipped
      // on the row (may be empty for those denials).
      { key: "side", kind: "radio", label: "Side", default: e.side === "buy" || e.side === "sell" ? e.side : "buy",
        options: [{ value: "buy", label: "BUY" }, { value: "sell", label: "SELL" }],
        hint: (v) => e.side && e.side !== "—" ? "original was " + e.side : "original side missing — pick one" },
      { key: "qty", kind: "number", label: "Quantity (" + e.sym + ")", step: 0.001, default: e.qty || 0,
        hint: (v) => v == null || isNaN(+v) || +v <= 0 ? "enter a qty (>0)" : e.qty > 0 && +v < e.qty * 0.5 ? "reducing by " + ((1 - +v / e.qty) * 100).toFixed(0) + "%" : e.qty > 0 && +v > e.qty ? "⚠ increasing vs original" : "ok" },
      { key: "orderType", kind: "radio", label: "Order type", default: "market",
        options: [{ value: "market", label: "Market" }, { value: "limit", label: "Limit" }],
        hint: (v) => v === "limit" ? "Post-only at your price" : "Takes liquidity at best ask/bid" },
      { key: "px", kind: "number", label: "Limit price (USDT)", step: 0.01, default: e.px,
        showIf: (v) => v.orderType === "limit",
        hint: (v) => v == null || isNaN(+v) ? "enter a price" : e.px > 0 ? "vs original " + e.px + " · " + ((+v - e.px) / e.px * 100).toFixed(2) + "%" : "" }],

      effects: (v) => [
      v.orderType + " " + (v.side || e.side) + " " + (v.qty || e.qty) + " " + e.sym + (v.orderType === "limit" ? " @ " + (v.px || e.px) : ""),
      "Original reason: " + e.err,
      "Re-runs risk checks before send"],

      confirmLabel: "Submit modified"
    }) }, "Modify\u2026"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn warn", onClick: () => onAction({
      title: "Skip failed entry",
      scope: e.strat + " · " + e.sym,
      severity: "low",
      _id: e.id,
      // Item 40: thread row_id + symbol + sid so the dispatch
      // can dismiss server-side via /reports/failed-entries/dismiss.
      _row_id: e._row_id,
      _symbol: e.sym,
      _strategyId: e._strategyId,
      description: "Drop this (strategy, symbol) group from the action-required queue. Server-side dismissal — visible to every operator and durable across browser reloads.",
      effects: ["Row(s) removed from failed-entries panel", "order_events.dismissed_at set to now()", "Strategy state unchanged", "No undo via UI"],
      confirmLabel: "Skip"
    }) }, "Skip")
  )
  )
  )
  )
  )
  )
  )
  ), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "Strategies"), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/
  React.createElement(SortHeader, { id: "code", label: "Strategy", sort: strategySort, onSort: setStrategySort }), /*#__PURE__*/
  React.createElement(SortHeader, { id: "status", label: "Status", sort: strategySort, onSort: setStrategySort }), /*#__PURE__*/
  React.createElement(SortHeader, { id: "equity", label: "Equity", sort: strategySort, onSort: setStrategySort, className: "r" }), /*#__PURE__*/
  React.createElement(SortHeader, { id: "pnlToday", label: "PnL today", sort: strategySort, onSort: setStrategySort, className: "r" }), /*#__PURE__*/
  React.createElement(SortHeader, { id: "pnlUnrealised", label: "Unreal", sort: strategySort, onSort: setStrategySort, className: "r" }), /*#__PURE__*/
  React.createElement(SortHeader, { id: "pnl7d", label: "7d", sort: strategySort, onSort: setStrategySort, className: "r" }), /*#__PURE__*/
  React.createElement(SortHeader, { id: "openPositions", label: "Positions", sort: strategySort, onSort: setStrategySort, className: "r" }), /*#__PURE__*/
  React.createElement(SortHeader, { id: "trend", label: "Trend", sort: strategySort, onSort: setStrategySort, className: "c" }), /*#__PURE__*/
  React.createElement("th", { className: "r" }, "Actions")
  )), /*#__PURE__*/
  React.createElement("tbody", null,
  strategyRows.map((s) => {
    const sts = statusClass(s.status);
    const curve = (NTStore.equityRaw || {})[s.id] || (NTStore.equity || {})[s.id] || [];
    const stratAlerts = NTStore.alerts.filter((a) => a.strat === s.code);
    const topAlert = stratAlerts[0];
    return (/*#__PURE__*/
      React.createElement("tr", { key: s.id, className: "clickable", onClick: () => setRoute("strategy:" + s.id) }, /*#__PURE__*/
      React.createElement("td", null, /*#__PURE__*/
      React.createElement("div", { style: { display: "flex", alignItems: "center", gap: 10 } }, /*#__PURE__*/
      React.createElement("span", { className: "mono dim", style: { fontSize: 10, letterSpacing: "0.08em", width: 52 } }, s.code), /*#__PURE__*/
      React.createElement("div", null, /*#__PURE__*/
      React.createElement("div", { style: { fontWeight: 500, fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 } },
      s.name,
      stratAlerts.length > 0 && /*#__PURE__*/
      React.createElement("span", { className: "row-alert " + topAlert.level, title: stratAlerts.map((a) => a.title).join(" · ") }, "\u25B3 ",
      stratAlerts.length, " alert", stratAlerts.length > 1 ? "s" : ""
      )

      ), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { fontSize: 11, fontFamily: "var(--font-mono)" } }, s.venue, " \xB7 ", s.mode)
      )
      )
      ), /*#__PURE__*/
      React.createElement("td", { "data-label": "Status" }, /*#__PURE__*/
      React.createElement("div", { style: { display: "flex", flexDirection: "column", gap: 4, alignItems: "flex-start" } }, /*#__PURE__*/
      React.createElement("span", { style: { display: "inline-flex", alignItems: "center", gap: 6 } }, /*#__PURE__*/
      React.createElement("span", { className: "s-dot " + sts }), /*#__PURE__*/React.createElement("span", { style: { fontSize: 12 } }, statusLabel(s.status))
      ), /*#__PURE__*/
      React.createElement("div", { style: { display: "inline-flex", alignItems: "center", gap: 4, flexWrap: "wrap" } }, /*#__PURE__*/
      React.createElement(Heartbeat, { ageS: s.heartbeatAgoS }),
      s.reconcile && /*#__PURE__*/React.createElement(ReconChip, { state: s.reconcile.state, compact: true,
        detail: s.reconcile.state ?
        "Recon " + s.reconcile.state + " · " + s.reconcile.confirmed + " ok / " + s.reconcile.pending + " pend / " + s.reconcile.conflict + " conf / " + s.reconcile.unmanaged + " unmg · last " + (s.reconcile.lastRunS != null ? s.reconcile.lastRunS + "s" : "—") + " ago" :
        "Reconciliation has not reported yet for this strategy" })
      )
      )
      ), /*#__PURE__*/
      React.createElement("td", { "data-label": "Equity", className: "r mono tnum" }, $fmt.usd(s.equity, 0)), /*#__PURE__*/
      React.createElement("td", { "data-label": "PnL today", className: "r mono tnum", style: { color: s.pnlToday >= 0 ? "var(--pos)" : "var(--neg)" } }, $fmt.signedUsd(s.pnlToday)), /*#__PURE__*/
      React.createElement("td", { "data-label": "Unreal", className: "r mono tnum dim" }, $fmt.signedUsd(s.pnlUnrealised)), /*#__PURE__*/
      React.createElement("td", { "data-label": "7d", className: "r mono tnum", style: { color: s.pnl7d >= 0 ? "var(--pos)" : "var(--neg)" } }, $fmt.signedUsd(s.pnl7d, 0)), /*#__PURE__*/
      React.createElement("td", { "data-label": "Positions", className: "r mono" }, (() => {
        // ACTUAL long/short count from open_trades — was previously
        // showing s.maxLong/s.maxShort which are config caps
        // (hardcoded to 0 in _transformStrategies, never enriched).
        // INT-026: source of truth for the leading count is the
        // SCALAR s.openPositions from /portfolio.strategies. The
        // L/S split comes from row-level NTStore.positions when
        // available; if rows are empty but the scalar > 0 (e.g.
        // /portfolio open_trades had a transient hiccup) we still
        // show the correct count and "—" for the split.
        const stratPos = (NTStore.positions || []).filter((p) => p.strat === s.code);
        const longN = stratPos.filter((p) => p.dir === "long").length;
        const shortN = stratPos.filter((p) => p.dir === "short").length;
        const total = Number.isFinite(+s.openPositions) ? s.openPositions : stratPos.length;
        const haveRows = stratPos.length > 0 || total === 0;
        return /*#__PURE__*/React.createElement(React.Fragment, null, total, /*#__PURE__*/React.createElement("span", { className: "dim" }, " \xB7 ", haveRows ? `${longN}L/${shortN}S` : "—"));
      })()), /*#__PURE__*/
      React.createElement("td", { "data-label": "Trend", className: "c" }, /*#__PURE__*/React.createElement("div", { style: { display: "inline-block", color: s.pnl7d >= 0 ? "var(--pos)" : "var(--neg)" } }, /*#__PURE__*/React.createElement(Spark, { values: curve, w: 90, h: 22 }))), /*#__PURE__*/
      React.createElement("td", { "data-label": "Actions", className: "r", onClick: (e) => e.stopPropagation() }, /*#__PURE__*/
      React.createElement("div", { className: "ibtn-row", style: { justifyContent: "flex-end" } },
      s.status === "running" ? /*#__PURE__*/
      React.createElement("button", { className: "ibtn warn", title: "Pause entries", onClick: () => onAction({ title: "Pause entries", scope: s.code + " · " + s.name, severity: "med", description: "Block new entries on this strategy. Existing positions remain and are managed normally.", effects: ["New signals → rejected", "Exits + stops → still active", "Resume anytime"], confirmLabel: "Pause entries" }) }, "Pause") : /*#__PURE__*/

      React.createElement("button", { className: "ibtn", title: "Resume entries", onClick: () => onAction({ title: "Resume entries", scope: s.code + " · " + s.name, severity: "med", description: "Re-enable entries on this strategy.", effects: ["New signals accepted", "No other state changes"], confirmLabel: "Resume" }) }, "Resume"), /*#__PURE__*/

      React.createElement("button", { className: "ibtn neg", title: "Exit all positions", onClick: () => onAction({
          title: "Emergency close · " + s.code,
          scope: s.code + " · " + s.name + " · " + s.openPositions + " open",
          severity: "high",
          description: "Flatten every open leg on this strategy via MARKET orders. Entries stay paused until you resume.",
          inputs: [],
          effects: [
          s.openPositions + " positions → MARKET-CLOSE",
          "Unrealised " + $fmt.signedUsd(s.pnlUnrealised) + " will be realised",
          "Strategy set to entries-paused",
          "No container restart"],

          confirmWord: "EXIT " + s.code,
          confirmLabel: "Exit all"
        }) }, "Exit all")
      )
      )
      ));

  })
  )
  )
  ),



  NTStore.positions.length > 0 && (() => {
    const all = NTStore.positions;
    const fresh = all.filter((p) => p.staleSecs != null && p.staleSecs <= 60).length;
    const slow = all.filter((p) => p.staleSecs != null && p.staleSecs > 60 && p.staleSecs <= 600).length;
    const stale = all.length - fresh - slow;
    const maxStale = all.reduce((m, p) => p.staleSecs != null && p.staleSecs > m ? p.staleSecs : m, 0);
    const nullN = all.filter((p) => p.staleSecs == null).length;
    const overall = stale > 0 ? "neg" : slow > 0 ? "warn" : "pos";
    const overallLabel = stale > 0 ? "STALE" : slow > 0 ? "SLOW" : "OK";
    const fmtSecs = (s) => s == null ? "—" : s < 60 ? `${s.toFixed(0)}s` : s < 3600 ? `${(s / 60).toFixed(0)} min` : `${(s / 3600).toFixed(1)} h`;
    const stratsAffected = new Set(all.filter((p) => p.staleSecs == null || p.staleSecs > 60).map((p) => p.strat)).size;
    return (/*#__PURE__*/
      React.createElement("div", { className: "sect", style: { display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" } }, /*#__PURE__*/
      React.createElement("span", null, "Data flow health"), /*#__PURE__*/
      React.createElement("span", { className: "chip " + overall, style: { fontSize: 10 }, title:
        stale > 0 ? `${stale} position(s) > 10 min stale across ${stratsAffected} strateg${stratsAffected === 1 ? "y" : "ies"} — bridge actor not receiving ticks. Check NUIBridgeActor 'Seeded mark price subs' line in the affected containers.` :
        slow > 0 ? `${slow} position(s) 1–10 min stale — recovering or low-volume symbol` :
        "All positions receiving ticks within 60s" },
      overallLabel), /*#__PURE__*/
      React.createElement("span", { className: "dim", style: { fontSize: 11, fontFamily: "var(--font-mono)", fontWeight: 400, textTransform: "none", letterSpacing: 0 } }, /*#__PURE__*/
      React.createElement("span", { style: { color: "var(--pos)" } }, fresh, " fresh"),
      slow > 0 && /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 ", /*#__PURE__*/React.createElement("span", { style: { color: "var(--warn)" } }, slow, " slow")),
      stale > 0 && /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 ", /*#__PURE__*/React.createElement("span", { style: { color: "var(--neg)" } }, stale, " stale")),
      nullN > 0 && /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 ", nullN, " never received"),
      " · max staleness ", fmtSecs(maxStale)
      )
      ));

  })(), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "All open positions ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, textTransform: "none", letterSpacing: 0, marginLeft: 8, fontSize: 11 } }, NTStore.positions.length, " legs across ", NTStore.strategies.filter((s) => s.openPositions > 0).length, " strategies \xB7 click any row to jump to that strategy with the position highlighted")), /*#__PURE__*/
  React.createElement(V3.PositionsReport, { onJump: (strat, sym) => setRoute("strategy:" + NTStore.strategies.find((s) => s.code === strat)?.id + ":pos=" + encodeURIComponent(sym)) })
  );
}
// Derive instrument class from adapter_config.account_type. Defaults to futures
// if adapter-config hasn't published yet (conservative — keeps funding UI visible).
function _isFuturesStrategy(s) {
  const adpt = window.NTData && NTData._adapterConfig && NTData._adapterConfig.strategies || {};
  const a = adpt[s.id] || adpt[s.code];
  if (!a) return true;
  const at = String(a.account_type || "").toUpperCase();
  return at === "" || at.indexOf("FUTURE") !== -1 || at === "MARGIN";
}

function StrategyPage({ sid, setRoute, onAction }) {
  const sidParts = String(sid || "").split(":");
  const s = NTStore.strategies.find((x) => x.id === sidParts[0]) || NTStore.strategies[0];
  const highlightSym = useMemo(() => {
    const seg = sidParts.find((p) => p.startsWith("pos="));
    return seg ? decodeURIComponent(seg.slice(4)) : null;
  }, [sid]);
  const [view, setView] = useState(localStorage.getItem("v3.sview") || "compact");
  const [tab, setTab] = useState("overview");
  useEffect(() => {if (tab === "positions") setTab("overview");}, [tab]);
  useEffect(() => {localStorage.setItem("v3.sview", view);}, [view]);
  // On mount w/ highlight, scroll the row into view after a tick
  useEffect(() => {
    if (!highlightSym) return;
    const id = setTimeout(() => {
      const el = document.querySelector('[data-pos-sym="' + CSS.escape(highlightSym) + '"]');
      if (el) el.scrollIntoView({ block: "center", behavior: "smooth" });
    }, 120);
    return () => clearTimeout(id);
  }, [highlightSym]);

  if (!s) return (/*#__PURE__*/
    React.createElement("div", { style: { padding: "48px 32px", color: "var(--text-2)", fontFamily: "var(--font-mono)", fontSize: 13 } }, /*#__PURE__*/
    React.createElement("div", { style: { marginBottom: 8, color: "var(--text-3)", fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em" } }, "Strategy"), /*#__PURE__*/
    React.createElement("div", null, "Loading strategies\u2026"), /*#__PURE__*/
    React.createElement("div", { style: { marginTop: 16 } }, /*#__PURE__*/React.createElement("a", { style: { cursor: "pointer", color: "var(--text-2)" }, onClick: () => setRoute("portfolio") }, "\u2190 Back to Portfolio"))
    ));


  const positions = NTStore.positions.filter((p) => p.strat === s.code);
  const stratAlerts = NTStore.alerts.filter((a) => a.strat === s.code);

  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "page-head" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/
  React.createElement("div", { className: "page-crumb" }, /*#__PURE__*/React.createElement("a", { onClick: () => setRoute("portfolio") }, "\u2190 Portfolio"), " \xB7 ", s.code), /*#__PURE__*/
  React.createElement("div", { className: "page-title" }, s.name), /*#__PURE__*/
  React.createElement("div", { className: "dim", style: { fontSize: 12, marginTop: 4, fontFamily: "var(--font-mono)" } }, s.container, " \xB7 ", s.venue, " \xB7 ", s.mode)
  ), /*#__PURE__*/
  React.createElement("div", { style: { display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" } }, /*#__PURE__*/
  React.createElement("span", { style: { display: "inline-flex", alignItems: "center", gap: 8 } }, /*#__PURE__*/
  React.createElement("span", null, /*#__PURE__*/React.createElement("span", { className: "s-dot " + statusClass(s.status) }), statusLabel(s.status)), /*#__PURE__*/
  React.createElement(Heartbeat, { ageS: s.heartbeatAgoS }),
  s.reconcile && /*#__PURE__*/React.createElement(ReconChip, { state: s.reconcile.state,
    detail: s.reconcile.state ?
    "Recon " + s.reconcile.state + " · " + s.reconcile.confirmed + " confirmed / " + s.reconcile.pending + " pending / " + s.reconcile.conflict + " conflict / " + s.reconcile.unmanaged + " unmanaged · last cycle " + (s.reconcile.lastRunS != null ? s.reconcile.lastRunS + "s" : "—") + " ago" :
    "Reconciliation has not reported yet for this strategy" }), /*#__PURE__*/




  React.createElement("span", { className: "dim", style: { fontSize: 11, fontFamily: "var(--font-mono)" } }, "up ",
  s.uptimeHrs > 0 ? s.uptimeHrs + "h" : "—", " \xB7",
  " ", Number.isFinite(s.cpuPct) ? s.cpuPct + "% cpu" : "— cpu", " \xB7",
  " ", Number.isFinite(s.memMb) && s.memMb > 0 ? (s.memMb / 1024).toFixed(1) + "G" : "—"
  )
  ), /*#__PURE__*/
  React.createElement("div", { className: "view-seg" }, /*#__PURE__*/
  React.createElement("button", { className: view === "compact" ? "on" : "", onClick: () => setView("compact") }, "Compact"), /*#__PURE__*/
  React.createElement("button", { className: view === "detailed" ? "on" : "", onClick: () => setView("detailed") }, "Detailed")
  ), /*#__PURE__*/
  React.createElement("div", { className: "ibtn-row" },
  s.status === "running" ? /*#__PURE__*/
  React.createElement("button", { className: "ibtn warn", onClick: () => onAction({ title: "Pause entries", scope: s.code, severity: "med", description: "Block new entries; existing positions remain managed.", effects: ["New signals → rejected", "Exits + stops → still active"], confirmLabel: "Pause entries" }) }, "Pause") : /*#__PURE__*/
  React.createElement("button", { className: "ibtn", onClick: () => onAction({ title: "Resume entries", scope: s.code, severity: "med", description: "Re-enable entries.", effects: ["New signals accepted"], confirmLabel: "Resume" }) }, "Resume"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", title: "Force reconciliation vs Binance", onClick: () => onAction({ title: "Force reconciliation", scope: s.code, severity: "low", description: "Run a reconciliation cycle now against Binance positionRisk and openOrders.", effects: ["Fetch " + positions.length + " leg(s) from exchange", "Diff vs PG live_trades", "Write any drift to reconciliation_log"], confirmLabel: "Reconcile now" }) }, "Force recon"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn neg", title: "Emergency close all positions for this strategy", onClick: () => onAction({ title: "Emergency close · " + s.code, scope: s.code + " · " + positions.length + " open", severity: "high", description: "FLATTEN every open position for this strategy via market orders, then halt entries. Container keeps running; no restart.", effects: [positions.length + " positions → market-close", "Unrealised " + $fmt.signedUsd(s.pnlUnrealised) + " realised", "Entries paused", "Kill-switch for this strategy toggled on"], confirmWord: "EXIT " + s.code, confirmLabel: "Emergency close" }) }, "Emergency close")
  )
  )
  ),

  stratAlerts.length > 0 && /*#__PURE__*/
  React.createElement("div", { className: "strat-alerts" },
  stratAlerts.map((a, i) => /*#__PURE__*/
  React.createElement("div", { key: i, className: "strat-alert " + a.level }, /*#__PURE__*/
  React.createElement("span", { className: "chip " + (a.level === "warn" ? "warn" : "info"), style: { fontSize: 10 } }, a.level.toUpperCase()), /*#__PURE__*/
  React.createElement("span", { style: { fontWeight: 500, fontSize: 13 } }, a.title), /*#__PURE__*/
  React.createElement("span", { className: "dim", style: { fontSize: 12 } }, a.body), /*#__PURE__*/
  React.createElement("span", { className: "mono dim", style: { fontSize: 11, marginLeft: "auto" } }, $fmt.ago(a.t))
  )
  )
  ), /*#__PURE__*/



  React.createElement(StrategyKpi, { s: s, view: view }), /*#__PURE__*/

  React.createElement("div", { className: "sub-tabs", style: { marginTop: 22 } }, /*#__PURE__*/
  React.createElement("button", { className: tab === "overview" ? "on" : "", onClick: () => setTab("overview") }, "Overview ", /*#__PURE__*/React.createElement("span", { className: "dim" }, "\xB7 ", positions.length, " pos")), /*#__PURE__*/
  React.createElement("button", { className: tab === "performance" ? "on" : "", onClick: () => setTab("performance") }, "Performance"), /*#__PURE__*/
  React.createElement("button", { className: tab === "orders" ? "on" : "", onClick: () => setTab("orders") }, "Orders"), /*#__PURE__*/
  React.createElement("button", { className: tab === "logs" ? "on" : "", onClick: () => setTab("logs") }, "Logs"), /*#__PURE__*/
  React.createElement("button", { className: tab === "commands" ? "on" : "", onClick: () => setTab("commands") }, "Commands"),
  view === "detailed" && /*#__PURE__*/React.createElement("button", { className: tab === "risk" ? "on" : "", onClick: () => setTab("risk") }, _isFuturesStrategy(s) ? "Risk & Funding" : "Risk"),
  view === "detailed" && /*#__PURE__*/React.createElement("button", { className: tab === "plan" ? "on" : "", onClick: () => setTab("plan") }, "Plan"),
  view === "detailed" && /*#__PURE__*/React.createElement("button", { className: tab === "config" ? "on" : "", onClick: () => setTab("config") }, "Config"), /*#__PURE__*/
  React.createElement("button", { className: tab === "metadata" ? "on" : "", onClick: () => setTab("metadata") }, "Metadata")
  ),



  tab === "overview" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Strategy/Overview" }, /*#__PURE__*/React.createElement(StrategyOverview, { s: s, view: view, positions: positions, onAction: onAction, highlightSym: highlightSym })),
  tab === "performance" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Strategy/Performance" }, /*#__PURE__*/React.createElement(V3.PerformanceTab, { s: s })),
  tab === "orders" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Strategy/Orders" }, /*#__PURE__*/React.createElement(V3.OrdersTab, { s: s })),
  tab === "logs" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Strategy/Logs" }, /*#__PURE__*/React.createElement(StrategyLogsTab, { s: s })),
  tab === "commands" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Strategy/Commands" }, /*#__PURE__*/React.createElement(V3.CommandsTab, { s: s, onAction: onAction })),
  tab === "risk" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Strategy/Risk" }, /*#__PURE__*/React.createElement(StrategyRisk, { s: s })),
  tab === "plan" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Strategy/Plan" }, /*#__PURE__*/React.createElement(StrategyPlan, { s: s })),
  tab === "config" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Strategy/Config" }, /*#__PURE__*/React.createElement(StrategyConfig, { s: s })),
  tab === "metadata" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Strategy/Metadata" }, /*#__PURE__*/React.createElement(V3.MetadataTab, { s: s }))
  );
}

// Per-strategy logs filter (reuses the LogsTable by pre-filtering strat)
function StrategyLogsTab({ s }) {
  return (/*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/
    React.createElement("div", { className: "uc dim mb", style: { marginBottom: 10 } }, "Live stream \xB7 filtered to ", s.code), /*#__PURE__*/
    React.createElement(LogsTable, { defaultStrat: s.code }), /*#__PURE__*/
    React.createElement("div", { className: "sect" }, "Trade journal"), /*#__PURE__*/
    React.createElement(TradeJournalTable, { defaultStrat: s.code })
    ));

}

function StrategyKpi({ s, view }) {
  const compact = view === "compact";
  return (/*#__PURE__*/
    React.createElement("div", { className: "kpi-strip" + (compact ? " compact" : ""), style: { gridTemplateColumns: compact ? "repeat(5, 1fr)" : "repeat(6, 1fr)" } }, /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Equity"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, $fmt.usd(s.equity, 0)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "live + open uPnL")), /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "PnL today"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum", style: { color: s.pnlToday >= 0 ? "var(--pos)" : "var(--neg)" } }, $fmt.signedUsd(s.pnlToday)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "realised ", $fmt.signedUsd(s.pnlRealisedToday), " \xB7 unreal ", $fmt.signedUsd(s.pnlUnrealised))), /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "PnL 7d"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum", style: { color: s.pnl7d >= 0 ? "var(--pos)" : "var(--neg)" } }, $fmt.signedUsd(s.pnl7d, 0)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, $fmt.pct(s.pnl7dPct))), /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, (() => {
      const stratPos = (NTStore.positions || []).filter((p) => p.strat === s.code);
      const longN = stratPos.filter((p) => p.dir === "long").length;
      const shortN = stratPos.filter((p) => p.dir === "short").length;
      return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Positions"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, stratPos.length), /*#__PURE__*/React.createElement("div", { className: "k-s" }, longN, "L / ", shortN, "S open"));
    })()), /*#__PURE__*/
    React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Last signal"), /*#__PURE__*/React.createElement("div", { className: "k-v", style: { fontFamily: "var(--font-mono)", fontSize: 17 } }, $fmt.ago(s.lastSignal)), /*#__PURE__*/React.createElement("div", { className: "k-s" }, s.trades, " trades total")),
    !compact && /*#__PURE__*/React.createElement("div", { className: "kpi" }, /*#__PURE__*/React.createElement("div", { className: "k-l" }, "Sharpe / MDD"), /*#__PURE__*/React.createElement("div", { className: "k-v tnum" }, s.sharpe.toFixed(2), " ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 14 } }, "/"), " ", /*#__PURE__*/React.createElement("span", { style: { color: "var(--neg)" } }, Number.isFinite(s.mdd) ? s.mdd.toFixed(1) + "%" : "Unavailable")), /*#__PURE__*/React.createElement("div", { className: "k-s" }, "calmar ", s.calmar.toFixed(2)))
    ));

}

function StrategyOverview({ s, view, positions, onAction, highlightSym }) {
  const curve = (NTStore.equityRaw || {})[s.id] || (NTStore.equity || {})[s.id] || [];
  const [range, setRange] = useState("All");
  const [mode, setMode] = useState("line");
  const [showDD, setShowDD] = useState(false);
  const [equityDetail, setEquityDetail] = useState(null);
  const [refreshing, setRefreshing] = useState(false);

  // DP-10: fetch detail equity data on range/strategy change — no skip guard,
  // always re-fetch so stale data from a previous range doesn't linger.
  React.useEffect(() => {
    let cancelled = false;
    if (window.NTBus && NTBus.fetchEquity) {
      NTBus.fetchEquity(s.id, range).then(function (res) {
        if (!cancelled) setEquityDetail(res);
      });
    }
    return function () {cancelled = true;};
  }, [range, s.id]);

  const detailCurve = equityDetail && equityDetail.values || curve;
  const detailIsHourly = equityDetail ? equityDetail.isHourly : range === "1D";
  const realizedEnd = detailCurve.length ? detailCurve[detailCurve.length - 1] : Number.isFinite(+s.equity) ? +s.equity : 0;
  const liveUpl = Number.isFinite(+s.pnlUnrealised) ? +s.pnlUnrealised : 0;
  const liveMarkedEquity = realizedEnd + liveUpl;

  const sliced = useMemo(() => {
    // DP-10: use server-fetched detail curve if available; fall back to sparkline.
    const src = detailCurve;
    const n = src.length;
    // For server-fetched ranges (1D/1W/1M) the server already limits the window,
    // so take all points; for sparkline-only ranges slice locally.
    const map = { "1D": n, "1W": n, "1M": n, "3M": 90, "YTD": Math.min(n, 110), "All": n };
    const take = map[range] || n;
    return src.slice(Math.max(0, n - take));
  }, [detailCurve, range]);
  // Drawdown series
  const ddSeries = useMemo(() => {
    let peak = -Infinity;return sliced.map((v) => {peak = Math.max(peak, v);return (v - peak) / peak;});
  }, [sliced]);
  const color = s.pnl7d >= 0 ? "var(--pos)" : "var(--neg)";
  // DP-10: cadence comes from server detail response; 1D defaults to hourly
  const cadence = detailIsHourly ? "hourly" : "daily";
  const startDate = useMemo(() => {
    const d = new Date();
    if (cadence === "hourly") d.setHours(d.getHours() - sliced.length + 1);else
    d.setDate(d.getDate() - sliced.length + 1);
    return d;
  }, [sliced.length, cadence]);
  const periodReturnPct = sliced.length > 1 && sliced[0] > 0 ? (sliced[sliced.length - 1] - sliced[0]) / sliced[0] * 100 : null;
  const endDate = new Date();

  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { style: { display: "grid", gridTemplateColumns: view === "detailed" ? "2fr 1fr" : "1fr", gap: 16, marginTop: 16 } }, /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", padding: 16 } }, /*#__PURE__*/
  React.createElement("div", { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, marginBottom: 10, flexWrap: "wrap" } }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/
  React.createElement("div", { className: "uc dim" }, "Realized equity curve"), /*#__PURE__*/




  React.createElement("div", { className: "mono dim", style: { fontSize: 11, marginTop: 3 } },
  sliced.length === 0 ?
  "No equity samples yet — first sample lands when the strategy publishes one" :
  startDate.toISOString().slice(0, 10) + " → " + endDate.toISOString().slice(0, 10) + " · " + sliced.length + " " + (cadence === "hourly" ? "hourly" : "daily") + " point" + (sliced.length === 1 ? "" : "s")

  )
  ), /*#__PURE__*/
  React.createElement("div", { style: { display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" } }, /*#__PURE__*/
  React.createElement("div", { className: "view-seg" },
  ["1D", "1W", "1M", "3M", "YTD", "All"].map((r) => /*#__PURE__*/
  React.createElement("button", { key: r, className: range === r ? "on" : "", onClick: () => setRange(r) }, r)
  )
  ),

  range === "1D" && /*#__PURE__*/
  React.createElement("button", { className: "view-seg", disabled: refreshing, onClick: () => {
      setRefreshing(true);
      NTBus.fetchEquity(s.id, "1D").then(function (res) {
        setEquityDetail(res);setRefreshing(false);
      });
    }, style: { opacity: refreshing ? 0.5 : 1 } },
  refreshing ? "..." : "Refresh"
  ), /*#__PURE__*/

  React.createElement("div", { className: "view-seg" }, /*#__PURE__*/
  React.createElement("button", { className: mode === "line" ? "on" : "", onClick: () => setMode("line") }, "Line"), /*#__PURE__*/
  React.createElement("button", { className: mode === "bar" ? "on" : "", onClick: () => setMode("bar") }, "Bar")
  ), /*#__PURE__*/
  React.createElement("label", { style: { display: "inline-flex", alignItems: "center", gap: 6, fontSize: 11, color: "var(--text-2)", cursor: "pointer" } }, /*#__PURE__*/
  React.createElement("input", { type: "checkbox", checked: showDD, onChange: (e) => setShowDD(e.target.checked), style: { margin: 0 } }), "Drawdown overlay"

  )
  )
  ), /*#__PURE__*/
  React.createElement("div", { style: { color } }, /*#__PURE__*/
  React.createElement(EquityChart, { values: sliced, ddValues: showDD ? ddSeries : null, mode: mode, w: 820, h: 240, startDate: startDate, cadence: cadence, timestamps: equityDetail && equityDetail.timestamps, isHourly: detailIsHourly })
  ), /*#__PURE__*/
  React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 8, fontFamily: "var(--font-mono)", display: "flex", gap: 14, flexWrap: "wrap" } }, /*#__PURE__*/
  React.createElement("span", null, "start ", $fmt.usd(sliced[0] || 0, 0)), /*#__PURE__*/
  React.createElement("span", null, "end ", $fmt.usd(sliced[sliced.length - 1] || 0, 0)), /*#__PURE__*/
  React.createElement("span", { style: { color: liveUpl >= 0 ? "var(--pos)" : "var(--neg)" } }, "live marked equity ", $fmt.usd(liveMarkedEquity, 2)), /*#__PURE__*/
  React.createElement("span", null, "live uPnL ", $fmt.signedUsd(liveUpl, 2)), /*#__PURE__*/
  React.createElement("span", { style: { color: periodReturnPct === null ? "var(--text-2)" : periodReturnPct >= 0 ? "var(--pos)" : "var(--neg)" } }, "period return ", periodReturnPct === null ? "—" : (periodReturnPct >= 0 ? "+" : "") + periodReturnPct.toFixed(2) + "%"), /*#__PURE__*/
  React.createElement("span", null, "peak ", $fmt.usd(s.peakEquity, 0)), /*#__PURE__*/
  React.createElement("span", null, "dd from peak ", s.peakEquity > 0 ? ((s.equity - s.peakEquity) / s.peakEquity * 100).toFixed(2) + "%" : "—")
  )
  ),
  view === "detailed" && /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", padding: 16 } }, /*#__PURE__*/
  React.createElement("div", { className: "uc dim mb" }, "Description"),



  s.logic ? /*#__PURE__*/
  React.createElement("div", { style: { fontSize: 13, lineHeight: 1.65 } }, s.logic) : /*#__PURE__*/
  React.createElement("div", { style: { fontSize: 13, lineHeight: 1.65, color: "var(--text-2)", fontStyle: "italic" } }, "No logic summary published \u2014 strategy can publish one via", /*#__PURE__*/

  React.createElement("code", { style: { margin: "0 4px" } }, "set_metadata(\"logic_summary\", \"...\")"), "or it can be added to db._STRATEGY_LOGIC_DEFAULTS for the catalogue fallback."

  ),
  s.description && /*#__PURE__*/React.createElement("div", { className: "dim", style: { fontSize: 11, marginTop: 6, fontFamily: "var(--font-mono)" } }, s.description), /*#__PURE__*/

  React.createElement("div", { className: "uc dim mb", style: { marginTop: 16 } }, "How it trades"),


  (() => {
    const cfgs = (NTStore.config || []).filter((c) => c.scope === s.code);
    const pickV = (...keys) => {
      const row = cfgs.find((c) => keys.includes(String(c.key || "").toLowerCase()));
      return row ? String(row.value) : null;
    };
    const adpt = window.NTData && NTData._adapterConfig && NTData._adapterConfig.strategies || {};
    const a = adpt[s.id] || adpt[s.code] || {};
    const r = NTStore.regime || {};
    const re = (NTStore.riskEngine && NTStore.riskEngine.perStrategy || []).find((x) => x.strat === s.code) || {};
    const stake = pickV("stake_pct", "stake_fraction", "stake_amount", "position_size");
    const cap = re.maxNotional > 0 ? "$" + re.maxNotional.toLocaleString() : null;
    const atrP = pickV("atr_period", "wilder_period");
    const atrM = pickV("atr_mult", "atr_multiplier", "stop_mult");
    const tf = pickV("timeframe", "tf", "bar_interval");
    const univ = pickV("universe_size", "universe", "symbols_count");
    const haltDD = re.haltThresh != null ? Math.abs(re.haltThresh) * 100 : null;
    const seg = (label, val) => val != null ? /*#__PURE__*/
    React.createElement("span", null, /*#__PURE__*/React.createElement("span", { className: "dim" }, label, ": "), /*#__PURE__*/React.createElement("span", { className: "mono", style: { color: "var(--text)" } }, val)) : /*#__PURE__*/
    React.createElement("span", { className: "dim" }, label, ": ", /*#__PURE__*/React.createElement("span", { className: "mono" }, "\u2014"));
    return (/*#__PURE__*/
      React.createElement("div", { style: { fontSize: 12.5, lineHeight: 1.65, color: "var(--text-2)" } }, /*#__PURE__*/
      React.createElement("div", { style: { marginBottom: 6 } }, /*#__PURE__*/
      React.createElement("span", { className: "dim" }, "Runs on "), /*#__PURE__*/
      React.createElement("span", { className: "mono", style: { color: "var(--text)" } }, s.venue), /*#__PURE__*/
      React.createElement("span", { className: "dim" }, " in "), /*#__PURE__*/
      React.createElement("span", { className: "mono", style: { color: "var(--text)" } }, s.mode), /*#__PURE__*/
      React.createElement("span", { className: "dim" }, " mode"),
      a.account_type ? /*#__PURE__*/React.createElement("span", { className: "dim" }, " \xB7 ", a.account_type) : null
      ), /*#__PURE__*/
      React.createElement("div", { style: { display: "grid", gridTemplateColumns: "1fr 1fr", rowGap: 4, columnGap: 14, fontSize: 11.5 } },
      seg("position size", stake),
      seg("max notional/signal", cap),
      seg("ATR period", atrP),
      seg("ATR multiplier", atrM),
      seg("timeframe", tf),
      seg("universe size", univ ? univ + " symbols" : null),
      seg("drawdown halt", haltDD != null ? "−" + haltDD.toFixed(0) + "%" : null),
      seg("regime state", r.state ? r.state + (r.stateLabel ? " · " + r.stateLabel : "") : null)
      ),
      stake == null && cap == null && atrP == null && atrM == null && tf == null && univ == null && /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { marginTop: 8, fontSize: 11, fontStyle: "italic" } }, "No config keys published yet \u2014 run \"Reload\" or wait for first show_config response."

      )

      ));

  })(), /*#__PURE__*/

  React.createElement("div", { className: "uc dim mb", style: { marginTop: 16 } }, "Process"), /*#__PURE__*/



  React.createElement("div", { className: "hl-grid", style: { gridTemplateColumns: "1fr 1fr", gap: 0 } }, /*#__PURE__*/
  React.createElement("div", { className: "hl-cell", style: { padding: "8px 10px" } }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Uptime"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontSize: 14 } }, Number.isFinite(s.uptimeHrs) && s.uptimeHrs > 0 ? s.uptimeHrs + "h" : "—")), /*#__PURE__*/
  React.createElement("div", { className: "hl-cell", style: { padding: "8px 10px" } }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Memory"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontSize: 14 } }, Number.isFinite(s.memMb) && s.memMb > 0 ? (s.memMb / 1024).toFixed(1) + " GB" : "—")), /*#__PURE__*/
  React.createElement("div", { className: "hl-cell", style: { padding: "8px 10px" } }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "CPU"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontSize: 14 } }, Number.isFinite(s.cpuPct) ? s.cpuPct + "%" : "—")), /*#__PURE__*/
  React.createElement("div", { className: "hl-cell", style: { padding: "8px 10px" } }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Trades"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontSize: 14 } }, Number.isFinite(s.trades) ? s.trades : "—"))
  )
  )

  ),






  positions.length > 0 && (() => {
    const fresh = positions.filter((p) => p.staleSecs != null && p.staleSecs <= 60).length;
    const slow = positions.filter((p) => p.staleSecs != null && p.staleSecs > 60 && p.staleSecs <= 600).length;
    const stale = positions.length - fresh - slow;
    const maxStale = positions.reduce((m, p) => p.staleSecs != null && p.staleSecs > m ? p.staleSecs : m, 0);
    const nullN = positions.filter((p) => p.staleSecs == null).length;
    const overall = stale > 0 ? "neg" : slow > 0 ? "warn" : "pos";
    const overallLabel = stale > 0 ? "STALE" : slow > 0 ? "SLOW" : "OK";
    const fmtSecs = (s) => s == null ? "—" : s < 60 ? `${s.toFixed(0)}s` : s < 3600 ? `${(s / 60).toFixed(0)} min` : `${(s / 3600).toFixed(1)} h`;
    return (/*#__PURE__*/
      React.createElement("div", { className: "sect", style: { display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap", marginTop: 18 } }, /*#__PURE__*/
      React.createElement("span", null, "Data flow health"), /*#__PURE__*/
      React.createElement("span", { className: "chip " + overall, style: { fontSize: 10 }, title:
        stale > 0 ? `${stale} position(s) > 10 min stale — bridge actor may not be receiving ticks for these symbols. Check container logs for 'Seeded mark price subs' line.` :
        slow > 0 ? `${slow} position(s) 1–10 min stale — recovering or low-volume symbol` :
        "All positions receiving ticks within 60s" },
      overallLabel), /*#__PURE__*/
      React.createElement("span", { className: "dim", style: { fontSize: 11, fontFamily: "var(--font-mono)", fontWeight: 400, textTransform: "none", letterSpacing: 0 } }, /*#__PURE__*/
      React.createElement("span", { style: { color: "var(--pos)" } }, fresh, " fresh"),
      slow > 0 && /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 ", /*#__PURE__*/React.createElement("span", { style: { color: "var(--warn)" } }, slow, " slow")),
      stale > 0 && /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 ", /*#__PURE__*/React.createElement("span", { style: { color: "var(--neg)" } }, stale, " stale")),
      nullN > 0 && /*#__PURE__*/React.createElement(React.Fragment, null, " \xB7 ", nullN, " never received"),
      " · max staleness ", fmtSecs(maxStale)
      )
      ));

  })(), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "Open positions ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, textTransform: "none", letterSpacing: 0, marginLeft: 8, fontSize: 11 } }, positions.length, " legs \xB7 LTP / PnL / SL / ATR update every tick \xB7 click a row to modify")), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/
  React.createElement("th", null, "Leg"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/React.createElement("th", null, "Dir"), /*#__PURE__*/
  React.createElement("th", { className: "r" }, "Qty"), /*#__PURE__*/
  React.createElement("th", { className: "r" }, "Entry"), /*#__PURE__*/
  React.createElement("th", { className: "r", title: "Last traded price from Binance WS" }, "LTP"), /*#__PURE__*/
  React.createElement("th", { className: "r", title: "Unrealized PnL in quote currency and % of entry" }, "PnL \xB7 %"), /*#__PURE__*/
  React.createElement("th", { className: "r", title: "Stop-loss price and distance from LTP" }, "SL \xB7 dist"), /*#__PURE__*/
  React.createElement("th", { className: "r", title: "Wilder-14 ATR, quote units \u2014 used to size the stop" }, "ATR", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400 } }, "(14)")), /*#__PURE__*/




  React.createElement("th", { className: "r", title: "Notional locked in this leg (qty \xD7 LTP) and percent of strategy's allocated slice" }, "Capital \xB7 slice"), /*#__PURE__*/
  React.createElement("th", { className: "r", title: "Liquidation price (perps only)" }, "Liq"), /*#__PURE__*/
  React.createElement("th", { className: "c", title: "Reconciliation state vs exchange" }, "Recon"), /*#__PURE__*/
  React.createElement("th", null, "Age"), /*#__PURE__*/
  React.createElement("th", { className: "r" }, "Per-leg actions")
  )), /*#__PURE__*/
  React.createElement("tbody", null,
  positions.map((p, i) => {
    const sign = p.dir === "long" ? 1 : -1;
    const ltpKnown = p.ltp != null && Number.isFinite(p.ltp);
    const pnlKnown = p.pnl != null && Number.isFinite(p.pnl);
    const slDistPct = p.stop && ltpKnown ? sign * (p.ltp - p.stop) / p.ltp * 100 : null;
    const atrMult = p.stop && ltpKnown && p.atr ? sign * (p.ltp - p.stop) / p.atr : null;
    const liqDistPct = p.liq && ltpKnown ? sign * (p.ltp - p.liq) / p.ltp * 100 : null;
    const reconMap = {
      confirmed: { cls: "pos", label: "OK", tip: "Confirmed — exchange state matches PG live_trades" },
      pending: { cls: "warn", label: "PEND", tip: "Pending — reconciliation in progress" },
      conflict: { cls: "neg", label: "CONF", tip: "Conflict — size or side drift detected, inspect reconciliation_log" },
      unmanaged: { cls: "info", label: "UNMG", tip: "Unmanaged — exists on exchange but not tracked by this strategy" }
    };
    const r = reconMap[p.recon] || reconMap.confirmed;
    return (/*#__PURE__*/
      React.createElement("tr", { key: i, "data-pos-sym": p.sym, className: highlightSym === p.sym ? "pos-highlight" : "" }, /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, String(i + 1).padStart(2, "0")), /*#__PURE__*/
      React.createElement("td", { className: "mono", style: { fontWeight: 500 } }, p.sym), /*#__PURE__*/
      React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (p.dir === "long" ? "pos" : "neg"), style: { fontSize: 10 } }, p.dir.toUpperCase())), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, $fmt.qty(p.qty)), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, $fmt.qty(p.entry)), /*#__PURE__*/
      React.createElement("td", { className: "r mono", style: { fontWeight: 500 } },
      (() => {
        // Staleness dot: green ≤30s, amber 30–120s, red >120s, grey null.
        // Source: live_trades.last_price_ts written by NUIBridgeActor's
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
      p.ltp == null ? /*#__PURE__*/React.createElement("span", { className: "dim" }, "unknown") : $fmt.qty(p.ltp)
      ), /*#__PURE__*/
      React.createElement("td", { className: "r mono", style: { color: pnlKnown ? p.pnl >= 0 ? "var(--pos)" : "var(--neg)" : "var(--text-2)" } },
      p.pnl == null ? /*#__PURE__*/React.createElement("span", { className: "dim" }, "unknown") : $fmt.signedUsd(p.pnl), /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 10, fontFamily: "var(--font-mono)", opacity: .75 } },
      p.pnl == null ? "mark missing" : $fmt.pct(p.pnlPct)
      )
      ), /*#__PURE__*/
      React.createElement("td", { className: "r mono" },
      p.stop ? /*#__PURE__*/React.createElement(React.Fragment, null,
      p.stop, /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 10, fontFamily: "var(--font-mono)", opacity: .75, color: slDistPct < 1 ? "var(--warn)" : "inherit" } },
      slDistPct == null ? "—" : (slDistPct >= 0 ? "+" : "") + slDistPct.toFixed(2) + "%"
      )
      ) : /*#__PURE__*/React.createElement("span", { className: "dim" }, "\u2014")
      ), /*#__PURE__*/
      React.createElement("td", { className: "r mono dim", title: p.stop && p.atr && atrMult != null ? `Stop is ${atrMult.toFixed(2)}× ATR from LTP` : "No stop · spot or SL managed externally" },
      p.atr == null ? /*#__PURE__*/React.createElement("span", { className: "dim" }, "\u2014") :
      p.atr < 0.01 ? p.atr.toFixed(4) :
      p.atr < 1 ? p.atr.toFixed(3) :
      p.atr.toFixed(2),
      p.stop && p.atr != null && atrMult != null && /*#__PURE__*/React.createElement("div", { style: { fontSize: 10, opacity: .75 } }, atrMult.toFixed(1), "\xD7")
      ), /*#__PURE__*/
      React.createElement("td", { className: "r mono" },
      p.notional > 0 ? /*#__PURE__*/React.createElement(React.Fragment, null,




      $fmt.usdSmart(p.notional), /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 10, fontFamily: "var(--font-mono)", opacity: .75,
          color: p.slicePct != null && p.slicePct > 50 ? "var(--warn)" : "inherit" },
        title: p.slicePct != null ? `${p.slicePct.toFixed(4)}% of strategy slice` : "Slice % unavailable" },
      p.slicePct != null ? $fmt.pctSmart(p.slicePct) : "—"
      )
      ) : /*#__PURE__*/React.createElement("span", { className: "dim" }, "\u2014")
      ), /*#__PURE__*/
      React.createElement("td", { className: "r mono", style: { color: p.liq ? liqDistPct < 20 ? "var(--warn)" : "inherit" : "var(--text-3)" } },
      p.liq ? /*#__PURE__*/React.createElement(React.Fragment, null,
      p.liq, /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 10, fontFamily: "var(--font-mono)", opacity: .75 } }, liqDistPct.toFixed(1), "%")
      ) : "—"
      ), /*#__PURE__*/
      React.createElement("td", { className: "c" }, /*#__PURE__*/
      React.createElement("span", { className: "chip " + r.cls, style: { fontSize: 10 }, title: r.tip }, r.label)
      ), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, p.age), /*#__PURE__*/
      React.createElement("td", { className: "r" }, /*#__PURE__*/
      React.createElement("div", { className: "ibtn-row", style: { justifyContent: "flex-end" } }, /*#__PURE__*/








      React.createElement("button", { className: "ibtn", title: "Modify size (reduce only)", onClick: () => onAction({
          title: "Reduce size",
          scope: s.code + " · " + p.sym + " · " + p.dir.toUpperCase() + " " + p.qty,
          severity: "med",
          // _tradeId must be a real position/row id — NOT the symbol —
          // so the `if (!action._tradeId)` guard in _dispatchAction
          // can fall through to a warning. Symbol travels separately
          // under _symbol. Backend (manager.reduce_position) also
          // rejects symbol-string trade_ids: fetch_trade_by_nt_position_id
          // returns None and the missing-row 409 fires.
          _tradeId: p.id || p._nt_position_id || p._iid,
          _symbol: p.sym,
          _strategyId: s.id,
          description: "Reduce this leg with a reduce-only market order. Choose how much of the current position to close — the remainder stays open under the same stop.",
          inputs: [{
            key: "reducePct", kind: "slider-pct", label: "Reduce by",
            min: 5, max: 100, step: 5, default: 25,
            quickPicks: [25, 50, 75, 100],
            preview: (v) => {
              const closeQty = +(p.qty * v / 100).toPrecision(6);
              const remainQty = +(p.qty - closeQty).toPrecision(6);
              const pnlKnown = p.pnl != null && Number.isFinite(p.pnl);
              const realisedText = pnlKnown ?
              `realises ${$fmt.signedUsd(+(p.pnl * v / 100).toFixed(2))} @ mark` :
              "realised PnL unknown until mark returns";
              return `Close ${closeQty} ${p.sym} · remaining ${remainQty} ${p.sym} · ${realisedText}`;
            }
          }],
          effects: (vals) => {
            const v = vals.reducePct || 25;
            const closeQty = +(p.qty * v / 100).toPrecision(6);
            const pnlKnown = p.pnl != null && Number.isFinite(p.pnl);
            return [
            "Reduce-only " + (p.dir === "long" ? "SELL" : "BUY") + " " + closeQty + " " + p.sym + " @ market",
            pnlKnown ?
            "Realises " + $fmt.signedUsd(+(p.pnl * v / 100).toFixed(2)) + " into live_trades" :
            "Realised PnL unknown until mark returns",
            v === 100 ? "Position fully closed · stop order cancelled" : "Stop order size adjusted to new qty"];

          },
          confirmLabel: "Send reduce order"
        }) }, "Reduce"),
      p.recon !== "confirmed" && /*#__PURE__*/React.createElement("button", { className: "ibtn", title: "Re-reconcile this leg", onClick: () => onAction({ title: "Reconcile leg", scope: s.code + " · " + p.sym, severity: "low", description: "Force a reconciliation cycle for this leg against Binance positionRisk.", effects: ["Fetch live position from exchange", "Compare vs PG snapshot", "Log any drift to reconciliation_log"] }) }, "Recon"), /*#__PURE__*/
      React.createElement("button", { className: "ibtn warn", title: "Force-exit this leg", onClick: () => onAction({
          title: "Force-exit leg",
          scope: s.code + " · " + p.sym + " · " + p.dir.toUpperCase() + " " + p.qty,
          severity: "high",
          // _tradeId must be a real position/row id — NOT the symbol —
          // so `if (!action._tradeId)` in _dispatchAction triggers the
          // "falling back to Emergency close" warning instead of being
          // silently masked by the symbol. Symbol is carried in _symbol.
          _tradeId: p.id || p._nt_position_id || p._iid,
          _symbol: p.sym,
          _strategyId: s.id,
          description: "Close this leg via the Actor command bus (MARKET order). Takes liquidity — slippage possible on thin books.",
          inputs: [],
          effects: () => {
            const side = p.dir === "long" ? "SELL" : "BUY";
            const pnlKnown = p.pnl != null && Number.isFinite(p.pnl);
            return [
            "Market " + side + " " + p.qty + " " + p.sym,
            pnlKnown ?
            "Realised PnL settled (~" + $fmt.signedUsd(p.pnl) + " @ mark)" :
            "Realised PnL unknown until mark returns",
            "Stop order cancelled"];

          },
          confirmWord: "EXIT",
          confirmLabel: "Send exit"
        }) }, "Exit")
      )
      )
      ));

  }),
  positions.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "13", style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, "No open positions."))
  )
  )
  )
  );
}

// ===== Equity chart (line or bar) with dated axes, grid, drawdown overlay =====
// Accepts `startDate` (Date) + `cadence` ("daily"|"hourly") to label the x-axis with real dates.
// Y-axis renders with 4 gridlines + $ labels. Drawdown overlay uses right-side % axis.
function EquityChart({ values, ddValues, mode = "line", w = 820, h = 240, startDate, cadence = "daily", timestamps, isHourly }) {
  if (!values || !values.length) return null;
  const padL = 58,padR = ddValues ? 52 : 14,padT = 12,padB = 28;
  const iw = w - padL - padR,ih = h - padT - padB;
  // ── Y domain: nice, padded, decimal-aware (INT-035) ───────────────────────
  // Fleet equity curves live in a sub-dollar band around the ~$400 initial
  // stake. A raw min..max scale with $-rounded tick labels renders five
  // identical "$400" ticks (axis is uninformative + literally wrong) and pins
  // flat/edge samples to the frame border. Build a padded "nice" domain and
  // derive tick decimals from the step so the axis reads accurately at any span.
  // Domain is computed over the finite subset so a stray NaN/Inf can't blank it.
  const finite = values.filter((v) => Number.isFinite(v));
  if (!finite.length) return null;
  const dataMin = Math.min(...finite),dataMax = Math.max(...finite);
  const niceNum = (range, round) => {
    if (!(range > 0)) return 1;
    const exp = Math.floor(Math.log10(range));
    const frac = range / Math.pow(10, exp);
    const nf = round ? frac < 1.5 ? 1 : frac < 3 ? 2 : frac < 7 ? 5 : 10 :
    frac <= 1 ? 1 : frac <= 2 ? 2 : frac <= 5 ? 5 : 10;
    return nf * Math.pow(10, exp);
  };
  let dMin = dataMin,dMax = dataMax;
  const rawSpan = dataMax - dataMin;
  if (rawSpan <= 1e-9) {
    // Perfectly flat series — symmetric band so the line sits centred, not on
    // an edge. ~0.25% of the level (≈±$1 at the $400 stake), floored at half a
    // cent so tiny/zero balances still get a visible band.
    const bandPad = Math.max(Math.abs(dataMin) * 0.0025, 0.005);
    dMin -= bandPad;dMax += bandPad;
  } else {
    const pad = rawSpan * 0.08; // 8% headroom top + bottom
    dMin -= pad;dMax += pad;
  }
  const yStep = niceNum((dMax - dMin) / 4, true);
  const min = Math.floor(dMin / yStep) * yStep; // nice axis floor
  const max = Math.ceil(dMax / yStep) * yStep; // nice axis ceiling
  const span = max - min || 1;
  const scaleY = (v) => padT + ih - (v - min) / span * ih;
  const scaleX = (i) => padL + i / (values.length - 1 || 1) * iw;
  const linePath = values.map((v, i) => (i === 0 ? "M" : "L") + scaleX(i) + " " + scaleY(v)).join(" ");
  const areaPath = linePath + " L " + scaleX(values.length - 1) + " " + (padT + ih) + " L " + scaleX(0) + " " + (padT + ih) + " Z";
  const barW = Math.max(1, iw / values.length - 1);

  // Y ticks — walk the nice domain in yStep increments.
  const yTicks = [];
  for (let v = min; v <= max + yStep * 1e-6; v += yStep) yTicks.push({ y: scaleY(v), v });
  // Tick-label formatting. Decimals are derived from the step *at the label's
  // own magnitude scale* ($, k, or M) so no two adjacent ticks ever collapse to
  // the same string — the exact defect this fix exists to kill, at any balance.
  // Negatives render as -$x (not $-x) so futures losses / zero-crossings read right.
  const decFor = (scale) => Math.max(0, Math.min(6, Math.ceil(-Math.log10(yStep / scale))));
  const fmtY = (v) => {
    const sign = v < 0 ? "-" : "";
    const a = Math.abs(v);
    if (a >= 1e6) return sign + "$" + (a / 1e6).toFixed(Math.max(2, decFor(1e6))) + "M";
    if (a >= 1e3) return sign + "$" + (a / 1e3).toFixed(Math.max(1, decFor(1e3))) + "k";
    return sign + "$" + a.toFixed(decFor(1));
  };

  // X ticks — dated
  // DP-10: use server-provided timestamps when available; fall back to arithmetic.
  const hourly = isHourly != null ? isHourly : cadence === "hourly";
  const base = startDate ? new Date(startDate) : new Date(Date.now() - values.length * 86400000);
  const dateAt = (i) => {
    if (timestamps && timestamps[i] != null) return new Date(timestamps[i] * 1000);
    const d = new Date(base);
    if (hourly) d.setHours(d.getHours() + i);else
    d.setDate(d.getDate() + i);
    return d;
  };
  const fmtDate = (d) => {
    if (hourly) return (d.getHours() + "").padStart(2, "0") + ":00";
    const m = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][d.getMonth()];
    return m + " " + d.getDate();
  };
  const tickCount = Math.min(6, values.length);
  const xTicks = Array.from({ length: tickCount }, (_, k) => {
    const i = Math.round(k / (tickCount - 1 || 1) * (values.length - 1));
    return { i, x: scaleX(i), label: fmtDate(dateAt(i)) };
  });

  // Drawdown right-axis
  const ddMin = ddValues ? Math.min(...ddValues, -0.001) : 0;
  const ddScaleY = (v) => padT + ih - (v - ddMin) / (0 - ddMin || 1) * ih;
  const ddTicks = ddValues ? [0, ddMin * 0.5, ddMin].map((v) => ({ y: ddScaleY(v), v })) : [];

  return (/*#__PURE__*/
    React.createElement("svg", { width: w, height: h, style: { display: "block", width: "100%", height: h, overflow: "visible" }, viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "none" }, /*#__PURE__*/

    React.createElement("rect", { x: padL, y: padT, width: iw, height: ih, fill: "none", stroke: "var(--line)", strokeWidth: "1" }),


    yTicks.map((t, k) => {
      const edge = k === 0 || k === yTicks.length - 1; // first/last tick = frame border
      return (/*#__PURE__*/
        React.createElement("g", { key: k }, /*#__PURE__*/
        React.createElement("line", { x1: padL, x2: padL + iw, y1: t.y, y2: t.y, stroke: "var(--line)", strokeWidth: "0.5", strokeDasharray: edge ? "0" : "2 3", opacity: edge ? 1 : 0.55 }), /*#__PURE__*/
        React.createElement("text", { x: padL - 8, y: t.y + 3, textAnchor: "end", style: { fontSize: 10, fontFamily: "var(--font-mono)", fill: "var(--text-3)" } }, fmtY(t.v))
        ));
    }), /*#__PURE__*/


    React.createElement("text", { x: padL - 46, y: padT + ih / 2, textAnchor: "middle", transform: `rotate(-90 ${padL - 46} ${padT + ih / 2})`,
      style: { fontSize: 9, fontFamily: "var(--font-mono)", fill: "var(--text-3)", letterSpacing: "0.1em", textTransform: "uppercase" } }, "Equity (USD)"),


    xTicks.map((t, k) => /*#__PURE__*/
    React.createElement("g", { key: k }, /*#__PURE__*/
    React.createElement("line", { x1: t.x, x2: t.x, y1: padT, y2: padT + ih, stroke: "var(--line)", strokeWidth: "0.5", strokeDasharray: "2 3", opacity: "0.4" }), /*#__PURE__*/
    React.createElement("line", { x1: t.x, x2: t.x, y1: padT + ih, y2: padT + ih + 4, stroke: "var(--text-3)", strokeWidth: "1" }), /*#__PURE__*/
    React.createElement("text", { x: t.x, y: padT + ih + 16, textAnchor: "middle", style: { fontSize: 10, fontFamily: "var(--font-mono)", fill: "var(--text-3)" } }, t.label)
    )
    ), /*#__PURE__*/


    React.createElement("text", { x: padL + iw / 2, y: h - 4, textAnchor: "middle",
      style: { fontSize: 9, fontFamily: "var(--font-mono)", fill: "var(--text-3)", letterSpacing: "0.1em", textTransform: "uppercase" } }, "Date"),


    mode === "line" && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("path", { d: areaPath, fill: "currentColor", opacity: "0.08" }), /*#__PURE__*/
    React.createElement("path", { d: linePath, fill: "none", stroke: "currentColor", strokeWidth: "1.5", strokeLinecap: "round", strokeLinejoin: "round" })
    ),
    mode === "bar" && values.map((v, i) => {
      const prev = i === 0 ? v : values[i - 1];
      const up = v >= prev;
      const y0 = scaleY(v),y1 = scaleY(prev);
      const top = Math.min(y0, y1),hgt = Math.max(1, Math.abs(y0 - y1));
      return /*#__PURE__*/React.createElement("rect", { key: i, x: scaleX(i) - barW / 2, y: top, width: barW, height: hgt, fill: up ? "currentColor" : "var(--text-3)", opacity: up ? 1 : 0.45 });
    }),


    ddValues && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("path", { d: ddValues.map((v, i) => (i === 0 ? "M" : "L") + scaleX(i) + " " + ddScaleY(v)).join(" "),
      fill: "none", stroke: "var(--neg)", strokeWidth: "1.1", strokeDasharray: "3 3", opacity: "0.75" }),
    ddTicks.map((t, k) => /*#__PURE__*/
    React.createElement("text", { key: k, x: padL + iw + 6, y: t.y + 3, style: { fontSize: 10, fontFamily: "var(--font-mono)", fill: "var(--neg)" } }, (t.v * 100).toFixed(1), "%")
    ), /*#__PURE__*/
    React.createElement("text", { x: padL + iw + 46, y: padT + ih / 2, textAnchor: "middle", transform: `rotate(90 ${padL + iw + 46} ${padT + ih / 2})`,
      style: { fontSize: 9, fontFamily: "var(--font-mono)", fill: "var(--neg)", letterSpacing: "0.1em", textTransform: "uppercase" } }, "Drawdown")
    )
    ));

}

function StrategyOrders({ s }) {
  const fills = NTStore.fills.filter((f) => f.strat === s.code);
  return (/*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "When"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/React.createElement("th", null, "Side"), /*#__PURE__*/React.createElement("th", null, "Kind"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Px"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Qty"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Fee"), /*#__PURE__*/React.createElement("th", null, "Status"))), /*#__PURE__*/
    React.createElement("tbody", null,
    fills.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "8", style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, "No recent orders.")),
    fills.map((f, i) => /*#__PURE__*/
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
    ));

}

function StrategyActions({ s, positions, onAction }) {
  const A = (opts) => () => onAction(opts);
  return (/*#__PURE__*/
    React.createElement("div", { className: "ctl-grid", style: { gridTemplateColumns: "1fr" } }, /*#__PURE__*/
    React.createElement("div", { className: "ctl-card" }, /*#__PURE__*/
    React.createElement("h4", null, "Strategy-level controls ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, fontSize: 11, marginLeft: 8, textTransform: "none", letterSpacing: 0 } }, "per-leg controls live on the Positions tab")), /*#__PURE__*/
    React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Pause entries"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Block new signals. Existing legs keep running.")), /*#__PURE__*/React.createElement("button", { className: "ibtn warn", onClick: A({ title: "Pause entries", scope: s.code, severity: "med", description: "Block new entries on this strategy. Existing legs continue to be managed (stops, exits).", effects: ["New signals → rejected", "Exits + stops → still active", "Strategy state → PAUSED"] }) }, "Pause")), /*#__PURE__*/
    React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Resume entries"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Re-enable new signals.")), /*#__PURE__*/React.createElement("button", { className: "ibtn", onClick: A({ title: "Resume entries", scope: s.code, severity: "med", description: "Re-enable entries on this strategy.", effects: ["New signals accepted", "Strategy state → RUNNING"] }) }, "Resume")), /*#__PURE__*/
    React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Reconcile now"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Run reconciliation cycle against Binance /fapi/v2/positionRisk.")), /*#__PURE__*/React.createElement("button", { className: "ibtn", onClick: A({ title: "Reconcile now", scope: s.code, severity: "low", description: "Trigger an on-demand reconciliation cycle.", effects: ["Fetch positions from Binance", "Compare against PG state", "Log any drift to reconciliation_log"] }) }, "Reconcile")), /*#__PURE__*/
    React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Reload config (hot)"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Re-read YAML \u2192 apply runtime-mutable keys only.")), /*#__PURE__*/React.createElement("button", { className: "ibtn", onClick: A({ title: "Reload config", scope: s.code, severity: "med", description: "Re-read strategy YAML and apply runtime-safe keys.", effects: ["YAML reparsed", "Hot-reload keys applied", "Restart-required keys ignored with warning"] }) }, "Reload")), /*#__PURE__*/
    React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Restart container"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Full restart. Will drop + re-subscribe to MessageBus.")), /*#__PURE__*/React.createElement("button", { className: "ibtn neg", onClick: A({ title: "Restart container", scope: s.code + " · " + s.container, severity: "high", description: "Restart the docker container. Actor state rebuilds from PG.", effects: ["docker restart " + s.container, "Actor reconnects to MessageBus", "State rehydrated from live_trades + order_events"], confirmWord: "RESTART" }) }, "Restart")), /*#__PURE__*/
    React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Stop container"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Stop container. Positions stay open on Binance.")), /*#__PURE__*/React.createElement("button", { className: "ibtn neg", onClick: A({ title: "Stop container", scope: s.code + " · " + s.container, severity: "high", description: "Stop docker container. Open positions remain on Binance and are NOT closed.", effects: ["Container stopped", "Strategy process killed", "Open positions remain on exchange"], confirmWord: "STOP" }) }, "Stop"))
    )
    ));

}

function StrategyRisk({ s }) {
  const riskCfg = NTStore.config.filter((c) => c.scope === s.code || c.scope === "global");
  const re = NTStore.riskEngine || { perStrategy: [], rejections: [] };
  const riskRow = re.perStrategy.find((r) => r.strat === s.code) || {};
  const isFutures = _isFuturesStrategy(s);
  const haltPct = riskRow.haltThresh != null ? (Math.abs(riskRow.haltThresh) * 100).toFixed(0) + "%" : "—";
  const curDdPct = s.peakEquity > 0 ? ((s.equity - s.peakEquity) / s.peakEquity * 100).toFixed(2) + "%" : "—";
  const maxNot = riskRow.maxNotional > 0 ? $fmt.usd(riskRow.maxNotional, 0) : "—";
  const now24h = Date.now() - 86400000;
  const rej24h = re.rejections.filter((r) => r.strat === s.code && r.t > now24h).length;
  const stakeCfg = riskCfg.find((c) => ["stake_pct", "stake_fraction", "stake_amount"].includes((c.key || "").toLowerCase()));
  const stakeTxt = stakeCfg ? stakeCfg.value : "—";
  const bases = riskRow.drawdownBases || {};
  const life = bases.lifetime_high_water || {};
  const approved = bases.operator_approval || {};
  const restart = bases.container_restart || {};
  const basisPct = (b) => b.available && Number.isFinite(+b.drawdown) ?
  (+b.drawdown * 100).toFixed(2) + "%" : b.display || "Unavailable";
  const restartDetail = [restart.state, restart.source,
  restart.event_id ? "event " + restart.event_id : null,
  restart.established_at != null && Number.isFinite(+restart.established_at) ? "established " + new Date(+restart.established_at * 1000).toISOString() : null,
  restart.age_s != null && Number.isFinite(+restart.age_s) ? "age " + (restart.age_s < 3600 ? Math.floor(restart.age_s / 60) + "m" : (restart.age_s / 3600).toFixed(1) + "h") : null].
  filter(Boolean).join(" · ");
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "hl-grid" }, /*#__PURE__*/
  React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Max drawdown halt"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, haltPct !== "—" ? "−" + haltPct : "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "curr ", curDdPct)), /*#__PURE__*/
  React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Stake fraction"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, stakeTxt), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "from show_config \xB7 risk-engine cap")), /*#__PURE__*/
  React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Max notional/order"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, maxNot), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "risk-engine cap")), /*#__PURE__*/
  React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Rejections (24h)"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { color: rej24h > 0 ? "var(--warn)" : "inherit" } }, rej24h), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "from risk engine log"))
  ), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "Drawdown bases \xB7 server-calculated"), /*#__PURE__*/
  React.createElement("div", { className: "hl-grid" }, /*#__PURE__*/
  React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Lifetime high-water"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, basisPct(life)), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "continuous across restarts \xB7 peak ", $fmt.usd(life.baseline_equity, 0))), /*#__PURE__*/
  React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Since approved resume"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontSize: 14 } }, basisPct(approved)), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "independent typed operator basis")), /*#__PURE__*/
  React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Since container restart"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontSize: 14 } }, restart.available ? basisPct(restart) : restart.state === "PENDING" || restart.state === "ACTUATED" ? "Unavailable — awaiting first post-restart equity" : basisPct(restart)), /*#__PURE__*/React.createElement("div", { className: "h-s" }, restartDetail || "no trusted restart event"))
  ),

  isFutures && (() => {
    const ip = window.NTData && NTData._indexPrices || {};
    const codeIids = NTStore.positions.filter((p) => p.strat === s.code).map((p) => p._iid).filter(Boolean);
    const rows = codeIids.
    map((iid) => ({ iid, d: ip[iid] })).
    filter((x) => x.d);
    if (!rows.length) return null;
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "sect" }, "Index / basis \xB7 per instrument"), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Instrument"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Mark"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Index"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Basis %"), /*#__PURE__*/React.createElement("th", null, "Updated"))), /*#__PURE__*/
    React.createElement("tbody", null,
    rows.map(({ iid, d }, i) => {
      const finite = (v) => Number.isFinite(+v) ? +v : null;
      const mark = finite(d.mark_price) ?? finite(d.last_price);
      const index = finite(d.index_price);
      const basis = finite(d.basis_pct) ?? (
      mark != null && index > 0 ? (mark - index) / index * 100 : null);
      const ts = d.ts_event ? d.ts_event / 1e6 : Date.now();
      return (/*#__PURE__*/
        React.createElement("tr", { key: i }, /*#__PURE__*/
        React.createElement("td", { className: "mono" }, iid.replace(/\..*$/, "")), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, mark != null ? $fmt.usd(mark) : "—"), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, index != null ? $fmt.usd(index) : "—"), /*#__PURE__*/
        React.createElement("td", { className: "r mono " + (basis != null && basis < 0 ? "neg" : basis != null && basis > 0 ? "pos" : "") }, basis != null ? basis.toFixed(3) + "%" : "—"), /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(ts))
        ));

    })
    )
    )
    )
    );
  })(),

  isFutures && /*#__PURE__*/React.createElement("div", { className: "sect" }, "Funding adjustments \xB7 24h"),
  isFutures && (() => {
    const rows = window.NTData && NTData._stratFunding && NTData._stratFunding[s.code] || [];
    const sumByInstr = rows.reduce((acc, r) => {
      const k = (r.instrument_id || "").replace(/\.BINANCE-PERP-USDT$/, "USDT").replace(/\..*$/, "") || "—";
      acc[k] = (acc[k] || 0) + (r.pnl_change || 0);
      return acc;
    }, {});
    const cumTotal = Object.values(sumByInstr).reduce((a, b) => a + b, 0);
    return /*#__PURE__*/React.createElement(React.Fragment, null,
    rows.length > 0 && /*#__PURE__*/
    React.createElement("div", { className: "hl-grid", style: { marginBottom: 10 } }, /*#__PURE__*/
    React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Cumulative (24h)"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { color: cumTotal >= 0 ? "var(--pos)" : "var(--neg)" } }, $fmt.signedUsd(cumTotal)), /*#__PURE__*/React.createElement("div", { className: "h-s" }, rows.length, " events across ", Object.keys(sumByInstr).length, " instrument", Object.keys(sumByInstr).length === 1 ? "" : "s")),
    Object.entries(sumByInstr).slice(0, 3).map(([k, v]) => /*#__PURE__*/
    React.createElement("div", { key: k, className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, k), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { color: v >= 0 ? "var(--pos)" : "var(--neg)" } }, $fmt.signedUsd(v)), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "cumulative"))
    )
    ), /*#__PURE__*/

    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "When"), /*#__PURE__*/React.createElement("th", null, "Instrument"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Adjustment"), /*#__PURE__*/React.createElement("th", null, "Effect"))), /*#__PURE__*/
    React.createElement("tbody", null,
    rows.length === 0 ? /*#__PURE__*/
    React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: 4, className: "dim", style: { textAlign: "center", padding: 10 } }, "No funding payments in last 24h")) :
    rows.slice(0, 20).map((r, i) => {
      const tsMs = r.ts_event ? r.ts_event / 1e6 : r.created_at ? new Date(r.created_at).getTime() : 0;
      const adj = r.pnl_change || 0;
      const neg = adj < 0;
      return (/*#__PURE__*/
        React.createElement("tr", { key: i }, /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(tsMs)), /*#__PURE__*/
        React.createElement("td", { className: "mono" }, (r.instrument_id || "").replace(/\.BINANCE-PERP-USDT$/, "USDT").replace(/\..*$/, "")), /*#__PURE__*/
        React.createElement("td", { className: "r mono " + (neg ? "neg" : "pos") }, $fmt.signedUsd(adj)), /*#__PURE__*/
        React.createElement("td", null, neg ? "paid funding" : "received funding")
        ));

    })
    )
    )
    )
    );
  })(), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "Risk parameters"), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Key"), /*#__PURE__*/React.createElement("th", null, "Scope"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Value"), /*#__PURE__*/React.createElement("th", null, "Type"), /*#__PURE__*/React.createElement("th", null, "Bounds"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Edit"))), /*#__PURE__*/
  React.createElement("tbody", null,
  riskCfg.map((c, i) => /*#__PURE__*/
  React.createElement("tr", { key: i }, /*#__PURE__*/React.createElement("td", { className: "mono", style: { fontWeight: 500, fontSize: 12 } }, c.key), /*#__PURE__*/React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip", style: { fontSize: 10 } }, c.scope)), /*#__PURE__*/React.createElement("td", { className: "r mono" }, String(c.value)), /*#__PURE__*/React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, c.type), /*#__PURE__*/React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, c.bounds), /*#__PURE__*/React.createElement("td", { className: "r" }, /*#__PURE__*/React.createElement("button", { className: "ibtn" }, "Edit")))
  )
  )
  )
  )
  );
}

function StrategyPlan({ s }) {
  const r = NTStore.regime || {};
  const cfg = (NTStore.config || []).filter((c) => c.scope === s.code);
  const pick = (...keys) => {
    const row = cfg.find((c) => keys.includes((c.key || "").toLowerCase()));
    return row ? row.value : null;
  };
  const universe = pick("universe_size", "universe", "symbols_count");
  const alpha = pick("alpha_floor", "momentum_alpha_floor");
  const fundLo = pick("funding_lo", "funding_min", "funding_band_lo");
  const fundHi = pick("funding_hi", "funding_max", "funding_band_hi");
  const atrMult = pick("atr_mult", "atr_multiplier", "stop_mult");
  const atrPeriod = pick("atr_period", "wilder_period");
  const timeframe = pick("timeframe", "tf", "bar_interval");
  const lMult = r.longMult != null ? Number(r.longMult).toFixed(1) : "—";
  const sMult = r.shortMult != null ? Number(r.shortMult).toFixed(1) : "—";
  const state = r.state || "—";
  const label = r.stateLabel || "unknown";
  return (/*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", padding: 22 } }, /*#__PURE__*/
    React.createElement("div", { className: "uc dim mb" }, "Strategy plan \xB7 this cycle"), /*#__PURE__*/
    React.createElement("div", { style: { fontFamily: "var(--font-mono)", fontSize: 12, lineHeight: 1.8, color: "var(--text-2)" } }, /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/React.createElement("span", { style: { color: "var(--text)" } }, "1."), " Universe \u2014 ", universe ? universe + " symbols" : "show_config: universe_size not published"), /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/React.createElement("span", { style: { color: "var(--text)" } }, "2."), " Regime gate \u2014 state ", state, " (", label, ") \xB7 long ", lMult, "\xD7 \xB7 short ", sMult, "\xD7"), /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/React.createElement("span", { style: { color: "var(--text)" } }, "3."), " Momentum scoring \u2014 ", alpha ? "alpha floor " + alpha : "alpha_floor not published"), /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/React.createElement("span", { style: { color: "var(--text)" } }, "4."), " Carry gate \u2014 ", fundLo != null && fundHi != null ? "funding in [" + fundLo + ", " + fundHi + "] band" : "funding band not published"), /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/React.createElement("span", { style: { color: "var(--text)" } }, "5."), " Top-K ", s.maxLong, " long / bottom-K ", s.maxShort, " short"), /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/React.createElement("span", { style: { color: "var(--text)" } }, "6."), " ATR stops \u2014 ", atrPeriod ? "Wilder(" + atrPeriod + ")" : "Wilder(?)", " \xB7 ", atrMult ? atrMult + "× multiplier" : "multiplier not published"), /*#__PURE__*/
    React.createElement("div", null, /*#__PURE__*/React.createElement("span", { style: { color: "var(--text)" } }, "7."), " Rebalance \u2014 ", timeframe ? "every " + timeframe + " bar" : "timeframe not published")
    ),
    (() => {
      const sigs = (window.NTData && NTData._signalEvents || []).
      filter((e) => !e.strategy_id || e.strategy_id === s.id || e.strategy_id === s.code).
      slice(0, 10);
      if (!sigs.length) return null;
      return (/*#__PURE__*/
        React.createElement("div", { style: { marginTop: 16, paddingTop: 16, borderTop: "1px solid var(--line)" } }, /*#__PURE__*/
        React.createElement("div", { className: "uc dim mb" }, "Recent signals \xB7 last ", sigs.length), /*#__PURE__*/
        React.createElement("div", { style: { fontSize: 11, lineHeight: 1.7, fontFamily: "var(--font-mono)" } },
        sigs.map((sig, i) => {
          const tsMs = sig.ts_event ? sig.ts_event / 1e6 : sig.ts || Date.now();
          const tone = sig.decision === "BLOCK" || sig.decision === "REJECT" ? "neg" :
          sig.decision === "PASS" || sig.decision === "ACCEPT" ? "pos" : "info";
          const conf = sig.confidence != null ? " · conf " + (+sig.confidence).toFixed(2) : "";
          return (/*#__PURE__*/
            React.createElement("div", { key: i, style: { display: "flex", gap: 8, alignItems: "center" } }, /*#__PURE__*/
            React.createElement("span", { className: "dim", style: { fontSize: 10, width: 60 } }, $fmt.ago(tsMs)), /*#__PURE__*/
            React.createElement("span", { className: "chip " + tone, style: { fontSize: 9 } }, (sig.decision || sig.signal_type || "SIGNAL").toUpperCase()), /*#__PURE__*/
            React.createElement("span", null, sig.instrument_id || sig.symbol || "—"), /*#__PURE__*/
            React.createElement("span", { className: "dim" }, sig.reason || sig.message || "", conf)
            ));

        })
        )
        ));

    })()
    ));

}

function StrategyConfig({ s }) {
  // INT-022/Wave-4 follow-up: the OLD code rendered NTStore.config UNFILTERED,
  // so all 4 strategies' config rows appeared on every Strategy → Config view
  // (visible: 4 'account' rows for V11/NS4/V12/V1 on NS4's tab). Filter to
  // this strategy's own scope. 'global' rows stay so cluster-wide settings
  // still appear if any are published.
  const cfg = (NTStore.config || []).filter((c) => c.scope === s.code || c.scope === "global");
  const adpt = window.NTData && NTData._adapterConfig && NTData._adapterConfig.strategies || {};
  const a = adpt[s.id] || adpt[s.code] || null;
  // INT-009: read declared schema for runtime_safe / type / bounds.
  // Source of truth = strategy code via NautilusUIClient.declare_metadata_schema()
  // → GET /api/v1/strategies/{sid}/metadata_schema → NTData._configMeta[sid]
  // Strategies that haven't declared yet → schema is {} → render "—".
  const meta = window.NTData && NTData._configMeta && NTData._configMeta[s.id] || {};
  const renderRuntimeSafe = (key) => {
    const m = meta[key];
    if (!m || m.runtime_safe == null) {
      return /*#__PURE__*/React.createElement("span", { className: "chip", style: { fontSize: 10 } }, "\u2014");
    }
    return m.runtime_safe ? /*#__PURE__*/
    React.createElement("span", { className: "chip pos", style: { fontSize: 10 } }, "hot-reload") : /*#__PURE__*/
    React.createElement("span", { className: "chip warn", style: { fontSize: 10 } }, "restart reqd");
  };
  return /*#__PURE__*/React.createElement(React.Fragment, null,
  a && /*#__PURE__*/
  React.createElement("div", { className: "hl-grid", style: { marginBottom: 12 } }, /*#__PURE__*/
  React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Account type"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontSize: 14 } }, a.account_type || "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "adapter_config")), /*#__PURE__*/
  React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "OMS type"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontSize: 14 } }, a.oms_type || "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "order management model")), /*#__PURE__*/
  React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Rate limit"), /*#__PURE__*/React.createElement("div", { className: "h-v", style: { fontSize: 14 } }, a.rate_per_sec != null ? a.rate_per_sec + " req/s" : "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "exchange cap"))
  ), /*#__PURE__*/

  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Key"), /*#__PURE__*/React.createElement("th", null, "Scope"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Value"), /*#__PURE__*/React.createElement("th", null, "Type"), /*#__PURE__*/React.createElement("th", null, "Bounds"), /*#__PURE__*/React.createElement("th", null, "Runtime-safe"))), /*#__PURE__*/
  React.createElement("tbody", null,
  cfg.map((c, i) => {
    // Prefer declared schema for type + bounds (more accurate than show_config heuristics)
    const m = meta[c.key];
    const typeTxt = m && m.type || c.type;
    const boundsTxt = m && (m.bounds || m.enum) ? Array.isArray(m.bounds || m.enum) ? (m.bounds || m.enum).join("..") : String(m.bounds || m.enum) : c.bounds;
    return (/*#__PURE__*/
      React.createElement("tr", { key: i }, /*#__PURE__*/
      React.createElement("td", { className: "mono", style: { fontWeight: 500 } }, c.key), /*#__PURE__*/
      React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip", style: { fontSize: 10 } }, c.scope)), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, String(c.value)), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, typeTxt || "—"), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, boundsTxt || "—"), /*#__PURE__*/
      React.createElement("td", null, renderRuntimeSafe(c.key))
      ));

  })
  )
  )
  )
  );
}

// ===== Logs & Reports (one page, two tables) =====
function LogsReportsPage() {
  const [tab, setTab] = useState("logs");
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "page-head" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "page-crumb" }, "Observability"), /*#__PURE__*/React.createElement("div", { className: "page-title" }, "Logs & Reports"))
  ), /*#__PURE__*/

  React.createElement("div", { className: "sub-tabs", style: { marginTop: 0 } }, /*#__PURE__*/
  React.createElement("button", { className: tab === "logs" ? "on" : "", onClick: () => setTab("logs") }, "Live logs"), /*#__PURE__*/
  React.createElement("button", { className: tab === "core_logs" ? "on" : "", onClick: () => setTab("core_logs") }, "Core logs"), /*#__PURE__*/
  React.createElement("button", { className: tab === "orders" ? "on" : "", onClick: () => setTab("orders") }, "Orders & fills"), /*#__PURE__*/
  React.createElement("button", { className: tab === "journal" ? "on" : "", onClick: () => setTab("journal") }, "Trade journal"), /*#__PURE__*/
  React.createElement("button", { className: tab === "account" ? "on" : "", onClick: () => setTab("account") }, "Account"), /*#__PURE__*/
  React.createElement("button", { className: tab === "audit" ? "on" : "", onClick: () => setTab("audit") }, "Audit"), /*#__PURE__*/
  React.createElement("button", { className: tab === "runbooks" ? "on" : "", onClick: () => setTab("runbooks") }, "Runbooks")
  ),

  tab === "logs" && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "sect", style: { marginTop: 0 } }, "Live stream ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, fontSize: 11, marginLeft: 8, textTransform: "none", letterSpacing: 0 } }, "JSON-structured, tailing ", (NTStore.strategies || []).length, " strateg", (NTStore.strategies || []).length === 1 ? "y" : "ies", " + sys")), /*#__PURE__*/
  React.createElement(LogsTable, null), /*#__PURE__*/
  React.createElement("div", { className: "sect" }, "Recent reports"), /*#__PURE__*/
  React.createElement(ReportsTable, null)
  ),
  tab === "core_logs" && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "sect", style: { marginTop: 0 } }, "Nautilus core JSONL ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, fontSize: 11, marginLeft: 8, textTransform: "none", letterSpacing: 0 } }, "file-backed, component-filterable")), /*#__PURE__*/
  React.createElement(CoreLogsTable, null)
  ),
  tab === "orders" && /*#__PURE__*/React.createElement(ReportsTable, null),
  tab === "journal" && /*#__PURE__*/React.createElement(TradeJournalTable, null),
  tab === "account" && /*#__PURE__*/React.createElement(V3.AccountReport, null),
  tab === "audit" && /*#__PURE__*/React.createElement(V3.AuditLog, null),
  tab === "runbooks" && /*#__PURE__*/React.createElement(V3.RunbooksPage, null)
  );
}

function _coreLogTs(row) {
  const raw = row && (row.ts_init || row.ts_event || row.timestamp || row.time || row.ts);
  if (raw == null) return null;
  if (typeof raw === "number") return raw < 1e12 ? raw * 1000 : raw;
  const parsed = Date.parse(raw);
  return Number.isFinite(parsed) ? parsed : null;
}

function _coreLogText(row) {
  if (!row) return "";
  return row.event || row.message || row.msg || row.raw || row.error_description || JSON.stringify(row);
}

function CoreLogsTable({ defaultStrat } = {}) {
  const strats = NTStore.strategies || [];
  const firstCode = defaultStrat || strats[0] && (strats[0].code || strats[0].id) || "all";
  const [strat, setStrat] = useState(firstCode);
  const [level, setLevel] = useState("all");
  const [component, setComponent] = useState("");
  const [contains, setContains] = useState("");
  const [commandId, setCommandId] = useState("");
  const [clientOrderId, setClientOrderId] = useState("");
  const [venueOrderId, setVenueOrderId] = useState("");
  const [positionId, setPositionId] = useState("");
  const [instrumentId, setInstrumentId] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const stratCodes = strats.length ? strats.map((s) => s.code || s.id) : [];
  const sidForCode = (code) => {
    if (!code || code === "all") return null;
    const s = strats.find((x) => x.code === code || x.id === code);
    return s ? s.id : code;
  };
  useEffect(() => {
    if ((!strat || strat === "all") && stratCodes.length) setStrat(stratCodes[0]);
  }, [stratCodes.join("|")]);
  const sid = sidForCode(strat);
  const current = NTStore.coreLogs || {};
  const rows = sid && current.strategyId === sid ? current.rows || [] : [];
  const logDir = sid && current.strategyId === sid ? current.logDir : "";
  const filters = () => ({
    limit: 300,
    max_bytes: 1048576,
    level,
    component: component.trim(),
    contains: contains.trim(),
    command_id: commandId.trim(),
    client_order_id: clientOrderId.trim(),
    venue_order_id: venueOrderId.trim(),
    position_id: positionId.trim(),
    instrument_id: instrumentId.trim()
  });
  const load = () => {
    if (!sid || !NTBus.fetchCoreLogs) return;
    setLoading(true);
    setError("");
    NTBus.fetchCoreLogs(sid, filters()).
    catch((e) => {
      setError(String(e && e.message || e));
      if (NTBus.toast) NTBus.toast("Core logs", String(e && e.message || e), "warn");
    }).
    finally(() => setLoading(false));
  };
  useEffect(load, [strat, level]);
  const exportRows = () => {
    if (NTBus.exportCsv) NTBus.exportCsv(rows, "core_logs_" + (sid || "strategy") + ".csv");
  };
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "filter-bar" }, /*#__PURE__*/
  React.createElement("span", { className: "lbl" }, "strategy"),
  stratCodes.map((x) => /*#__PURE__*/React.createElement("button", { key: x, className: "chipf" + (strat === x ? " on" : ""), onClick: () => setStrat(x) }, x)), /*#__PURE__*/
  React.createElement("span", { className: "lbl", style: { marginLeft: 12 } }, "level"),
  ["all", "TRACE", "DEBUG", "INFO", "WARNING", "ERROR"].map((x) => /*#__PURE__*/React.createElement("button", { key: x, className: "chipf" + (level === x ? " on" : ""), onClick: () => setLevel(x) }, x)), /*#__PURE__*/
  React.createElement("input", { className: "input search", placeholder: "component", value: component, onChange: (e) => setComponent(e.target.value) }), /*#__PURE__*/
  React.createElement("input", { className: "input search", placeholder: "contains", value: contains, onChange: (e) => setContains(e.target.value) }), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", disabled: !sid || loading, onClick: load }, loading ? "Loading" : "Refresh"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", onClick: exportRows }, "Export")
  ), /*#__PURE__*/
  React.createElement("div", { className: "filter-bar", style: { marginTop: -4 } }, /*#__PURE__*/
  React.createElement("input", { className: "input search", placeholder: "command_id", value: commandId, onChange: (e) => setCommandId(e.target.value) }), /*#__PURE__*/
  React.createElement("input", { className: "input search", placeholder: "client_order_id", value: clientOrderId, onChange: (e) => setClientOrderId(e.target.value) }), /*#__PURE__*/
  React.createElement("input", { className: "input search", placeholder: "venue_order_id", value: venueOrderId, onChange: (e) => setVenueOrderId(e.target.value) }), /*#__PURE__*/
  React.createElement("input", { className: "input search", placeholder: "position_id", value: positionId, onChange: (e) => setPositionId(e.target.value) }), /*#__PURE__*/
  React.createElement("input", { className: "input search", placeholder: "instrument_id", value: instrumentId, onChange: (e) => setInstrumentId(e.target.value) })
  ), /*#__PURE__*/
  React.createElement("div", { className: "dim mono", style: { fontSize: 11, margin: "2px 0 8px", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" } },
  logDir || (sid ? "log_dir pending refresh" : "select a strategy")
  ), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto", maxHeight: 520 } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Time"), /*#__PURE__*/React.createElement("th", null, "Level"), /*#__PURE__*/React.createElement("th", null, "Component"), /*#__PURE__*/React.createElement("th", null, "File"), /*#__PURE__*/React.createElement("th", null, "Event / message"), /*#__PURE__*/React.createElement("th", null, "command_id"), /*#__PURE__*/React.createElement("th", null, "client_order_id"), /*#__PURE__*/React.createElement("th", null, "venue_order_id"), /*#__PURE__*/React.createElement("th", null, "position_id"), /*#__PURE__*/React.createElement("th", null, "instrument_id"))), /*#__PURE__*/
  React.createElement("tbody", null,
  rows.map((r, i) => {
    const t = _coreLogTs(r);
    const lv = String(r.level || r.lvl || "INFO").toUpperCase();
    return (/*#__PURE__*/
      React.createElement("tr", { key: (r._file || "core") + "-" + i }, /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, t ? $fmt.time(t) : "—"), /*#__PURE__*/
      React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (lv === "ERROR" ? "neg" : lv === "WARNING" ? "warn" : ""), style: { fontSize: 10 } }, lv)), /*#__PURE__*/
      React.createElement("td", { className: "mono", style: { fontSize: 12 } }, r.component || r.target || "—"), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, r._file || "—"), /*#__PURE__*/
      React.createElement("td", { style: { minWidth: 260, maxWidth: 480, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }, title: _coreLogText(r) }, _coreLogText(r)), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, r.command_id || "—"), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, r.client_order_id || "—"), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, r.venue_order_id || "—"), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, r.position_id || "—"), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, r.instrument_id || "—")
      ));

  }),
  rows.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "10", style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, error || "No Nautilus core logs found for this filter."))
  )
  )
  )
  );
}

// INT-006: removed LOG_LINES synthetic generator (was a 60-line mock with hardcoded
// "S1"/"S6"/"BTCUSDT 68120.4"/etc.). The V3 log path is fully alive end-to-end:
// strategies write to nui_logs PG table via NautilusUIClient.log()
// (nui/sdk/client.py:554) → manager polls every 2s and broadcasts SSE "log"
// (manager.py:325) → nt_data.js subscriber pushes to _logBuffer → LogsTable
// renders. The empty state (line shown when buffer empty) is correct UX before
// the first log arrives.

function LogsTable({ defaultStrat } = {}) {
  const [lv, setLv] = useState("all");
  const [strat, setStrat] = useState(defaultStrat || "all");
  const [q, setQ] = useState("");
  // Item 46/48: re-seed the buffer on mount so navigating to Logs from
  // another tab shows historical context, not an empty list waiting for
  // the next SSE push (3-min gap between heartbeats).
  useEffect(() => {
    if (window.NTBus && NTBus.refreshLogs) NTBus.refreshLogs();
  }, []);
  const liveRows = NTData._logBuffer || [];
  const rows = useMemo(() => liveRows.filter((r) => (lv === "all" || r.lv === lv) && (strat === "all" || r.strat === strat) && (!q || r.msg.toLowerCase().includes(q.toLowerCase()))), [lv, strat, q, liveRows]);
  const stratCodes = ["all", "sys", ...new Set((NTStore.strategies || []).map((s) => s.code))];
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "filter-bar" }, /*#__PURE__*/
  React.createElement("span", { className: "lbl" }, "level"),
  ["all", "info", "warn", "err", "dbg"].map((x) => /*#__PURE__*/React.createElement("button", { key: x, className: "chipf" + (lv === x ? " on" : ""), onClick: () => setLv(x) }, x)), /*#__PURE__*/
  React.createElement("span", { className: "lbl", style: { marginLeft: 12 } }, "strategy"),
  stratCodes.map((x) => /*#__PURE__*/React.createElement("button", { key: x, className: "chipf" + (strat === x ? " on" : ""), onClick: () => setStrat(x) }, x)), /*#__PURE__*/
  React.createElement("input", { className: "input search", placeholder: "search message\u2026", value: q, onChange: (e) => setQ(e.target.value) }), /*#__PURE__*/
  React.createElement("button", { className: "ibtn" }, "Pause"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn" }, "Export")
  ), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", maxHeight: 360, overflow: "auto" } },
  rows.map((r, i) => /*#__PURE__*/
  React.createElement("div", { key: i, className: "log-line" }, /*#__PURE__*/
  React.createElement("span", { className: "dim" }, $fmt.time(r.t)), /*#__PURE__*/
  React.createElement("span", { className: "lv " + r.lv }, r.lv.toUpperCase().padEnd(4)), /*#__PURE__*/
  React.createElement("span", { className: "dim" }, r.strat), /*#__PURE__*/
  React.createElement("span", null, r.msg)
  )
  ),
  rows.length === 0 && /*#__PURE__*/React.createElement("div", { style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, "No logs match.")
  )
  );
}

function TradeJournalTable({ defaultStrat } = {}) {
  const [strat, setStrat] = useState(defaultStrat || "all");
  const [status, setStatus] = useState("all");
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const strats = NTStore.strategies || [];
  const stratCodes = ["all", ...new Set(strats.map((s) => s.code))];
  const sidForCode = (code) => {
    if (!code || code === "all") return null;
    const s = strats.find((x) => x.code === code || x.id === code);
    return s ? s.id : code;
  };
  const journalPnlOrNull = (value) => {
    if (typeof value !== "number" && typeof value !== "string") return null;
    if (typeof value === "string" && !value.trim()) return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  };
  const renderJournalPnl = (value) => value == null ? /*#__PURE__*/
  React.createElement("span", { title: "UNAVAILABLE" }, "\u2014") :
  $fmt.signedUsd(value, 2);
  const params = () => {
    const p = { status: status, limit: 1000 };
    const sid = sidForCode(strat);
    if (sid) p.strategy = sid;
    if (q.trim()) p.symbol = q.trim();
    return p;
  };
  const load = () => {
    if (!NTBus.fetchTradeJournal) return;
    setLoading(true);
    NTBus.fetchTradeJournal(params()).
    then((d) => {
      setRows(d && d.journal || []);
      setTotal(d && d.total || 0);
    }).
    catch((e) => {
      setRows([]);
      setTotal(0);
      if (NTBus.toast) NTBus.toast("Trade journal", String(e && e.message || e), "warn");
    }).
    finally(() => setLoading(false));
  };
  useEffect(load, [strat, status, q]);
  const download = () => {
    const p = params();
    p.limit = 50000;
    if (NTBus.downloadTradeJournalCsv) NTBus.downloadTradeJournalCsv(p);
  };
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "filter-bar" }, /*#__PURE__*/
  React.createElement("span", { className: "lbl" }, "status"),
  ["all", "open", "closed"].map((x) => /*#__PURE__*/React.createElement("button", { key: x, className: "chipf" + (status === x ? " on" : ""), onClick: () => setStatus(x) }, x)), /*#__PURE__*/
  React.createElement("span", { className: "lbl", style: { marginLeft: 12 } }, "strategy"),
  stratCodes.map((x) => /*#__PURE__*/React.createElement("button", { key: x, className: "chipf" + (strat === x ? " on" : ""), onClick: () => setStrat(x) }, x)), /*#__PURE__*/
  React.createElement("input", { className: "input search", placeholder: "symbol\u2026", value: q, onChange: (e) => setQ(e.target.value) }), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", onClick: load }, loading ? "Loading" : "Refresh"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", onClick: download }, "Download CSV"), /*#__PURE__*/
  React.createElement("span", { className: "dim", style: { fontSize: 11 } }, total, " row", total === 1 ? "" : "s", " \xB7 showing ", rows.length)
  ), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto", maxHeight: 520 } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "When"), /*#__PURE__*/React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/React.createElement("th", null, "Status"), /*#__PURE__*/React.createElement("th", null, "Dir"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Entry"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Exit/LTP"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Qty"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Deployed"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Realized"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Unreal"), /*#__PURE__*/React.createElement("th", null, "Reason"))), /*#__PURE__*/
  React.createElement("tbody", null,
  rows.map((t, i) => {
    const when = t.exit_time || t.entry_time;
    const exitOrLtp = Number(t.exit_price || t.current_price || 0);
    const real = journalPnlOrNull(t.realized_pnl);
    const unreal = journalPnlOrNull(t.unrealized_pnl);
    return (/*#__PURE__*/
      React.createElement("tr", { key: (t.id || i) + "-" + (t.status || "") }, /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, when ? $fmt.ago(when) : "—"), /*#__PURE__*/
      React.createElement("td", { className: "mono", style: { fontSize: 12 } }, (strats.find((s) => s.id === t.strategy_id) || {}).code || t.strategy_id), /*#__PURE__*/
      React.createElement("td", { className: "mono", style: { fontWeight: 500 } }, t.symbol), /*#__PURE__*/
      React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (t.status === "open" ? "pos" : "dim"), style: { fontSize: 10 } }, t.status)), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, t.direction || t.side || "—"), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, $fmt.qty(Number(t.entry_price) || 0)), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, $fmt.qty(exitOrLtp)), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, $fmt.qty(Number(t.qty) || 0)), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, $fmt.usd(Number(t.capital_deployed) || 0, 0)), /*#__PURE__*/
      React.createElement("td", { className: "r mono", style: { color: real == null ? "var(--warn)" : real >= 0 ? "var(--pos)" : "var(--neg)" } }, renderJournalPnl(real)), /*#__PURE__*/
      React.createElement("td", { className: "r mono", style: { color: unreal == null ? "var(--warn)" : unreal >= 0 ? "var(--pos)" : "var(--neg)" } }, renderJournalPnl(unreal)), /*#__PURE__*/
      React.createElement("td", { className: "dim", style: { fontSize: 11, maxWidth: 260, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }, title: t.reason || t.entry_tag || "" }, t.reason || t.entry_tag || "—")
      ));

  }),
  rows.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "12", style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, loading ? "Loading trade journal…" : "No journal rows match."))
  )
  )
  )
  );
}

function ReportsTable() {
  const [kind, setKind] = useState("all");
  const [strat, setStrat] = useState("all");
  const [q, setQ] = useState("");
  const rows = useMemo(() => NTStore.fills.filter((f) => (kind === "all" || f.kind === kind) && (strat === "all" || f.strat === strat) && (!q || f.sym.toLowerCase().includes(q.toLowerCase()))), [kind, strat, q, NTStore.fills]);
  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "filter-bar" }, /*#__PURE__*/
  React.createElement("span", { className: "lbl" }, "type"),
  ["all", "entry", "exit", "stop"].map((x) => /*#__PURE__*/React.createElement("button", { key: x, className: "chipf" + (kind === x ? " on" : ""), onClick: () => setKind(x) }, x)), /*#__PURE__*/
  React.createElement("span", { className: "lbl", style: { marginLeft: 12 } }, "strategy"),
  ["all", ...new Set((NTStore.strategies || []).map((s) => s.code))].map((x) => /*#__PURE__*/React.createElement("button", { key: x, className: "chipf" + (strat === x ? " on" : ""), onClick: () => setStrat(x) }, x)), /*#__PURE__*/
  React.createElement("input", { className: "input search", placeholder: "symbol\u2026", value: q, onChange: (e) => setQ(e.target.value) }), /*#__PURE__*/
  React.createElement("button", { className: "ibtn" }, "Download CSV")
  ), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "When"), /*#__PURE__*/React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/React.createElement("th", null, "Side"), /*#__PURE__*/React.createElement("th", null, "Kind"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Px"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Qty"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Notional"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Fee"))), /*#__PURE__*/
  React.createElement("tbody", null,
  rows.map((f, i) => /*#__PURE__*/
  React.createElement("tr", { key: i }, /*#__PURE__*/
  React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(f.t)), /*#__PURE__*/
  React.createElement("td", { className: "mono", style: { fontSize: 12 } }, f.strat), /*#__PURE__*/
  React.createElement("td", { className: "mono", style: { fontWeight: 500 } }, f.sym), /*#__PURE__*/
  React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (f.side.includes("sell") ? "neg" : "pos"), style: { fontSize: 10 } }, f.side)), /*#__PURE__*/
  React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, f.kind), /*#__PURE__*/
  React.createElement("td", { className: "r mono" }, $fmt.qty(f.px)), /*#__PURE__*/
  React.createElement("td", { className: "r mono" }, $fmt.qty(f.qty)), /*#__PURE__*/
  React.createElement("td", { className: "r mono" }, $fmt.usd(f.px * f.qty, 0)), /*#__PURE__*/
  React.createElement("td", { className: "r mono dim" }, f.fee.toFixed(3))
  )
  ),
  rows.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "9", style: { padding: 30, textAlign: "center", color: "var(--text-3)" } }, "No reports match."))
  )
  )
  )
  );
}

// ===== Health page =====
function HealthPage({ onAction }) {
  const sys = NTStore.systemHealth;
  const re = NTStore.riskEngine;
  const serviceTiles = [
  { k: "NT Core engine", v: sys.ntCore, sub: sys.ntCore.detail },
  { k: "PostgreSQL", v: sys.pg, sub: sys.pg.detail },
  { k: "SQLite · manager", v: sys.sqlite, sub: sys.sqlite.detail },
  { k: "Binance WS", v: sys.binanceWS, sub: sys.binanceWS.detail },
  { k: "Binance REST", v: sys.binanceREST, sub: sys.binanceREST.detail },
  { k: "SSE stream", v: sys.sse, sub: sys.sse.detail },
  { k: "Reconciliation", v: sys.recon, sub: sys.recon.detail },
  { k: "Manager process", v: sys.manager, sub: sys.manager.detail }];

  const svState = (state) => state === "running" || state === "clean" ? "running" : state === "degraded" || state === "drift" || state === "pending" ? "paused" : "stopped";
  const svChip = (state) => state === "running" || state === "clean" ? "pos" : state === "degraded" || state === "drift" || state === "pending" ? "warn" : "neg";
  const degraded = serviceTiles.filter((t) => svState(t.v.state) === "paused");
  const stopped = serviceTiles.filter((t) => svState(t.v.state) === "stopped");
  const sysOk = stopped.length === 0 && degraded.length === 0;
  const sysChipCls = stopped.length > 0 ? "neg" : degraded.length > 0 ? "warn" : "pos";
  const sysChipTxt = stopped.length > 0 ? stopped.length + " service(s) stopped" :
  degraded.length > 0 ? degraded.length + " service(s) degraded" :
  "All services reporting";
  const recoveryStore = NTStore.recovery || {};
  const strategyTargets = NTStore.recovery && NTStore.recovery.targets || recoveryStore.targets || [];
  const recoveryOp = recoveryStore.activeOp;
  const recoveryBusy = recoveryOp && (recoveryOp.status === "queued" || recoveryOp.status === "running");
  const recoveryStatusCls = (st) => st === "completed" ? "pos" : st === "partial_failed" ? "warn" : st === "failed" ? "neg" : "info";
  const rateRows = re && re.rateUtilization || [];
  const recoveryRun = (opts) => onAction(Object.assign({}, opts, {
    effects: opts.effects || ["Backend validates the fixed action id", "Mutating actions take a Redis lease", "Status and sanitized logs stay visible below"]
  }));

  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement("div", { className: "page-head" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "page-crumb" }, "System"), /*#__PURE__*/React.createElement("div", { className: "page-title" }, "Health")), /*#__PURE__*/
  React.createElement("div", { style: { display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" } }, /*#__PURE__*/
  React.createElement("span", { className: "chip " + sysChipCls }, /*#__PURE__*/React.createElement("span", { className: "dot " + sysChipCls }), sysChipTxt), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", onClick: () => onAction({ title: "Reconcile all strategies", scope: (NTStore.strategies || []).length + " strategies · " + NTStore.positions.length + " legs", severity: "low", description: "Run a manual reconciliation cycle across every strategy against Binance positionRisk + openOrders.", effects: ["Fetch all open positions from exchange", "Diff vs PG live_trades snapshot", "Any drift written to reconciliation_log"], confirmLabel: "Run reconciliation" }) }, "Reconcile all"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", onClick: () => onAction({ title: "Download system logs", scope: "nautilus-manager + all strategies", severity: "low", description: "Export stdout + Python logger output for the last N hours as .tar.gz.", effects: ["Default window: last 24h", "Compressed to /exports/logs_<ts>.tar.gz", "Streamed to browser"] }) }, "Download logs"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn warn", onClick: () => onAction({ title: "Clear stale heartbeats", scope: NTStore.manager.staleHeartbeats.length + " stale row(s)", severity: "med", description: "Delete heartbeat rows older than 10 minutes from the manager's in-memory registry. Strategies must re-announce.", effects: [NTStore.manager.staleHeartbeats.length + " stale entries removed", "Strategies re-register on next heartbeat", "No container restart"], confirmLabel: "Clear stale" }) }, "Clear stale heartbeats"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", onClick: () => onAction({ title: "Restart Manager process", scope: "nautilus-manager", severity: "high", description: "Restart the manager service. ~8s downtime; strategies keep running unaffected.", effects: ["supervisor → stop nautilus-manager", "supervisor → start nautilus-manager", "SSE clients reconnect", "No trading impact"], confirmWord: "RESTART" }) }, "Restart manager"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn neg", title: "Emergency kill switch \u2014 flatten everything", onClick: () => onAction({ title: "EMERGENCY KILL SWITCH", scope: "ALL " + (NTStore.strategies || []).length + " strategies · ALL positions · ALL open orders", severity: "high", description: "Immediately flatten every open position with market orders, cancel every open order, and halt every strategy. Requires typing CONFIRM.", effects: [NTStore.positions.length + " positions → market-close", "Every open order → cancel", "All " + (NTStore.strategies || []).length + " strategies → entries paused", "kill_switch flag → true in nui_metadata", "Manager banner pinned until disarmed"], confirmWord: "CONFIRM", confirmLabel: "Execute kill switch" }) }, "Kill switch")
  )
  ),

  (() => {
    const alerts = window.NTData && NTData._componentAlerts || [];
    if (!alerts.length) return null;
    return (/*#__PURE__*/
      React.createElement("div", { role: "alert", style: { background: "var(--neg-soft,#2d1a1a)", border: "1px solid var(--neg)", borderRadius: 4, padding: "10px 14px", marginBottom: 12, display: "flex", alignItems: "flex-start", gap: 12 } }, /*#__PURE__*/
      React.createElement("span", { className: "chip neg", style: { flexShrink: 0, marginTop: 1 } }, "DEGRADED"), /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 12, lineHeight: 1.6 } },
      alerts.slice(0, 5).map((a, i) => /*#__PURE__*/
      React.createElement("div", { key: i }, /*#__PURE__*/React.createElement("span", { className: "mono", style: { fontWeight: 600 } }, a.component || a.actor || "?"), " \xB7 ", a.state || a.status || "FAULTED", a.message ? " — " + a.message : "")
      )
      )
      ));

  })(),
  (() => {
    const qa = window.NTData && NTData._queueAlerts || [];
    const pcd = window.NTData && NTData._posCheckDisc || [];
    const ci = window.NTData && NTData._cacheIntegrityFails || [];
    if (!qa.length && !pcd.length && !ci.length) return null;
    return (/*#__PURE__*/
      React.createElement("div", { role: "alert", style: { background: "var(--warn-soft,#2d2208)", border: "1px solid var(--warn)", borderRadius: 4, padding: "10px 14px", marginBottom: 12, fontSize: 12, lineHeight: 1.8 } },
      qa.length > 0 && /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("span", { className: "chip warn", style: { fontSize: 9, marginRight: 6 } }, "QUEUE"), qa[0].message || qa[0].detail || JSON.stringify(qa[0])),
      pcd.length > 0 && /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("span", { className: "chip warn", style: { fontSize: 9, marginRight: 6 } }, "POS CHECK"), pcd[0].symbol || pcd[0].instrument_id || "?", " \u2014 ", pcd[0].detail || pcd[0].message || "discrepancy"),
      ci.length > 0 && /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("span", { className: "chip neg", style: { fontSize: 9, marginRight: 6 } }, "CACHE"), ci[0].message || ci[0].detail || "cache integrity failure")
      ));

  })(), /*#__PURE__*/
  React.createElement("div", { className: "sect", style: { marginTop: 0 } }, "Live services"), /*#__PURE__*/
  React.createElement("div", { className: "hl-grid" },
  serviceTiles.map((t, i) => /*#__PURE__*/
  React.createElement("div", { key: i, className: "hl-cell" }, /*#__PURE__*/
  React.createElement("div", { className: "h-l", style: { display: "flex", justifyContent: "space-between", alignItems: "center" } }, /*#__PURE__*/
  React.createElement("span", null, t.k), /*#__PURE__*/
  React.createElement("span", { className: "chip " + svChip(t.v.state), style: { fontSize: 9, padding: "1px 6px" } }, t.v.state.toUpperCase())
  ), /*#__PURE__*/
  React.createElement("div", { className: "h-v", style: { display: "inline-flex", alignItems: "center", gap: 6 } }, /*#__PURE__*/
  React.createElement("span", { className: "s-dot " + svState(t.v.state) }), /*#__PURE__*/
  React.createElement("span", { style: { fontSize: 15, textTransform: "capitalize" } }, t.v.state)
  ), /*#__PURE__*/
  React.createElement("div", { className: "h-s", style: { fontFamily: "var(--font-mono)" } }, t.sub)
  )
  )
  ), /*#__PURE__*/

  React.createElement(V3.IdentityRepairPanel, { onAction: onAction }), /*#__PURE__*/

  React.createElement("div", { className: "sect", style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, flexWrap: "wrap" } }, /*#__PURE__*/
  React.createElement("span", null, "Manual recovery ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, textTransform: "none", letterSpacing: 0, marginLeft: 8, fontSize: 11 } }, strategyTargets.length, " strategy target", strategyTargets.length === 1 ? "" : "s", " validated by backend")),
  recoveryBusy && /*#__PURE__*/React.createElement("span", { className: "chip warn", style: { fontSize: 10 } }, "RECOVERY RUNNING")
  ), /*#__PURE__*/
  React.createElement("div", { className: "ctl-grid" }, /*#__PURE__*/
  React.createElement("div", { className: "ctl-card" }, /*#__PURE__*/React.createElement("h4", null, "Diagnostics"), /*#__PURE__*/
  React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "PG health check"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Check candle and funding freshness from PostgreSQL.")), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", onClick: () => recoveryRun({ title: "PG health check", scope: "marketdata PG", severity: "low", description: "Run backend freshness checks for 5m, 1h, 6h, 1d candles and funding_rates.", confirmLabel: "Run check", _recoveryAction: "pg_freshness" }) }, "Check")
  ), /*#__PURE__*/
  React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Check Redis startup slot"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Inspect fleet:startup:slot TTL without exposing the raw value.")), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", onClick: () => recoveryRun({ title: "Check Redis startup slot", scope: "Redis DB 0 · fleet:startup:slot", severity: "low", description: "Read only key existence, TTL, and stale status for the fleet startup throttle slot.", confirmLabel: "Check slot", _recoveryAction: "redis_startup_slot_status" }) }, "Check")
  ), /*#__PURE__*/
  React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Clear stale Redis slot"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Delete the startup throttle key only when Redis reports it as stale.")), /*#__PURE__*/
  React.createElement("button", { className: "ibtn warn", disabled: recoveryBusy, onClick: () => recoveryRun({ title: "Clear stale Redis slot", scope: "Redis DB 0 · fleet:startup:slot", severity: "med", description: "Delete only the fixed fleet startup slot when it exists without a valid TTL. Active slots are left untouched.", effects: ["Inspect fleet:startup:slot", "Delete only when stale", "No strategy container restart"], confirmLabel: "Clear stale", _recoveryAction: "redis_startup_slot_clear" }) }, "Clear")
  )
  ), /*#__PURE__*/

  React.createElement("div", { className: "ctl-card" }, /*#__PURE__*/React.createElement("h4", null, "Fleet recovery"), /*#__PURE__*/
  React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Restart updater: startup catch-up"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Restart data updater to trigger its 6h, 1d, and funding startup catch-up.")), /*#__PURE__*/
  React.createElement("button", { className: "ibtn warn", disabled: recoveryBusy, onClick: () => recoveryRun({ title: "Restart updater: startup catch-up", scope: "nt-v3-binance-data-updater", severity: "med", description: "Restart the updater container. Its startup script runs catch-up for 6h futures candles, 1d futures candles, and funding rates.", effects: ["docker restart nt-v3-binance-data-updater", "Wait for healthcheck result", "Run PG freshness check after restart"], confirmWord: "RESTART", _recoveryAction: "data_updater_startup_catchup" }) }, "Restart")
  ), /*#__PURE__*/
  React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Quiet fleet restart"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Clear stale Redis slot, then restart validated strategy containers sequentially.")), /*#__PURE__*/
  React.createElement("button", { className: "ibtn warn", disabled: recoveryBusy || !strategyTargets.length, onClick: () => recoveryRun({ title: "Quiet fleet restart", scope: strategyTargets.length + " strategy container(s)", severity: "high", description: "Restart only Docker containers discovered by the nautilus.monitor=true strategy label.", effects: ["Validate strategy targets from backend labels", "Clear stale Redis startup slot before each restart", "Restart one container at a time and wait for health"], confirmWord: "RESTART", _recoveryAction: "fleet_quiet_restart" }) }, "Restart")
  ), /*#__PURE__*/
  React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Restart + reconcile"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Run quiet fleet restart, then enqueue reconcile_now for all strategies.")), /*#__PURE__*/
  React.createElement("button", { className: "ibtn neg", disabled: recoveryBusy || !strategyTargets.length, onClick: () => recoveryRun({ title: "Restart + reconcile", scope: strategyTargets.length + " strategy container(s)", severity: "high", description: "Use this after crash recovery when containers need restart and PG/exchange state should be reconciled immediately.", effects: ["Quiet fleet restart sequence", "Queue reconcile_now for every configured strategy", "Return partial_failed if any restart or reconcile enqueue fails"], confirmWord: "RESTART", _recoveryAction: "fleet_restart_reconcile" }) }, "Run")
  )
  )
  ), /*#__PURE__*/

  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto", marginTop: 12 } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Strategy container"), /*#__PURE__*/React.createElement("th", null, "State"), /*#__PURE__*/React.createElement("th", null, "Health"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Recovery actions"))), /*#__PURE__*/
  React.createElement("tbody", null,
  strategyTargets.map((c) => /*#__PURE__*/
  React.createElement("tr", { key: c.name }, /*#__PURE__*/
  React.createElement("td", { className: "mono", style: { fontWeight: 500, fontSize: 12 } }, c.name), /*#__PURE__*/
  React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, c.state || "unknown"), /*#__PURE__*/
  React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (c.health === "healthy" ? "pos" : c.health === "starting" ? "warn" : c.health === "missing_healthcheck" ? "warn" : "neg"), style: { fontSize: 10 } }, String(c.health || "unknown").toUpperCase())), /*#__PURE__*/
  React.createElement("td", { className: "r" }, /*#__PURE__*/
  React.createElement("div", { className: "ibtn-row", style: { justifyContent: "flex-end" } }, /*#__PURE__*/
  React.createElement("button", { className: "ibtn", onClick: () => {if (window.NTBus) NTBus.showContainerLogs(c.name);} }, "Logs"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn warn", disabled: recoveryBusy, onClick: () => recoveryRun({ title: "Clean restart", scope: c.name, severity: "high", description: "Clear the stale Redis startup slot when needed, restart this strategy container, and wait for health.", effects: ["Backend revalidates this name against nautilus.monitor=true", "Clear only stale fleet:startup:slot", "docker restart " + c.name, "Wait for healthcheck"], confirmWord: "RESTART", _recoveryAction: "strategy_clean_restart", _container: c.name }) }, "Clean restart"), /*#__PURE__*/
  React.createElement("button", { className: "ibtn", disabled: recoveryBusy, onClick: () => recoveryRun({ title: "Direct restart", scope: c.name, severity: "high", description: "Restart this validated strategy container without Redis startup-slot cleanup.", effects: ["Backend revalidates this name against nautilus.monitor=true", "docker restart " + c.name, "Wait for healthcheck"], confirmWord: "RESTART", _recoveryAction: "strategy_direct_restart", _container: c.name }) }, "Direct restart")
  )
  )
  )
  ),
  strategyTargets.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "4", style: { padding: 22, textAlign: "center", color: "var(--text-3)" } }, "No backend-validated strategy recovery targets are available."))
  )
  )
  ),

  recoveryOp && /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", marginTop: 12, padding: 12 } }, /*#__PURE__*/
  React.createElement("div", { style: { display: "flex", alignItems: "center", gap: 8, justifyContent: "space-between", flexWrap: "wrap" } }, /*#__PURE__*/
  React.createElement("div", null, /*#__PURE__*/React.createElement("span", { className: "uc dim", style: { fontSize: 10, marginRight: 8 } }, "Recovery operation"), /*#__PURE__*/React.createElement("span", { className: "mono", style: { fontSize: 12 } }, recoveryOp.action_id)), /*#__PURE__*/
  React.createElement("span", { className: "chip " + recoveryStatusCls(recoveryOp.status), style: { fontSize: 10 } }, String(recoveryOp.status || "unknown").toUpperCase())
  ),
  (recoveryOp.error || recoveryOp.logs && recoveryOp.logs.length > 0) && /*#__PURE__*/
  React.createElement("div", { style: { marginTop: 8, fontSize: 11, lineHeight: 1.7 } },
  recoveryOp.error && /*#__PURE__*/React.createElement("div", { className: "mono", style: { color: "var(--neg)" } }, recoveryOp.error),
  (recoveryOp.logs || []).slice(-6).map((l, i) => /*#__PURE__*/
  React.createElement("div", { key: i, className: "mono dim" }, l.message || l.status || JSON.stringify(l))
  )
  )

  ), /*#__PURE__*/


  React.createElement("div", { className: "sect" }, "Risk engine \xB7 rate utilization"), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/
  React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", null, "Limiter"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Submit queue"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Modify queue"), /*#__PURE__*/React.createElement("th", null, "Safety backlog"), /*#__PURE__*/React.createElement("th", null, "Safety lane")
  )), /*#__PURE__*/
  React.createElement("tbody", null,
  rateRows.map((row, i) => {
    const submit = row.submit || {};
    const modify = row.modify || {};
    const safety = row.safety_backlog || {};
    const limiting = !!(submit.is_limiting || modify.is_limiting);
    const backlogTxt = safety.max_threshold != null ?
    (safety.warning_threshold ?? "—") + " / " + (safety.critical_threshold ?? "—") + " / " + safety.max_threshold :
    "—";
    return (/*#__PURE__*/
      React.createElement("tr", { key: row.strategy_id || i }, /*#__PURE__*/
      React.createElement("td", { className: "mono", style: { fontWeight: 500 } }, row.strat || row.strategy_id), /*#__PURE__*/
      React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + (limiting ? "warn" : "pos"), style: { fontSize: 10 } }, limiting ? "LIMITING" : "READY")), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, submit.qsize ?? "—", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 11 } }, " / ", submit.limit ?? "—")), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, modify.qsize ?? "—", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 11 } }, " / ", modify.limit ?? "—")), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, backlogTxt), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, row.max_order_submit_safety_rate || "—")
      ));

  }),
  rateRows.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "6", style: { padding: 22, textAlign: "center", color: "var(--text-3)" } }, "No RiskEngine rate utilization telemetry has been published yet."))
  )
  )
  ), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "Risk engine \xB7 per-strategy limits"), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/
  React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", null, "Circuit"), /*#__PURE__*/
  React.createElement("th", { className: "r" }, "Notional util"), /*#__PURE__*/React.createElement("th", null, ""), /*#__PURE__*/
  React.createElement("th", { className: "r" }, "Position util"), /*#__PURE__*/React.createElement("th", null, ""), /*#__PURE__*/
  React.createElement("th", { className: "r" }, "Orders/min util"), /*#__PURE__*/React.createElement("th", null, ""), /*#__PURE__*/
  React.createElement("th", { className: "r" }, "Drawdown vs halt")
  )), /*#__PURE__*/
  React.createElement("tbody", null,
  re.perStrategy.map((row, i) => {
    const bar = (cur, max) => {
      if (!max || !Number.isFinite(max) || max <= 0) {
        return /*#__PURE__*/React.createElement("span", { className: "mono dim", style: { fontSize: 10 } }, "\u2014 no limit set");
      }
      const pct = Math.max(0, Math.min(100, cur / max * 100));
      const tone = pct < 70 ? "pos" : pct < 90 ? "warn" : "neg";
      return (/*#__PURE__*/
        React.createElement("div", { style: { width: 140, height: 10, background: "var(--bg)", border: "1px solid var(--line)", position: "relative", overflow: "hidden" } }, /*#__PURE__*/
        React.createElement("div", { style: { width: pct + "%", height: "100%", background: `var(--${tone})`, opacity: .85 } })
        ));

    };
    const pctTxt = (cur, max, unit = "$") => {
      if (!max || !Number.isFinite(max) || max <= 0) return /*#__PURE__*/React.createElement("span", { className: "mono dim", style: { fontSize: 11 } }, "\u2014");
      const p = (cur / max * 100).toFixed(0);
      return /*#__PURE__*/React.createElement("span", { className: "mono dim", style: { fontSize: 11 } }, unit === "$" ? "$" + cur.toLocaleString() : cur, " / ", unit === "$" ? "$" + max.toLocaleString() : max, " \xB7 ", p, "%");
    };
    // Audit-FIX: haltThresh is stored as a NEGATIVE fraction (e.g.
    // -0.25 = halt at -25% drawdown). The previous `> 0` check
    // collapsed the percent-of-halt sub-line to "—" for every real
    // strategy. Compare against |haltThresh| instead.
    const ddPct = Number.isFinite(row.drawdownPct) && Number.isFinite(row.haltThresh) && row.haltThresh !== 0 ?
    row.drawdownPct / Math.abs(row.haltThresh) * 100 : 0;
    const ddTone = ddPct < 70 ? "pos" : ddPct < 90 ? "warn" : "neg";
    return (/*#__PURE__*/
      React.createElement("tr", { key: i }, /*#__PURE__*/
      React.createElement("td", { className: "mono", style: { fontWeight: 500 } }, row.strat), /*#__PURE__*/
      React.createElement("td", null,
      row.circuit === "normal" && /*#__PURE__*/React.createElement("span", { className: "chip pos", style: { fontSize: 10 } }, "NORMAL"),
      row.circuit === "armed" && /*#__PURE__*/React.createElement("span", { className: "chip warn", style: { fontSize: 10 } }, "ARMED"),
      row.circuit === "tripped" && /*#__PURE__*/React.createElement("span", { className: "chip neg", style: { fontSize: 10 } }, "TRIPPED")
      ), /*#__PURE__*/
      React.createElement("td", { className: "r" }, pctTxt(row.curNotional, row.maxNotional, "$")), /*#__PURE__*/
      React.createElement("td", null, bar(row.curNotional, row.maxNotional)), /*#__PURE__*/
      React.createElement("td", { className: "r" }, pctTxt(row.curPosSize, row.maxPosSize, "")), /*#__PURE__*/
      React.createElement("td", null, bar(row.curPosSize, row.maxPosSize)), /*#__PURE__*/
      React.createElement("td", { className: "r" }, pctTxt(row.curOrdersMin, row.maxOrdersMin, "")), /*#__PURE__*/
      React.createElement("td", null, bar(row.curOrdersMin, row.maxOrdersMin)), /*#__PURE__*/
      React.createElement("td", { className: "r mono", style: { color: `var(--${ddTone === "pos" ? "pos" : ddTone === "warn" ? "warn" : "neg"})` } }, /*#__PURE__*/
      React.createElement("div", null, "Lifetime high-water: ", Number.isFinite(row.drawdownPct) ? (row.drawdownPct * 100).toFixed(2) + "%" : "Unavailable", " / ", Number.isFinite(row.haltThresh) ? (row.haltThresh * 100).toFixed(0) + "%" : "—"), /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 10, opacity: .75 } }, Number.isFinite(ddPct) && row.haltThresh !== 0 ? ddPct.toFixed(0) + "% of halt" : "—"), /*#__PURE__*/
      React.createElement("div", { style: { fontSize: 10, opacity: .75 } }, "Since container restart: ", (() => {const b = (row.drawdownBases || {}).container_restart || {};return b.available && Number.isFinite(+b.drawdown) ? (+b.drawdown * 100).toFixed(2) + "%" : b.state === "PENDING" || b.state === "ACTUATED" ? "Unavailable — awaiting first post-restart equity" : b.display || "Unavailable";})())
      )
      ));

  })
  )
  )
  ),








  (() => {
    const grouped = {};
    const order = [];
    (re.rejections || []).forEach((r) => {
      // Reason often carries the dynamic balance ("free=3.41…") — strip
      // those numerics so identical-shaped failures collapse together.
      const reasonKey = String(r.reason || "").
      split(":")[0].
      replace(/\b\d+\.\d+\b/g, "*").
      trim();
      const k = (r.strat || "?") + "|" + (r.sym || "?") + "|" + reasonKey;
      if (!(k in grouped)) {
        grouped[k] = { ...r, _occurrences: 1, _firstT: r.t };
        order.push(k);
      } else {
        grouped[k]._occurrences += 1;
        if ((r.t || 0) > (grouped[k].t || 0)) {
          const c = grouped[k]._occurrences,first = grouped[k]._firstT;
          grouped[k] = { ...r, _occurrences: c, _firstT: first };
        }
      }
    });
    const dedup = order.map((k) => grouped[k]);
    return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
    React.createElement("div", { className: "sect", style: { display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 } }, /*#__PURE__*/
    React.createElement("span", null, "Risk engine \xB7 recent rejections ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, textTransform: "none", letterSpacing: 0, marginLeft: 8, fontSize: 11 } }, dedup.length, " unique \xB7 ", (re.rejections || []).length, " occurrences \xB7 last 24h")), /*#__PURE__*/
    React.createElement("button", { className: "ibtn", style: { textTransform: "none", letterSpacing: 0, fontSize: 11 },
      onClick: () => {if (window.NTBus && NTBus.refreshData) NTBus.refreshData();} }, "Refresh")
    ), /*#__PURE__*/
    React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "auto" } }, /*#__PURE__*/
    React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
    React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/
    React.createElement("th", null, "Last seen"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Count"), /*#__PURE__*/React.createElement("th", null, "Strategy"), /*#__PURE__*/React.createElement("th", null, "Symbol"), /*#__PURE__*/React.createElement("th", null, "Reason"), /*#__PURE__*/React.createElement("th", null, "Detail")
    )), /*#__PURE__*/
    React.createElement("tbody", null,
    dedup.map((r, i) => {
      const reasonStr = String(r.reason || "");
      const tone = reasonStr === "CIRCUIT_BREAKER" || reasonStr === "INSUFFICIENT_BAL" ? "neg" : "warn";
      const reasonShort = reasonStr.split(":")[0] || reasonStr;
      return (/*#__PURE__*/
        React.createElement("tr", { key: i }, /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(r.t)), /*#__PURE__*/
        React.createElement("td", { className: "r mono" }, /*#__PURE__*/React.createElement("span", { className: "chip " + (r._occurrences > 1 ? "warn" : "info"), style: { fontSize: 10 } }, r._occurrences, "\xD7")), /*#__PURE__*/
        React.createElement("td", { className: "mono", style: { fontSize: 12 } }, r.strat), /*#__PURE__*/
        React.createElement("td", { className: "mono" }, r.sym), /*#__PURE__*/
        React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + tone, style: { fontSize: 10, fontFamily: "var(--font-mono)" } }, reasonShort)), /*#__PURE__*/
        React.createElement("td", { className: "dim", style: { fontSize: 12 } }, r.detail)
        ));

    }),
    dedup.length === 0 && /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: "6", style: { padding: 24, textAlign: "center", color: "var(--text-3)" } }, "No rejections in the last 24h."))
    )
    )
    )
    );
  })(), /*#__PURE__*/

  React.createElement("div", { className: "sect", style: { marginTop: 0 } }, "System overview"),
  (() => {
    const sys = window.NTData && NTData._systemStats || {};
    const loadTxt = sys.load_1m != null ? sys.load_1m + " · " + sys.load_5m + " · " : "— · — · ";
    const diskTxt = sys.disk_used_gb != null ? sys.disk_used_gb + " / " + sys.disk_total_gb + " GB" : "—";
    const ramTxt = sys.ram_used_mb != null ? (sys.ram_used_mb / 1024).toFixed(0) + " / " + (sys.ram_total_mb / 1024).toFixed(0) + " GB RAM" : "—";
    const uptimeDays = sys.uptime_s != null ? Math.floor(sys.uptime_s / 86400) + "d " + Math.floor(sys.uptime_s % 86400 / 3600) + "h" : "—";
    return (/*#__PURE__*/
      React.createElement("div", { className: "hl-grid" }, /*#__PURE__*/
      React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Host"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, sys.cpu_pct != null ? sys.cpu_pct + "% cpu" : "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, ramTxt)), /*#__PURE__*/
      React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Load avg"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, loadTxt, /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontSize: 11 } }, "1m")), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "5m avg: ", sys.load_5m != null ? sys.load_5m : "—")), /*#__PURE__*/
      React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Disk"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, diskTxt), /*#__PURE__*/React.createElement("div", { className: "h-s" }, sys.disk_pct != null ? sys.disk_pct + "% used" : "")), /*#__PURE__*/
      React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Uptime"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, uptimeDays), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "psutil \xB7 /api/v1/admin/system-stats"))
      ));

  })(), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "Docker containers \xB7 ", NTStore.containers.length), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Container"), /*#__PURE__*/React.createElement("th", null, "Status"), /*#__PURE__*/React.createElement("th", { className: "r" }, "CPU"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Mem"), /*#__PURE__*/React.createElement("th", null, "Uptime"), /*#__PURE__*/React.createElement("th", null, "Image"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Actions"))), /*#__PURE__*/
  React.createElement("tbody", null,
  NTStore.containers.map((c) => {
    const cls = c.status === "healthy" ? "ct-running" : c.status === "degraded" ? "ct-degraded" : "ct-stopped";
    return (/*#__PURE__*/
      React.createElement("tr", { key: c.name }, /*#__PURE__*/
      React.createElement("td", { className: "mono", style: { fontWeight: 500, fontSize: 12 } }, c.name), /*#__PURE__*/
      React.createElement("td", { className: cls, style: { fontSize: 12 } }, /*#__PURE__*/React.createElement("span", { className: "s-dot " + (c.status === "healthy" ? "running" : c.status === "degraded" ? "paused" : "stopped") }), c.status), /*#__PURE__*/


      React.createElement("td", { className: "r mono" }, Number.isFinite(c.cpu) && c.cpu > 0 ? c.cpu + "%" : "—"), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, Number.isFinite(c.mem) && c.mem > 0 ? c.mem >= 1024 ? (c.mem / 1024).toFixed(1) + "G" : c.mem + "M" : "—"), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, c.uptime), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, c.img), /*#__PURE__*/
      React.createElement("td", { className: "r" }, /*#__PURE__*/
      React.createElement("div", { className: "ibtn-row", style: { justifyContent: "flex-end" } }, /*#__PURE__*/
      React.createElement("button", { className: "ibtn", onClick: () => {if (window.NTBus) NTBus.showContainerLogs(c.name);} }, "Logs"),









      c.name !== "nt-v3-manager" && /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
      React.createElement("button", { className: "ibtn", onClick: () => onAction({ title: "Restart container", scope: c.name, severity: "high", description: "docker restart " + c.name, confirmWord: "RESTART", _container: c.name }) }, "Restart"), /*#__PURE__*/
      React.createElement("button", { className: "ibtn neg", onClick: () => onAction({ title: "Stop container", scope: c.name, severity: "high", description: "docker stop " + c.name, confirmWord: "STOP", _container: c.name }) }, "Stop")
      )
      )
      )
      ));

  })
  )
  )
  ), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "Database \xB7 PostgreSQL 16"),
  (() => {
    const db = window.NTData && NTData._dbStats || {};
    const sys = window.NTData && NTData._systemStats || {};
    const connPct = db.max_conn > 0 ? (db.conn_count / db.max_conn * 100).toFixed(0) + "%" : "";
    const uptimeH = sys.uptime_s > 0 ? (sys.uptime_s / 3600).toFixed(0) + "h" : "—";
    return (/*#__PURE__*/
      React.createElement("div", { className: "hl-grid" }, /*#__PURE__*/
      React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Schema version"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, db.schema_version || "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, "nui_metadata \xB7 schema_version")), /*#__PURE__*/
      React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Connections"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, db.conn_count != null ? db.conn_count + " / " + db.max_conn : "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, connPct ? connPct + " utilisation" : "pg_stat_activity")), /*#__PURE__*/
      React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "live_trades"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, db.open_trades != null ? db.open_trades + " open" : "—"), /*#__PURE__*/React.createElement("div", { className: "h-s" }, db.closed_trades != null ? db.closed_trades + " closed total" : "")), /*#__PURE__*/
      React.createElement("div", { className: "hl-cell" }, /*#__PURE__*/React.createElement("div", { className: "h-l" }, "Host uptime"), /*#__PURE__*/React.createElement("div", { className: "h-v" }, uptimeH), /*#__PURE__*/React.createElement("div", { className: "h-s" }, sys.cpu_pct != null ? sys.cpu_pct + "% cpu · " + (sys.ram_pct != null ? sys.ram_pct + "% ram" : "") : "—"))
      ));

  })(),

  (() => {
    const stuck = NTStore.stuckCommands || [];
    if (!stuck.length) return null;
    return (/*#__PURE__*/
      React.createElement("div", { style: { background: "rgba(var(--neg-rgb),0.12)", border: "1px solid var(--neg)", padding: "10px 14px", marginTop: 16, marginBottom: 4 } }, /*#__PURE__*/
      React.createElement("div", { style: { fontWeight: 600, fontSize: 13, color: "var(--neg)", marginBottom: 6 } },
      stuck.length, " stuck command", stuck.length > 1 ? "s" : "", " \u2014 PROCESSING > 120s (reaper will retry)"
      ),
      stuck.map(function (c) {
        return (/*#__PURE__*/
          React.createElement("div", { key: c.id, className: "mono dim", style: { fontSize: 11, padding: "2px 0" } }, "\xB7 [",
          c.strategy_id, "] ", c.command, " \u2014 ", c.age_s, "s ago \xB7 retry ", c.retry_count, "/3"
          ));

      })
      ));

  })(), /*#__PURE__*/
  React.createElement("div", { className: "ctl-grid", style: { marginTop: 16 } }, /*#__PURE__*/
  React.createElement("div", { className: "ctl-card" }, /*#__PURE__*/React.createElement("h4", null, "Database controls"), /*#__PURE__*/
  React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Run migration"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "Apply pending init/*.sql files idempotently.")), /*#__PURE__*/React.createElement("button", { className: "ibtn", onClick: () => onAction({ title: "Run migrations", scope: "postgres", severity: "med", description: "Apply init SQL files in order. Idempotent." }) }, "Migrate")), /*#__PURE__*/
  React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Backup now"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "pg_dump \u2192 /backups/ with timestamp.")), /*#__PURE__*/React.createElement("button", { className: "ibtn", onClick: () => onAction({ title: "Backup now", scope: "postgres", severity: "low", description: "pg_dump full snapshot." }) }, "Backup")), /*#__PURE__*/
  React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Vacuum + analyze"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "VACUUM ANALYZE across live_trades, order_events.")), /*#__PURE__*/React.createElement("button", { className: "ibtn", onClick: () => onAction({ title: "Vacuum analyze", scope: "postgres", severity: "low", description: "Run VACUUM ANALYZE on hot tables." }) }, "Vacuum")), /*#__PURE__*/
  React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Reset kill switch flag"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "UPDATE nui_metadata SET value='false' WHERE key='kill_switch'.")), /*#__PURE__*/React.createElement("button", { className: "ibtn warn", onClick: () => onAction({ title: "Reset kill switch", scope: "nui_metadata", severity: "high", description: "Clear kill_switch flag. Entries resume across all strategies once flag clears.", confirmWord: "RESET" }) }, "Reset flag"))
  ),
  (() => {
    const recon = NTStore.systemHealth && NTStore.systemHealth.recon || {};
    const conflicts = recon.conflicts || 0;
    const symCount = recon.symbolsChecked || 0;
    const lastS = recon.lastRunS || 0;
    const nextS = Math.max(0, 60 - lastS);
    const chipCls = conflicts > 0 ? "neg" : "pos";
    const chipLbl = conflicts > 0 ? conflicts + " CONFLICT" + (conflicts > 1 ? "S" : "") : "CLEAN";
    return (/*#__PURE__*/
      React.createElement("div", { className: "ctl-card" }, /*#__PURE__*/React.createElement("h4", null, "Reconciliation \xB7 last cycle ", lastS, "s ago"), /*#__PURE__*/
      React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "All positions"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, symCount, " symbols checked \xB7 ", conflicts, " conflict", conflicts !== 1 ? "s" : "")), /*#__PURE__*/React.createElement("span", { className: "chip " + chipCls, style: { fontSize: 10 } }, chipLbl)), /*#__PURE__*/





      React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Next auto cycle"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "in ", nextS, "s \xB7 every 60s")), /*#__PURE__*/React.createElement("button", { className: "ibtn", onClick: () => onAction({ title: "Reconcile all strategies", scope: "all strategies", severity: "low", description: "Run reconciliation cycle against Binance positionRisk + openOrders for every strategy.", effects: ["Fetch all open positions from exchange", "Diff vs PG live_trades snapshot", "Any drift written to reconciliation_log"], confirmLabel: "Run reconciliation" }) }, "Run now")), /*#__PURE__*/
      React.createElement("div", { className: "ctl-row" }, /*#__PURE__*/React.createElement("div", null, /*#__PURE__*/React.createElement("div", { className: "ctl-t" }, "Reconciliation log"), /*#__PURE__*/React.createElement("div", { className: "ctl-d" }, "via PG reconciliation_log table")), /*#__PURE__*/React.createElement("button", { className: "ibtn" }, "View"))
      ));

  })()
  ), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "NT component health"), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Component"), /*#__PURE__*/React.createElement("th", null, "Status"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Last seen"), /*#__PURE__*/React.createElement("th", null, "Type"))), /*#__PURE__*/
  React.createElement("tbody", null,
  (() => {
    const polled = window.NTData && NTData._componentHealth && NTData._componentHealth.components || [];
    const wsMap = window.NTData && NTData._wsHealthByComponent || {};
    // Merge: collect all unique component_ids, prefer SSE-fresh entry where available
    const byId = {};
    polled.forEach((c) => {byId[c.component_id] = { ...c };});
    Object.keys(wsMap).forEach((k) => {byId[k] = { ...(byId[k] || {}), ...wsMap[k], component_id: k };});
    const rows = Object.values(byId);
    if (!rows.length) return /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("td", { colSpan: 4, className: "dim", style: { textAlign: "center", padding: 10 } }, "No component data \u2014 PostgreSQL or SSE required"));
    const stateClass = (st) => {
      st = (st || "").toUpperCase();
      return st === "RUNNING" ? "running" : st === "DEGRADED" || st === "DEGRADING" ? "paused" : st === "FAULTED" || st === "FAULTING" ? "stopped" : "paused";
    };
    const stateLabel = (st) => {
      st = (st || "").toUpperCase();
      return st === "RUNNING" ? "Healthy" : st === "DEGRADED" ? "Degraded" : st === "FAULTED" ? "Faulted" : st || "—";
    };
    return rows.map((c, i) => {
      const tsS = c.ts_event ? Math.floor(c.ts_event / 1e9) : c.created_at ? Math.floor(new Date(c.created_at).getTime() / 1000) : 0;
      const agoS = tsS ? Math.max(0, Math.floor(Date.now() / 1000) - tsS) : null;
      const agoStr = agoS === null ? "—" : agoS < 60 ? agoS + "s ago" : agoS < 3600 ? Math.floor(agoS / 60) + "m ago" : Math.floor(agoS / 3600) + "h ago";
      const sc = stateClass(c.state);
      return (/*#__PURE__*/
        React.createElement("tr", { key: i }, /*#__PURE__*/
        React.createElement("td", { className: "mono", style: { fontSize: 12 } }, c.component_id || "—"), /*#__PURE__*/
        React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "s-dot " + sc }), stateLabel(c.state)), /*#__PURE__*/
        React.createElement("td", { className: "r mono dim", style: { fontSize: 11 } }, agoStr), /*#__PURE__*/
        React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, c.component_type || "—")
        ));

    });
  })()
  )
  )
  ), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "Data feeds"), /*#__PURE__*/
  React.createElement("div", { style: { border: "1px solid var(--line)", background: "var(--bg-2)", overflow: "hidden" } }, /*#__PURE__*/
  React.createElement("table", { className: "row-tbl" }, /*#__PURE__*/
  React.createElement("thead", null, /*#__PURE__*/React.createElement("tr", null, /*#__PURE__*/React.createElement("th", null, "Feed"), /*#__PURE__*/React.createElement("th", null, "Interval"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Last fetch"), /*#__PURE__*/React.createElement("th", { className: "r" }, "Rows"), /*#__PURE__*/React.createElement("th", null, "Status"))), /*#__PURE__*/
  React.createElement("tbody", null,
  NTStore.datafeeds.map((f, i) => {
    const stale = f.status === "stale";
    const chipCls = stale ? "warn" : "pos";
    const isFunding = (f.feed || "").includes("funding_rates");
    // funding_rates: flag if stale (>10h = missed cron cycle)
    const staleFunding = isFunding && stale;
    return (/*#__PURE__*/
      React.createElement("tr", { key: i, style: staleFunding ? { background: "rgba(var(--warn-rgb,200,150,0),0.06)" } : {} }, /*#__PURE__*/
      React.createElement("td", { className: "mono", style: { fontSize: 12 } }, f.feed, staleFunding && /*#__PURE__*/React.createElement("span", { className: "chip warn", style: { fontSize: 9, marginLeft: 6 } }, "MISSED CYCLE")), /*#__PURE__*/
      React.createElement("td", { className: "mono dim", style: { fontSize: 11 } }, f.interval), /*#__PURE__*/




      React.createElement("td", { className: "r mono dim", style: { fontSize: 11 } }, $fmt.ago(f.lastFetch), f.ageS >= 3600 && /*#__PURE__*/React.createElement("span", { className: "dim", style: { marginLeft: 6, fontSize: 10 } }, "\xB7 ", Math.floor(f.ageS / 3600), "h")), /*#__PURE__*/
      React.createElement("td", { className: "r mono" }, (f.rows || 0).toLocaleString()), /*#__PURE__*/
      React.createElement("td", null, /*#__PURE__*/React.createElement("span", { className: "chip " + chipCls, style: { fontSize: 10 } }, f.status.toUpperCase()))
      ));

  })
  )
  )
  ), /*#__PURE__*/

  React.createElement(V3.DataPipelineSection, null), /*#__PURE__*/

  React.createElement(V3.ReconPanel, { onAction: onAction }), /*#__PURE__*/

  React.createElement("div", { className: "sect" }, "Instrument locks \xB7 system-wide ", /*#__PURE__*/React.createElement("span", { className: "dim", style: { fontWeight: 400, fontSize: 11, marginLeft: 8, textTransform: "none", letterSpacing: 0 } }, NTStore.locks.length, " active across ", (NTStore.strategies || []).length, " strategies")), /*#__PURE__*/
  React.createElement(V3.LocksTable, { rows: NTStore.locks, onAction: onAction, showStrat: true }),

  (() => {
    const diag = window.NTData && NTData._msgbusDiag;
    if (!diag || !Object.keys(diag).length) return null;
    const entries = Object.entries(diag).filter(([k]) => k !== "ts_event" && k !== "ts");
    return (/*#__PURE__*/
      React.createElement("div", { style: { marginTop: 16, padding: "8px 14px", border: "1px dashed var(--line)", background: "var(--bg)", fontSize: 11 } }, /*#__PURE__*/
      React.createElement("span", { className: "uc dim", style: { fontSize: 10, marginRight: 8 } }, "MessageBus diag"),
      entries.slice(0, 8).map(([k, v]) => /*#__PURE__*/
      React.createElement("span", { key: k, className: "mono dim", style: { marginRight: 12 } }, k, "=", typeof v === "object" ? JSON.stringify(v) : String(v))
      )
      ));

  })(), /*#__PURE__*/

  React.createElement(V3.OrphanPanel, { onAction: onAction })
  );
}

// ===== Notifications drawer =====
function NotifDrawer({ open, onClose }) {
  if (!open) return null;
  return (/*#__PURE__*/
    React.createElement("div", { style: { position: "fixed", inset: 0, background: "rgba(0,0,0,0.35)", zIndex: 200 }, onClick: onClose }, /*#__PURE__*/
    React.createElement("div", { style: { position: "absolute", right: 0, top: 0, bottom: 0, width: 380, background: "var(--bg-2)", borderLeft: "1px solid var(--line)", padding: 20, overflow: "auto" }, onClick: (e) => e.stopPropagation() }, /*#__PURE__*/
    React.createElement("div", { style: { display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 } }, /*#__PURE__*/
    React.createElement("div", { className: "page-title", style: { fontSize: 18 } }, "Alerts"), /*#__PURE__*/
    React.createElement("button", { className: "ibtn", onClick: onClose }, "Close")
    ),
    NTStore.alerts.map((a, i) => /*#__PURE__*/
    React.createElement("div", { key: i, style: { padding: "12px 0", borderBottom: "1px solid var(--line)" } }, /*#__PURE__*/
    React.createElement("div", { style: { display: "flex", justifyContent: "space-between", marginBottom: 4 } }, /*#__PURE__*/
    React.createElement("span", { className: "chip " + (a.level === "warn" ? "warn" : "info"), style: { fontSize: 10 } }, a.level.toUpperCase()), /*#__PURE__*/
    React.createElement("span", { className: "mono dim", style: { fontSize: 11 } }, $fmt.ago(a.t))
    ), /*#__PURE__*/
    React.createElement("div", { style: { fontWeight: 500, fontSize: 13 } }, a.title), /*#__PURE__*/
    React.createElement("div", { className: "dim", style: { fontSize: 12, marginTop: 2 } }, a.body),
    a.strat && /*#__PURE__*/React.createElement("div", { className: "mono dim", style: { fontSize: 11, marginTop: 4 } }, a.strat)
    )
    )
    )
    ));

}

// ===== Mobile bottom nav (fixed) =====
function MobileBottomNav({ route, setRoute, onNotif, onKill, unreadCount }) {
  const root = route.split(":")[0];
  const isStrategy = root === "strategy";
  const isPortfolioChild = isStrategy || root === "portfolio-pnl";
  const items = [
  { id: "portfolio", label: "Portfolio", icon: "⌂", active: root === "portfolio" || isPortfolioChild },
  { id: "logs", label: "Logs", icon: "≡", active: root === "logs" },
  { id: "health", label: "Health", icon: "♥", active: root === "health" },
  { id: "alerts", label: "Alerts", icon: "△", active: false, onClick: onNotif, badge: unreadCount },
  { id: "kill", label: "Kill", icon: "■", active: false, onClick: onKill, danger: true }];

  return (/*#__PURE__*/
    React.createElement("nav", { className: "v2-bottom-nav" },
    items.map((it) => /*#__PURE__*/
    React.createElement("button", { key: it.id, className: "bn-btn" + (it.active ? " on" : "") + (it.danger ? " danger" : ""),
      onClick: it.onClick || (() => setRoute(it.id)) }, /*#__PURE__*/
    React.createElement("span", { className: "bn-icon" }, it.icon), /*#__PURE__*/
    React.createElement("span", { className: "bn-label" }, it.label),
    it.badge > 0 && /*#__PURE__*/React.createElement("span", { className: "bn-badge" }, it.badge)
    )
    )
    ));

}

// ===== Root App =====
// ═════════════════════════════════════════════════════════════════════════
// Action dispatcher — maps confirm-dialog action objects to NTBus API calls.
// Uses title + scope string matching to avoid threading apiCall through
// every component. Extracts the strategy code from scope and looks up the
// real backend strategy_id via NTStore.strategies.
// ═════════════════════════════════════════════════════════════════════════
function _accountingExecutionAction(preview, prior) {
  return {
    title: "Execute accounting reset",
    scope: "Accounting pool · " + prior._accountingPoolId,
    severity: "high",
    description: "Signed preview baseline: " + preview.baseline.amount + " " + preview.baseline.asset + ". The final signed source will be read again before one atomic epoch activation.",
    effects: [
    "Close the current accounting epoch",
    "Open the exact Binance baseline under HOUSE/UNATTRIBUTED",
    "Start the replacement epoch with entry authorization blocked"],

    confirmWord: "RESET",
    confirmLabel: "Execute reset",
    _accountingAction: "execute",
    _accountingPoolId: prior._accountingPoolId,
    _accountingReason: prior._accountingReason,
    _accountingPreview: preview
  };
}

function _capitalAdjustmentTargetsFromAction(action) {
  return (action._capitalAdjustmentStrategyIds || []).map((strategyId) => ({
    strategy_id: strategyId,
    target_realized_wallet: String((action.values || {})["target:" + strategyId] || "")
  }));
}

function _capitalAdjustmentExecutionAction(preview, prior) {
  const economics = Array.isArray(preview.economics) ? preview.economics : [];
  return {
    title: "Execute fixed-capital adjustment",
    scope: "Accounting pool · " + prior._accountingPoolId,
    severity: "high",
    description: "Execute only this matching, unexpired preview. Capital basis moves between strategies and HOUSE; no Binance withdrawal is initiated.",
    effects: economics.map((row) =>
    String(row.strategy_id) + ": " + String(row.current_realized_wallet) + " → " + String(row.requested_target) +
    " · delta " + String(row.computed_delta) + " · HOUSE " + String(row.resulting_house)
    ).concat([
    "Append the fixed-capital transfer and bind version/hash atomically",
    "Prepare HOUSE capital only; any external withdrawal remains manual"]
    ),
    confirmWord: "ADJUST",
    confirmLabel: "Execute adjustment",
    _capitalAdjustmentAction: "execute",
    _accountingPoolId: prior._accountingPoolId,
    _capitalAdjustmentReason: prior._capitalAdjustmentReason,
    _capitalAdjustmentTargets: prior._capitalAdjustmentTargets,
    _capitalAdjustmentStrategyIds: prior._capitalAdjustmentStrategyIds,
    _capitalAdjustmentPreview: preview
  };
}

function _dispatchAction(action) {
  if (!action || !window.NTBus) return;
  const title = String(action.title || "").toLowerCase().trim();
  const scope = String(action.scope || "");
  const vals = action.values || {};

  // Prefer explicit _strategyId, fall back to extracting from scope
  const scopeHead = scope.split(/[·\-]/)[0].trim();
  const strat = (window.NTStore && NTStore.strategies || []).find((s) =>
  s.code === scopeHead || s.id === scopeHead ||
  scopeHead && (s.name || "").startsWith(scopeHead)
  );
  const sid = action._strategyId || strat && strat.id;

  try {
    // Accounting reset actions are intentionally identified by a private,
    // explicit discriminator.  Never infer a financial mutation from title text.
    if (action._accountingAction === "preview") {
      return NTBus.previewAccountingReset(
        action._accountingPoolId,
        action._accountingReason
      );
    }
    if (action._accountingAction === "execute") {
      return NTBus.executeAccountingReset(action);
    }
    if (action._capitalAdjustmentAction === "preview") {
      const reason = String((action.values || {}).reason || "");
      const targets = _capitalAdjustmentTargetsFromAction(action);
      action._capitalAdjustmentReason = reason;
      action._capitalAdjustmentTargets = targets;
      return NTBus.previewCapitalAdjustment(action._accountingPoolId, reason, targets);
    }
    if (action._capitalAdjustmentAction === "execute") {
      return NTBus.executeCapitalAdjustment(action);
    }
    if (action._reservationRecoveryAction === true) {
      return NTBus.recoverCapitalReservation(
        action._accountingPoolId,
        action._capitalReservationId,
        String((action.values || {}).reason || "")
      );
    }

    // ── Strategy lifecycle ───────────────────────────────────────────────
    if (title === "start strategy" && sid) return NTBus.startStrategy(sid);
    if (title === "stop strategy" && sid) return NTBus.stopStrategy(sid);
    if (title === "pause entries" && sid) return NTBus.pauseStrategy(sid);
    if (title === "resume entries" && sid) return NTBus.resumeStrategy(sid);
    if (title.startsWith("reload config") && sid) return NTBus.reloadConfig(sid);
    if (title.startsWith("reset drawdown halt") && sid) return NTBus.resetHalt(sid);
    if (title === "reset halt" && sid) return NTBus.resetHalt(sid);

    // ── Per-leg exit — MUST be before the generic force-exit matcher ─────
    // Closes ONLY the specific position whose _tradeId is threaded in.
    if (title === "force-exit leg" && sid) {
      const tradeId = action._tradeId || "all";
      if (!action._tradeId) {
        NTBus.toast("Force-exit leg", "Missing position ID — falling back to Emergency close", "warn");
      }
      // 3G-A: pass the leg symbol so the endpoint can resolve the position even
      // when tradeId is the nt_position_id string (PK absent on the object).
      return NTBus.forceExit(sid, tradeId, "market", action._symbol);
    }

    // ── Force-exit (whole strategy) — DP-04: always market ───────────────
    if ((title.startsWith("force-exit") || title === "force exit all" || title.startsWith("emergency close")) && sid) {
      return NTBus.forceExit(sid, "all", "market");
    }

    // ── Kill-strategy (per-strategy emergency halt) ──────────────────────
    if (title === "kill strategy" && sid) {
      return NTBus.forceExit(sid, "all", "market").
      then(() => NTBus.pauseStrategy(sid));
    }

    // ── KILL SWITCH FLAT (from kill-banner "Flat now") ───────────────────
    if (title === "kill switch flat") {
      return NTBus.killSwitchFlat();
    }

    // ── Global kill switch (arm) — DP-02: mode from dialog radio ─────────
    // action.values.killMode is "halt" or "halt_flat" from the picker dialog.
    if (title.includes("kill switch") && !title.includes("reset")) {
      const mode = action && action.values && action.values.killMode || "halt";
      return NTBus.killSwitch(mode);
    }

    // ── Reset kill switch (set every strategy back to ACTIVE) ────────────
    if (title === "reset kill switch") {
      return NTBus.resetKillSwitch();
    }

    // ── Lock clear — strict match (was too broad before) ─────────────────
    if (title === "clear lock") {
      const lock = (NTStore.locks || []).find((l) => scope.includes(l.sym));
      if (lock && lock._id) return NTBus.deleteLock(lock._sid, lock._id);
      NTBus.toast("Clear lock", "Lock not found in current view", "warn");
      return;
    }

    // ── Add lock (from LocksTable "Lock" button) ─────────────────────────
    if (title === "add lock" && sid) {
      const pair = vals.pair || action._symbol;
      const hours = Number(vals.hours) || 1;
      const reason = vals.reason || "manual";
      if (!pair) {NTBus.toast("Add lock", "Missing symbol", "warn");return;}
      return NTBus.addLock(sid, pair, hours, reason);
    }

    // ── Notification config toggle ───────────────────────────────────────
    if (title.startsWith("toggle notif ") && vals.__notif_key) {
      return NTBus.setNotifConfig(vals.__notif_key, !!vals.__notif_enabled);
    }

    // ── View container logs (Health page) ────────────────────────────────
    if (title === "view logs" && action._container) {
      return NTBus.showContainerLogs(action._container);
    }

    // ── Reconciliation ────────────────────────────────────────────────────
    if (title === "reconcile all strategies" || title === "run reconciliation") {
      return NTBus.reconcileAll();
    }
    if ((title === "reconcile now" || title === "force reconciliation") && sid) {
      return NTBus.reconcileStrategy(sid);
    }
    if (title === "reconcile leg" && sid) {
      return NTBus.reconcileStrategy(sid); // same as per-sid; backend uses symbol context
    }
    if (title.startsWith("adopt unmanaged position")) {
      // scope format: "S11 · MATIC-spot"  →  extract symbol after the middle-dot
      const sym = action._symbol || (scope.split("·")[1] || "").trim();
      return NTBus.reconAdopt(sid, {
        symbol: sym, direction: action._direction || vals.direction || "long",
        qty: Number(vals.qty) || action._qty || 0,
        entry_price: Number(vals.entry_price) || action._entry || 0
      });
    }
    if (title.startsWith("accept exchange size")) {
      const sym = action._symbol || (scope.split("·")[1] || "").trim();
      return NTBus.reconAccept(sid, {
        symbol: sym, direction: action._direction || vals.direction || "long",
        qty: Number(vals.qty) || action._qty || 0
      });
    }

    // ── P3-4: Orphan control ─────────────────────────────────────────────
    if (action._orphanAction === "mark-closed" && Array.isArray(action._orphanIds)) {
      return NTBus.markOrphansClosed(action._orphanIds);
    }
    if (action._orphanAction === "purge" && Array.isArray(action._orphanIds)) {
      return NTBus.purgeOrphans(action._orphanIds);
    }

    // ── Identity repair: queue fresh proof only; never present as repaired ──
    if (title === "queue identity repair") {
      return NTBus.queueIdentityRepair(
        action._identityRepairId,
        action._identityRepairVersion
      );
    }

    // ── Manual recovery controls (Health page) ───────────────────────────
    if (action._recoveryAction) {
      const payload = action._container ? { container: action._container } : {};
      return NTBus.runRecoveryAction(action._recoveryAction, payload);
    }

    // ── Per-position ──────────────────────────────────────────────────────
    // Item 52 (deferred future feature): "modify stop" dispatch handler
    // removed alongside the UI button. Re-add when per-strategy
    // handlers ship. NTBus.modifyStop helper kept in nt_data.js for
    // when the feature returns.
    if (title === "reduce size" && sid && action._tradeId) {
      const pct = vals.reducePct || vals.reduce_pct;
      if (!pct) {NTBus.toast("Reduce size", "Missing percentage", "warn");return;}
      return NTBus.reducePosition(sid, action._tradeId, pct, null);
    }

    // ── Failed Entries: Retry / Modify / Skip ─────────────────────────────
    if ((title === "retry failed entry" || title === "retry with modifications") && sid) {
      // Modify lets the operator override side/qty/orderType/limit when the
      // original event lacked them (RiskEngine denials persist NULL columns).
      // For plain Retry, vals is empty and we fall back to the row's data.
      const sideRaw = String(vals.side || action._side || "").toLowerCase();
      const qtyRaw = vals.qty != null ? Number(vals.qty) : action._qty;
      const otype = vals.orderType || vals.order_type || "market";
      const limitPx = otype === "limit" ? Number(vals.px || vals.limit_price || 0) : undefined;
      if (!sideRaw || sideRaw !== "buy" && sideRaw !== "sell") {
        NTBus.toast("Retry", "Side must be BUY or SELL", "warn");return;
      }
      if (!qtyRaw || qtyRaw <= 0) {
        NTBus.toast("Retry", "Quantity must be > 0", "warn");return;
      }
      return NTBus.resubmitOrder(sid, {
        symbol: action._symbol, side: sideRaw, qty: qtyRaw,
        order_type: otype,
        ...(limitPx ? { limit_price: limitPx } : {})
      }).then(function () {
        // Auto-dismiss every (strategy, symbol) failure on the panel since
        // a successful resubmit makes the queued denial obsolete. Without
        // this, the same row reappears on every refresh until the operator
        // hits Skip — confusing because the order DID go through.
        return NTBus.dismissFailedEntries({
          strategy: sid,
          symbol: action._symbol
        }).catch(function () {/* non-fatal: row stays until next Skip */});
      }).then(function () {
        // Refresh the panel so the cleared rows disappear immediately.
        return NTBus.refreshFailedEntries().catch(function () {});
      });
    }
    if (title === "skip failed entry") {
      // Item 40: server-side durable dismissal so all operators see the
      // same cleared queue and the dismissal survives browser reloads.
      // Falls back to localStorage if the dismiss endpoint isn't reachable
      // so a stale frontend can still hide rows transiently.
      const rowId = action._row_id;
      const sym = action._symbol;
      const sid = action._strategyId;
      const dismissBody = rowId != null ?
      { row_ids: [rowId] } :
      sid && sym ? { strategy: sid, symbol: sym } : null;
      if (dismissBody && NTBus.dismissFailedEntries) {
        return NTBus.dismissFailedEntries(dismissBody).
        then(() => {NTBus.toast("Dismissed", "Entry cleared from queue", "info");}).
        catch((e) => {
          // Local-only fallback — preserves prior behaviour on backend outage
          try {
            const key = "v3.failed.dismissed";
            const cur = new Set(JSON.parse(localStorage.getItem(key) || "[]"));
            if (action._id) cur.add(action._id);
            localStorage.setItem(key, JSON.stringify([...cur]));
          } catch (_e) {}
          NTBus.toast("Dismiss (local only)", String(e && e.message || e), "warn");
        });
      }
      NTBus.toast("Dismiss failed", "Missing row id and (sid, symbol)", "warn");
      return;
    }
    if (title === "clear failed-entries queue") {
      if (!NTBus.dismissFailedEntries) return;
      return NTBus.dismissFailedEntries({ all: true }).
      then(() => {NTBus.toast("Queue cleared", "All visible failed entries dismissed", "info");}).
      catch((e) => {NTBus.toast("Clear failed", String(e && e.message || e), "neg");});
    }

    // ── Container ops ─────────────────────────────────────────────────────
    if (title === "restart container" && (action._container || scope)) {
      const name = action._container || scope.trim();
      return NTBus.restartContainer(name);
    }
    if (title === "stop container" && (action._container || scope)) {
      const name = action._container || scope.trim();
      return NTBus.stopContainer(name);
    }
    if (title === "view logs" && (action._container || scope)) {
      return NTBus.showContainerLogs(action._container || scope.trim());
    }

    // ── Admin / system ────────────────────────────────────────────────────
    if (title === "clear stale heartbeats") return NTBus.clearStaleHeartbeats();
    if (title === "restart manager process") return NTBus.restartManager();
    if (title === "run migrations") return NTBus.pgMigrate();
    if (title === "backup now") return NTBus.pgBackup();
    if (title === "vacuum analyze") return NTBus.pgVacuum();
    if (title === "download system logs") return NTBus.downloadLogArchive(24);

    // ── Final fallback — honest (was "logged", which was a lie) ──────────
    NTBus.toast(action.title, "Not yet wired — no action taken", "warn");
  } catch (e) {
    NTBus.toast("Action failed", e && e.message || String(e), "neg");
  }
}

// INT-012: ErrorBoundary — a single failed endpoint must NOT blank the app.
// Catches render-time exceptions in any subtree, logs to console + NTStore.alerts,
// and shows a structured fallback that keeps the rest of the page usable.
class ErrorBoundary extends React.Component {
  constructor(props) {super(props);this.state = { hasError: false, error: null, info: null, copied: false };}
  static getDerivedStateFromError(error) {return { hasError: true, error };}
  componentDidCatch(error, info) {
    try {
      console.error("[ErrorBoundary] " + (this.props.label || "") + " crashed:", error, info);
      if (window.NTStore && Array.isArray(NTStore.alerts)) {
        NTStore.alerts.unshift({
          level: "error",
          title: "UI crash · " + (this.props.label || "unknown"),
          body: String(error && error.message || error),
          strat: "system",
          t: Date.now()
        });
      }
      if (window.NTBus && typeof NTBus.forceUpdate === "function") NTBus.forceUpdate();
    } catch (_) {}
    this.setState({ info });
  }
  _retry() {this.setState({ hasError: false, error: null, info: null, copied: false });}
  _copyDetails() {
    try {
      const txt = "[" + (this.props.label || "") + "]\n" + (
      this.state.error && this.state.error.stack || String(this.state.error || "")) + "\n" + (
      this.state.info && this.state.info.componentStack || "");
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt);
        this.setState({ copied: true });
      }
    } catch (_) {}
  }
  render() {
    if (!this.state.hasError) return this.props.children;
    const msg = String(this.state.error && this.state.error.message || this.state.error || "unknown error");
    return (/*#__PURE__*/
      React.createElement("div", { style: { border: "1px solid var(--neg)", background: "var(--bg-2)", padding: 14, margin: "12px 0", fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--text-2)" } }, /*#__PURE__*/
      React.createElement("div", { style: { color: "var(--neg)", fontWeight: 600, fontSize: 13, marginBottom: 6, letterSpacing: "0.04em" } }, "\u26A0 COMPONENT CRASHED \xB7 ",
      this.props.label || "unknown"
      ), /*#__PURE__*/
      React.createElement("div", { style: { marginBottom: 8 } }, msg), /*#__PURE__*/
      React.createElement("div", { style: { display: "flex", gap: 8, flexWrap: "wrap" } }, /*#__PURE__*/
      React.createElement("button", { className: "ibtn", onClick: () => this._retry() }, "Retry"), /*#__PURE__*/
      React.createElement("button", { className: "ibtn", onClick: () => this._copyDetails() }, this.state.copied ? "Copied" : "Copy details")
      ), /*#__PURE__*/
      React.createElement("div", { className: "dim", style: { marginTop: 8, fontSize: 11 } }, "The rest of the page is unaffected. Check console for the full stack."

      )
      ));

  }
}

function App() {
  const [theme, setTheme] = useState(() => {
    // Item 49: clamp stale theme ids (sumi/washi/shoji/aizome/kintsugi/etc)
    // back to paper-dark so the picker stays in sync with what's offered.
    const stored = localStorage.getItem("v3.theme") || "paper-dark";
    return THEMES_VALID.has(stored) ? stored : "paper-dark";
  });
  const [route, setRoute] = useState(() => localStorage.getItem("v3.route") || "portfolio");
  const [pending, setPending] = useState(null); // confirm dialog
  const [notif, setNotif] = useState(false);
  const [killArmed, setKillArmed] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);
  const [_tick, _setTick] = useState(0); // bumped by window._ntForceUpdate on real-data change
  const [readIds, setReadIds] = useState(() => {
    try {return new Set(JSON.parse(localStorage.getItem("v3.notif.read") || "[]"));} catch (e) {return new Set();}
  });
  const markRead = (id) => setReadIds((s) => {const n = new Set(s);n.add(id);try {localStorage.setItem("v3.notif.read", JSON.stringify([...n]));} catch (e) {}return n;});
  const markAllRead = () => {const n = new Set((NTStore.notifFeed || []).map((x) => x.id || x.t));setReadIds(n);try {localStorage.setItem("v3.notif.read", JSON.stringify([...n]));} catch (e) {}};
  const unreadCount = (NTStore.notifFeed || []).filter((n) => !readIds.has(n.id || n.t)).length;

  // DP-31+DP-33: trailing-edge 50ms debounce; both window._ntForceUpdate (legacy)
  // and window.__NUI._forceUpdate (DP-33 namespace) point at the same function.
  useEffect(() => {
    let timer = null;
    const fire = function () {
      if (timer) return;
      timer = setTimeout(function () {
        timer = null;
        _setTick(function (t) {return t + 1;});
      }, 50);
    };
    window._ntForceUpdate = fire;
    if (window.__NUI) window.__NUI._forceUpdate = fire;
    window.__nuiReactRendered = true;
    return function () {
      if (window._ntForceUpdate) window._ntForceUpdate = null;
      if (window.__NUI) window.__NUI._forceUpdate = null;
      if (timer) clearTimeout(timer);
    };
  }, []);

  // DP-17: two-way killArmed sync — arm AND disarm follow backend state on every poll tick.
  useEffect(() => {
    const backendArmed = !!(window.NTStore && NTStore.manager && NTStore.manager.killSwitch);
    setKillArmed(backendArmed);
  }, [_tick]);

  useEffect(() => {document.documentElement.setAttribute("data-theme", theme);localStorage.setItem("v3.theme", theme);}, [theme]);
  useEffect(() => {localStorage.setItem("v3.route", route);}, [route]);

  const onAction = (opts) => setPending(opts);
  const doConfirm = (action) => {
    setPending(null);
    const dispatched = _dispatchAction(action);
    if (action._accountingAction === "preview") {
      Promise.resolve(dispatched).then((preview) => {
        setPending(_accountingExecutionAction(preview, action));
      }).catch((error) => {
        NTBus.toast("Accounting reset preview failed", String(error && error.message || error), "neg");
      });
      return;
    }
    if (action._accountingAction === "execute") {
      Promise.resolve(dispatched).catch((error) => {
        if (error && error.status === 409) {
          return NTBus.previewAccountingReset(
            action._accountingPoolId,
            action._accountingReason
          ).then((preview) => {
            NTBus.toast("Accounting preview refreshed", "Signed evidence changed; review the replacement preview", "warn");
            setPending(_accountingExecutionAction(preview, action));
          });
        }
        NTBus.toast("Accounting reset failed", String(error && error.message || error), "neg");
      }).catch((error) => {
        NTBus.toast("Accounting preview refresh failed", String(error && error.message || error), "neg");
      });
      return;
    }
    if (action._capitalAdjustmentAction === "preview") {
      Promise.resolve(dispatched).then((preview) => {
        setPending(_capitalAdjustmentExecutionAction(preview, action));
      }).catch((error) => {
        NTBus.toast("Capital adjustment preview failed", String(error && error.message || error), "neg");
      });
      return;
    }
    if (action._capitalAdjustmentAction === "execute") {
      Promise.resolve(dispatched).catch((error) => {
        if (error && error.status === 409) {
          return NTBus.previewCapitalAdjustment(
            action._accountingPoolId,
            action._capitalAdjustmentReason,
            action._capitalAdjustmentTargets
          ).then((preview) => {
            NTBus.toast("Capital preview refreshed", "The prior preview was stale; review the replacement economics", "warn");
            setPending(_capitalAdjustmentExecutionAction(preview, action));
          });
        }
        NTBus.toast("Capital adjustment failed", String(error && error.message || error), "neg");
      }).catch((error) => {
        NTBus.toast("Capital preview refresh failed", String(error && error.message || error), "neg");
      });
      return;
    }
    if (action._reservationRecoveryAction === true) {
      Promise.resolve(dispatched).catch((error) => {
        NTBus.toast("Reservation recovery failed", String(error && error.message || error), "neg");
      });
    }
  };

  const handleKill = () => {
    if (killArmed) {handleDisarm();return;}
    // DP-02: kill-switch picker — operator chooses halt-only or halt+flat before typing KILL.
    setPending({
      title: "Arm kill switch", scope: "All strategies", severity: "high",
      description: "Choose action scope then type KILL to execute. Both modes are atomic (single backend call).",
      inputs: [{
        key: "killMode", kind: "radio", label: "Action scope",
        options: [
        { value: "halt", label: "Halt entries only — positions retained, entries paused" },
        { value: "halt_flat", label: "Halt + Flat — market-close all positions then halt entries" }],

        default: "halt",
        hint: (v) => v === "halt_flat" ?
        "Market orders will fire immediately. Slippage risk on large positions." :
        "Open positions remain. Use Flat separately if needed."
      }],
      effects: (vals) => vals.killMode === "halt_flat" ?
      ["All positions → MARKET-CLOSE", "All strategies → HALTED", "kill_switch → true in nui_metadata"] :
      ["All strategies → ENTRIES PAUSED", "Open positions retained", "kill_switch → true in nui_metadata"],
      confirmWord: "KILL", confirmLabel: "Arm kill switch",
      __onConfirm: () => setKillArmed(true)
    });
  };
  const handleFlat = () => {
    const running = (window.NTStore && NTStore.strategies || []).filter((s) => s.status === "running" || s.status === "paused");
    const posCount = (window.NTStore && NTStore.positions || []).length;
    setPending({
      title: "KILL SWITCH FLAT",
      scope: "ALL · " + running.length + " strategies · " + posCount + " positions",
      severity: "high",
      description: "Flatten every open position across every running strategy via MARKET orders, then halt entries. This is irreversible mid-flight. Requires typed confirmation.",
      effects: [posCount + " positions → MARKET-CLOSE", "Unrealised P&L → realised", "All " + running.length + " strategies → HALTED", "Kill-switch banner remains until Disarm"],
      confirmWord: "FLAT", confirmLabel: "Flatten all"
    });
  };
  const handleDisarm = () => {
    setPending({
      title: "Reset kill switch",
      scope: "All strategies",
      severity: "high",
      description: "Resume all strategies from kill-switch state. This is a systemwide user command and will only execute after typed confirmation.",
      effects: ["All strategies → ACTIVE", "kill_switch → false in nui_metadata"],
      confirmWord: "RESUME ALL",
      confirmLabel: "Resume all"
    });
  };
  const onConfirmWrapped = (a) => {if (a.__onConfirm) a.__onConfirm();doConfirm(a);};

  const root = route.split(":")[0];
  const sid = route.split(":")[1];

  return /*#__PURE__*/React.createElement(React.Fragment, null, /*#__PURE__*/
  React.createElement(Topbar, { route: route, setRoute: setRoute, theme: theme, setTheme: setTheme,
    killArmed: killArmed, onKill: handleKill, onDisarm: handleDisarm, onFlat: handleFlat,
    onNotif: () => setNotif(true), mobileNav: mobileNav, setMobileNav: setMobileNav,
    unreadCount: unreadCount }), /*#__PURE__*/
  React.createElement("main", { className: "v2-main" },


  root === "portfolio" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Portfolio" }, /*#__PURE__*/React.createElement(PortfolioPage, { setRoute: setRoute, onAction: onAction })),
  root === "portfolio-pnl" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Portfolio PnL" }, /*#__PURE__*/React.createElement(PortfolioPnlPage, { setRoute: setRoute })),
  root === "strategy" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Strategy:" + (sid || "?") }, /*#__PURE__*/React.createElement(StrategyPage, { sid: sid, setRoute: setRoute, onAction: onAction })),
  root === "logs" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Logs & Reports" }, /*#__PURE__*/React.createElement(LogsReportsPage, null)),
  root === "health" && /*#__PURE__*/React.createElement(ErrorBoundary, { label: "Health" }, /*#__PURE__*/React.createElement(HealthPage, { onAction: onAction }))
  ), /*#__PURE__*/
  React.createElement(MobileBottomNav, { route: route, setRoute: setRoute, onNotif: () => setNotif(true), onKill: handleKill, unreadCount: unreadCount }), /*#__PURE__*/
  React.createElement(ConfirmDialog, { action: pending, onConfirm: onConfirmWrapped, onCancel: () => setPending(null) }), /*#__PURE__*/
  React.createElement(V3.BellPopover, { open: notif, onClose: () => setNotif(false), setRoute: setRoute,
    readIds: readIds, onMarkRead: markRead, onMarkAllRead: markAllRead })

  );
}

// INT-012: outermost boundary catches anything the per-route boundaries miss.
ReactDOM.createRoot(document.getElementById("root")).render(/*#__PURE__*/React.createElement(ErrorBoundary, { label: "App" }, /*#__PURE__*/React.createElement(App, null)));
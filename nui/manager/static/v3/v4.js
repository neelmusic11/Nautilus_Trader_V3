// A separate read-only entry point on the manager's existing static mount.
(() => {
  "use strict";
  const h = React.createElement;
  const {useState, useEffect} = React;
  const pages = {
    "Platform overview": ["strategies", "alerts", "health"],
    "Strategies": ["strategies"],
    "Positions & orders": ["positions", "orders", "executions"],
    "Reconciliation": ["reconciliation", "recoveries"],
    "Analytics": ["analytics"],
    "Financial journal": ["journal"],
    "Exchanges": ["exchanges"],
    "Data": ["data"],
    "System health": ["health", "alerts"],
    "Deployment & config": ["deployment", "config", "metadata"],
    "Logs & reports": ["logs", "reports", "commands"],
  };
  const tabs = {
    Overview: ["strategies", "positions"], Performance: ["analytics"], Orders: ["orders", "executions"],
    Logs: ["logs"], Commands: ["commands"], Risk: ["risk"], Plan: ["plan"],
    Config: ["config"], Metadata: ["metadata"],
  };
  const headings = {
    analytics: "Performance history", health: "Service health", journal: "Journal entries",
    recovery: "Recovery", recoveries: "Recovery episodes", reconciliation: "Checks",
    commands: "Command receipts", config: "Configuration",
  };
  const labels = {net_pnl: "Net PnL", realised_pnl: "Realised PnL", unrealised_pnl: "Unrealised PnL",
    daily_pnl:"Daily PnL", cumulative_pnl:"Cumulative PnL",
    strategy_id: "Strategy", as_of_ms: "As of (UTC)", check_id: "Check", command_id: "Command ID"};
  const measured = new Set(["daily_pnl","cumulative_pnl","daily_return","cumulative_return","drawdown",
    "win_rate","trade_count","quantity","filled_quantity","price","amount","net_pnl","equity","exposure","unrealised_pnl"]);
  const label = key => labels[key] || key.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
  const text = value => typeof value === "string" && value.trim().length > 0;
  const record = value => value && typeof value === "object" && !Array.isArray(value);
  const validTime = time => Number.isSafeInteger(time) && time >= 0 && time <= Date.now();
  const timeLabel = time => new Date(time).toISOString().replace("T", " ").replace("Z", " UTC");
  const invalid = {state:"error", reason:"Invalid projection"};
  const stale = {state:"stale", reason:"The last observation is at least 10 seconds old."};

  function validReceipt(row, kind, asOf) {
    if (!record(row) || row.contract !== "V4-PF7.1" || row.receipt_type !== kind ||
        !validTime(row.as_of_ms) || row.as_of_ms > asOf || !text(row.strategy_id)) return false;
    const command = kind === "command";
    const ids = [row.correlation_id, row.idempotency_key,
      ...(command ? [row.command_id] : [row.episode_id, row.operation_id])];
    if (!ids.every(text) || new Set(ids).size !== ids.length) return false;
    const outcome = row.outcome?.type;
    if (row.outcome?.known !== (outcome !== "UNCERTAIN")) return false;
    if (["UNCERTAIN","FAILED"].includes(outcome) ? !text(row.reason) : row.reason !== null) return false;
    if (command) return text(row.command) &&
      ["queued","claimed","dispatched","uncertain","verified","failed"].includes(row.state) &&
      outcome === row.state.toUpperCase();
    const verification = {VERIFIED:"verified", FAILED:"failed", UNCERTAIN:"unknown", RECONCILE_ONLY:"observed"};
    return Object.hasOwn(verification, outcome) && row.verification?.state === verification[outcome];
  }

  function validate(data) {
    if (data?.contract !== "V4-PF7.1" || data.schema_version !== "1.0.0" ||
        data.resource !== "dashboard" || data.source?.read_only !== true ||
        !text(data.source.kind) || data.source.kind.trim().toLowerCase() === "live_trades" ||
        !text(data.method) || !text(data.method_version)) return invalid;
    if (data.state !== "fresh") {
      return ["stale","unknown","error"].includes(data.state) && data.payload === null && text(data.reason)
        ? data : invalid;
    }
    if (!validTime(data.as_of_ms) || data.reason !== null ||
        !text(data.source.source_generation) || !text(data.source.journal_watermark)) return invalid;
    if (Date.now() - data.as_of_ms >= 10000) return stale;
    const p = data.payload;
    const valuation = p?.valuation;
    if (!text(valuation?.scope) || !text(valuation.source) || valuation.currency !== "USDT" ||
        valuation.coverage !== "complete" || !validTime(valuation.valued_at_ms) ||
        !validTime(valuation.calculated_at_ms) || valuation.valued_at_ms > valuation.calculated_at_ms ||
        valuation.calculated_at_ms > data.as_of_ms) return invalid;
    if (!record(p?.fields) || !Object.values(p.fields).every(field => text(field?.definition) && text(field.unit)) ||
        !record(p?.metrics) || !record(p.sections ?? {}) ||
        !Array.isArray(p.commands) || !Array.isArray(p.recoveries) ||
        !p.commands.every(r => validReceipt(r, "command", data.as_of_ms)) ||
        !p.recoveries.every(r => validReceipt(r, "recovery", data.as_of_ms))) return invalid;
    for (const metric of Object.values(p.metrics)) {
      if (!text(metric?.definition) || typeof metric.unit !== "string") return invalid;
      if (metric.state === "UNKNOWN" && metric.value === null && text(metric.reason)) continue;
      if (metric.state !== "KNOWN" || metric.reason != null ||
          !text(metric.value) || !/^-?\d+(\.\d+)?$/.test(metric.value)) return invalid;
    }
    for (const rows of Object.values(p.sections ?? {})) {
      if (!Array.isArray(rows) || !rows.every(row => record(row) &&
          Object.values(row).every(value => value === null || typeof value === "string"))) return invalid;
    }
    return data;
  }

  function useDashboard() {
    const [data, setData] = useState({state:"loading", reason:"Loading dashboard…"});
    useEffect(() => {
      let closed = false, timer, expiry, request;
      async function refresh() {
        const started = performance.now();
        request = new AbortController();
        const timeout = setTimeout(() => request.abort(), 1800);
        let next;
        try {
          const response = await fetch("/api/v4/dashboard", {
            credentials:"same-origin", cache:"no-store", redirect:"error", signal:request.signal,
          });
          if (response.status === 403 || response.status === 401) {
            if (closed) return;
            clearTimeout(expiry);
            ReactDOM.flushSync(() => setData({state:"denied", reason:"Dashboard access denied"}));
            const body = await response.json().catch(() => ({}));
            next = {state:"denied", reason:text(body?.detail) ? body.detail : "Dashboard access denied"};
          } else if (!response.ok) {
            next = {state:"error", reason:"Dashboard unavailable (HTTP " + response.status + ")"};
          } else {
            next = validate(await response.json());
          }
        } catch {
          next = {state:"error", reason:"Could not load dashboard evidence"};
        } finally {
          clearTimeout(timeout);
        }
        if (closed) return;
        clearTimeout(expiry);
        setData(next);
        if (next.state === "fresh") {
          expiry = setTimeout(() => setData(stale), Math.max(0, next.as_of_ms + 10000 - Date.now()));
        }
        timer = setTimeout(refresh, Math.max(0, 1500 - (performance.now() - started)));
      }
      refresh();
      return () => { closed = true; request.abort(); clearTimeout(timer); clearTimeout(expiry); };
    }, []);
    return data;
  }

  function Metrics({metrics}) {
    if (!Object.keys(metrics).length) return h("p", null, "No metrics supplied");
    return h("div", {className:"metrics"}, Object.entries(metrics).map(([key, metric]) =>
      h("article", {key}, h("h2", null, label(key)),
        metric.state === "KNOWN"
          ? h("strong", null, h("span", null, metric.value), " ", h("small", null, metric.unit))
          : h("strong", null, "Unknown · ", metric.reason),
        h("p", null, metric.definition))));
  }

  function Check({row}) {
    const [open, toggle] = useState(false);
    return h(React.Fragment, null,
      h("button", {type:"button", "aria-expanded":open, onClick:() => toggle(!open)}, open ? "Hide" : "View"),
      open && h("p", null, row.detail || "Detail unknown"));
  }

  function rowsFor(payload, name) {
    if (name !== "commands" && name !== "recoveries") return payload.sections?.[name];
    return payload[name].map(row => {
      const {contract, receipt_type, outcome, verification, ...fields} = row;
      const priority = verification
        ? {outcome:outcome.type, verification:verification.state}
        : {state:row.state, command:row.command};
      return {...priority, reason:row.reason, strategy_id:row.strategy_id, ...fields};
    });
  }

  function Section({name, payload, selected, select}) {
    const data = rowsFor(payload, name);
    const rows = selected ? data?.filter(row => row.strategy_id === selected) : data;
    const title = headings[name] || label(name);
    const columns = [...new Set(rows?.flatMap(Object.keys))];
    function cell(row, field) {
      const value = row[field];
      if (name === "strategies" && !selected && (field === "name" || (!row.name && field === "strategy_id"))) {
        return h("button", {type:"button", onClick:() => select(row.strategy_id)}, row.name || row.strategy_id);
      }
      if (name === "reconciliation" && field === "detail") {
        return h(Check, {key:row.check_id, row});
      }
      if (value == null || value === "") return field === "reason" ? "—" : "Unknown";
      if (field === "as_of_ms") return timeLabel(value);
      if (["state","severity","outcome"].includes(field)) {
        const attention = /^(uncertain|unknown|failed|blocked|warning|degraded|killed)$/i.test(value);
        return h("span", {className:attention ? "chip attention" : "chip"}, value);
      }
      return value;
    }
    const glossary = columns.filter(key => measured.has(key));
    return h("section", null, h("h2", null, title),
      rows?.length
        ? h("div", {className:"scroll", tabIndex:0, role:"region", "aria-label":title},
          h("table", {"aria-label":title},
            h("thead", null, h("tr", null, columns.map(key => h("th", {key, scope:"col"}, label(key))))),
            h("tbody", null, rows.map((row, index) => h("tr", {key:index},
              columns.map(key => h("td", {key}, cell(row, key))))))))
        : h("p", null, data ? "No records returned" : "Unknown · No evidence supplied"),
      glossary.length > 0 && h("dl", null, glossary.map(key => {
        const metric = payload.fields[key];
        return h("div", {key}, h("dt", null, label(key) + (metric?.unit ? " · " + metric.unit : "") + ":"),
          h("dd", null, metric?.definition || "Definition and unit unknown"));
      })));
  }

  function exportJournal(data) {
    if (validate(data).state !== "fresh") return;
    const {contract, schema_version, as_of_ms, method, method_version, source, payload} = data;
    const snapshot = {contract, schema_version, as_of_ms, method, method_version, source,
      valuation:payload.valuation, amount:payload.fields.amount, journal:payload.sections.journal};
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(snapshot)], {type:"application/json"}));
    link.download = "nt-v4-journal-" + as_of_ms + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  function App() {
    const data = useDashboard();
    const [page, navigate] = useState("Platform overview");
    const [strategy, select] = useState(null);
    const [tab, switchTab] = useState("Overview");
    const payload = data.state === "fresh" ? data.payload : null;
    const valuation = payload?.valuation;
    const active = payload?.sections?.strategies?.find(row => row.strategy_id === strategy);
    const sections = strategy ? tabs[tab] : pages[page];
    const group = (names, current, handler) => Object.keys(names).map(name =>
      h("button", {type:"button", key:name, "aria-current":current === name ? "page" : undefined,
        onClick:() => handler(name)}, name));
    return h(React.Fragment, null,
      h("a", {href:"#content", className:"skip"}, "Skip to content"),
      h("aside", null,
        h("div", {className:"brand"}, "NT", h("span", null, "V4"), h("small", null, "Operations")),
        h("nav", {"aria-label":"Platform"}, group(pages, page, name => { navigate(name); select(null); }))),
      h("main", {id:"content", tabIndex:-1},
        h("header", null, h("span", null, "Read only"), h("span", {role:"status", className:data.state}, label(data.state))),
        h("h1", null, active ? active.name || strategy : page),
        !payload ? h("p", {role:"status"}, data.reason) : h(React.Fragment, null,
          h("div", {className:"source"},
            h("span", null, "As of ", timeLabel(data.as_of_ms)),
            h("span", null, data.source.kind, " · ", data.source.source_generation, " · ", data.source.journal_watermark),
            h("span", null, data.method, " v", data.method_version),
            h("span", null, valuation.scope, " · ", valuation.currency, " · Coverage: ", valuation.coverage),
            h("span", null, "Valued at ", timeLabel(valuation.valued_at_ms), " · ", valuation.source),
            h("span", null, "Calculated at ", timeLabel(valuation.calculated_at_ms))),
          page === "Platform overview" && h(Metrics, {metrics:payload.metrics}),
          page === "Financial journal" && payload.sections?.journal &&
            h("button", {type:"button", onClick:() => exportJournal(data)}, "Export journal JSON"),
          active && h("nav", {"aria-label":"Strategy"}, group(tabs, tab, switchTab)),
          strategy && !active ? h("p", null, "Selected strategy unavailable") :
            sections.map(name => h(Section, {key:name, name, payload, selected:strategy,
              select:id => { select(id); switchTab("Overview"); navigate("Strategies"); }})))));
  }

  ReactDOM.createRoot(document.getElementById("nt-v4")).render(h(App));
})();

// INT-021: single source of truth for heartbeat staleness thresholds.
// Both per-row Heartbeat chips and the Portfolio header chip read these so
// the operator never sees "all green" while a row says "hb 3m". Tunable via
// global override BEFORE this script loads (window.HB_THRESHOLDS pre-set).
window.HB_THRESHOLDS = window.HB_THRESHOLDS || {
  green: 30,   // <30 s old → green / running dot
  amber: 60,   // 30..60 s → amber / paused dot
  // >60 s → red / error dot. The Portfolio header aggregates by max severity.
};
window.classifyHb = function (ageS) {
  if (ageS == null || !Number.isFinite(ageS)) return "unknown";
  if (ageS < window.HB_THRESHOLDS.green) return "green";
  if (ageS < window.HB_THRESHOLDS.amber) return "amber";
  return "red";
};

// Shared helpers (pure JS, global) for all themes.
window.$fmt = {
  usd(n, dp = 2) {
    if (!Number.isFinite(n)) return "—";
    const s = Math.abs(n).toLocaleString(undefined, { minimumFractionDigits: dp, maximumFractionDigits: dp });
    return (n < 0 ? "-$" : "$") + s;
  },
  usdShort(n) {
    if (!Number.isFinite(n)) return "—";
    const a = Math.abs(n);
    if (a >= 1e6) return (n/1e6).toFixed(2) + "M";
    if (a >= 1e3) return (n/1e3).toFixed(2) + "k";
    return n.toFixed(2);
  },
  signedUsd(n, dp = 2) {
    if (!Number.isFinite(n)) return "—";
    const s = Math.abs(n).toLocaleString(undefined, { minimumFractionDigits: dp, maximumFractionDigits: dp });
    return (n >= 0 ? "+$" : "-$") + s;
  },
  // Adaptive-precision USD: picks dp by magnitude so a $0.00083 notional
  // doesn't render as "$0". Used in the OPEN POSITIONS Capital·slice
  // column where strategies can have sub-cent positions on illiquid
  // markets / spot assets.
  //   |n| ≥ 1000      → 0dp     ($12,345)
  //   |n| ≥ 1         → 0dp     ($12)
  //   |n| ≥ 0.01      → 4dp     ($0.0083)
  //   |n| > 0         → 6dp     ($0.000826)
  //   0               → "$0"
  usdSmart(n) {
    if (!Number.isFinite(n)) return "—";
    if (n === 0) return "$0";
    const a = Math.abs(n);
    let dp;
    if (a >= 1)        dp = 0;
    else if (a >= 0.01) dp = 4;
    else                dp = 6;
    const s = a.toLocaleString(undefined, { minimumFractionDigits: dp, maximumFractionDigits: dp });
    return (n < 0 ? "-$" : "$") + s;
  },
  // Adaptive-precision percent: similar to usdSmart but for percent values.
  //   |n| ≥ 1   → 1dp   (12.3%)
  //   |n| ≥ 0.01 → 2dp  (0.05%)
  //   |n| > 0    → "<0.01%"
  //   0          → "0.0%"
  pctSmart(n) {
    if (!Number.isFinite(n)) return "—";
    if (n === 0) return "0.0%";
    const a = Math.abs(n);
    if (a >= 1)        return n.toFixed(1) + "%";
    if (a >= 0.01)     return n.toFixed(2) + "%";
    return (n < 0 ? "-" : "") + "<0.01%";
  },
  pct(n, dp = 2) {
    if (!Number.isFinite(n)) return "—";
    return (n >= 0 ? "+" : "") + n.toFixed(dp) + "%";
  },
  num(n, dp = 2) {
    if (!Number.isFinite(n)) return "—";
    return n.toLocaleString(undefined, { minimumFractionDigits: dp, maximumFractionDigits: dp });
  },
  // Smart 3-decimal price/qty rounding requested 2026-04-26.
  // Default 3 dp, but preserve significance for sub-0.001 values
  // (PEPE-class tokens) by widening to whatever significant digits
  // the value actually carries. Uses comma grouping for large numbers.
  qty(n, maxDp = 3) {
    if (!Number.isFinite(n)) return "—";
    const abs = Math.abs(n);
    let dp = maxDp;
    if (abs > 0 && abs < 0.001) {
      // Preserve at least 4 significant digits even for sub-millimal values.
      const exp = Math.floor(Math.log10(abs));
      dp = Math.max(maxDp, -exp + 3);
      dp = Math.min(dp, 12);
    }
    return n.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: dp });
  },
  ago(t) {
    if (!t || !Number.isFinite(t)) return "—";
    const s = Math.max(0, (Date.now() - t) / 1000);
    if (s < 60) return Math.round(s) + "s ago";
    if (s < 3600) return Math.round(s/60) + "m ago";
    if (s < 86400) return Math.round(s/3600) + "h ago";
    return Math.round(s/86400) + "d ago";
  },
  time(t) {
    if (!t) return "—";
    const d = new Date(t);
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  },
  clock(t = Date.now()) {
    const d = new Date(t);
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  },
};

// Tiny sparkline / line path generator.
window.$sparkPath = function(values, w, h, pad = 2) {
  if (!values || !values.length) return "";
  if (values.length === 1) return `M${pad.toFixed(2)} ${(h / 2).toFixed(2)} L${(w - pad).toFixed(2)} ${(h / 2).toFixed(2)}`;
  const min = Math.min(...values), max = Math.max(...values);
  const rng = max - min || 1;
  const n = values.length;
  const pts = values.map((v, i) => {
    const x = pad + (i / (n - 1)) * (w - pad * 2);
    const y = pad + (1 - (v - min) / rng) * (h - pad * 2);
    return [x, y];
  });
  let d = `M${pts[0][0].toFixed(2)} ${pts[0][1].toFixed(2)}`;
  for (let i = 1; i < pts.length; i++) d += ` L${pts[i][0].toFixed(2)} ${pts[i][1].toFixed(2)}`;
  return d;
};

// Build an area path too.
window.$areaPath = function(values, w, h, pad = 2) {
  if (!values || !values.length) return "";
  if (values.length === 1) return "";
  const min = Math.min(...values), max = Math.max(...values);
  const rng = max - min || 1;
  const n = values.length;
  const pts = values.map((v, i) => {
    const x = pad + (i / (n - 1)) * (w - pad * 2);
    const y = pad + (1 - (v - min) / rng) * (h - pad * 2);
    return [x, y];
  });
  let d = `M${pts[0][0].toFixed(2)} ${(h-pad).toFixed(2)} L${pts[0][0].toFixed(2)} ${pts[0][1].toFixed(2)}`;
  for (let i = 1; i < pts.length; i++) d += ` L${pts[i][0].toFixed(2)} ${pts[i][1].toFixed(2)}`;
  d += ` L${pts[n-1][0].toFixed(2)} ${(h-pad).toFixed(2)} Z`;
  return d;
};

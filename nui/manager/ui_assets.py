"""
NautilusUI dashboard HTML template.

V3 (current):  Claude Design V3 — multi-theme, 8 themes, mobile-first.
               Served from static/v3/ files; HTML shell returned by _get_dashboard_html_v3().
V2 (rollback): Claude Design V2 — Paper Dark/Light, real SSE/API wiring.
               Available at /v2; HTML returned by _get_dashboard_html_v2().

Dispatching:
  _get_dashboard_html() → _get_dashboard_html_v3()   (production)
"""
import hashlib, os as _os

def _v3_cache_bust() -> str:
    """Short hash of all /static/v3/ file mtimes — changes on every rebuild."""
    static_dir = _os.path.join(_os.path.dirname(__file__), "static", "v3")
    h = hashlib.md5()
    for root, _, files in _os.walk(static_dir):
        for fname in sorted(files):
            try:
                h.update(str(_os.path.getmtime(_os.path.join(root, fname))).encode())
            except OSError:
                pass
    return h.hexdigest()[:8]


def _get_dashboard_html() -> str:
    """Return the active dashboard HTML (currently V3)."""
    return _get_dashboard_html_v3()


def _get_dashboard_html_v3() -> str:
    """V3 shell — all JS/CSS loaded from /static/v3/ with cache-bust query param."""
    v = _v3_cache_bust()
    html = r"""<!DOCTYPE html>
<html lang="en" data-theme="obsidian">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Nautilus Trader · v3</title>
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><rect width='32' height='32' rx='6' fill='%230a0b0d'/><text y='24' x='4' font-size='22' font-family='monospace' fill='%23e2e3e7'>N</text></svg>"/>
<link rel="stylesheet" href="/static/v3/styles.css"/>
<style>
  /* Item 42: FOUC-safe baseline. Falls back to dark when theme vars
     haven't loaded yet, but defers to var(--bg)/var(--text) once
     styles.css applies. The previous version hardcoded #0a0b0d which
     beat the theme CSS via cascade source-order — Paper Black, Paper
     and Sakura Dusk all rendered the wrong body background until this
     was switched to var(...) with fallback. */
  html, body { margin: 0; padding: 0; background: var(--bg, #0a0b0d); color: var(--text, #e2e3e7); }
  #login-overlay { background: var(--bg, #0a0b0d); }
  .login-card { background: var(--bg-2, #101217); border: 1px solid var(--line, #232834); border-radius: 10px; }
  #root { background: var(--bg, #0a0b0d); min-height: 100vh; }

  /* P3-8: self-hosted fonts — no CDN dependency. Files under /static/v3/fonts/. */
  @font-face { font-family: "Inter Tight"; src: url("/static/v3/fonts/inter-tight-var.woff2") format("woff2"); font-weight: 100 900; font-style: normal; font-display: swap; }
  @font-face { font-family: "JetBrains Mono"; src: url("/static/v3/fonts/jetbrains-mono-var.woff2") format("woff2"); font-weight: 100 900; font-style: normal; font-display: swap; }
  @font-face { font-family: "Fraunces"; src: url("/static/v3/fonts/fraunces-var.woff2") format("woff2"); font-weight: 100 900; font-style: normal; font-display: swap; }
  /* Legacy display serifs (Cormorant Garamond / Shippori Mincho) were used by V2
     themes; V3 falls back to Fraunces → Georgia for these. */

  /* V2 additions */
  .v2-topbar { height: 52px; display:flex; align-items:center; gap:14px; padding: 0 20px; border-bottom: 1px solid var(--line); background: var(--bg-2); position: sticky; top: 0; z-index: 40; }
  .v2-nav { display:flex; gap:2px; align-items:center; }
  .v2-nav a { padding: 6px 12px; font-size: 13px; color: var(--text-2); cursor: pointer; border-bottom: 2px solid transparent; margin-bottom:-14px; padding-bottom:14px; padding-top:14px; }
  .v2-nav a.active { color: var(--text); border-bottom-color: var(--text); }
  .v2-nav a:hover { color: var(--text); }
  .v2-main { padding: 22px 28px 80px; max-width: 1680px; margin: 0 auto; }
  @media (max-width: 900px) { .v2-main { padding: 16px 14px 96px; } }

  /* Page header */
  .page-head { display:flex; align-items:flex-end; justify-content:space-between; gap:16px; margin-bottom: 18px; flex-wrap: wrap; }
  .page-title { font-family: var(--font-display); font-size: 28px; letter-spacing: -0.02em; font-weight: 500; line-height: 1.1; }
  .page-crumb { font-size: 12px; color: var(--text-3); font-family: var(--font-mono); text-transform: uppercase; letter-spacing: 0.1em; margin-bottom: 4px; }
  .page-crumb a { color: var(--text-2); cursor:pointer; }
  .page-crumb a:hover { color: var(--text); }

  /* KPI strip */
  .kpi-strip { display:grid; grid-template-columns: repeat(5, 1fr); gap: 0; border: 1px solid var(--line); background: var(--bg-2); }
  .kpi-strip .kpi { padding: 14px 18px; border-right: 1px solid var(--line); }
  .kpi-strip .kpi:last-child { border-right: none; }
  .kpi .k-l { font-size: 11px; color: var(--text-3); text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 4px; }
  .kpi .k-v { font-family: var(--font-display); font-size: 22px; letter-spacing: -0.01em; font-weight: 500; }
  .kpi .k-s { font-size: 12px; color: var(--text-2); font-family: var(--font-mono); margin-top: 2px; }
  @media (max-width: 1100px) { .kpi-strip { grid-template-columns: repeat(2, 1fr); } .kpi-strip .kpi { border-right:none; border-bottom: 1px solid var(--line); } }

  /* Row-table (portfolio) */
  .row-tbl { width:100%; border-collapse: collapse; font-size: 13px; }
  .row-tbl th { text-align:left; padding: 10px 14px; font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); font-weight: 500; border-bottom: 1px solid var(--line); background: var(--bg-2); }
  .row-tbl td { padding: 14px; border-bottom: 1px solid var(--line); vertical-align: middle; }
  .row-tbl tr.clickable { cursor: pointer; transition: background 100ms; }
  .row-tbl tr.clickable:hover td { background: var(--chip); }
  .row-tbl tr.pos-highlight td { background: color-mix(in oklab, var(--info) 14%, var(--bg-2)); box-shadow: inset 3px 0 0 var(--info); }
  @keyframes posPulse { 0%,100% { background: color-mix(in oklab, var(--info) 14%, var(--bg-2)); } 50% { background: color-mix(in oklab, var(--info) 28%, var(--bg-2)); } }
  .row-tbl tr.pos-highlight td { animation: posPulse 1.8s ease-in-out 2; }
  .row-tbl td.r, .row-tbl th.r { text-align: right; }
  .row-tbl td.c, .row-tbl th.c { text-align: center; }

  /* Icon-only mini button */
  .ibtn { height: 26px; min-width: 26px; padding: 0 8px; background: transparent; border: 1px solid var(--line); color: var(--text-2); border-radius: var(--radius-sm); cursor: pointer; font-size: 11px; font-family: var(--font-mono); letter-spacing: 0.04em; text-transform: uppercase; }
  .ibtn:hover { color: var(--text); border-color: var(--line-2); }
  .ibtn:focus-visible { outline: 2px solid var(--info); outline-offset: 2px; }
  .ibtn.on { background: var(--text); color: var(--bg); border-color: var(--text); }
  .ibtn.on:hover { background: var(--text); color: var(--bg); border-color: var(--text); }
  .ibtn.neg:hover { color: var(--neg); border-color: var(--neg); }
  .ibtn.warn:hover { color: var(--warn); border-color: var(--warn); }
  .ibtn-row { display:inline-flex; gap: 4px; }

  /* Status dot + label */
  .s-dot { width: 6px; height: 6px; border-radius: 50%; display:inline-block; margin-right:7px; vertical-align: middle; }
  .s-dot.running { background: var(--pos); box-shadow: 0 0 0 3px color-mix(in oklab, var(--pos) 22%, transparent); }
  .s-dot.paused  { background: var(--warn); }
  .s-dot.paper   { background: var(--info); }
  .s-dot.stopped { background: var(--text-3); }
  .s-dot.error   { background: var(--neg); }

  /* Compact/Detailed toggle */
  .view-seg { display:inline-flex; border: 1px solid var(--line); padding: 2px; background: var(--bg-2); }
  .view-seg button { background: transparent; border: none; color: var(--text-2); padding: 4px 12px; font-size: 12px; cursor: pointer; font-family: inherit; }
  .view-seg button.on { background: var(--text); color: var(--bg); }

  /* Sub-tabs */
  .sub-tabs { display:flex; border-bottom: 1px solid var(--line); margin-bottom: 18px; overflow-x: auto; }
  .sub-tabs button { background: transparent; border: none; padding: 10px 16px; color: var(--text-3); font-size: 13px; cursor: pointer; font-family: inherit; border-bottom: 2px solid transparent; margin-bottom: -1px; white-space: nowrap; }
  .sub-tabs button.on { color: var(--text); border-bottom-color: var(--text); font-weight: 500; }
  .sub-tabs button:hover { color: var(--text); }

  /* Filter bar */
  .filter-bar { display: flex; gap: 8px; align-items: center; padding: 10px 12px; border: 1px solid var(--line); border-bottom: none; background: var(--bg-2); flex-wrap: wrap; }
  .filter-bar .lbl { font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); margin-right: 2px; }
  .filter-bar .chipf { font-size: 11px; padding: 3px 10px; border: 1px solid var(--line); background: var(--bg-3); color: var(--text-2); cursor: pointer; font-family: var(--font-mono); border-radius: var(--radius-sm); }
  .filter-bar .chipf.on { background: var(--text); color: var(--bg); border-color: var(--text); }
  .filter-bar .search { flex: 1; min-width: 200px; }

  /* Kill banner */
  .kill-banner { background: color-mix(in oklab, var(--neg) 12%, var(--bg-2)); border-bottom: 1px solid color-mix(in oklab, var(--neg) 30%, var(--line)); padding: 10px 20px; display:flex; align-items:center; gap: 14px; font-size: 13px; }
  .kill-banner .pill { font-family: var(--font-mono); font-size: 10px; letter-spacing: 0.1em; text-transform: uppercase; padding: 2px 8px; background: var(--neg); color: #fff; border-radius: 2px; }

  /* Actions panel */
  .ctl-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  @media (max-width: 900px) { .ctl-grid { grid-template-columns: 1fr; } }
  .ctl-card { border: 1px solid var(--line); background: var(--bg-2); }
  .ctl-card h4 { margin: 0; padding: 12px 16px; font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-2); border-bottom: 1px solid var(--line); font-weight: 500; }
  .ctl-row { display: grid; grid-template-columns: 1fr auto; gap: 12px; align-items: center; padding: 12px 16px; border-bottom: 1px solid var(--line); }
  .ctl-row:last-child { border-bottom: none; }
  .ctl-row .ctl-t { font-size: 13px; }
  .ctl-row .ctl-d { font-size: 11px; color: var(--text-3); margin-top: 2px; }

  /* Section heading */
  .sect { font-size: 11px; text-transform: uppercase; letter-spacing: 0.1em; color: var(--text-3); margin: 22px 0 10px; font-weight: 500; }

  /* Log rows (terminal) */
  .log-line { font-family: var(--font-mono); font-size: 12px; padding: 4px 12px; border-bottom: 1px solid color-mix(in oklab, var(--line) 50%, transparent); display: grid; grid-template-columns: 80px 70px 100px 1fr; gap: 12px; }
  .log-line:hover { background: var(--chip); }
  .log-line .lv { font-weight: 600; }
  .log-line .lv.warn { color: var(--warn); }
  .log-line .lv.err  { color: var(--neg); }
  .log-line .lv.info { color: var(--info); }
  .log-line .lv.dbg  { color: var(--text-3); }

  /* Sparkline inline */
  .mini-spark { width: 100px; height: 22px; display:block; }

  /* Health grid */
  .hl-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 0; border: 1px solid var(--line); background: var(--bg-2); }
  .hl-cell { padding: 14px 16px; border-right: 1px solid var(--line); border-bottom: 1px solid var(--line); }
  .hl-cell:nth-child(4n) { border-right: none; }
  .hl-cell .h-l { font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); }
  .hl-cell .h-v { font-family: var(--font-display); font-size: 18px; margin-top: 2px; }
  .hl-cell .h-s { font-size: 11px; font-family: var(--font-mono); color: var(--text-2); margin-top: 2px; }
  @media (max-width: 1100px) { .hl-grid { grid-template-columns: repeat(2, 1fr); } .hl-cell:nth-child(2n) { border-right: none; } .hl-cell:nth-child(4n) { border-right: 1px solid var(--line); } }

  /* Container health table rows with inline controls */
  .ct-running { color: var(--pos); }
  .ct-degraded { color: var(--warn); }
  .ct-stopped { color: var(--text-3); }

  /* Responsive kpi strip for compact */
  .kpi-strip.compact .kpi { padding: 10px 14px; }
  .kpi-strip.compact .k-v { font-size: 17px; }

  /* Regime badge inline */
  .rchip { display:inline-flex; align-items:center; gap:6px; font-family: var(--font-mono); font-size: 11px; padding: 3px 8px; border: 1px solid var(--line); }

  /* Hide scrollbar on sub-tabs but keep scrollable */
  .sub-tabs::-webkit-scrollbar { height: 0; }

  /* Theme-specific topbar tweaks */
  :root[data-theme="sumi"] .v2-topbar,
  :root[data-theme="washi"] .v2-topbar { border-bottom: 1px solid var(--line); }
  :root[data-theme="sumi"] .ibtn,
  :root[data-theme="washi"] .ibtn { border-radius: 0; }
  :root[data-theme="sumi"] .view-seg,
  :root[data-theme="washi"] .view-seg { border-radius: 0; }
  :root[data-theme="sumi"] .view-seg button,
  :root[data-theme="washi"] .view-seg button { border-radius: 0; }
  :root[data-theme="sumi"] .filter-bar .chipf,
  :root[data-theme="washi"] .filter-bar .chipf { border-radius: 0; }
  :root[data-theme="sumi"] .kpi-strip,
  :root[data-theme="washi"] .kpi-strip,
  :root[data-theme="sumi"] .hl-grid,
  :root[data-theme="washi"] .hl-grid,
  :root[data-theme="sumi"] .ctl-card,
  :root[data-theme="washi"] .ctl-card { border-radius: 0; }

  /* Japanese-theme text accent */
  :root[data-theme="sumi"] .page-title::after,
  :root[data-theme="washi"] .page-title::after { content:""; display:inline-block; width: 24px; height: 1px; background: var(--accent); margin-left: 14px; vertical-align: middle; }

  /* ===== Alert banner (sticky, global) ===== */
  .alert-banner { position: sticky; top: 52px; z-index: 39; display: flex; align-items: center; gap: 10px; padding: 8px 20px; border-bottom: 1px solid var(--line); background: var(--bg-2); font-size: 12.5px; }
  .alert-banner.warn { background: color-mix(in oklab, var(--warn) 8%, var(--bg-2)); border-bottom-color: color-mix(in oklab, var(--warn) 28%, var(--line)); }
  .alert-banner.info { background: color-mix(in oklab, var(--info) 6%, var(--bg-2)); }
  .alert-banner.err  { background: color-mix(in oklab, var(--neg) 10%, var(--bg-2)); border-bottom-color: color-mix(in oklab, var(--neg) 30%, var(--line)); }
  .dot-pg { width: 5px; height: 5px; border-radius: 50%; background: var(--line-2); display: inline-block; cursor: pointer; }
  .dot-pg.on { background: var(--text-2); }

  /* Bell badge */
  .bell-badge { position: absolute; top: -4px; right: -4px; min-width: 16px; height: 16px; padding: 0 4px; background: var(--warn); color: var(--bg); font-size: 10px; font-family: var(--font-mono); font-weight: 600; border-radius: 8px; display: grid; place-items: center; line-height: 1; }

  /* Row alert chip on strategies table */
  .row-alert { display: inline-flex; align-items: center; gap: 4px; font-size: 10px; font-family: var(--font-mono); letter-spacing: 0.04em; padding: 1px 6px; border: 1px solid var(--line); border-radius: var(--radius-sm); color: var(--text-2); background: var(--bg-3); }
  .row-alert.warn { color: var(--warn); border-color: color-mix(in oklab, var(--warn) 40%, var(--line)); background: color-mix(in oklab, var(--warn) 10%, var(--bg-3)); }
  .row-alert.err  { color: var(--neg);  border-color: color-mix(in oklab, var(--neg) 40%, var(--line)); }

  /* Strategy page alerts callout */
  .strat-alerts { display: grid; gap: 6px; margin-bottom: 16px; }
  .strat-alert { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border: 1px solid var(--line); background: var(--bg-2); font-size: 13px; flex-wrap: wrap; }
  .strat-alert.warn { border-color: color-mix(in oklab, var(--warn) 35%, var(--line)); background: color-mix(in oklab, var(--warn) 6%, var(--bg-2)); }
  .strat-alert.err  { border-color: color-mix(in oklab, var(--neg)  40%, var(--line)); background: color-mix(in oklab, var(--neg)  8%, var(--bg-2)); }

  /* ===== Mobile bottom nav ===== */
  .v2-bottom-nav { display: none; position: fixed; bottom: 0; left: 0; right: 0; height: 60px; background: var(--bg-2); border-top: 1px solid var(--line); z-index: 45; padding-bottom: env(safe-area-inset-bottom, 0); }
  .v2-bottom-nav .bn-btn { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; background: transparent; border: none; color: var(--text-3); font-family: inherit; font-size: 10px; cursor: pointer; padding: 6px 0; position: relative; }
  .v2-bottom-nav .bn-btn.on { color: var(--text); }
  .v2-bottom-nav .bn-btn.danger { color: var(--neg); }
  .v2-bottom-nav .bn-icon { font-size: 18px; line-height: 1; }
  .v2-bottom-nav .bn-label { font-family: var(--font-mono); text-transform: uppercase; letter-spacing: 0.06em; }
  .v2-bottom-nav .bn-badge { position: absolute; top: 4px; right: calc(50% - 18px); min-width: 14px; height: 14px; padding: 0 4px; background: var(--warn); color: var(--bg); font-size: 9px; font-weight: 600; border-radius: 7px; display: grid; place-items: center; font-family: var(--font-mono); }

  /* Mobile slide-down nav panel (from menu button) */
  .v2-mobile-nav { display: none; position: sticky; top: 52px; z-index: 38; background: var(--bg-2); border-bottom: 1px solid var(--line); padding: 8px 16px; flex-direction: column; gap: 2px; }
  .v2-mobile-nav a { padding: 10px 8px; font-size: 14px; color: var(--text-2); cursor: pointer; border-bottom: 1px solid color-mix(in oklab, var(--line) 40%, transparent); }
  .v2-mobile-nav a.active { color: var(--text); font-weight: 500; }
  .v2-mobile-nav a:last-child { border-bottom: none; }

  .v2-mobile-only { display: none !important; }

  /* ===== Responsive ===== */
  @media (max-width: 900px) {
    .v2-topbar { padding: 0 12px; gap: 8px; height: 52px; }
    .v2-hide-md { display: none !important; }
    .v2-mobile-only { display: inline-flex !important; }
    .v2-mobile-nav { display: flex; }
    .v2-bottom-nav { display: flex; }
    .v2-main { padding-bottom: 80px !important; }
    .alert-banner { padding: 6px 12px; font-size: 12px; }
    .page-head { flex-direction: column; align-items: stretch; gap: 10px; }
    .page-title { font-size: 22px; }
    .kpi-strip { grid-template-columns: repeat(2, 1fr); }
    .kpi-strip .kpi { border-right: 1px solid var(--line); border-bottom: 1px solid var(--line); }
    .kpi-strip .kpi:nth-child(2n) { border-right: none; }
    .kpi .k-v { font-size: 17px; }
    .hl-grid { grid-template-columns: repeat(2, 1fr); }
    .hl-cell:nth-child(2n) { border-right: none; }
    main .sect + div[style*="grid-template-columns: repeat(4, 1fr)"],
    main .sect + div[style*="grid-template-columns: repeat(5, 1fr)"] { grid-template-columns: repeat(2, 1fr) !important; }
    .row-tbl thead { display: none; }
    .row-tbl, .row-tbl tbody, .row-tbl tr, .row-tbl td { display: block; width: 100%; }
    .row-tbl tr { border-bottom: 1px solid var(--line); padding: 10px 12px; }
    .row-tbl td { border-bottom: none; padding: 3px 0; text-align: left !important; }
    .row-tbl td.r { text-align: left !important; }
    .row-tbl td.c { text-align: left !important; }
    .row-tbl td[class*="r"] { display: flex; justify-content: space-between; }
    .row-tbl td[data-label]::before { content: attr(data-label); color: var(--text-3); font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; margin-right: 8px; }
    .row-tbl td:first-child { margin-bottom: 6px; font-size: 14px; }
    .ibtn-row { justify-content: flex-start !important; margin-top: 8px; flex-wrap: wrap; }
    .ibtn { height: 32px; padding: 0 12px; font-size: 11px; }
    .sub-tabs { margin: 0 -12px 16px; padding: 0 12px; }
    .ctl-grid { grid-template-columns: 1fr; }
  }
  @media (max-width: 600px) {
    .v2-hide-sm { display: none !important; }
    .kpi-strip { grid-template-columns: 1fr 1fr; }
    .page-title { font-size: 20px; }
    .brand-glyph { width: 26px; height: 26px; font-size: 13px; }
  }

  .v2-bottom-nav::-webkit-scrollbar { display: none; }

  /* ===== V3 tweaks (density / lines / kpi accent / tabular nums) ===== */
  :root[data-density="compact"] .row-tbl td { padding: 8px 12px; }
  :root[data-density="compact"] .row-tbl th { padding: 6px 12px; }
  :root[data-density="compact"] .kpi-strip .kpi { padding: 10px 14px; }
  :root[data-density="compact"] .kpi .k-v { font-size: 18px; }
  :root[data-density="compact"] .hl-cell { padding: 10px 14px; }
  :root[data-density="compact"] .hl-cell .h-v { font-size: 15px; }
  :root[data-density="compact"] .sect { margin: 14px 0 8px; }
  :root[data-density="compact"] .ctl-row { padding: 8px 14px; }

  :root[data-table-lines="faint"] .row-tbl td { border-bottom-color: color-mix(in oklab, var(--line) 35%, transparent); }
  :root[data-table-lines="faint"] .hl-cell { border-right-color: color-mix(in oklab, var(--line) 35%, transparent); border-bottom-color: color-mix(in oklab, var(--line) 35%, transparent); }

  :root[data-kpi-accent="left-bar"] .kpi { position: relative; }
  :root[data-kpi-accent="left-bar"] .kpi::before { content:""; position:absolute; left:0; top:10px; bottom:10px; width:2px; background: var(--accent); opacity:0.8; }
  :root[data-kpi-accent="underline"] .kpi .k-v { display:inline-block; border-bottom: 2px solid var(--accent); padding-bottom:2px; }

  :root[data-mono="tabular"] .mono, :root[data-mono="tabular"] .tnum, :root[data-mono="tabular"] .k-v, :root[data-mono="tabular"] .h-v { font-variant-numeric: tabular-nums; font-feature-settings: "tnum"; }

  /* ===== V3 additions: disabled ibtn, chip info, bell wrapper ===== */
  .ibtn:disabled { opacity: 0.35; cursor: not-allowed; }
  .ibtn:disabled:hover { color: var(--text-2); border-color: var(--line); }
  .chip.info { background: color-mix(in oklab, var(--info) 12%, var(--bg-3)); color: var(--info); border-color: color-mix(in oklab, var(--info) 30%, var(--line)); }
  .bell-wrap { position: relative; display: inline-block; }
  .chip.dim { opacity: 0.6; }

  /* ===== Login overlay (gates the entire app) ===== */
  #login-overlay { position: fixed; inset: 0; z-index: 10000; background: var(--bg); display: flex; align-items: center; justify-content: center; }
  #login-overlay.hidden { display: none; }
  #login-overlay .login-card { width: 360px; max-width: calc(100vw - 32px); padding: 28px 28px 22px; border: 1px solid var(--line); background: var(--bg-2); border-radius: var(--radius); }
  #login-overlay .login-title { font-family: var(--font-display); font-size: 22px; font-weight: 500; letter-spacing: -0.01em; margin-bottom: 4px; }
  #login-overlay .login-sub { font-size: 12px; color: var(--text-2); font-family: var(--font-mono); letter-spacing: 0.04em; margin-bottom: 20px; }
  #login-overlay .pw-wrap { position: relative; }
  #login-overlay input.login-pw { width: 100%; height: 38px; padding: 0 72px 0 12px; background: var(--bg-3); border: 1px solid var(--line-2); color: var(--text); font-family: var(--font-mono); font-size: 13px; letter-spacing: 0.02em; box-sizing: border-box; border-radius: var(--radius-sm); }
  #login-overlay input.login-pw:focus { outline: none; border-color: var(--text-2); }
  #login-overlay .pw-btns { position: absolute; right: 4px; top: 4px; bottom: 4px; display: flex; gap: 2px; }
  #login-overlay .pw-mini { width: 30px; height: 30px; background: transparent; border: none; color: var(--text-2); cursor: pointer; display: grid; place-items: center; border-radius: var(--radius-sm); padding: 0; min-width: unset; font-size: 14px; font-weight: 400; }
  #login-overlay .pw-mini:hover { color: var(--text); background: color-mix(in oklab, var(--line) 50%, transparent); }
  #login-overlay .pw-mini svg { width: 16px; height: 16px; stroke: currentColor; fill: none; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
  #login-overlay .login-err { min-height: 16px; font-size: 11px; color: var(--neg); font-family: var(--font-mono); margin: 8px 0; }
  #login-overlay .login-submit { width: 100%; height: 38px; background: var(--text); color: var(--bg); border: none; font-family: inherit; font-size: 13px; font-weight: 500; letter-spacing: 0.02em; cursor: pointer; border-radius: var(--radius-sm); }
  #login-overlay .login-submit:disabled { opacity: 0.5; cursor: not-allowed; }
  #login-overlay .login-foot { font-size: 10px; color: var(--text-3); font-family: var(--font-mono); text-transform: uppercase; letter-spacing: 0.1em; margin-top: 16px; text-align: center; }
  #login-overlay .login-foot-row { display: flex; justify-content: space-between; align-items: center; margin-top: 14px; font-size: 10px; color: var(--text-3); font-family: var(--font-mono); text-transform: uppercase; letter-spacing: 0.1em; }
  #login-overlay .login-foot-row .link-btn { background: transparent; border: none; color: var(--text-3); cursor: pointer; font: inherit; text-decoration: underline; text-underline-offset: 2px; padding: 0; }
  #login-overlay .login-foot-row .link-btn:hover { color: var(--text); }

  /* SSE connection status dot (data live / connecting / disconnected) */
  .sse-chip { display: inline-flex; align-items: center; gap: 6px; font-size: 10px; font-family: var(--font-mono); letter-spacing: 0.04em; color: var(--text-3); }
  .sse-chip .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--text-3); }
  .sse-chip.live .dot { background: var(--pos); box-shadow: 0 0 0 3px color-mix(in oklab, var(--pos) 22%, transparent); }
  .sse-chip.down .dot { background: var(--neg); }

  /* Toast container */
  #nt-toasts { position: fixed; bottom: 20px; right: 20px; z-index: 300; display: flex; flex-direction: column; gap: 8px; pointer-events: none; }
  #nt-toasts .toast { pointer-events: auto; min-width: 260px; max-width: 420px; padding: 10px 14px; border: 1px solid var(--line-2); background: var(--bg-2); font-size: 12.5px; box-shadow: 0 8px 24px rgba(0,0,0,0.24); border-radius: var(--radius-sm); animation: tin 180ms ease-out; }
  #nt-toasts .toast.pos { border-left: 3px solid var(--pos); }
  #nt-toasts .toast.neg { border-left: 3px solid var(--neg); }
  #nt-toasts .toast.warn { border-left: 3px solid var(--warn); }
  #nt-toasts .toast.info { border-left: 3px solid var(--info); }
  #nt-toasts .toast .t-title { font-weight: 600; font-size: 12.5px; margin-bottom: 2px; }
  #nt-toasts .toast .t-body { color: var(--text-2); font-size: 11.5px; }
  @keyframes tin { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }
</style>
</head>
<body>
<!-- Login overlay — gates access to the dashboard -->
<div id="login-overlay">
  <div class="login-card">
    <div class="login-title">Nautilus Trader</div>
    <div class="login-sub">v3 · console login</div>
    <div class="pw-wrap">
      <input id="login-pw" class="login-pw" type="password" placeholder="Password" autocomplete="current-password" autofocus/>
      <div class="pw-btns">
        <button id="login-pw-toggle" class="pw-mini" type="button" title="Show / hide password" aria-label="Toggle password visibility">
          <svg viewBox="0 0 24 24"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7-11-7-11-7z"/><circle cx="12" cy="12" r="3"/></svg>
        </button>
        <button id="login-pw-reset" class="pw-mini" type="button" title="Clear password" aria-label="Clear password">
          <svg viewBox="0 0 24 24"><path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
        </button>
      </div>
    </div>
    <div id="login-err" class="login-err"></div>
    <button id="login-btn" class="login-submit" type="button">Unlock</button>
    <div class="login-foot-row">
      <button id="login-forgot" class="link-btn" type="button">Forgot password?</button>
      <span>Session · 15 min / 30 d</span>
    </div>
  </div>
</div>
<!-- Hidden help panel shown when "Forgot password?" is clicked -->
<div id="login-help" style="position:fixed;inset:0;z-index:10001;background:rgba(0,0,0,0.78);display:none;align-items:center;justify-content:center;padding:16px;">
  <div style="max-width:460px;width:100%;background:var(--bg-2);border:1px solid var(--line);border-radius:var(--radius);padding:24px;">
    <div style="font-family:var(--font-display);font-size:18px;font-weight:500;margin-bottom:10px;">Reset login</div>
    <div style="font-size:13px;color:var(--text-2);line-height:1.6;margin-bottom:14px;">
      The console password is set by the operator at deploy time via the
      <span style="font-family:var(--font-mono);color:var(--text);">NAUTILUS_UI_PASSWORD</span> environment variable. It is not stored in a database and cannot be reset from the browser.
    </div>
    <div style="font-size:12px;color:var(--text-3);font-family:var(--font-mono);background:var(--bg-3);border:1px solid var(--line);padding:10px;border-radius:var(--radius-sm);margin-bottom:14px;white-space:pre-wrap;line-height:1.5;">cd nautilus_ui
echo 'NAUTILUS_UI_PASSWORD=newpass' > .env
docker compose -f docker-compose.dev.yml up -d --force-recreate manager</div>
    <div style="font-size:11px;color:var(--text-3);margin-bottom:16px;">After restart, all active sessions are invalidated and the new password takes effect.</div>
    <div style="display:flex;justify-content:flex-end;gap:8px;">
      <button id="login-help-close" class="login-submit" type="button" style="width:auto;padding:0 16px;">Close</button>
    </div>
  </div>
</div>

<div id="root" style="display:none"><div id="nt-loading" style="display:flex;align-items:center;justify-content:center;min-height:100vh;color:#555;font-size:13px;font-family:monospace;">Loading…</div></div>

<!-- Toast container (populated by NTBus.toast) -->
<div id="nt-toasts" role="alert" aria-live="assertive" aria-atomic="false"></div>

<script src="https://unpkg.com/react@18.3.1/umd/react.development.js" integrity="sha384-hD6/rw4ppMLGNu3tX5cjIb+uRZ7UkRJ6BPkLpg4hAu/6onKUg4lLsHAs9EBPT82L" crossorigin="anonymous"></script>
<script src="https://unpkg.com/react-dom@18.3.1/umd/react-dom.development.js" integrity="sha384-u6aeetuaXnQ38mYT8rp6sbXaQe3NL9t+IBXmnYxwkUI2Hw4bsp2Wvmx4yRQF1uAm" crossorigin="anonymous"></script>
<!-- P2-17: @babel/standalone runtime removed. JSX is pre-compiled via
     `npm run build` inside static/v3/ → static/v3/dist/*.js. Edit the .jsx
     source files then re-run the build before reloading the dashboard. -->

<script src="/static/v3/data/helpers.js"></script>
<!-- Live data layer: NTStore init, apiFetch, NTBus, NTData, SSE, login flow -->
<script src="/static/v3/data/nt_data.js"></script>

<script src="/static/v3/dist/v3_ext.js"></script>
<script src="/static/v3/dist/v3_app.js"></script>
</body>
</html>"""
    # Inject cache-bust version into all /static/v3/ src attributes
    for path in (
        "/static/v3/data/helpers.js",
        "/static/v3/data/nt_data.js",
        "/static/v3/dist/v3_ext.js",
        "/static/v3/dist/v3_app.js",
    ):
        html = html.replace(f'src="{path}"', f'src="{path}?v={v}"')
    html = html.replace('href="/static/v3/styles.css"', f'href="/static/v3/styles.css?v={v}"')
    return html


def _get_dashboard_html_v2() -> str:
    return r"""<!DOCTYPE html>
<html lang="en" data-theme="paper-dark">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"/>
<title>Nautilus Trader</title>
<style>
/* P3-8: self-hosted fonts — no CDN dependency. Files under /static/v3/fonts/. */
@font-face { font-family: "Inter Tight"; src: url("/static/v3/fonts/inter-tight-var.woff2") format("woff2"); font-weight: 100 900; font-style: normal; font-display: swap; }
@font-face { font-family: "JetBrains Mono"; src: url("/static/v3/fonts/jetbrains-mono-var.woff2") format("woff2"); font-weight: 100 900; font-style: normal; font-display: swap; }
@font-face { font-family: "Fraunces"; src: url("/static/v3/fonts/fraunces-var.woff2") format("woff2"); font-weight: 100 900; font-style: normal; font-display: swap; }

/* ===== Paper Dark theme (default) ===== */
:root, :root[data-theme="paper-dark"] {
  --bg: #14110c;
  --bg-2: #1c1812;
  --bg-3: #221d16;
  --bg-4: #2a2419;
  --line: #33291d;
  --line-2: #443626;
  --text: #f2ead9;
  --text-2: #b3a88f;
  --text-3: #796e59;
  --accent: #f2ead9;
  --pos: #8fbf8a;
  --neg: #e08880;
  --warn: #d4a654;
  --info: #8ab0d4;
  --chip: rgba(242,234,217,0.06);
  --chip-b: rgba(242,234,217,0.12);
  --font-ui: "Inter Tight", Georgia, "Times New Roman", serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Fraunces", "Playfair Display", Georgia, serif;
  --radius: 18px;
  --radius-sm: 12px;
  --shadow: 0 1px 0 rgba(255,255,255,0.02) inset, 0 10px 28px rgba(0,0,0,0.4);
}

/* ===== Paper theme (light) ===== */
:root[data-theme="paper"] {
  --bg: #f4f1ea;
  --bg-2: #fbf8f1;
  --bg-3: #fbf8f1;
  --bg-4: #ece8df;
  --line: #d9d3c4;
  --line-2: #b8b1a0;
  --text: #1b1a17;
  --text-2: #5a544a;
  --text-3: #8a8271;
  --accent: #1b1a17;
  --pos: #2a5e3a;
  --neg: #9e2a2a;
  --warn: #8a5a0e;
  --info: #2a4a74;
  --chip: rgba(27,26,23,0.04);
  --chip-b: rgba(27,26,23,0.10);
  --font-ui: "Inter Tight", Georgia, "Times New Roman", serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Fraunces", "Playfair Display", Georgia, serif;
  --radius: 18px;
  --radius-sm: 12px;
  --shadow: 0 1px 2px rgba(0,0,0,0.03), 0 10px 24px rgba(27,26,23,0.05);
}

/* ===== Japanese minimalist themes (V2) ===== */
:root[data-theme="sumi"] {
  --bg: #0d0d0e;
  --bg-2: #141416;
  --bg-3: #1a1a1d;
  --bg-4: #222226;
  --line: #26262a;
  --line-2: #36363c;
  --text: #ecece8;
  --text-2: #9a9a95;
  --text-3: #5a5a57;
  --accent: #c9a96a;
  --pos: #7fb069;
  --neg: #c96a5a;
  --warn: #c9a96a;
  --info: #7fa7c9;
  --chip: rgba(236,236,232,0.04);
  --chip-b: rgba(236,236,232,0.10);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", "Times New Roman", serif;
  --radius: 2px;
  --radius-sm: 2px;
  --shadow: none;
}

:root[data-theme="washi"] {
  --bg: #f3f0e8;
  --bg-2: #faf7ef;
  --bg-3: #faf7ef;
  --bg-4: #ece8dd;
  --line: #d9d3c2;
  --line-2: #a8a293;
  --text: #1a1816;
  --text-2: #56524b;
  --text-3: #8a857a;
  --accent: #8a5a2b;
  --pos: #4a7a3a;
  --neg: #a83a2a;
  --warn: #8a5a1a;
  --info: #2a5a7a;
  --chip: rgba(26,24,22,0.04);
  --chip-b: rgba(26,24,22,0.14);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", "Times New Roman", serif;
  --radius: 2px;
  --radius-sm: 2px;
  --shadow: none;
}

/* ===== Japanese artistic themes (V2) ===== */
:root[data-theme="shoji"] {
  --bg: #f7f3e8;
  --bg-2: #fcf9f0;
  --bg-3: #fcf9f0;
  --bg-4: #efe8d5;
  --line: #e0d6ba;
  --line-2: #b89f6e;
  --text: #2a2418;
  --text-2: #6b5f47;
  --text-3: #a0927a;
  --accent: #8a5a2b;
  --pos: #4e7a3a;
  --neg: #a83a2a;
  --warn: #9a6a1a;
  --info: #3a6a8a;
  --chip: rgba(42,36,24,0.04);
  --chip-b: rgba(42,36,24,0.12);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", Georgia, serif;
  --radius: 2px;
  --radius-sm: 2px;
  --shadow: none;
}

:root[data-theme="aizome"] {
  --bg: #0c1824;
  --bg-2: #142030;
  --bg-3: #1a2838;
  --bg-4: #223244;
  --line: #283a50;
  --line-2: #3a5070;
  --text: #e8ecf2;
  --text-2: #a8b4c8;
  --text-3: #6a7893;
  --accent: #d9a73c;
  --pos: #86b079;
  --neg: #d94a3c;
  --warn: #d9a73c;
  --info: #7fb0d9;
  --chip: rgba(232,236,242,0.04);
  --chip-b: rgba(232,236,242,0.12);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", Georgia, serif;
  --radius: 3px;
  --radius-sm: 2px;
  --shadow: none;
}

:root[data-theme="sakura"] {
  --bg: #18171a;
  --bg-2: #201f24;
  --bg-3: #26252c;
  --bg-4: #2d2c34;
  --line: #302f38;
  --line-2: #44434e;
  --text: #ecebe9;
  --text-2: #a8a6ac;
  --text-3: #6a6872;
  --accent: #d99eaf;
  --pos: #9ab98e;
  --neg: #d9766a;
  --warn: #d9a87a;
  --info: #9eb4d9;
  --chip: rgba(236,235,233,0.04);
  --chip-b: rgba(236,235,233,0.10);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", Georgia, serif;
  --radius: 4px;
  --radius-sm: 3px;
  --shadow: none;
}

:root[data-theme="kintsugi"] {
  --bg: #0a0909;
  --bg-2: #111010;
  --bg-3: #171615;
  --bg-4: #201e1c;
  --line: #40331a;
  --line-2: #6e5628;
  --text: #f0e8d8;
  --text-2: #b0a890;
  --text-3: #6a6250;
  --accent: #c99a3a;
  --pos: #8ab06c;
  --neg: #d96a5a;
  --warn: #c99a3a;
  --info: #8aa8c9;
  --chip: rgba(240,232,216,0.04);
  --chip-b: rgba(201,154,58,0.28);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", Georgia, serif;
  --radius: 2px;
  --radius-sm: 2px;
  --shadow: none;
}

* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; background: var(--bg); color: var(--text); font-family: var(--font-ui); }
body { font-feature-settings: "ss01", "cv11"; -webkit-font-smoothing: antialiased; text-rendering: optimizeLegibility; font-size: 14px; line-height: 1.45; }

/* ── Utility classes ── */
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
.display { font-family: var(--font-display); letter-spacing: -0.02em; }
.tnum { font-variant-numeric: tabular-nums; }
.uc { text-transform: uppercase; letter-spacing: 0.08em; font-size: 11px; }
.eye { color: var(--text-2); }
.dim { color: var(--text-3); }
.pos { color: var(--pos); }
.neg { color: var(--neg); }
.warn { color: var(--warn); }
.info { color: var(--info); }

/* ── Login overlay ── */
.login-overlay { position: fixed; inset: 0; background: var(--bg); z-index: 500; display: flex; align-items: center; justify-content: center; }
.login-overlay.hidden { display: none; }
.login-box { background: var(--bg-2); border: 1px solid var(--line); border-radius: var(--radius); padding: 40px; max-width: 380px; width: 90%; box-shadow: var(--shadow); text-align: center; }
.login-box h2 { font-family: var(--font-display); font-size: 24px; font-weight: 500; margin-bottom: 6px; letter-spacing: -0.02em; }
.login-box p { font-size: 13px; color: var(--text-2); margin-bottom: 24px; }
.login-box input { width: 100%; padding: 12px 16px; background: var(--bg-3); border: 1px solid var(--line-2); border-radius: var(--radius-sm); color: var(--text); font-family: var(--font-mono); font-size: 14px; outline: none; }
.login-box input:focus { border-color: var(--info); }
.login-box .login-err { color: var(--neg); font-size: 12px; margin-top: 8px; min-height: 18px; }
.login-box button { width: 100%; margin-top: 16px; padding: 12px; background: var(--text); color: var(--bg); border: none; border-radius: var(--radius-sm); font-family: inherit; font-size: 14px; font-weight: 600; cursor: pointer; }
.login-box button:hover { opacity: 0.9; }

/* ===== UI V2 shell ===== */
.app { min-height: 100vh; display: block; background: var(--bg); color: var(--text); }
.sidebar, .fab { display: none !important; }
.main { max-width: 1680px; margin: 0 auto; padding: 22px 28px 88px; overflow-x: hidden; }
@media (max-width: 900px) { .main { padding: 16px 14px 96px; } }

.v2-topbar {
  height: 52px; display:flex; align-items:center; gap:14px; padding: 0 20px;
  border-bottom: 1px solid var(--line); background: var(--bg-2); position: sticky; top: 0; z-index: 40;
}
.v2-nav { display:flex; gap:2px; align-items:center; }
.v2-nav a {
  padding: 14px 12px; font-size: 13px; color: var(--text-2); cursor: pointer;
  border-bottom: 2px solid transparent; margin-bottom: -2px; text-decoration: none;
}
.v2-nav a.active { color: var(--text); border-bottom-color: var(--text); }
.v2-nav a:hover { color: var(--text); }
.v2-main { padding-top: 16px; }

.page-head { display:flex; align-items:flex-end; justify-content:space-between; gap:16px; margin-bottom: 18px; flex-wrap: wrap; }
.page-title { font-family: var(--font-display); font-size: 28px; letter-spacing: -0.02em; font-weight: 500; line-height: 1.1; }
.page-crumb { font-size: 12px; color: var(--text-3); font-family: var(--font-mono); text-transform: uppercase; letter-spacing: 0.1em; margin-bottom: 4px; }
.page-crumb a { color: var(--text-2); cursor:pointer; text-decoration: none; }
.page-crumb a:hover { color: var(--text); }

.sub-tabs { display:flex; border-bottom: 1px solid var(--line); margin-bottom: 16px; overflow-x: auto; }
.sub-tabs button {
  background: transparent; border: none; padding: 10px 16px; color: var(--text-3);
  font-size: 13px; cursor: pointer; font-family: inherit; border-bottom: 2px solid transparent;
  margin-bottom: -1px; white-space: nowrap;
}
.sub-tabs button.on { color: var(--text); border-bottom-color: var(--text); font-weight: 500; }
.sub-tabs button:hover { color: var(--text); }

.kpi-strip { display:grid; grid-template-columns: repeat(5, 1fr); gap: 0; border: 1px solid var(--line); background: var(--bg-2); }
.kpi-strip .kpi { padding: 14px 18px; border-right: 1px solid var(--line); }
.kpi-strip .kpi:last-child { border-right: none; }
.kpi .k-l { font-size: 11px; color: var(--text-3); text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 4px; }
.kpi .k-v { font-family: var(--font-display); font-size: 22px; letter-spacing: -0.01em; font-weight: 500; }
.kpi .k-s { font-size: 12px; color: var(--text-2); font-family: var(--font-mono); margin-top: 2px; }

.row-tbl { width:100%; border-collapse: collapse; font-size: 13px; }
.row-tbl th { text-align:left; padding: 10px 14px; font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); font-weight: 500; border-bottom: 1px solid var(--line); background: var(--bg-2); }
.row-tbl td { padding: 14px; border-bottom: 1px solid var(--line); vertical-align: middle; }
.row-tbl tr.clickable { cursor: pointer; transition: background 100ms; }
.row-tbl tr.clickable:hover td { background: var(--chip); }
.row-tbl tr.row-flash td { animation: flashRow 2.5s ease-out; }
@keyframes flashRow {
  0% { background: color-mix(in oklab, var(--info) 18%, var(--bg-2)); }
  100% { background: transparent; }
}
.row-tbl td.r, .row-tbl th.r { text-align: right; }
.row-tbl td.c, .row-tbl th.c { text-align: center; }

.ibtn { height: 26px; min-width: 26px; padding: 0 8px; background: transparent; border: 1px solid var(--line); color: var(--text-2); border-radius: var(--radius-sm); cursor: pointer; font-size: 11px; font-family: var(--font-mono); letter-spacing: 0.04em; text-transform: uppercase; }
.ibtn:hover { color: var(--text); border-color: var(--line-2); }
.ibtn:focus-visible { outline: 2px solid var(--info); outline-offset: 2px; }
.ibtn.on { background: var(--text); color: var(--bg); border-color: var(--text); }
.ibtn.on:hover { background: var(--text); color: var(--bg); border-color: var(--text); }
.ibtn.neg:hover { color: var(--neg); border-color: var(--neg); }
.ibtn.warn:hover { color: var(--warn); border-color: var(--warn); }
.ibtn-row { display:inline-flex; gap: 4px; }

.s-dot { width: 6px; height: 6px; border-radius: 50%; display:inline-block; margin-right:7px; vertical-align: middle; }
.s-dot.running { background: var(--pos); box-shadow: 0 0 0 3px color-mix(in oklab, var(--pos) 22%, transparent); }
.s-dot.paused  { background: var(--warn); }
.s-dot.paper   { background: var(--info); }
.s-dot.stopped { background: var(--text-3); }
.s-dot.error   { background: var(--neg); }

.view-seg { display:inline-flex; border: 1px solid var(--line); padding: 2px; background: var(--bg-2); }
.view-seg button { background: transparent; border: none; color: var(--text-2); padding: 4px 12px; font-size: 12px; cursor: pointer; font-family: inherit; }
.view-seg button.on { background: var(--text); color: var(--bg); }

.filter-bar { display: flex; gap: 8px; align-items: center; padding: 10px 12px; border: 1px solid var(--line); border-bottom: none; background: var(--bg-2); flex-wrap: wrap; }
.filter-bar .lbl { font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); margin-right: 2px; }
.filter-bar .chipf { font-size: 11px; padding: 3px 10px; border: 1px solid var(--line); background: var(--bg-3); color: var(--text-2); cursor: pointer; font-family: var(--font-mono); border-radius: var(--radius-sm); }
.filter-bar .chipf.on { background: var(--text); color: var(--bg); border-color: var(--text); }
.filter-bar .search { flex: 1; min-width: 200px; }

.sect { font-size: 11px; text-transform: uppercase; letter-spacing: 0.1em; color: var(--text-3); margin: 22px 0 10px; font-weight: 500; }

.log-line { font-family: var(--font-mono); font-size: 12px; padding: 4px 12px; border-bottom: 1px solid color-mix(in oklab, var(--line) 50%, transparent); display: grid; grid-template-columns: 92px 64px minmax(96px, 180px) minmax(0, 1fr); gap: 10px; align-items: center; }
.log-line:hover { background: var(--chip); }
.log-line .lv { font-weight: 600; }
.log-line .lv.warn { color: var(--warn); }
.log-line .lv.err  { color: var(--neg); }
.log-line .lv.info { color: var(--info); }
.log-line .lv.dbg  { color: var(--text-3); }
.log-line > span { min-width: 0; }
.log-line .strat { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.log-line .msg { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.row-code { display: inline-block; width: 64px; max-width: 64px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 0 0 64px; }
.row-name { display: inline-block; max-width: min(35vw, 360px); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; vertical-align: bottom; }
.health-note { font-size: 11px; color: var(--text-3); font-family: var(--font-mono); }

.hl-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 0; border: 1px solid var(--line); background: var(--bg-2); }
.hl-cell { padding: 14px 16px; border-right: 1px solid var(--line); border-bottom: 1px solid var(--line); }
.hl-cell:nth-child(4n) { border-right: none; }
.hl-cell .h-l { font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); }
.hl-cell .h-v { font-family: var(--font-display); font-size: 18px; margin-top: 2px; }
.hl-cell .h-s { font-size: 11px; font-family: var(--font-mono); color: var(--text-2); margin-top: 2px; }

.ctl-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.ctl-card { border: 1px solid var(--line); background: var(--bg-2); }
.ctl-card h4 { margin: 0; padding: 12px 16px; font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-2); border-bottom: 1px solid var(--line); font-weight: 500; }
.ctl-row { display: grid; grid-template-columns: 1fr auto; gap: 12px; align-items: center; padding: 12px 16px; border-bottom: 1px solid var(--line); }
.ctl-row:last-child { border-bottom: none; }
.ctl-row .ctl-t { font-size: 13px; }
.ctl-row .ctl-d { font-size: 11px; color: var(--text-3); margin-top: 2px; }

.v2-mobile-nav {
  display: none; position: sticky; top: 52px; z-index: 38; background: var(--bg-2);
  border-bottom: 1px solid var(--line); padding: 8px 16px; flex-direction: column; gap: 2px;
}
.v2-mobile-nav a {
  padding: 10px 8px; font-size: 14px; color: var(--text-2); cursor: pointer;
  border-bottom: 1px solid color-mix(in oklab, var(--line) 40%, transparent); text-decoration: none;
}
.v2-mobile-nav a:last-child { border-bottom: none; }
.v2-mobile-nav a.active { color: var(--text); font-weight: 500; }

.v2-bottom-nav {
  display: none; position: fixed; bottom: 0; left: 0; right: 0; height: 60px; background: var(--bg-2);
  border-top: 1px solid var(--line); z-index: 45; padding-bottom: env(safe-area-inset-bottom, 0);
}
.v2-bottom-nav .bn-btn {
  flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center;
  gap: 2px; background: transparent; border: none; color: var(--text-3); font-family: inherit;
  font-size: 10px; cursor: pointer; padding: 6px 0;
}
.v2-bottom-nav .bn-btn.on { color: var(--text); }
.v2-bottom-nav .bn-label { font-family: var(--font-mono); text-transform: uppercase; letter-spacing: 0.06em; }

.v2-hide-md { display: inline-flex; }
.v2-mobile-only { display: none !important; }

@media (max-width: 900px) {
  .v2-topbar { padding: 0 12px; gap: 8px; }
  .v2-hide-md { display: none !important; }
  .v2-mobile-only { display: inline-flex !important; }
  .v2-mobile-nav { display: flex; }
  .v2-bottom-nav { display: flex; }
  .page-title { font-size: 22px; }
  .kpi-strip { grid-template-columns: repeat(2, 1fr); }
  .kpi-strip .kpi { border-right: 1px solid var(--line); border-bottom: 1px solid var(--line); }
  .kpi-strip .kpi:nth-child(2n) { border-right: none; }
  .hl-grid { grid-template-columns: repeat(2, 1fr); }
  .hl-cell:nth-child(2n) { border-right: none; }
  .row-tbl thead { display: none; }
  .row-tbl, .row-tbl tbody, .row-tbl tr, .row-tbl td { display: block; width: 100%; }
  .row-tbl tr { border-bottom: 1px solid var(--line); padding: 10px 12px; }
  .row-tbl td { border-bottom: none; padding: 3px 0; text-align: left !important; }
  .row-tbl td[data-label]::before { content: attr(data-label); color: var(--text-3); font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; margin-right: 8px; }
  .ctl-grid { grid-template-columns: 1fr; }
}

/* ── Brand ── */
.brand { display: flex; align-items: center; gap: 10px; font-weight: 600; letter-spacing: -0.01em; }
.brand-glyph { width: 26px; height: 26px; border-radius: 7px; background: var(--text); color: var(--bg); display: grid; place-items: center; font-family: var(--font-mono); font-size: 13px; font-weight: 700; }

/* ── Cards ── */
.card { background: var(--bg-2); border: 1px solid var(--line); border-radius: var(--radius); box-shadow: var(--shadow); }
.card-pad { padding: 18px; }
.card-head { display: flex; align-items: center; justify-content: space-between; padding: 14px 18px; border-bottom: 1px solid var(--line); }
.card-title { font-weight: 600; font-size: 13px; letter-spacing: -0.005em; color: var(--text); }
.card-sub { color: var(--text-3); font-size: 12px; }

/* ── Chips and pills ── */
.chip { display: inline-flex; align-items: center; gap: 6px; font-size: 11px; padding: 3px 8px; border-radius: 999px; background: var(--chip); color: var(--text-2); border: 1px solid var(--chip-b); font-family: var(--font-mono); }
.chip.pos { color: var(--pos); border-color: color-mix(in oklab, var(--pos) 35%, transparent); background: color-mix(in oklab, var(--pos) 10%, transparent); }
.chip.neg { color: var(--neg); border-color: color-mix(in oklab, var(--neg) 35%, transparent); background: color-mix(in oklab, var(--neg) 10%, transparent); }
.chip.warn { color: var(--warn); border-color: color-mix(in oklab, var(--warn) 35%, transparent); background: color-mix(in oklab, var(--warn) 10%, transparent); }
.chip.info { color: var(--info); border-color: color-mix(in oklab, var(--info) 35%, transparent); background: color-mix(in oklab, var(--info) 10%, transparent); }

.dot { width: 7px; height: 7px; border-radius: 50%; background: var(--text-3); display: inline-block; }
.dot.pos { background: var(--pos); box-shadow: 0 0 0 4px color-mix(in oklab, var(--pos) 20%, transparent); }
.dot.neg { background: var(--neg); }
.dot.warn { background: var(--warn); }
.dot.info { background: var(--info); }

.pulse { position: relative; }
.pulse::after { content: ""; position: absolute; inset: -4px; border-radius: 50%; background: currentColor; opacity: 0.25; animation: pulse 1.8s ease-out infinite; }
@keyframes pulse { 0% { transform: scale(1); opacity: 0.35; } 100% { transform: scale(2.4); opacity: 0; } }

/* ── Nav ── */
.nav-item { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-radius: 10px; color: var(--text-2); font-size: 13px; cursor: pointer; user-select: none; transition: background 120ms; }
.nav-item:hover { background: var(--chip); color: var(--text); }
.nav-item.active { background: var(--chip); color: var(--text); font-weight: 500; }
.nav-group { margin-top: 18px; }
.nav-group-label { color: var(--text-3); font-size: 10px; letter-spacing: 0.1em; text-transform: uppercase; padding: 6px 12px; }

/* ── Buttons ── */
.btn { display: inline-flex; align-items: center; gap: 8px; height: 34px; padding: 0 14px; border-radius: 10px; border: 1px solid var(--line-2); background: var(--bg-3); color: var(--text); font-family: var(--font-ui); font-size: 13px; font-weight: 500; cursor: pointer; transition: all 120ms; }
.btn:hover { background: var(--bg-4); }
.btn:focus-visible { outline: 2px solid var(--info); outline-offset: 2px; }
.btn:disabled { opacity: 0.4; pointer-events: none; }
.btn.primary { background: var(--text); color: var(--bg); border-color: var(--text); }
.btn.primary:hover { opacity: 0.9; }
.btn.danger { background: var(--neg); color: #fff; border-color: var(--neg); }
.btn.ghost { background: transparent; border-color: transparent; color: var(--text-2); }
.btn.ghost:hover { color: var(--text); background: var(--chip); }
.btn.sm { height: 28px; padding: 0 10px; font-size: 12px; }

/* ── Tables ── */
.tbl { width: 100%; border-collapse: collapse; font-size: 13px; }
.tbl th, .tbl td { text-align: left; padding: 10px 14px; border-bottom: 1px solid var(--line); }
.tbl th { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--text-3); font-weight: 500; background: var(--bg-2); position: sticky; top: 0; }
.tbl tr:hover td { background: var(--chip); }
.tbl td.r, .tbl th.r { text-align: right; }
.tbl td.c, .tbl th.c { text-align: center; }

/* ── Big number ── */
.bignum { font-family: var(--font-display); font-size: 40px; letter-spacing: -0.03em; line-height: 1; font-weight: 500; }
.bignum.tight { font-size: 32px; }

/* ── Strategy card ── */
.strat-card { padding: 18px; display: grid; gap: 10px; cursor: pointer; transition: transform 120ms, border-color 120ms; }
.strat-card:hover { border-color: var(--line-2); transform: translateY(-1px); }
.strat-header { display: flex; align-items: center; justify-content: space-between; }
.strat-code { font-family: var(--font-mono); font-size: 11px; color: var(--text-3); letter-spacing: 0.08em; }
.strat-name { font-weight: 600; font-size: 16px; letter-spacing: -0.01em; }
.strat-bignum { font-family: var(--font-display); font-size: 28px; letter-spacing: -0.02em; line-height: 1; font-weight: 500; }
.strat-row { display: flex; justify-content: space-between; font-size: 12px; color: var(--text-2); }
.strat-row .mono { color: var(--text); }

/* ── Spark ── */
.spark { stroke: currentColor; fill: none; stroke-width: 1.5; stroke-linecap: round; stroke-linejoin: round; }
.spark-area { fill: currentColor; opacity: 0.1; }

/* ── Grid utilities ── */
.grid { display: grid; gap: 16px; }
.g2 { grid-template-columns: repeat(2, minmax(0,1fr)); }
.g3 { grid-template-columns: repeat(3, minmax(0,1fr)); }
.g4 { grid-template-columns: repeat(4, minmax(0,1fr)); }
.g5 { grid-template-columns: repeat(5, minmax(0,1fr)); }
@media (max-width: 1100px) { .g5 { grid-template-columns: repeat(2, minmax(0,1fr)); } .g4 { grid-template-columns: repeat(2, minmax(0,1fr)); } .g3 { grid-template-columns: 1fr; } .g2 { grid-template-columns: 1fr; } }

.flex { display: flex; }
.flex.center { align-items: center; }
.flex.between { justify-content: space-between; }
.gap-sm { gap: 8px; }
.gap { gap: 12px; }
.gap-lg { gap: 20px; }
.mt { margin-top: 12px; }
.mt-lg { margin-top: 20px; }
.mb { margin-bottom: 12px; }

/* ── Regime grid ── */
.regime-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 2px; width: 180px; aspect-ratio: 1; border: 1px solid var(--line); border-radius: var(--radius-sm); overflow: hidden; background: var(--line); }
.regime-cell { background: var(--bg-3); padding: 12px; display: grid; place-content: center; text-align: center; transition: all 200ms; }
.regime-cell.active { background: var(--pos); color: #0a0b0d; }
.regime-cell .rl { font-family: var(--font-mono); font-size: 18px; font-weight: 700; }
.regime-cell .rd { font-size: 10px; opacity: 0.8; }

/* ── Scrollbar ── */
::-webkit-scrollbar { width: 8px; height: 8px; }
::-webkit-scrollbar-thumb { background: var(--line-2); border-radius: 4px; }
::-webkit-scrollbar-track { background: transparent; }

/* ── Bottom bar (mobile) ── */
.bb-item { display: flex; flex-direction: column; align-items: center; justify-content: center; color: var(--text-3); font-size: 10px; gap: 2px; cursor: pointer; }
.bb-item.active { color: var(--text); }
.bb-glyph { width: 22px; height: 22px; display: grid; place-items: center; }
.bb-glyph svg { width: 20px; height: 20px; stroke: currentColor; stroke-width: 1.8; fill: none; }

/* ── Kill switch ── */
.kill { background: linear-gradient(180deg, #2a1416, #1a0c0e); border: 1px solid color-mix(in oklab, var(--neg) 40%, var(--line)); border-radius: var(--radius); padding: 18px; display: flex; align-items: center; justify-content: space-between; gap: 14px; }
:root[data-theme="paper"] .kill { background: #f3e9e8; border-color: color-mix(in oklab, var(--neg) 40%, var(--line)); border-radius: 4px; }
.kill .big { font-family: var(--font-display); font-size: 18px; font-weight: 600; }
.kill .tiny { color: var(--text-2); font-size: 12px; }

/* ── Progress bar ── */
.bar { height: 4px; background: var(--line); border-radius: 999px; overflow: hidden; }
.bar > span { display: block; height: 100%; background: var(--text); border-radius: inherit; }

/* ── Terminal (telegram log) ── */
.term { font-family: var(--font-mono); font-size: 12px; line-height: 1.7; }
.term .in { color: var(--text); }
.term .out { color: var(--text-2); }
.term .cmd { color: var(--info); }
.term .alert { color: var(--warn); }
.term ._time { color: var(--text-3); margin-right: 10px; }

/* ── Inputs ── */
.input { background: var(--bg-3); border: 1px solid var(--line-2); border-radius: 8px; padding: 6px 10px; color: var(--text); font-family: var(--font-mono); font-size: 13px; min-width: 80px; }
.input:focus { outline: 2px solid color-mix(in oklab, var(--info) 50%, transparent); border-color: var(--info); }

/* ── Segment control ── */
.seg { display: flex; background: var(--bg-3); border-radius: 10px; padding: 3px; border: 1px solid var(--line); }
.seg button { flex: 1; height: 28px; border: none; background: transparent; color: var(--text-2); font-size: 12px; border-radius: 8px; cursor: pointer; font-family: inherit; }
.seg button:focus-visible { outline: 2px solid var(--info); outline-offset: -2px; }
.seg button.on { background: var(--text); color: var(--bg); }

/* ── FAB (mobile) ── */
.fab { position: fixed; right: 18px; bottom: 84px; z-index: 30; width: 52px; height: 52px; border-radius: 50%; background: var(--text); color: var(--bg); display: none; place-items: center; box-shadow: 0 10px 28px rgba(0,0,0,0.4); cursor: pointer; }
@media (max-width: 900px) { .fab { display: grid; } }

/* ── Ticker tape ── */
.ticker-wrap { overflow: hidden; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); background: var(--bg-2); }
.ticker-track { display: inline-flex; gap: 32px; padding: 8px 0; animation: slide 60s linear infinite; white-space: nowrap; }
@keyframes slide { to { transform: translateX(-50%); } }
.ticker-item { display: inline-flex; align-items: baseline; gap: 8px; font-family: var(--font-mono); font-size: 12px; color: var(--text-2); }
.ticker-item .sym { color: var(--text); font-weight: 600; letter-spacing: 0.02em; }

/* ── Responsive mobile (real viewport) ── */
@media (max-width: 900px) {
  .tbl { display: block; font-size: 12px; }
  .tbl thead { display: none; }
  .tbl tbody { display: block; }
  .tbl tr { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; padding: 10px 14px; border-bottom: 1px solid var(--line); }
  .tbl tr:last-child { border-bottom: none; }
  .tbl td { padding: 0; border: none; font-size: 12px; white-space: nowrap; display: inline-flex; align-items: baseline; gap: 4px; }
  .tbl td[data-label]::before { content: attr(data-label); color: var(--text-3); font-size: 9.5px; text-transform: uppercase; letter-spacing: 0.06em; font-weight: 500; margin-right: 2px; }
  .tbl td[data-label="Status"]::before, .tbl td[data-label="Side"]::before, .tbl td[data-label="Kind"]::before, .tbl td[data-label="Actions"]::before, .tbl td.primary-cell::before { content: ""; margin: 0; }
  .tbl td:first-child { order: 1; flex: 0 0 auto; font-size: 14px; font-weight: 600; }
  .tbl td[data-label="Status"], .tbl td[data-label="Side"], .tbl td[data-label="Strategy"], .tbl td[data-label="Kind"] { order: 2; flex: 0 0 auto; }
  .tbl td:last-child { order: 3; flex: 0 0 auto; margin-left: auto; }
  .tbl td:not(:first-child):not(:last-child):not([data-label="Status"]):not([data-label="Side"]):not([data-label="Strategy"]):not([data-label="Kind"]) { order: 10; flex: 0 0 auto; font-size: 11.5px; color: var(--text-2); }
  .tbl tr::after { content: ""; flex-basis: 100%; height: 0; order: 9; }
  .tbl td .chip { font-size: 10px; padding: 2px 7px; }
  .tbl td.primary-cell { flex-direction: row; align-items: baseline; gap: 6px; font-size: 14px; font-weight: 600; }
  .tbl td.primary-cell > div:first-child { font-size: 10px; color: var(--text-3); font-weight: 500; }
  .flex.between { flex-wrap: wrap; gap: 10px; }
  .telegram-grid { grid-template-columns: 1fr !important; }
}

/* ── Loading spinner ── */
.loading-wrap { display: flex; align-items: center; justify-content: center; min-height: 300px; color: var(--text-3); font-size: 14px; }
.loading-spin { width: 24px; height: 24px; border: 2px solid var(--line); border-top-color: var(--text); border-radius: 50%; animation: spin 0.8s linear infinite; margin-right: 12px; }
@keyframes spin { to { transform: rotate(360deg); } }
/* ===== V2 Source-of-Truth Style Override (from Nautilus Trader UI_V2/styles.css) ===== */
/* Obsidian theme — dark quant terminal */
:root[data-theme="obsidian"] {
  --bg: #0a0b0d;
  --bg-2: #101217;
  --bg-3: #171a21;
  --bg-4: #1e222c;
  --line: #232834;
  --line-2: #2e3441;
  --text: #e7ecf3;
  --text-2: #9aa3b2;
  --text-3: #5f6775;
  --accent: #e7ecf3;
  --pos: #6ee7b7;
  --neg: #f87171;
  --warn: #f59e0b;
  --info: #7dd3fc;
  --chip: rgba(231,236,243,0.06);
  --chip-b: rgba(231,236,243,0.10);
  --font-ui: "Inter Tight", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  --font-display: "Inter Tight", var(--font-ui);
  --radius: 12px;
  --radius-sm: 8px;
  --shadow: 0 1px 0 rgba(255,255,255,0.03) inset, 0 8px 24px rgba(0,0,0,0.35);
}

/* Pebble theme — soft modern iOS */
:root[data-theme="pebble"] {
  --bg: #f5f5f2;
  --bg-2: #ffffff;
  --bg-3: #ffffff;
  --bg-4: #efeee9;
  --line: #e6e4dd;
  --line-2: #d8d6ce;
  --text: #141414;
  --text-2: #5a5a55;
  --text-3: #8a8a82;
  --accent: #141414;
  --pos: #0b8457;
  --neg: #c43a3a;
  --warn: #b46a00;
  --info: #1f6feb;
  --chip: rgba(20,20,20,0.04);
  --chip-b: rgba(20,20,20,0.08);
  --font-ui: "Inter Tight", -apple-system, BlinkMacSystemFont, "SF Pro Text", "SF Pro Display", system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, "SF Mono", Menlo, monospace;
  --font-display: "Inter Tight", var(--font-ui);
  --radius: 20px;
  --radius-sm: 14px;
  --shadow: 0 1px 2px rgba(0,0,0,0.04), 0 12px 30px rgba(20,20,20,0.06);
}

/* Paper theme — editorial hedge-fund (light) */
:root[data-theme="paper"] {
  --bg: #f4f1ea;
  --bg-2: #fbf8f1;
  --bg-3: #fbf8f1;
  --bg-4: #ece8df;
  --line: #d9d3c4;
  --line-2: #b8b1a0;
  --text: #1b1a17;
  --text-2: #5a544a;
  --text-3: #8a8271;
  --accent: #1b1a17;
  --pos: #2a5e3a;
  --neg: #9e2a2a;
  --warn: #8a5a0e;
  --info: #2a4a74;
  --chip: rgba(27,26,23,0.04);
  --chip-b: rgba(27,26,23,0.10);
  --font-ui: "Inter Tight", Georgia, "Times New Roman", serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Fraunces", "Playfair Display", Georgia, serif;
  --radius: 18px;
  --radius-sm: 12px;
  --shadow: 0 1px 2px rgba(0,0,0,0.03), 0 10px 24px rgba(27,26,23,0.05);
}

/* Shoji — rice-paper light, warm wood accent, lattice dividers */
:root[data-theme="shoji"] {
  --bg: #f7f3e8;
  --bg-2: #fcf9f0;
  --bg-3: #fcf9f0;
  --bg-4: #efe8d5;
  --line: #e0d6ba;
  --line-2: #b89f6e;
  --text: #2a2418;
  --text-2: #6b5f47;
  --text-3: #a0927a;
  --accent: #8a5a2b;
  --pos: #4e7a3a;
  --neg: #a83a2a;
  --warn: #9a6a1a;
  --info: #3a6a8a;
  --chip: rgba(42,36,24,0.04);
  --chip-b: rgba(42,36,24,0.12);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", Georgia, serif;
  --radius: 2px;
  --radius-sm: 2px;
  --shadow: none;
}
:root[data-theme="shoji"] body { background-image: repeating-linear-gradient(90deg, transparent 0, transparent 119px, rgba(184,159,110,0.09) 119px, rgba(184,159,110,0.09) 120px); }
:root[data-theme="shoji"] .card, :root[data-theme="shoji"] .ctl-card, :root[data-theme="shoji"] .kpi-strip, :root[data-theme="shoji"] .hl-grid { border-radius: 0; background: rgba(252,249,240,0.92); }
:root[data-theme="shoji"] .chip { border-radius: 0; }
:root[data-theme="shoji"] .chip.pos, :root[data-theme="shoji"] .chip.neg { font-family: var(--font-display); font-weight: 500; }
:root[data-theme="shoji"] .btn, :root[data-theme="shoji"] .ibtn, :root[data-theme="shoji"] .input, :root[data-theme="shoji"] .view-seg, :root[data-theme="shoji"] .view-seg button, :root[data-theme="shoji"] .seg, :root[data-theme="shoji"] .seg button, :root[data-theme="shoji"] .nav-item, :root[data-theme="shoji"] .filter-bar .chipf { border-radius: 0; }
:root[data-theme="shoji"] .brand-glyph { border-radius: 0; background: var(--text); color: var(--bg-2); font-family: var(--font-display); }
:root[data-theme="shoji"] .page-title { font-style: italic; }

/* Aizome — indigo-dyed dark, cloth texture, vermillion negatives */
:root[data-theme="aizome"] {
  --bg: #0c1824;
  --bg-2: #142030;
  --bg-3: #1a2838;
  --bg-4: #223244;
  --line: #283a50;
  --line-2: #3a5070;
  --text: #e8ecf2;
  --text-2: #a8b4c8;
  --text-3: #6a7893;
  --accent: #d9a73c;
  --pos: #86b079;
  --neg: #d94a3c;
  --warn: #d9a73c;
  --info: #7fb0d9;
  --chip: rgba(232,236,242,0.04);
  --chip-b: rgba(232,236,242,0.12);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", Georgia, serif;
  --radius: 3px;
  --radius-sm: 2px;
  --shadow: none;
}
:root[data-theme="aizome"] body { background-image: radial-gradient(circle at 12% 8%, rgba(127,176,217,0.05) 0 1px, transparent 1px), radial-gradient(circle at 78% 44%, rgba(127,176,217,0.04) 0 1px, transparent 1px); background-size: 80px 80px, 120px 120px; }
:root[data-theme="aizome"] .card, :root[data-theme="aizome"] .ctl-card, :root[data-theme="aizome"] .kpi-strip, :root[data-theme="aizome"] .hl-grid { border-radius: 3px; box-shadow: none; }
:root[data-theme="aizome"] .brand-glyph { background: var(--accent); color: var(--bg); font-family: var(--font-display); border-radius: 0; }
:root[data-theme="aizome"] .v2-topbar { background: linear-gradient(180deg, rgba(20,32,48,0.98), rgba(12,24,36,0.98)); }
:root[data-theme="aizome"] .chip.pos, :root[data-theme="aizome"] .chip.neg { font-family: var(--font-display); font-weight: 500; }
:root[data-theme="aizome"] .sidebar, :root[data-theme="aizome"] .kpi, :root[data-theme="aizome"] .ctl-card h4 { background-image: linear-gradient(135deg, transparent 49%, rgba(217,167,60,0.04) 49%, rgba(217,167,60,0.04) 51%, transparent 51%); background-size: 22px 22px; }

/* Sakura Dusk — charcoal, ash, muted sakura-pink accent, torn-edge cards */
:root[data-theme="sakura"] {
  --bg: #18171a;
  --bg-2: #201f24;
  --bg-3: #26252c;
  --bg-4: #2d2c34;
  --line: #302f38;
  --line-2: #44434e;
  --text: #ecebe9;
  --text-2: #a8a6ac;
  --text-3: #6a6872;
  --accent: #d99eaf;
  --pos: #9ab98e;
  --neg: #d9766a;
  --warn: #d9a87a;
  --info: #9eb4d9;
  --chip: rgba(236,235,233,0.04);
  --chip-b: rgba(236,235,233,0.10);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", Georgia, serif;
  --radius: 4px;
  --radius-sm: 3px;
  --shadow: none;
}
:root[data-theme="sakura"] .card, :root[data-theme="sakura"] .ctl-card, :root[data-theme="sakura"] .kpi-strip, :root[data-theme="sakura"] .hl-grid { position: relative; border-top: 1px solid var(--accent); border-top-style: dashed; box-shadow: none; }
:root[data-theme="sakura"] .brand-glyph { background: transparent; color: var(--accent); border: 1px solid var(--accent); border-radius: 50%; font-family: var(--font-display); }
:root[data-theme="sakura"] .page-title { color: var(--text); letter-spacing: -0.01em; }
:root[data-theme="sakura"] .page-title::after { background: var(--accent) !important; }
:root[data-theme="sakura"] .chip.pos, :root[data-theme="sakura"] .chip.neg { font-family: var(--font-display); font-weight: 500; }
:root[data-theme="sakura"] .v2-nav a.active { border-bottom-color: var(--accent); }

/* Kintsugi — lacquer black, gold hairline veins on borders */
:root[data-theme="kintsugi"] {
  --bg: #0a0909;
  --bg-2: #111010;
  --bg-3: #171615;
  --bg-4: #201e1c;
  --line: #40331a;
  --line-2: #6e5628;
  --text: #f0e8d8;
  --text-2: #b0a890;
  --text-3: #6a6250;
  --accent: #c99a3a;
  --pos: #8ab06c;
  --neg: #d96a5a;
  --warn: #c99a3a;
  --info: #8aa8c9;
  --chip: rgba(240,232,216,0.04);
  --chip-b: rgba(201,154,58,0.28);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", Georgia, serif;
  --radius: 2px;
  --radius-sm: 2px;
  --shadow: none;
}
:root[data-theme="kintsugi"] .card, :root[data-theme="kintsugi"] .ctl-card, :root[data-theme="kintsugi"] .kpi-strip, :root[data-theme="kintsugi"] .hl-grid { border-color: var(--line-2); box-shadow: 0 0 0 1px rgba(201,154,58,0.12) inset; border-radius: 2px; }
:root[data-theme="kintsugi"] .kpi, :root[data-theme="kintsugi"] .hl-cell { border-color: var(--line); }
:root[data-theme="kintsugi"] .brand-glyph { background: linear-gradient(135deg, var(--accent), #8a6622); color: var(--bg); font-family: var(--font-display); border-radius: 0; }
:root[data-theme="kintsugi"] .v2-topbar { border-bottom: 1px solid var(--line-2); }
:root[data-theme="kintsugi"] .v2-nav a.active { border-bottom-color: var(--accent); color: var(--accent); }
:root[data-theme="kintsugi"] .sect { color: var(--accent); }
:root[data-theme="kintsugi"] .page-title { color: var(--text); }
:root[data-theme="kintsugi"] .page-title::after { background: var(--accent) !important; width: 40px !important; }
:root[data-theme="kintsugi"] .chip { border-radius: 0; }
:root[data-theme="kintsugi"] .chip.pos, :root[data-theme="kintsugi"] .chip.neg { font-family: var(--font-display); font-weight: 500; }
:root[data-theme="kintsugi"] .btn.primary { background: var(--accent); color: var(--bg); border-color: var(--accent); }
:root[data-theme="kintsugi"] tr.clickable:hover td { background: rgba(201,154,58,0.06); }

/* Sumi — Japanese minimalist, dark (ink on washi) */
:root[data-theme="sumi"] {
  --bg: #0d0d0e;
  --bg-2: #141416;
  --bg-3: #1a1a1d;
  --bg-4: #222226;
  --line: #26262a;
  --line-2: #36363c;
  --text: #ecece8;
  --text-2: #9a9a95;
  --text-3: #5a5a57;
  --accent: #c9a96a;
  --pos: #7fb069;
  --neg: #c96a5a;
  --warn: #c9a96a;
  --info: #7fa7c9;
  --chip: rgba(236,236,232,0.04);
  --chip-b: rgba(236,236,232,0.10);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", "Times New Roman", serif;
  --radius: 2px;
  --radius-sm: 2px;
  --shadow: none;
}

/* Washi — Japanese minimalist, light (paper) */
:root[data-theme="washi"] {
  --bg: #f3f0e8;
  --bg-2: #faf7ef;
  --bg-3: #faf7ef;
  --bg-4: #ece8dd;
  --line: #d9d3c2;
  --line-2: #a8a293;
  --text: #1a1816;
  --text-2: #56524b;
  --text-3: #8a857a;
  --accent: #8a5a2b;
  --pos: #4a7a3a;
  --neg: #a83a2a;
  --warn: #8a5a1a;
  --info: #2a5a7a;
  --chip: rgba(26,24,22,0.04);
  --chip-b: rgba(26,24,22,0.14);
  --font-ui: "Inter Tight", -apple-system, system-ui, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Cormorant Garamond", "Shippori Mincho", "Times New Roman", serif;
  --radius: 2px;
  --radius-sm: 2px;
  --shadow: none;
}

/* Sumi/Washi aesthetic overrides — hairline rules, no shadows */
:root[data-theme="sumi"] .card,
:root[data-theme="washi"] .card { box-shadow: none; border-radius: 2px; }
:root[data-theme="sumi"] .btn,
:root[data-theme="washi"] .btn { border-radius: 2px; }
:root[data-theme="sumi"] .brand-glyph,
:root[data-theme="washi"] .brand-glyph { border-radius: 0; background: transparent; color: var(--text); border: 1px solid var(--text); font-family: var(--font-display); font-weight: 500; }
:root[data-theme="sumi"] .chip,
:root[data-theme="washi"] .chip { border-radius: 0; }
:root[data-theme="sumi"] .nav-item,
:root[data-theme="washi"] .nav-item { border-radius: 0; }
:root[data-theme="sumi"] .seg,
:root[data-theme="washi"] .seg { border-radius: 0; }
:root[data-theme="sumi"] .seg button,
:root[data-theme="washi"] .seg button { border-radius: 0; }
:root[data-theme="sumi"] .input,
:root[data-theme="washi"] .input { border-radius: 0; }

/* Paper Dark — editorial serif, dark */
:root[data-theme="paper-dark"] {
  --bg: #14110c;
  --bg-2: #1c1812;
  --bg-3: #221d16;
  --bg-4: #2a2419;
  --line: #33291d;
  --line-2: #443626;
  --text: #f2ead9;
  --text-2: #b3a88f;
  --text-3: #796e59;
  --accent: #f2ead9;
  --pos: #8fbf8a;
  --neg: #e08880;
  --warn: #d4a654;
  --info: #8ab0d4;
  --chip: rgba(242,234,217,0.06);
  --chip-b: rgba(242,234,217,0.12);
  --font-ui: "Inter Tight", Georgia, "Times New Roman", serif;
  --font-mono: "JetBrains Mono", ui-monospace, Menlo, monospace;
  --font-display: "Fraunces", "Playfair Display", Georgia, serif;
  --radius: 18px;
  --radius-sm: 12px;
  --shadow: 0 1px 0 rgba(255,255,255,0.02) inset, 0 10px 28px rgba(0,0,0,0.4);
}

* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; background: var(--bg); color: var(--text); font-family: var(--font-ui); }
body { font-feature-settings: "ss01", "cv11"; -webkit-font-smoothing: antialiased; text-rendering: optimizeLegibility; font-size: 14px; line-height: 1.45; }

.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
.display { font-family: var(--font-display); letter-spacing: -0.02em; }
.tnum { font-variant-numeric: tabular-nums; }
.uc { text-transform: uppercase; letter-spacing: 0.08em; font-size: 11px; }
.eye { color: var(--text-2); }
.dim { color: var(--text-3); }
.pos { color: var(--pos); }
.neg { color: var(--neg); }
.warn { color: var(--warn); }
.info { color: var(--info); }

/* App shell */
.app {
  min-height: 100vh;
  background: var(--bg);
  color: var(--text);
  display: grid;
  grid-template-columns: 240px 1fr;
  grid-template-rows: 56px 1fr;
  grid-template-areas: "top top" "side main";
}
@media (max-width: 900px) {
  .app { grid-template-columns: 1fr; grid-template-rows: 56px 1fr 64px; grid-template-areas: "top" "main" "bottom"; }
  .sidebar { display: none; }
}
.topbar {
  grid-area: top;
  border-bottom: 1px solid var(--line);
  background: var(--bg-2);
  display: flex; align-items: center; gap: 16px;
  padding: 0 20px;
  position: sticky; top: 0; z-index: 10;
}
.sidebar {
  grid-area: side;
  border-right: 1px solid var(--line);
  background: var(--bg-2);
  padding: 20px 12px;
  min-height: calc(100vh - 56px);
  position: sticky; top: 56px;
  height: calc(100vh - 56px);
  overflow-y: auto;
}
.main { grid-area: main; padding: 24px 28px 80px; max-width: 100%; overflow-x: hidden; }
@media (max-width: 900px) { .main { padding: 16px 14px 96px; } }

.bottombar {
  display: none;
  grid-area: bottom;
  position: fixed; left: 0; right: 0; bottom: 0;
  height: 64px; background: var(--bg-2); border-top: 1px solid var(--line);
  z-index: 20;
  padding-bottom: env(safe-area-inset-bottom);
}
@media (max-width: 900px) { .bottombar { display: grid; } }

/* Brand */
.brand { display: flex; align-items: center; gap: 10px; font-weight: 600; letter-spacing: -0.01em; }
.brand-glyph {
  width: 26px; height: 26px; border-radius: 7px;
  background: var(--text); color: var(--bg);
  display: grid; place-items: center;
  font-family: var(--font-mono); font-size: 13px; font-weight: 700;
}
:root[data-theme="paper"] .brand-glyph { border-radius: 2px; }

/* Cards */
.card {
  background: var(--bg-2);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
}
.card-pad { padding: 18px; }
.card-head { display: flex; align-items: center; justify-content: space-between; padding: 14px 18px; border-bottom: 1px solid var(--line); }
.card-title { font-weight: 600; font-size: 13px; letter-spacing: -0.005em; color: var(--text); }
.card-sub { color: var(--text-3); font-size: 12px; }

/* Chips and pills */
.chip {
  display: inline-flex; align-items: center; gap: 6px;
  font-size: 11px; padding: 3px 8px; border-radius: 999px;
  background: var(--chip); color: var(--text-2);
  border: 1px solid var(--chip-b);
  font-family: var(--font-mono);
}
.chip.pos { color: var(--pos); border-color: color-mix(in oklab, var(--pos) 35%, transparent); background: color-mix(in oklab, var(--pos) 10%, transparent); }
.chip.neg { color: var(--neg); border-color: color-mix(in oklab, var(--neg) 35%, transparent); background: color-mix(in oklab, var(--neg) 10%, transparent); }
.chip.warn { color: var(--warn); border-color: color-mix(in oklab, var(--warn) 35%, transparent); background: color-mix(in oklab, var(--warn) 10%, transparent); }
.chip.info { color: var(--info); border-color: color-mix(in oklab, var(--info) 35%, transparent); background: color-mix(in oklab, var(--info) 10%, transparent); }

.dot { width: 7px; height: 7px; border-radius: 50%; background: var(--text-3); display: inline-block; }
.dot.pos { background: var(--pos); box-shadow: 0 0 0 4px color-mix(in oklab, var(--pos) 20%, transparent); }
.dot.neg { background: var(--neg); }
.dot.warn { background: var(--warn); }
.dot.info { background: var(--info); }

.pulse { position: relative; }
.pulse::after {
  content: ""; position: absolute; inset: -4px; border-radius: 50%;
  background: currentColor; opacity: 0.25;
  animation: pulse 1.8s ease-out infinite;
}
@keyframes pulse {
  0% { transform: scale(1); opacity: 0.35; }
  100% { transform: scale(2.4); opacity: 0; }
}

/* Nav */
.nav-item {
  display: flex; align-items: center; gap: 10px;
  padding: 8px 12px; border-radius: 10px;
  color: var(--text-2); font-size: 13px;
  cursor: pointer; user-select: none;
  transition: background 120ms;
}
.nav-item:hover { background: var(--chip); color: var(--text); }
.nav-item.active { background: var(--chip); color: var(--text); font-weight: 500; }
.nav-group { margin-top: 18px; }
.nav-group-label { color: var(--text-3); font-size: 10px; letter-spacing: 0.1em; text-transform: uppercase; padding: 6px 12px; }

/* Buttons */
.btn {
  display: inline-flex; align-items: center; gap: 8px;
  height: 34px; padding: 0 14px;
  border-radius: 10px; border: 1px solid var(--line-2);
  background: var(--bg-3); color: var(--text);
  font-family: var(--font-ui); font-size: 13px; font-weight: 500;
  cursor: pointer; transition: all 120ms;
}
.btn:hover { background: var(--bg-4); }
.btn.primary { background: var(--text); color: var(--bg); border-color: var(--text); }
.btn.primary:hover { opacity: 0.9; }
.btn.danger { background: var(--neg); color: #fff; border-color: var(--neg); }
.btn.ghost { background: transparent; border-color: transparent; color: var(--text-2); }
.btn.ghost:hover { color: var(--text); background: var(--chip); }
.btn.sm { height: 28px; padding: 0 10px; font-size: 12px; }

/* Tables */
.tbl { width: 100%; border-collapse: collapse; font-size: 13px; }
.tbl th, .tbl td { text-align: left; padding: 10px 14px; border-bottom: 1px solid var(--line); }
.tbl th { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--text-3); font-weight: 500; background: var(--bg-2); position: sticky; top: 0; }
.tbl tr:hover td { background: var(--chip); }
.tbl td.r, .tbl th.r { text-align: right; }
.tbl td.c, .tbl th.c { text-align: center; }

/* Big number */
.bignum { font-family: var(--font-display); font-size: 40px; letter-spacing: -0.03em; line-height: 1; font-weight: 500; }
.bignum.tight { font-size: 32px; }

/* Ticker tape */
.ticker-wrap { overflow: hidden; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); background: var(--bg-2); }
.ticker-track { display: inline-flex; gap: 32px; padding: 8px 0; animation: slide 60s linear infinite; white-space: nowrap; }
@keyframes slide { to { transform: translateX(-50%); } }
.ticker-item { display: inline-flex; align-items: baseline; gap: 8px; font-family: var(--font-mono); font-size: 12px; color: var(--text-2); }
.ticker-item .sym { color: var(--text); font-weight: 600; letter-spacing: 0.02em; }

/* Strategy card */
.strat-card { padding: 18px; display: grid; gap: 10px; cursor: pointer; transition: transform 120ms, border-color 120ms; }
.strat-card:hover { border-color: var(--line-2); transform: translateY(-1px); }
.strat-header { display: flex; align-items: center; justify-content: space-between; }
.strat-code { font-family: var(--font-mono); font-size: 11px; color: var(--text-3); letter-spacing: 0.08em; }
.strat-name { font-weight: 600; font-size: 16px; letter-spacing: -0.01em; }
.strat-bignum { font-family: var(--font-display); font-size: 28px; letter-spacing: -0.02em; line-height: 1; font-weight: 500; }
.strat-row { display: flex; justify-content: space-between; font-size: 12px; color: var(--text-2); }
.strat-row .mono { color: var(--text); }

/* Spark */
.spark { stroke: currentColor; fill: none; stroke-width: 1.5; stroke-linecap: round; stroke-linejoin: round; }
.spark-area { fill: currentColor; opacity: 0.1; }

/* Grid utilities */
.grid { display: grid; gap: 16px; }
.g2 { grid-template-columns: repeat(2, minmax(0,1fr)); }
.g3 { grid-template-columns: repeat(3, minmax(0,1fr)); }
.g4 { grid-template-columns: repeat(4, minmax(0,1fr)); }
.g5 { grid-template-columns: repeat(5, minmax(0,1fr)); }
@media (max-width: 1100px) { .g5 { grid-template-columns: repeat(2, minmax(0,1fr)); } .g4 { grid-template-columns: repeat(2, minmax(0,1fr)); } .g3 { grid-template-columns: 1fr; } .g2 { grid-template-columns: 1fr; } }

.flex { display: flex; }
.flex.center { align-items: center; }
.flex.between { justify-content: space-between; }
.gap-sm { gap: 8px; }
.gap { gap: 12px; }
.gap-lg { gap: 20px; }
.mt { margin-top: 12px; }
.mt-lg { margin-top: 20px; }
.mb { margin-bottom: 12px; }

/* Regime state visual */
.regime-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 2px; width: 180px; aspect-ratio: 1; border: 1px solid var(--line); border-radius: var(--radius-sm); overflow: hidden; background: var(--line); }
.regime-cell { background: var(--bg-3); padding: 12px; display: grid; place-content: center; text-align: center; transition: all 200ms; }
.regime-cell.active { background: var(--pos); color: #0a0b0d; }
.regime-cell .rl { font-family: var(--font-mono); font-size: 18px; font-weight: 700; }
.regime-cell .rd { font-size: 10px; opacity: 0.8; }

/* Scrollbar */
::-webkit-scrollbar { width: 8px; height: 8px; }
::-webkit-scrollbar-thumb { background: var(--line-2); border-radius: 4px; }
::-webkit-scrollbar-track { background: transparent; }

/* Bottom bar (mobile) */
.bb-item {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  color: var(--text-3); font-size: 10px; gap: 2px;
  cursor: pointer;
}
.bb-item.active { color: var(--text); }
.bb-glyph { width: 22px; height: 22px; display: grid; place-items: center; }
.bb-glyph svg { width: 20px; height: 20px; stroke: currentColor; stroke-width: 1.8; fill: none; }

/* Tweaks panel */
.tweaks {
  position: fixed; right: 18px; bottom: 18px; z-index: 100;
  width: 280px; background: var(--bg-2); border: 1px solid var(--line);
  border-radius: 14px; padding: 14px; box-shadow: 0 12px 32px rgba(0,0,0,0.35);
}
@media (max-width: 900px) { .tweaks { bottom: 80px; right: 12px; left: 12px; width: auto; } }
.tweaks h4 { margin: 0 0 10px; font-size: 13px; font-weight: 600; }
.tweaks label { display: block; font-size: 11px; color: var(--text-3); text-transform: uppercase; letter-spacing: 0.08em; margin-top: 10px; margin-bottom: 6px; }
.seg { display: flex; background: var(--bg-3); border-radius: 10px; padding: 3px; border: 1px solid var(--line); }
.seg button {
  flex: 1; height: 28px; border: none; background: transparent; color: var(--text-2);
  font-size: 12px; border-radius: 8px; cursor: pointer; font-family: inherit;
}
.seg button.on { background: var(--text); color: var(--bg); }

/* Kill switch big button */
.kill {
  background: linear-gradient(180deg, #2a1416, #1a0c0e);
  border: 1px solid color-mix(in oklab, var(--neg) 40%, var(--line));
  border-radius: var(--radius);
  padding: 18px;
  display: flex; align-items: center; justify-content: space-between; gap: 14px;
}
:root[data-theme="pebble"] .kill { background: #fff3f2; border-color: color-mix(in oklab, var(--neg) 35%, var(--line)); }
:root[data-theme="paper"] .kill { background: #f3e9e8; border-color: color-mix(in oklab, var(--neg) 40%, var(--line)); border-radius: 4px; }
.kill .big { font-family: var(--font-display); font-size: 18px; font-weight: 600; }
.kill .tiny { color: var(--text-2); font-size: 12px; }

/* Progress bar */
.bar { height: 4px; background: var(--line); border-radius: 999px; overflow: hidden; }
.bar > span { display: block; height: 100%; background: var(--text); border-radius: inherit; }

/* Terminal (telegram log) */
.term { font-family: var(--font-mono); font-size: 12px; line-height: 1.7; }
.term .in { color: var(--text); }
.term .out { color: var(--text-2); }
.term .cmd { color: var(--info); }
.term .alert { color: var(--warn); }
.term ._time { color: var(--text-3); margin-right: 10px; }

/* Inputs */
.input {
  background: var(--bg-3); border: 1px solid var(--line-2); border-radius: 8px;
  padding: 6px 10px; color: var(--text); font-family: var(--font-mono); font-size: 13px;
  min-width: 80px;
}
.input:focus { outline: 2px solid color-mix(in oklab, var(--info) 50%, transparent); border-color: var(--info); }

/* FAB (mobile quick action) */
.fab {
  position: fixed; right: 18px; bottom: 84px; z-index: 30;
  width: 52px; height: 52px; border-radius: 50%;
  background: var(--text); color: var(--bg);
  display: none; place-items: center;
  box-shadow: 0 10px 28px rgba(0,0,0,0.4);
  cursor: pointer;
}
@media (max-width: 900px) { .fab { display: grid; } }

/* Paper themes keep card shadow */
:root[data-theme="paper"] .strat-card,
:root[data-theme="paper-dark"] .strat-card { border-radius: var(--radius); }

/* Pebble theme specific */
:root[data-theme="pebble"] .sidebar { background: var(--bg-4); }
:root[data-theme="pebble"] .topbar { background: rgba(255,255,255,0.8); backdrop-filter: blur(12px); }
:root[data-theme="pebble"] .nav-item.active { background: var(--bg-2); }
:root[data-theme="pebble"] .tbl th { background: var(--bg-4); }

/* ===== V2 Inline Cutover Style Pack (from Nautilus Trader UI v2.html) ===== */
  /* V2 additions */
  .v2-topbar { height: 52px; display:flex; align-items:center; gap:14px; padding: 0 20px; border-bottom: 1px solid var(--line); background: var(--bg-2); position: sticky; top: 0; z-index: 40; }
  .v2-nav { display:flex; gap:2px; align-items:center; }
  .v2-nav a { padding: 6px 12px; font-size: 13px; color: var(--text-2); cursor: pointer; border-bottom: 2px solid transparent; margin-bottom:-14px; padding-bottom:14px; padding-top:14px; }
  .v2-nav a.active { color: var(--text); border-bottom-color: var(--text); }
  .v2-nav a:hover { color: var(--text); }
  .v2-main { padding: 22px 28px 80px; max-width: 1680px; margin: 0 auto; }
  @media (max-width: 900px) { .v2-main { padding: 16px 14px 96px; } }

  /* Page header */
  .page-head { display:flex; align-items:flex-end; justify-content:space-between; gap:16px; margin-bottom: 18px; flex-wrap: wrap; }
  .page-title { font-family: var(--font-display); font-size: 28px; letter-spacing: -0.02em; font-weight: 500; line-height: 1.1; }
  .page-crumb { font-size: 12px; color: var(--text-3); font-family: var(--font-mono); text-transform: uppercase; letter-spacing: 0.1em; margin-bottom: 4px; }
  .page-crumb a { color: var(--text-2); cursor:pointer; }
  .page-crumb a:hover { color: var(--text); }

  /* KPI strip */
  .kpi-strip { display:grid; grid-template-columns: repeat(5, 1fr); gap: 0; border: 1px solid var(--line); background: var(--bg-2); }
  .kpi-strip .kpi { padding: 14px 18px; border-right: 1px solid var(--line); }
  .kpi-strip .kpi:last-child { border-right: none; }
  .kpi .k-l { font-size: 11px; color: var(--text-3); text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 4px; }
  .kpi .k-v { font-family: var(--font-display); font-size: 22px; letter-spacing: -0.01em; font-weight: 500; }
  .kpi .k-s { font-size: 12px; color: var(--text-2); font-family: var(--font-mono); margin-top: 2px; }
  @media (max-width: 1100px) { .kpi-strip { grid-template-columns: repeat(2, 1fr); } .kpi-strip .kpi { border-right:none; border-bottom: 1px solid var(--line); } }

  /* Row-table (portfolio) */
  .row-tbl { width:100%; border-collapse: collapse; font-size: 13px; }
  .row-tbl th { text-align:left; padding: 10px 14px; font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); font-weight: 500; border-bottom: 1px solid var(--line); background: var(--bg-2); }
  .row-tbl td { padding: 14px; border-bottom: 1px solid var(--line); vertical-align: middle; }
  .row-tbl tr.clickable { cursor: pointer; transition: background 100ms; }
  .row-tbl tr.clickable:hover td { background: var(--chip); }
  .row-tbl td.r, .row-tbl th.r { text-align: right; }
  .row-tbl td.c, .row-tbl th.c { text-align: center; }

  /* Icon-only mini button */
  .ibtn { height: 26px; min-width: 26px; padding: 0 8px; background: transparent; border: 1px solid var(--line); color: var(--text-2); border-radius: var(--radius-sm); cursor: pointer; font-size: 11px; font-family: var(--font-mono); letter-spacing: 0.04em; text-transform: uppercase; }
  .ibtn:hover { color: var(--text); border-color: var(--line-2); }
  .ibtn:focus-visible { outline: 2px solid var(--info); outline-offset: 2px; }
  .ibtn.on { background: var(--text); color: var(--bg); border-color: var(--text); }
  .ibtn.on:hover { background: var(--text); color: var(--bg); border-color: var(--text); }
  .ibtn.neg:hover { color: var(--neg); border-color: var(--neg); }
  .ibtn.warn:hover { color: var(--warn); border-color: var(--warn); }
  .ibtn-row { display:inline-flex; gap: 4px; }

  /* Status dot + label */
  .s-dot { width: 6px; height: 6px; border-radius: 50%; display:inline-block; margin-right:7px; vertical-align: middle; }
  .s-dot.running { background: var(--pos); box-shadow: 0 0 0 3px color-mix(in oklab, var(--pos) 22%, transparent); }
  .s-dot.paused  { background: var(--warn); }
  .s-dot.paper   { background: var(--info); }
  .s-dot.stopped { background: var(--text-3); }
  .s-dot.error   { background: var(--neg); }

  /* Compact/Detailed toggle */
  .view-seg { display:inline-flex; border: 1px solid var(--line); padding: 2px; background: var(--bg-2); }
  .view-seg button { background: transparent; border: none; color: var(--text-2); padding: 4px 12px; font-size: 12px; cursor: pointer; font-family: inherit; }
  .view-seg button.on { background: var(--text); color: var(--bg); }

  /* Sub-tabs */
  .sub-tabs { display:flex; border-bottom: 1px solid var(--line); margin-bottom: 18px; overflow-x: auto; }
  .sub-tabs button { background: transparent; border: none; padding: 10px 16px; color: var(--text-3); font-size: 13px; cursor: pointer; font-family: inherit; border-bottom: 2px solid transparent; margin-bottom: -1px; white-space: nowrap; }
  .sub-tabs button.on { color: var(--text); border-bottom-color: var(--text); font-weight: 500; }
  .sub-tabs button:hover { color: var(--text); }

  /* Filter bar */
  .filter-bar { display: flex; gap: 8px; align-items: center; padding: 10px 12px; border: 1px solid var(--line); border-bottom: none; background: var(--bg-2); flex-wrap: wrap; }
  .filter-bar .lbl { font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); margin-right: 2px; }
  .filter-bar .chipf { font-size: 11px; padding: 3px 10px; border: 1px solid var(--line); background: var(--bg-3); color: var(--text-2); cursor: pointer; font-family: var(--font-mono); border-radius: var(--radius-sm); }
  .filter-bar .chipf.on { background: var(--text); color: var(--bg); border-color: var(--text); }
  .filter-bar .search { flex: 1; min-width: 200px; }

  /* Kill banner */
  .kill-banner { background: color-mix(in oklab, var(--neg) 12%, var(--bg-2)); border-bottom: 1px solid color-mix(in oklab, var(--neg) 30%, var(--line)); padding: 10px 20px; display:flex; align-items:center; gap: 14px; font-size: 13px; }
  .kill-banner .pill { font-family: var(--font-mono); font-size: 10px; letter-spacing: 0.1em; text-transform: uppercase; padding: 2px 8px; background: var(--neg); color: #fff; border-radius: 2px; }

  /* Actions panel */
  .ctl-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  @media (max-width: 900px) { .ctl-grid { grid-template-columns: 1fr; } }
  .ctl-card { border: 1px solid var(--line); background: var(--bg-2); }
  .ctl-card h4 { margin: 0; padding: 12px 16px; font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-2); border-bottom: 1px solid var(--line); font-weight: 500; }
  .ctl-row { display: grid; grid-template-columns: 1fr auto; gap: 12px; align-items: center; padding: 12px 16px; border-bottom: 1px solid var(--line); }
  .ctl-row:last-child { border-bottom: none; }
  .ctl-row .ctl-t { font-size: 13px; }
  .ctl-row .ctl-d { font-size: 11px; color: var(--text-3); margin-top: 2px; }

  /* Section heading */
  .sect { font-size: 11px; text-transform: uppercase; letter-spacing: 0.1em; color: var(--text-3); margin: 22px 0 10px; font-weight: 500; }

  /* Log rows (terminal) */
  .log-line { font-family: var(--font-mono); font-size: 12px; padding: 4px 12px; border-bottom: 1px solid color-mix(in oklab, var(--line) 50%, transparent); display: grid; grid-template-columns: 92px 64px minmax(96px, 180px) minmax(0, 1fr); gap: 10px; align-items: center; }
  .log-line:hover { background: var(--chip); }
  .log-line .lv { font-weight: 600; }
  .log-line .lv.warn { color: var(--warn); }
  .log-line .lv.err  { color: var(--neg); }
  .log-line .lv.info { color: var(--info); }
  .log-line .lv.dbg  { color: var(--text-3); }
  .log-line > span { min-width: 0; }
  .log-line .strat { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .log-line .msg { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row-code { display: inline-block; width: 64px; max-width: 64px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 0 0 64px; }
  .row-name { display: inline-block; max-width: min(35vw, 360px); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; vertical-align: bottom; }
  .health-note { font-size: 11px; color: var(--text-3); font-family: var(--font-mono); }

  /* Sparkline inline */
  .mini-spark { width: 100px; height: 22px; display:block; }

  /* Health grid */
  .hl-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 0; border: 1px solid var(--line); background: var(--bg-2); }
  .hl-cell { padding: 14px 16px; border-right: 1px solid var(--line); border-bottom: 1px solid var(--line); }
  .hl-cell:nth-child(4n) { border-right: none; }
  .hl-cell .h-l { font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); }
  .hl-cell .h-v { font-family: var(--font-display); font-size: 18px; margin-top: 2px; }
  .hl-cell .h-s { font-size: 11px; font-family: var(--font-mono); color: var(--text-2); margin-top: 2px; }
  @media (max-width: 1100px) { .hl-grid { grid-template-columns: repeat(2, 1fr); } .hl-cell:nth-child(2n) { border-right: none; } .hl-cell:nth-child(4n) { border-right: 1px solid var(--line); } }

  /* Container health table rows with inline controls */
  .ct-running { color: var(--pos); }
  .ct-degraded { color: var(--warn); }
  .ct-stopped { color: var(--text-3); }

  /* Responsive kpi strip for compact */
  .kpi-strip.compact .kpi { padding: 10px 14px; }
  .kpi-strip.compact .k-v { font-size: 17px; }

  /* Regime badge inline */
  .rchip { display:inline-flex; align-items:center; gap:6px; font-family: var(--font-mono); font-size: 11px; padding: 3px 8px; border: 1px solid var(--line); }

  /* Hide scrollbar on sub-tabs but keep scrollable */
  .sub-tabs::-webkit-scrollbar { height: 0; }

  /* Theme-specific topbar tweaks */
  :root[data-theme="sumi"] .v2-topbar,
  :root[data-theme="washi"] .v2-topbar { border-bottom: 1px solid var(--line); }
  :root[data-theme="sumi"] .ibtn,
  :root[data-theme="washi"] .ibtn { border-radius: 0; }
  :root[data-theme="sumi"] .view-seg,
  :root[data-theme="washi"] .view-seg { border-radius: 0; }
  :root[data-theme="sumi"] .view-seg button,
  :root[data-theme="washi"] .view-seg button { border-radius: 0; }
  :root[data-theme="sumi"] .filter-bar .chipf,
  :root[data-theme="washi"] .filter-bar .chipf { border-radius: 0; }
  :root[data-theme="sumi"] .kpi-strip,
  :root[data-theme="washi"] .kpi-strip,
  :root[data-theme="sumi"] .hl-grid,
  :root[data-theme="washi"] .hl-grid,
  :root[data-theme="sumi"] .ctl-card,
  :root[data-theme="washi"] .ctl-card { border-radius: 0; }

  /* Japanese-theme text accent */
  :root[data-theme="sumi"] .page-title::after,
  :root[data-theme="washi"] .page-title::after { content:""; display:inline-block; width: 24px; height: 1px; background: var(--accent); margin-left: 14px; vertical-align: middle; }

  /* ===== Alert banner (sticky, global) ===== */
  .alert-banner { position: sticky; top: 52px; z-index: 39; display: flex; align-items: center; gap: 10px; padding: 8px 20px; border-bottom: 1px solid var(--line); background: var(--bg-2); font-size: 12.5px; }
  .alert-banner.warn { background: color-mix(in oklab, var(--warn) 8%, var(--bg-2)); border-bottom-color: color-mix(in oklab, var(--warn) 28%, var(--line)); }
  .alert-banner.info { background: color-mix(in oklab, var(--info) 6%, var(--bg-2)); }
  .alert-banner.err  { background: color-mix(in oklab, var(--neg) 10%, var(--bg-2)); border-bottom-color: color-mix(in oklab, var(--neg) 30%, var(--line)); }
  .dot-pg { width: 5px; height: 5px; border-radius: 50%; background: var(--line-2); display: inline-block; cursor: pointer; }
  .dot-pg.on { background: var(--text-2); }

  /* Bell badge */
  .bell-badge { position: absolute; top: -4px; right: -4px; min-width: 16px; height: 16px; padding: 0 4px; background: var(--warn); color: var(--bg); font-size: 10px; font-family: var(--font-mono); font-weight: 600; border-radius: 8px; display: grid; place-items: center; line-height: 1; }

  /* Row alert chip on strategies table */
  .row-alert { display: inline-flex; align-items: center; gap: 4px; font-size: 10px; font-family: var(--font-mono); letter-spacing: 0.04em; padding: 1px 6px; border: 1px solid var(--line); border-radius: var(--radius-sm); color: var(--text-2); background: var(--bg-3); }
  .row-alert.warn { color: var(--warn); border-color: color-mix(in oklab, var(--warn) 40%, var(--line)); background: color-mix(in oklab, var(--warn) 10%, var(--bg-3)); }
  .row-alert.err  { color: var(--neg);  border-color: color-mix(in oklab, var(--neg) 40%, var(--line)); }

  /* Strategy page alerts callout */
  .strat-alerts { display: grid; gap: 6px; margin-bottom: 16px; }
  .strat-alert { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border: 1px solid var(--line); background: var(--bg-2); font-size: 13px; flex-wrap: wrap; }
  .strat-alert.warn { border-color: color-mix(in oklab, var(--warn) 35%, var(--line)); background: color-mix(in oklab, var(--warn) 6%, var(--bg-2)); }
  .strat-alert.err  { border-color: color-mix(in oklab, var(--neg)  40%, var(--line)); background: color-mix(in oklab, var(--neg)  8%, var(--bg-2)); }

  /* ===== Mobile bottom nav ===== */
  .v2-bottom-nav { display: none; position: fixed; bottom: 0; left: 0; right: 0; height: 60px; background: var(--bg-2); border-top: 1px solid var(--line); z-index: 45; padding-bottom: env(safe-area-inset-bottom, 0); }
  .v2-bottom-nav .bn-btn { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; background: transparent; border: none; color: var(--text-3); font-family: inherit; font-size: 10px; cursor: pointer; padding: 6px 0; position: relative; }
  .v2-bottom-nav .bn-btn.on { color: var(--text); }
  .v2-bottom-nav .bn-btn.danger { color: var(--neg); }
  .v2-bottom-nav .bn-icon { font-size: 18px; line-height: 1; }
  .v2-bottom-nav .bn-label { font-family: var(--font-mono); text-transform: uppercase; letter-spacing: 0.06em; }
  .v2-bottom-nav .bn-badge { position: absolute; top: 4px; right: calc(50% - 18px); min-width: 14px; height: 14px; padding: 0 4px; background: var(--warn); color: var(--bg); font-size: 9px; font-weight: 600; border-radius: 7px; display: grid; place-items: center; font-family: var(--font-mono); }

  /* Mobile slide-down nav panel (from menu button) */
  .v2-mobile-nav { display: none; position: sticky; top: 52px; z-index: 38; background: var(--bg-2); border-bottom: 1px solid var(--line); padding: 8px 16px; flex-direction: column; gap: 2px; }
  .v2-mobile-nav a { padding: 10px 8px; font-size: 14px; color: var(--text-2); cursor: pointer; border-bottom: 1px solid color-mix(in oklab, var(--line) 40%, transparent); }
  .v2-mobile-nav a.active { color: var(--text); font-weight: 500; }
  .v2-mobile-nav a:last-child { border-bottom: none; }

  .v2-mobile-only { display: none !important; }

  /* ===== Responsive ===== */
  @media (max-width: 900px) {
    .v2-topbar { padding: 0 12px; gap: 8px; height: 52px; }
    .v2-hide-md { display: none !important; }
    .v2-mobile-only { display: inline-flex !important; }
    .v2-mobile-nav { display: flex; }
    .v2-bottom-nav { display: flex; }
    .v2-main { padding-bottom: 80px !important; }
    .alert-banner { padding: 6px 12px; font-size: 12px; }
    .page-head { flex-direction: column; align-items: stretch; gap: 10px; }
    .page-title { font-size: 22px; }
    .kpi-strip { grid-template-columns: repeat(2, 1fr); }
    .kpi-strip .kpi { border-right: 1px solid var(--line); border-bottom: 1px solid var(--line); }
    .kpi-strip .kpi:nth-child(2n) { border-right: none; }
    .kpi .k-v { font-size: 17px; }
    .hl-grid { grid-template-columns: repeat(2, 1fr); }
    .hl-cell:nth-child(2n) { border-right: none; }
    /* Regime panel: 2-col tiles, stacked metrics */
    main .sect + div[style*="grid-template-columns: repeat(4, 1fr)"],
    main .sect + div[style*="grid-template-columns: repeat(5, 1fr)"] { grid-template-columns: repeat(2, 1fr) !important; }
    /* Row table → card rows */
    .row-tbl thead { display: none; }
    .row-tbl, .row-tbl tbody, .row-tbl tr, .row-tbl td { display: block; width: 100%; }
    .row-tbl tr { border-bottom: 1px solid var(--line); padding: 10px 12px; }
    .row-tbl td { border-bottom: none; padding: 3px 0; text-align: left !important; }
    .row-tbl td.r { text-align: left !important; }
    .row-tbl td.c { text-align: left !important; }
    .row-tbl td[class*="r"] { display: flex; justify-content: space-between; }
    .row-tbl td[data-label]::before { content: attr(data-label); color: var(--text-3); font-size: 10px; text-transform: uppercase; letter-spacing: 0.08em; margin-right: 8px; }
    .row-tbl td:first-child { margin-bottom: 6px; font-size: 14px; }
    .ibtn-row { justify-content: flex-start !important; margin-top: 8px; flex-wrap: wrap; }
    .ibtn { height: 32px; padding: 0 12px; font-size: 11px; }
    .sub-tabs { margin: 0 -12px 16px; padding: 0 12px; }
    .ctl-grid { grid-template-columns: 1fr; }
  }
  @media (max-width: 600px) {
    .v2-hide-sm { display: none !important; }
    .kpi-strip { grid-template-columns: 1fr 1fr; }
    .page-title { font-size: 20px; }
    .brand-glyph { width: 26px; height: 26px; font-size: 13px; }
  }

  /* Hide scrollbar on bottom nav if needed */
  .v2-bottom-nav::-webkit-scrollbar { display: none; }

  /* Runtime V2 hard layout override (prevents legacy grid scaling drift) */
  html, body, #root {
    width: 100% !important;
    min-width: 100% !important;
  }
  #root {
    display: block !important;
  }
  .app {
    display: block !important;
    grid-template-columns: 1fr !important;
    grid-template-rows: auto !important;
    grid-template-areas: none !important;
    width: 100% !important;
    max-width: 100% !important;
  }
  .v2-topbar {
    width: 100% !important;
  }
  .v2-main {
    display: block !important;
    box-sizing: border-box;
    width: 100% !important;
    max-width: 1680px !important;
    margin: 0 auto !important;
  }
  @media (max-width: 900px) {
    .v2-main {
      width: 100% !important;
      max-width: 100% !important;
    }
  }

</style>
</head>
<body>

<!-- Login overlay (shown before auth) -->
<div id="login-overlay" class="login-overlay">
  <div class="login-box">
    <div class="brand" style="justify-content:center;margin-bottom:20px">
      <div class="brand-glyph">N</div>
      <div style="font-size:18px;font-weight:600;letter-spacing:-0.01em">Nautilus Trader</div>
    </div>
    <p>Enter your dashboard password to continue.</p>
    <input id="login-pw" type="password" placeholder="Password" autofocus/>
    <div id="login-err" class="login-err"></div>
    <button id="login-btn" onclick="doLogin()">Sign in</button>
  </div>
</div>

<div id="root"></div>

<script src="/static/vendor/react.development.js"></script>
<script src="/static/vendor/react-dom.development.js"></script>
<script src="/static/vendor/babel.min.js"></script>

<script>
// ═══════════════════════════════════════════════════════════════════════════
// Auth + API data layer (vanilla JS — runs before React)
// ═══════════════════════════════════════════════════════════════════════════

var _accessToken = null;
var _refreshToken = null;

function hideLoginOverlay() {
  var overlay = document.getElementById("login-overlay");
  if (!overlay) return;
  overlay.classList.add("hidden");
  overlay.style.display = "none";
}

function showLoginOverlay(message) {
  var overlay = document.getElementById("login-overlay");
  if (overlay) {
    overlay.classList.remove("hidden");
    overlay.style.display = "";
  }
  if (message !== undefined) {
    var err = document.getElementById("login-err");
    if (err) err.textContent = message || "";
  }
}

function showAppBootError(err) {
  var root = document.getElementById("root");
  if (!root) return;
  var reason = err && err.message ? err.message : String(err || "unknown error");
  root.innerHTML =
    '<div style="padding:24px;font-family:var(--font-ui);color:var(--text)">' +
      '<div style="font-size:18px;font-weight:600;margin-bottom:8px">Dashboard loaded, but app initialization failed.</div>' +
      '<div style="color:var(--text-2);font-size:13px">Breakpoint: frontend runtime boot. Reason: ' + reason.replace(/[<>&]/g, function(c){ return {"<":"&lt;",">":"&gt;","&":"&amp;"}[c]; }) + '</div>' +
      '<div style="color:var(--text-2);font-size:13px;margin-top:8px">Refresh the page after the manager container finishes rebuilding. If this persists, check the browser console and manager logs.</div>' +
    '</div>';
  try { console.error("Nautilus UI boot failed", err); } catch (_) {}
}

function startFrontendBootWatchdog() {
  setTimeout(function() {
    var overlay = document.getElementById("login-overlay");
    var root = document.getElementById("root");
    var overlayHidden = overlay && getComputedStyle(overlay).display === "none";
    var rootEmpty = root && root.childElementCount === 0 && !String(root.textContent || "").trim();
    if (overlayHidden && rootEmpty && !window.__nuiReactRendered) {
      showAppBootError(new Error("React/Babel bundle did not render the NUI app"));
    }
  }, 3500);
}

function doLogin() {
  var pwEl = document.getElementById("login-pw");
  var btn = document.getElementById("login-btn");
  var pw = pwEl ? pwEl.value : "";
  if (btn) btn.disabled = true;
  showLoginOverlay("");
  fetch("/api/v1/token/login", {
    method: "POST", headers: {"Content-Type":"application/json"},
    body: JSON.stringify({password: pw}),
    credentials: "same-origin",
  }).then(function(r) {
    if (!r.ok) throw new Error("Wrong password");
    return r.json();
  }).then(function(d) {
    _accessToken = d.access_token;
    _refreshToken = d.refresh_token;
    hideLoginOverlay();
    startFrontendBootWatchdog();
    Promise.resolve().then(function() {
      return bootApp();
    }).catch(showAppBootError);
  }).catch(function(e) {
    showLoginOverlay(e.message);
  }).finally(function() {
    if (btn) btn.disabled = false;
  });
}
document.getElementById("login-pw").addEventListener("keydown", function(e) {
  if (e.key === "Enter") doLogin();
});

// Authenticated fetch — uses session cookie (HttpOnly, set at login).
// The cookie is sent automatically; _accessToken is kept as fallback for
// non-cookie scenarios but the primary auth is the session cookie.
function apiFetch(url, opts) {
  opts = opts || {};
  opts.credentials = "same-origin";
  if (!opts.headers) opts.headers = {};
  if (_accessToken) opts.headers["Authorization"] = "Bearer " + _accessToken;
  // Read CSRF token from cookie for mutating requests
  if (opts.method && opts.method !== "GET") {
    var csrf = (document.cookie.match(/(?:^|;\s*)(?:nautilus_csrf|nt_csrf)=([^;]*)/) || [])[1];
    if (csrf) opts.headers["X-CSRF-Token"] = csrf;
  }
  return fetch(url, opts).then(function(r) {
    if (r.status === 401) {
      // Session expired — show login again
      showLoginOverlay("Session expired");
      throw new Error("Session expired");
    }
    if (!r.ok) {
      return r.text().then(function(t) {
        var msg = "";
        try {
          var j = JSON.parse(t || "{}");
          msg = (j && (j.detail || j.message)) ? String(j.detail || j.message) : String(t || "");
        } catch (e) {
          msg = String(t || "");
        }
        msg = msg || ("HTTP " + r.status + " " + (r.statusText || ""));
        throw new Error(msg);
      });
    }
    return r;
  });
}

// ═══════════════════════════════════════════════════════════════════════════
// Formatting helpers
// ═══════════════════════════════════════════════════════════════════════════

window.$fmt = {
  usd: function(n, dp) {
    if (dp === undefined) dp = 2;
    var s = Math.abs(n).toLocaleString(undefined, {minimumFractionDigits:dp, maximumFractionDigits:dp});
    return (n < 0 ? "-$" : "$") + s;
  },
  signedUsd: function(n, dp) {
    if (dp === undefined) dp = 2;
    var s = Math.abs(n).toLocaleString(undefined, {minimumFractionDigits:dp, maximumFractionDigits:dp});
    return (n >= 0 ? "+$" : "-$") + s;
  },
  pct: function(n, dp) { if (dp === undefined) dp = 2; return (n >= 0 ? "+" : "") + n.toFixed(dp) + "%"; },
  ago: function(t) {
    var s = Math.max(0, (Date.now() - t) / 1000);
    if (s < 60) return Math.round(s) + "s ago";
    if (s < 3600) return Math.round(s/60) + "m ago";
    if (s < 86400) return Math.round(s/3600) + "h ago";
    return Math.round(s/86400) + "d ago";
  },
  time: function(t) { return new Date(t).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit",second:"2-digit"}); },
  clock: function(t) { return new Date(t || Date.now()).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit",second:"2-digit"}); },
  px: function(n) {
    var v = Number(n || 0);
    if (!isFinite(v)) return "—";
    if (Math.abs(v) < 1) return v.toFixed(6);
    if (Math.abs(v) < 1000) return v.toFixed(4);
    return v.toFixed(2);
  },
};

function _safeParseTs(ts) {
  if (!ts) return null;
  var s = String(ts);
  if (s.indexOf("T") !== -1 && s.endsWith("Z") === false) s += "Z";
  var n = Date.parse(s);
  return Number.isFinite(n) ? n : null;
}

function _extractSymbolRoot(v) {
  var s = String(v || "").toUpperCase();
  if (!s) return "";
  if (s.indexOf(".") !== -1) s = s.split(".")[0];
  if (s.indexOf("-") !== -1) s = s.split("-")[0];
  if (s.endsWith("USDT")) s = s.slice(0, -4);
  s = s.replace(/^1000/, "");
  return s;
}

function _parseMetaNumber(raw) {
  if (raw == null) return null;
  if (typeof raw === "number" && Number.isFinite(raw)) return raw;
  var n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

function _firstPresentNumber() {
  for (var i = 0; i < arguments.length; i++) {
    var n = _parseMetaNumber(arguments[i]);
    if (n != null) return n;
  }
  return null;
}

function _normalizeDir(raw) {
  var d = String(raw || "").toLowerCase();
  if (d === "buy") return "long";
  if (d === "sell") return "short";
  return d;
}

function _livePriceValue(position) {
  return _firstPresentNumber(
    position.last_price,
    position.current_price,
    position.current_rate,
    position.last,
  );
}

function _livePnlValue(position) {
  return _firstPresentNumber(
    position.unrealized_pnl,
    position.upnl_usdt,
    position.pnl_abs,
    position.profit_abs,
  );
}

function _applyPriceTickToPositions(instrumentId, rawPrice, tsMs) {
  var root = _extractSymbolRoot(instrumentId);
  var px = _parseMetaNumber(rawPrice);
  if (!root || px == null) return 0;
  var touched = 0;
  var isoTs = new Date(tsMs || Date.now()).toISOString();
  (NTData.positions || []).forEach(function(p) {
    var pRoot = _extractSymbolRoot(p.symbol || p.instrument_id || p.pair);
    if (!pRoot || pRoot !== root) return;
    p.last_price = px;
    p.current_price = px;
    p.last_price_ts = isoTs;
    touched += 1;
    var qty = _firstPresentNumber(p.amount, p.qty, p.quantity);
    var entry = _firstPresentNumber(p.entry_price, p.open_rate, p.avg_px_open, p.entry);
    var dir = _normalizeDir(p.direction || p.trade_direction);
    var hasNtPositionId = !!String(p.nt_position_id || "").trim();
    if (hasNtPositionId && qty != null && entry != null) {
      var absQty = Math.abs(qty);
      var pnl = dir === "short" ? (entry - px) * absQty : (px - entry) * absQty;
      if (Number.isFinite(pnl)) {
        p.unrealized_pnl = pnl;
        p.pnl_abs = pnl;
      }
    }
  });
  return touched;
}

function _recomputeLiveAggregates() {
  var byStrategy = {};
  var totalOpenPnl = 0;
  (NTData.positions || []).forEach(function(p) {
    var sid = String(p.strategy_id || "");
    var pnl = _livePnlValue(p) || 0;
    totalOpenPnl += pnl;
    if (sid) byStrategy[sid] = (byStrategy[sid] || 0) + pnl;
  });
  NTData.portfolio = NTData.portfolio || {};
  NTData.portfolio.total_open_pnl = totalOpenPnl;
  (NTData.strategies || []).forEach(function(s) {
    var sid = String(s.id || "");
    s.open_pnl = byStrategy[sid] || 0;
  });
}

function _buildStrategyOverlays(metaObj) {
  // Returns { "<SYMBOL>|<DIRECTION>": {sl, atr, tp}, "__strategy__": {sl, atr} }
  var out = { "__strategy__": {} };
  if (!metaObj || typeof metaObj !== "object") return out;
  Object.entries(metaObj).forEach(function(entry) {
    var key = entry[0];
    var wrapped = entry[1];
    var value = wrapped && typeof wrapped === "object" && "value" in wrapped ? wrapped.value : wrapped;
    if (value == null) return;
    var k = String(key || "").toLowerCase();
    if (!k) return;
    // Strategy-level defaults
    if (k === "config_stoploss" || k === "stoploss" || k === "stop_loss") {
      out.__strategy__.sl = _parseMetaNumber(value);
      return;
    }
    if (k === "config_atr_mult" || k === "atr_mult" || k === "atr_multiplier") {
      out.__strategy__.atr = _parseMetaNumber(value);
      return;
    }
    // Per-position overlays from flat keys
    var m = String(key).match(/([A-Za-z0-9]+)(?:_|-)(long|short|buy|sell)?(?:_|-)?(sl|stop|stop_level|trail|trailing_sl|atr|atr_level|tp|take_profit)$/i);
    if (!m) return;
    var sym = _extractSymbolRoot(m[1]);
    if (!sym) return;
    var direction = (m[2] || "").toLowerCase();
    if (direction === "buy") direction = "long";
    if (direction === "sell") direction = "short";
    var legKey = sym + "|" + (direction || "any");
    if (!out[legKey]) out[legKey] = {};
    var n = _parseMetaNumber(value);
    if (n == null) return;
    var field = String(m[3] || "").toLowerCase();
    if (field === "sl" || field === "stop" || field === "stop_level") out[legKey].sl = n;
    if (field === "trail" || field === "trailing_sl") out[legKey].trail = n;
    if (field === "atr" || field === "atr_level") out[legKey].atr = n;
    if (field === "tp" || field === "take_profit") out[legKey].tp = n;
  });
  return out;
}

function _positionOverlay(position) {
  var sid = String(position.strategy_id || "");
  var overlays = NTData.strategyOverlays[sid] || {};
  var sym = _extractSymbolRoot(position.symbol || position.pair || position.instrument_id);
  var dir = String(position.direction || position.trade_direction || "").toLowerCase();
  if (dir === "buy") dir = "long";
  if (dir === "sell") dir = "short";
  var directSl = _firstPresentNumber(position.sl, position.trailing_sl, position.stop, position.stop_level);
  var directAtr = _firstPresentNumber(position.atr);
  var directTrail = _firstPresentNumber(position.trailing_sl, position.trail);
  var leg = overlays[sym + "|" + dir] || overlays[sym + "|any"] || {};
  var strategyDefault = overlays.__strategy__ || {};
  var sl = _firstPresentNumber(leg.sl, leg.trail, directSl, strategyDefault.sl);
  var atr = _firstPresentNumber(leg.atr, directAtr, strategyDefault.atr);
  var trail = _firstPresentNumber(leg.trail, directTrail);
  return { sl: sl, atr: atr, trail: trail };
}

function _positionDataQuality(position) {
  var entry = _firstPresentNumber(position.entry_price, position.open_rate, position.avg_px_open);
  var qty = _firstPresentNumber(position.amount, position.qty, position.quantity);
  var direction = _normalizeDir(position.direction || position.trade_direction);
  var ntPositionId = String(position.nt_position_id || "").trim();
  var pnl = _livePnlValue(position);
  var livePx = _livePriceValue(position);
  var issues = [];
  // nt_position_id may be absent for spot positions / legacy reconciled rows; not a UI data-quality failure.
  if (!(entry != null && entry > 0)) issues.push("entry_price_missing");
  if (!(qty != null && Math.abs(qty) > 0)) issues.push("qty_missing");
  if (!(direction === "long" || direction === "short")) issues.push("direction_missing");
  if (pnl == null && livePx != null) issues.push("upnl_missing");
  return { ok: issues.length === 0, issues: issues };
}

// Sparkline path generators
window.$sparkPath = function(values, w, h, pad) {
  if (pad === undefined) pad = 2;
  if (!values || !values.length) return "";
  var min = Math.min.apply(null, values), max = Math.max.apply(null, values), rng = max - min || 1, n = values.length;
  var pts = values.map(function(v, i) { return [(pad + (i/(n-1))*(w-pad*2)).toFixed(2), (pad + (1-(v-min)/rng)*(h-pad*2)).toFixed(2)]; });
  return "M" + pts[0][0] + " " + pts[0][1] + pts.slice(1).map(function(p) { return " L" + p[0] + " " + p[1]; }).join("");
};
window.$areaPath = function(values, w, h, pad) {
  if (pad === undefined) pad = 2;
  if (!values || !values.length) return "";
  var min = Math.min.apply(null, values), max = Math.max.apply(null, values), rng = max - min || 1, n = values.length;
  var pts = values.map(function(v, i) { return [(pad + (i/(n-1))*(w-pad*2)).toFixed(2), (pad + (1-(v-min)/rng)*(h-pad*2)).toFixed(2)]; });
  var d = "M" + pts[0][0] + " " + (h-pad).toFixed(2) + " L" + pts[0][0] + " " + pts[0][1];
  for (var i = 1; i < pts.length; i++) d += " L" + pts[i][0] + " " + pts[i][1];
  d += " L" + pts[n-1][0] + " " + (h-pad).toFixed(2) + " Z";
  return d;
};

// ═══════════════════════════════════════════════════════════════════════════
// Live data store (global, mutated by SSE + periodic fetches)
// ═══════════════════════════════════════════════════════════════════════════

window.NTData = {
  strategies: [],
  positions: [],
  regime: { state: "—", stateLabel: "Loading…", btcPrice: 0, btcSma200: 0, atrRank: 0, volThreshold: 0.4, longMult: 0, shortMult: 0, asOf: Date.now(), history: [] },
  equity: {},
  containers: [],
  datafeeds: [],
  fills: [],
  config: [],
  ticker: [],
  portfolio: { total_equity: 0, total_open_pnl: 0, open_count: 0 },
  strategyMeta: {},
  strategyOverlays: {},
  health: {},
  _sysinfo: {},
  _commandMetrics: {},
  _upnlStreamMetrics: {},
  _componentHealth: { components: [] },
  _quotes: { quotes: [] },
  _instrumentStatus: { events: [] },
  _accountState: { strategies: {} },
  _indexPrices: {},
  _tradeTape: {},
  _venueSnapshots: {},
  _reconAlerts: [],
  _reconStatus: {},
  _reconOrderEvents: [],
  _riskStateByStrategy: {},
  _externalOrders: [],
  _statsCalcByStrategy: {},
  _queueAlerts: [],
  _posCheckDiscrepancies: [],
  _heartbeatStaleEvents: [],
  _heartbeatRecoveredEvents: [],
  _signalEvents: [],
  _cacheIntegrityFails: [],
  loading: true,
  sseConnected: false,
  lastFetchTs: 0,
  _metaFetchedAt: {},
};

function refreshStrategyMetadata(strategyIds) {
  var ids = (strategyIds || []).filter(Boolean);
  if (!ids.length) return Promise.resolve();
  var nowMs = Date.now();
  var calls = ids.map(function(sid) {
    var lastFetch = Number((NTData._metaFetchedAt || {})[sid] || 0);
    if ((nowMs - lastFetch) < 5000) return Promise.resolve();
    return apiFetch("/api/v1/strategies/" + encodeURIComponent(sid) + "/metadata")
      .then(function(r) { return r.json(); })
      .then(function(meta) {
        NTData.strategyMeta[sid] = meta || {};
        NTData.strategyOverlays[sid] = _buildStrategyOverlays(meta || {});
        NTData._metaFetchedAt[sid] = Date.now();
      })
      .catch(function() {});
  });
  return Promise.all(calls);
}

// Fetch all data from the manager APIs
function fetchAllData() {
  var fetches = [
    apiFetch("/api/v1/portfolio").then(function(r) { return r.json(); }).then(function(d) {
      NTData.portfolio = d;
      // Build strategies array from portfolio response
      if (d.strategies && d.strategies.length) {
        NTData.strategies = d.strategies.map(function(s) {
          var eq = d.equity && d.equity[s.id] || {};
          return Object.assign({}, s, {
            equity: eq.equity || 0,
            open_pnl: eq.open_pnl || 0,
            drawdown_pct: eq.drawdown_pct || 0,
          });
        });
      }
      if (d.open_trades) NTData.positions = d.open_trades;
      _recomputeLiveAggregates();
    }).catch(function(e) { console.warn("[NTData] portfolio fetch:", e); }),

    apiFetch("/api/v1/admin/health").then(function(r) { return r.json(); }).then(function(d) {
      NTData.health = d;
    }).catch(function(e) { console.warn("[NTData] health fetch:", e); }),

    apiFetch("/api/v1/audit?limit=50").then(function(r) { return r.json(); }).then(function(d) {
      if (Array.isArray(d)) NTData.fills = d;
    }).catch(function(e) { console.warn("[NTData] audit fetch:", e); }),

    apiFetch("/api/v1/dashboard/overview").then(function(r) { return r.json(); }).then(function(d) {
      NTData.overview = d;
    }).catch(function(e) { console.warn("[NTData] overview fetch:", e); }),

    apiFetch("/api/v1/account-state").then(function(r) { return r.json(); }).then(function(d) {
      NTData._accountState = d || { strategies: {} };
    }).catch(function(e) { console.warn("[NTData] account-state fetch:", e); }),

    apiFetch("/api/v1/sysinfo").then(function(r) { return r.json(); }).then(function(d) {
      NTData._sysinfo = d || {};
    }).catch(function(e) { console.warn("[NTData] sysinfo fetch:", e); }),

    apiFetch("/api/v1/admin/command_metrics").then(function(r) { return r.json(); }).then(function(d) {
      NTData._commandMetrics = d || {};
    }).catch(function(e) { console.warn("[NTData] command_metrics fetch:", e); }),

    apiFetch("/api/v1/admin/upnl_stream_metrics").then(function(r) { return r.json(); }).then(function(d) {
      NTData._upnlStreamMetrics = d || {};
    }).catch(function(e) { console.warn("[NTData] upnl_stream_metrics fetch:", e); }),

    apiFetch("/api/v1/component-health").then(function(r) { return r.json(); }).then(function(d) {
      NTData._componentHealth = d || { components: [] };
    }).catch(function(e) { console.warn("[NTData] component-health fetch:", e); }),

    apiFetch("/api/v1/quotes").then(function(r) { return r.json(); }).then(function(d) {
      NTData._quotes = d || { quotes: [] };
    }).catch(function(e) { console.warn("[NTData] quotes fetch:", e); }),

    apiFetch("/api/v1/regime").then(function(r) { return r.json(); }).then(function(d) {
      NTData.regime = d || {};
    }).catch(function(e) { console.warn("[NTData] regime fetch:", e); }),

    apiFetch("/api/v1/instrument-status?limit=50").then(function(r) { return r.json(); }).then(function(d) {
      NTData._instrumentStatus = d || { events: [] };
    }).catch(function(e) { console.warn("[NTData] instrument-status fetch:", e); }),
  ];

  return Promise.all(fetches).then(function() {
    var strategyIds = (NTData.strategies || []).map(function(s) { return s.id; });
    return refreshStrategyMetadata(strategyIds);
  }).then(function() {
    NTData.loading = false;
    NTData.lastFetchTs = Date.now();
    if (window._ntForceUpdate) window._ntForceUpdate();
  });
}

// SSE connection for real-time events
var _sseSource = null;
function connectSSE() {
  if (_sseSource) { _sseSource.close(); _sseSource = null; }
  _sseSource = new EventSource("/api/v1/events", { withCredentials: true });

  _sseSource.onopen = function() {
    NTData.sseConnected = true;
    if (window._ntForceUpdate) window._ntForceUpdate();
  };
  _sseSource.onerror = function() {
    NTData.sseConnected = false;
    if (window._ntForceUpdate) window._ntForceUpdate();
  };

  // uPnL tick — update position PnL in real time
  _sseSource.addEventListener("upnl_tick", function(e) {
    try {
      var d = JSON.parse(e.data);
      var tsMs = Number(d.ts_ms || Date.now());
      if (Array.isArray(d.positions) && d.strategy_id) {
        // Merge uPnL into positions array.
        // Match priority: nt_position_id -> instrument root symbol.
        d.positions.forEach(function(up) {
          var upPid = String(up.position_id || "").trim();
          var upSym = _extractSymbolRoot(up.instrument_id || d.instrument_id);
          var existing = NTData.positions.find(function(p) {
            if (String(p.strategy_id || "") !== String(d.strategy_id || "")) return false;
            var pPid = String(p.nt_position_id || "").trim();
            if (upPid && pPid && upPid === pPid) return true;
            return _extractSymbolRoot(p.symbol || p.instrument_id || p.pair) === upSym;
          });
          if (!existing) return;
          var upnl = _parseMetaNumber(up.unrealized_pnl);
          if (upnl != null) {
            existing.unrealized_pnl = upnl;
            existing.pnl_abs = upnl;
          }
          var px = _firstPresentNumber(up.last_price, d.mark_price);
          if (px != null) {
            existing.last_price = px;
            existing.current_price = px;
            existing.last_price_ts = new Date(tsMs).toISOString();
          }
        });
      } else if (d.instrument_id) {
        // Fallback UPNL_TICK may only include instrument + mark (no positions list).
        _applyPriceTickToPositions(d.instrument_id, d.mark_price, tsMs);
      }
      _recomputeLiveAggregates();
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // Quote tick — update ticker tape
  _sseSource.addEventListener("quote_tick", function(e) {
    try {
      var d = JSON.parse(e.data);
      var sym = (d.instrument_id || "").replace(/\..*$/, "");
      var existing = NTData.ticker.find(function(t) { return t.sym === sym; });
      var bid = _firstPresentNumber(d.bid_price, d.bid);
      var ask = _firstPresentNumber(d.ask_price, d.ask);
      var mid = (bid != null && ask != null) ? ((bid + ask) / 2) : null;
      if (existing && mid != null) { existing.px = mid; }
      else if (sym && mid != null) { NTData.ticker.push({ sym: sym, px: mid, dPct: 0 }); }
      if (d.instrument_id && mid != null) {
        _applyPriceTickToPositions(d.instrument_id, mid, Number(d.ts_ms || d.ts_event || Date.now()));
        _recomputeLiveAggregates();
      }
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // Trade tick — LTP update + trade tape accumulation
  _sseSource.addEventListener("trade_tick", function(e) {
    try {
      var d = JSON.parse(e.data);
      var px = _firstPresentNumber(d.price, d.last_price);
      if (d.instrument_id && px != null) {
        _applyPriceTickToPositions(d.instrument_id, px, Number(d.ts_ms || d.ts_event || Date.now()));
        _recomputeLiveAggregates();
        // AL-P3-DATA-003: accumulate last 50 trades per instrument for tape display
        var tape = NTData._tradeTape[d.instrument_id] || [];
        tape.unshift({ px: px, qty: d.quantity || d.size, side: d.aggressor_side || d.side, ts: d.ts_ms || (d.ts_event ? Math.floor(d.ts_event / 1e6) : Date.now()) });
        if (tape.length > 50) tape.length = 50;
        NTData._tradeTape[d.instrument_id] = tape;
      }
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // Venue truth snapshot — used to surface orphan positions (venue has it, NT/PG doesn't).
  _sseSource.addEventListener("venue_positions_snapshot", function(e) {
    try {
      var d = JSON.parse(e.data);
      var v = String(d.venue || "binance").toUpperCase();
      var a = String(d.account_type || "futures").toLowerCase();
      var key = v + ":" + a;
      NTData._venueSnapshots[key] = d;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // Order events — trigger data refresh
  _sseSource.addEventListener("order_event", function() { fetchAllData(); });
  _sseSource.addEventListener("position_changed", function() { fetchAllData(); });

  // Component state
  _sseSource.addEventListener("component_state", function(e) {
    try {
      var d = JSON.parse(e.data);
      var s = NTData.strategies.find(function(s) { return s.id === d.strategy_id; });
      if (s && d.state) s.status = d.state;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // Strategy update (heartbeat monitor — offline detection)
  _sseSource.addEventListener("strategy_update", function(e) {
    try {
      var d = JSON.parse(e.data);
      var s = NTData.strategies.find(function(s) { return s.id === d.id; });
      if (s && d.status) s.status = d.status;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // Trade/equity updates — refresh data
  _sseSource.addEventListener("trade_update", function() { fetchAllData(); });
  _sseSource.addEventListener("trade_entry", function() { fetchAllData(); });
  _sseSource.addEventListener("trade_exit", function() { fetchAllData(); });
  _sseSource.addEventListener("equity_update", function() { fetchAllData(); });

  // Kill switch — critical alert
  _sseSource.addEventListener("kill_switch", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._lastKillSwitch = d;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });
  _sseSource.addEventListener("kill_switch_ack", function() { fetchAllData(); });
  _sseSource.addEventListener("force_exit_ack", function() { fetchAllData(); });

  // Account state
  _sseSource.addEventListener("account_state", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._accountState = d;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // Funding rate
  _sseSource.addEventListener("funding_rate", function(e) {
    try {
      var d = JSON.parse(e.data);
      if (!NTData._fundingRates) NTData._fundingRates = [];
      NTData._fundingRates.unshift(d);
      if (NTData._fundingRates.length > 100) NTData._fundingRates.length = 100;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // Index price + basis (mark premium over index) for basis-trading signal visibility
  _sseSource.addEventListener("index_price", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._indexPrices[d.instrument_id] = d;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // Component alert
  _sseSource.addEventListener("component_alert", function(e) {
    try {
      var d = JSON.parse(e.data);
      if (!NTData._componentAlerts) NTData._componentAlerts = [];
      NTData._componentAlerts.unshift(d);
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // WebSocket health (adapter reconnect monitoring)
  _sseSource.addEventListener("ws_health", function(e) {
    try {
      var d = JSON.parse(e.data);
      if (!NTData._wsHealthByComponent) NTData._wsHealthByComponent = {};
      var key = d.component_id || (d.component_type || "unknown");
      NTData._wsHealthByComponent[key] = d;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  // Instrument status (market halts)
  _sseSource.addEventListener("instrument_status", function(e) {
    try {
      var d = JSON.parse(e.data);
      if (!NTData._instrumentAlerts) NTData._instrumentAlerts = [];
      NTData._instrumentAlerts.unshift(d);
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });
  _sseSource.addEventListener("instrument_alert", function(e) {
    try {
      var d = JSON.parse(e.data);
      if (!NTData._instrumentAlerts) NTData._instrumentAlerts = [];
      NTData._instrumentAlerts.unshift(d);
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  _sseSource.addEventListener("position_adjusted", function() { fetchAllData(); });

  _sseSource.addEventListener("reconciliation_alert", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._reconAlerts.unshift(d);
      if (NTData._reconAlerts.length > 100) NTData._reconAlerts.length = 100;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });
  _sseSource.addEventListener("reconciliation_status", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._reconStatus[d.strategy_id || "default"] = d;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });
  _sseSource.addEventListener("recon_order_event", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._reconOrderEvents.unshift(d);
      if (NTData._reconOrderEvents.length > 200) NTData._reconOrderEvents.length = 200;
      if (!NTData._reconOrderThrottlePending) {
        NTData._reconOrderThrottlePending = true;
        setTimeout(function() {
          NTData._reconOrderThrottlePending = false;
          if (window._ntForceUpdate) window._ntForceUpdate();
        }, 500);
      }
    } catch(ex) {}
  });

  _sseSource.addEventListener("risk_state_change", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._riskStateByStrategy[d.strategy_id || "default"] = d;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  _sseSource.addEventListener("external_order", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._externalOrders.unshift(d);
      if (NTData._externalOrders.length > 50) NTData._externalOrders.length = 50;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  _sseSource.addEventListener("stats_calculated", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._statsCalcByStrategy[d.strategy_id || "default"] = d;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  _sseSource.addEventListener("queue_alert", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._queueAlerts.unshift(d);
      if (NTData._queueAlerts.length > 50) NTData._queueAlerts.length = 50;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });
  _sseSource.addEventListener("position_check_discrepancy", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._posCheckDiscrepancies.unshift(d);
      if (NTData._posCheckDiscrepancies.length > 50) NTData._posCheckDiscrepancies.length = 50;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  _sseSource.addEventListener("heartbeat_stale", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._heartbeatStaleEvents.unshift(d);
      if (NTData._heartbeatStaleEvents.length > 50) NTData._heartbeatStaleEvents.length = 50;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });
  _sseSource.addEventListener("heartbeat_recovered", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._heartbeatRecoveredEvents.unshift(d);
      if (NTData._heartbeatRecoveredEvents.length > 50) NTData._heartbeatRecoveredEvents.length = 50;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  _sseSource.addEventListener("cache_integrity_fail", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._cacheIntegrityFails.unshift(d);
      if (NTData._cacheIntegrityFails.length > 20) NTData._cacheIntegrityFails.length = 20;
      if (window._ntForceUpdate) window._ntForceUpdate();
    } catch(ex) {}
  });

  _sseSource.addEventListener("signal_event", function(e) {
    try {
      var d = JSON.parse(e.data);
      NTData._signalEvents.unshift(d);
      if (NTData._signalEvents.length > 200) NTData._signalEvents.length = 200;
      if (!NTData._signalThrottlePending) {
        NTData._signalThrottlePending = true;
        setTimeout(function() {
          NTData._signalThrottlePending = false;
          if (window._ntForceUpdate) window._ntForceUpdate();
        }, 1000);
      }
    } catch(ex) {}
  });
}

// Boot the app after successful login
function bootApp() {
  fetchAllData().then(function() {
    connectSSE();
    // Periodic refresh every 30s
    setInterval(fetchAllData, 30000);
  });
}

// Auto-login check: try a ping with credentials to see if session cookie is still valid
(function() {
  fetch("/api/v1/ping", { credentials: "same-origin" }).then(function(r) {
    // Session cookie might still be valid — try fetching strategies
    return apiFetch("/api/v1/strategies");
  }).then(function(r) {
    if (r.ok) {
      hideLoginOverlay();
      startFrontendBootWatchdog();
      Promise.resolve().then(function() {
        return bootApp();
      }).catch(showAppBootError);
    }
  }).catch(function() {
    // Not logged in — login overlay stays visible
  });
})();
</script>

<!-- ═══════════════════════════════════════════════════════════════════════ -->
<!-- React components (JSX via Babel) -->
<!-- ═══════════════════════════════════════════════════════════════════════ -->

<script type="text/babel">
const { useState, useEffect, useMemo, useRef, createContext, useContext, useCallback } = React;

// ─── Icons ───────────────────────────────────────────────────────────────
const Icon = ({ name, size = 16 }) => {
  const P = (d) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">{d}</svg>;
  switch(name) {
    case "dashboard": return P(<><rect x="3" y="3" width="7" height="9"/><rect x="14" y="3" width="7" height="5"/><rect x="14" y="12" width="7" height="9"/><rect x="3" y="16" width="7" height="5"/></>);
    case "positions": return P(<><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18"/><path d="M9 4v16"/></>);
    case "pnl": return P(<><path d="M3 3v18h18"/><path d="M7 15l4-6 4 3 5-9"/></>);
    case "health": return P(<><path d="M22 12h-4l-3 9L9 3l-3 9H2"/></>);
    case "runbook": return P(<><path d="M4 4v16h16"/><path d="M4 4h16v16"/><path d="M8 8h8M8 12h5M8 16h8"/></>);
    case "telegram": return P(<><path d="M2 12l20-8-8 20-4-8-8-4z"/></>);
    case "config": return P(<><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 11-2.83 2.83l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-4 0v-.09a1.65 1.65 0 00-1-1.51 1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 11-2.83-2.83l.06-.06a1.65 1.65 0 00.33-1.82 1.65 1.65 0 00-1.51-1H3a2 2 0 010-4h.09a1.65 1.65 0 001.51-1 1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 112.83-2.83l.06.06a1.65 1.65 0 001.82.33H9a1.65 1.65 0 001-1.51V3a2 2 0 014 0v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 112.83 2.83l-.06.06a1.65 1.65 0 00-.33 1.82V9a1.65 1.65 0 001.51 1H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z"/></>);
    case "data": return P(<><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0018 0V5M3 12a9 3 0 0018 0"/></>);
    case "audit": return P(<><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path d="M14 2v6h6M16 13H8M16 17H8M10 9H8"/></>);
    case "bell": return P(<><path d="M6 8a6 6 0 0112 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10 21a2 2 0 004 0"/></>);
    case "chev": return P(<><path d="M9 18l6-6-6-6"/></>);
    case "chev-left": return P(<><path d="M15 18l-6-6 6-6"/></>);
    case "stop": return P(<><rect x="6" y="6" width="12" height="12" rx="1"/></>);
    case "play": return P(<><path d="M8 5v14l11-7z"/></>);
    case "pause": return P(<><rect x="6" y="5" width="4" height="14"/><rect x="14" y="5" width="4" height="14"/></>);
    case "shield": return P(<><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></>);
    case "plus": return P(<><path d="M12 5v14M5 12h14"/></>);
    case "more": return P(<><circle cx="12" cy="5" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="12" cy="19" r="1"/></>);
    case "lock": return P(<><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0110 0v4"/></>);
    case "logs": return P(<><path d="M4 6h16M4 10h16M4 14h10M4 18h7"/></>);
    case "report": return P(<><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h8M8 9h2"/></>);
    case "compare": return P(<><path d="M18 20V10M12 20V4M6 20v-6"/></>);
    case "resume": return P(<><path d="M5 4l14 8-14 8z"/></>);
    case "refresh": return P(<><path d="M23 4v6h-6M1 20v-6h6"/><path d="M3.51 9a9 9 0 0114.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0020.49 15"/></>);
    case "download": return P(<><path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"/><path d="M7 10l5 5 5-5M12 15V3"/></>);
    case "activity": return P(<><path d="M22 12h-4l-3 9L9 3l-3 9H2"/></>);
    default: return null;
  }
};

function statusLabel(raw) {
  const s = String(raw || "").toLowerCase();
  if (s === "online" || s === "running") return "Running";
  if (s === "paused" || s === "stopped_entries") return "Entries paused";
  if (s === "paper") return "Paper";
  if (s === "error" || s === "degraded") return "Error";
  if (s === "stopped" || s === "offline") return "Stopped";
  return raw || "Unknown";
}

function statusClass(raw) {
  const s = String(raw || "").toLowerCase();
  if (s === "online" || s === "running") return "running";
  if (s === "paused" || s === "stopped_entries") return "paused";
  if (s === "paper") return "paper";
  if (s === "error" || s === "degraded") return "error";
  return "stopped";
}

// ─── Clock ───────────────────────────────────────────────────────────────
function Clock() {
  const [t, setT] = useState(Date.now());
  useEffect(() => { const id = setInterval(() => setT(Date.now()), 1000); return () => clearInterval(id); }, []);
  return <span className="mono dim" style={{fontSize:12}}>{$fmt.clock(t)} UTC</span>;
}

// ─── Spark ───────────────────────────────────────────────────────────────
function Spark({ values, w = 120, h = 36, color, area = true, responsive = false }) {
  if (!values || !values.length) return <svg width={w} height={h}/>;
  const d = $sparkPath(values, w, h);
  const a = $areaPath(values, w, h);
  const width = responsive ? "100%" : w;
  return (
    <svg width={width} height={h} viewBox={"0 0 " + w + " " + h} preserveAspectRatio="none" style={{color, display:"block"}}>
      {area && <path d={a} className="spark-area"/>}
      <path d={d} className="spark"/>
    </svg>
  );
}

// ─── Confirm context ─────────────────────────────────────────────────────
const ConfirmCtx = createContext(null);
const useConfirm = () => useContext(ConfirmCtx);

function ConfirmDialog({ action, onConfirm, onCancel }) {
  const [typed, setTyped] = useState("");
  useEffect(() => { setTyped(""); }, [action]);
  if (!action) return null;
  const needsType = action.severity === "high" || action.confirmWord;
  const word = action.confirmWord || "CONFIRM";
  const disabled = needsType && typed.trim().toUpperCase() !== word;
  return (
    <div style={{position:"fixed",inset:0,background:"rgba(0,0,0,0.55)",zIndex:300,display:"grid",placeItems:"center",padding:16}} onClick={onCancel}>
      <div className="card" style={{maxWidth:460,width:"100%",background:"var(--bg-2)"}} onClick={e => e.stopPropagation()}>
        <div className="card-head">
          <div>
            <div className="card-title">{action.title}</div>
            <div className="card-sub">{action.scope}</div>
          </div>
          <span className={"chip " + (action.severity === "high" ? "neg" : action.severity === "med" ? "warn" : "info")}>
            {(action.severity || "low").toUpperCase()}
          </span>
        </div>
        <div style={{padding:18}}>
          <div style={{fontSize:14,marginBottom:12}}>{action.description}</div>
          {action.effects && (
            <div className="card card-pad" style={{padding:12,background:"var(--bg-3)",marginBottom:12}}>
              <div className="uc dim mb">This will</div>
              {action.effects.map((e,i) => <div key={i} style={{fontSize:12,padding:"3px 0"}}>{"· " + e}</div>)}
            </div>
          )}
          {needsType && (
            <div>
              <div className="uc dim mb">Type <span className="mono" style={{color:"var(--text)"}}>{word}</span> to enable</div>
              <input className="input" style={{width:"100%",marginTop:6}} value={typed} onChange={e => setTyped(e.target.value)} placeholder={word} autoFocus/>
            </div>
          )}
          <div className="flex gap-sm mt-lg" style={{justifyContent:"flex-end"}}>
            <button className="btn ghost" onClick={onCancel}>Cancel</button>
            <button className={"btn " + (action.severity === "high" ? "danger" : "primary")} disabled={disabled} onClick={() => onConfirm(action)}>
              {action.confirmLabel || "Confirm"}
            </button>
          </div>
          <div className="dim mt" style={{fontSize:11}}>Action is logged to the audit trail with operator and timestamp.</div>
        </div>
      </div>
    </div>
  );
}

function ConfirmProvider({ children }) {
  const [action, setAction] = useState(null);
  const [toast, setToast] = useState(null);
  const ask = useCallback((a) => new Promise((resolve) => setAction({ ...a, _resolve: resolve })), []);
  const onConfirm = (a) => {
    setAction(null);
    setToast({ msg: (a.toast || (a.title + " executed")) });
    setTimeout(() => setToast(null), 2400);
    a._resolve?.(true);
  };
  const onCancel = () => { action?._resolve?.(false); setAction(null); };
  return (
    <ConfirmCtx.Provider value={ask}>
      {children}
      <ConfirmDialog action={action} onConfirm={onConfirm} onCancel={onCancel}/>
      {toast && (
        <div style={{position:"fixed",left:"50%",transform:"translateX(-50%)",bottom:100,zIndex:400,padding:"10px 18px",background:"var(--bg-2)",border:"1px solid var(--line)",borderRadius:10,boxShadow:"0 12px 28px rgba(0,0,0,0.25)",fontSize:13}}>
          {"✓ " + toast.msg}
        </div>
      )}
    </ConfirmCtx.Provider>
  );
}

// ─── V2 top-level navigation + theming ───────────────────────────────────
const TOP_TABS = [
  { id: "portfolio", label: "Portfolio", route: "portfolio:overview" },
  { id: "logs", label: "Logs & Reports", route: "logs:reports" },
  { id: "health", label: "Health", route: "health" },
];

const THEMES = [
  { group:"Standard", items:[
    { id:"paper-dark", label:"Paper Dark" },
    { id:"paper",      label:"Paper" },
  ]},
  { group:"Japanese minimalist", items:[
    { id:"sumi",  label:"Sumi" },
    { id:"washi", label:"Washi" },
  ]},
  { group:"Japanese artistic", items:[
    { id:"shoji",    label:"Shoji" },
    { id:"aizome",   label:"Aizome" },
    { id:"sakura",   label:"Sakura Dusk" },
    { id:"kintsugi", label:"Kintsugi" },
  ]},
];

function _normalizeRoute(route) {
  const raw = String(route || "");
  const i = raw.indexOf(":");
  const root = i >= 0 ? raw.slice(0, i) : raw;
  const sub = i >= 0 ? raw.slice(i + 1) : "";
  if (root === "dashboard") return "portfolio:overview";
  if (root === "positions") return "portfolio:positions";
  if (root === "pnl") return sub ? ("strategy:" + sub) : "portfolio:strategies";
  if (root === "reports") return "logs:reports";
  if (root === "runbook") return sub ? ("logs:runbook:" + sub) : "logs:runbook";
  if (root === "telegram") return "logs:telegram";
  if (root === "data") return "logs:data";
  if (root === "audit") return "logs:audit";
  if (root === "config") return "logs:config";
  return route || "portfolio:overview";
}

function _splitRoute(route) {
  const s = String(route || "");
  const i = s.indexOf(":");
  return i >= 0 ? [s.slice(0, i), s.slice(i + 1)] : [s, ""];
}

function _routeToTopTab(route) {
  const root = String(route || "").split(":")[0];
  if (root === "portfolio" || root === "strategy") return "portfolio";
  if (root === "health") return "health";
  return "logs";
}

function _isTopTabActive(route, tabId) {
  return _routeToTopTab(_normalizeRoute(route)) === tabId;
}

function ThemeMenu({ theme, setTheme }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    const h = e => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const all = THEMES.flatMap(g => g.items);
  const cur = all.find(t => t.id === theme) || all[0];
  return (
    <div ref={ref} style={{position:"relative"}}>
      <button className="btn sm" onClick={() => setOpen(o => !o)} style={{height:30}}>{cur.label}</button>
      {open && (
        <div style={{position:"absolute",right:0,top:"calc(100% + 6px)",width:230,background:"var(--bg-2)",border:"1px solid var(--line)",borderRadius:"var(--radius-sm)",boxShadow:"0 8px 32px rgba(0,0,0,0.18)",zIndex:100,padding:6}}>
          {THEMES.map(g => (
            <div key={g.group} style={{padding:"6px 4px"}}>
              <div className="uc dim" style={{fontSize:10,padding:"4px 10px 6px",letterSpacing:"0.1em"}}>{g.group}</div>
              {g.items.map(t => {
                const active = t.id === theme;
                return (
                  <button
                    key={t.id}
                    onClick={() => { setTheme(t.id); setOpen(false); }}
                    style={{display:"block",width:"100%",padding:"7px 10px",background:active?"var(--bg-3)":"transparent",border:"1px solid " + (active?"var(--line-2)":"transparent"),color:"var(--text)",cursor:"pointer",textAlign:"left",borderRadius:"var(--radius-sm)",marginBottom:2,fontSize:12}}
                  >{t.label}</button>
                );
              })}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function AlertBanner({ alerts, onNotif }) {
  const [idx, setIdx] = useState(0);
  const [dismissed, setDismissed] = useState(false);
  const rows = Array.isArray(alerts) ? alerts : [];
  useEffect(() => {
    if (dismissed || rows.length <= 1) return undefined;
    const id = setInterval(() => setIdx(i => (i + 1) % rows.length), 6000);
    return () => clearInterval(id);
  }, [dismissed, rows.length]);
  if (dismissed || rows.length === 0) return null;
  const a = rows[idx % rows.length];
  const level = String(a.level || "info").toLowerCase();
  return (
    <div className={"alert-banner " + (level === "warn" ? "warn" : (level === "err" ? "err" : "info"))}>
      <span className={"chip " + (level === "warn" ? "warn" : (level === "err" ? "neg" : "info"))} style={{fontSize:10}}>{level.toUpperCase()}</span>
      {a.strat && <span className="mono" style={{fontSize:11,color:"var(--text-2)"}}>{a.strat}</span>}
      <span style={{fontSize:12.5,fontWeight:500}}>{a.title || "Alert"}</span>
      <span className="dim v2-hide-sm" style={{fontSize:12}}>· {a.body || "—"}</span>
      <span className="mono dim v2-hide-sm" style={{fontSize:11,marginLeft:"auto"}}>{$fmt.ago(a.t || Date.now())}</span>
      <span className="v2-hide-md" style={{display:"flex",gap:4,alignItems:"center"}}>
        {rows.map(function(_, i) { return <span key={i} className={"dot-pg " + (i === idx ? "on" : "")} onClick={() => setIdx(i)}/>; })}
      </span>
      <button className="ibtn" style={{height:24,padding:"0 8px",fontSize:10}} onClick={onNotif}>View all · {rows.length}</button>
      <button className="ibtn" style={{height:24,padding:"0 6px",fontSize:12,border:"none"}} onClick={() => setDismissed(true)} title="Dismiss">×</button>
    </div>
  );
}

function Topbar({ route, setRoute, theme, setTheme, onNotif, alertCount }) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const normalized = _normalizeRoute(route);
  const root = normalized.split(":")[0];
  const isStrategy = root === "strategy";
  const tabs = [
    { id: "portfolio", label: "Portfolio", route: "portfolio" },
    { id: "logs", label: "Logs & Reports", route: "logs" },
    { id: "health", label: "Health", route: "health" },
  ];
  return (
    <>
      <header className="v2-topbar">
        <button className="ibtn v2-mobile-only" onClick={() => setMobileNavOpen(v => !v)} style={{height:30,padding:"0 8px"}} aria-label="Menu">≡</button>
        <div className="brand">
          <div className="brand-glyph">N</div>
          <div style={{fontSize:13,fontWeight:600,letterSpacing:"-0.01em"}} className="v2-hide-sm">Nautilus</div>
        </div>
        <div className="chip info v2-hide-sm" style={{marginLeft:4}}>
          <span className={"dot " + (NTData.sseConnected ? "info pulse" : "warn")}></span>
          <span className="mono" style={{fontSize:10}}>{NTData.sseConnected ? "LIVE · Binance Demo" : "RECONNECTING"}</span>
        </div>
        <div className="v2-nav v2-hide-md" style={{marginLeft:20}}>
          {tabs.map(t => (
            <a key={t.id} className={(root === t.id || (t.id === "portfolio" && isStrategy)) ? "active" : ""} onClick={() => setRoute(t.route)}>{t.label}</a>
          ))}
        </div>
        <div style={{flex:1}}/>
        <span className="v2-hide-md"><Clock/></span>
        <ThemeMenu theme={theme} setTheme={setTheme}/>
        <button className="btn ghost sm" onClick={onNotif} style={{position:"relative"}} title={String(alertCount || 0) + " alerts"}>
          <Icon name="bell" size={14}/>
          {(alertCount || 0) > 0 && <span className="bell-badge">{alertCount}</span>}
        </button>
      </header>
      {mobileNavOpen && (
        <nav className="v2-mobile-nav" onClick={() => setMobileNavOpen(false)}>
          {tabs.map(t => (
            <a key={t.id} className={(root === t.id || (t.id === "portfolio" && isStrategy)) ? "active" : ""} onClick={() => setRoute(t.route)}>{t.label}</a>
          ))}
        </nav>
      )}
    </>
  );
}

function V2BottomNav({ route, setRoute }) {
  const normalized = _normalizeRoute(route);
  const root = normalized.split(":")[0];
  const items = [
    { id: "portfolio:overview", label: "Home", icon: "dashboard" },
    { id: "portfolio:positions", label: "Positions", icon: "positions" },
    { id: "logs:reports", label: "Logs", icon: "report" },
    { id: "health", label: "Health", icon: "health" },
    { id: "more", label: "More", icon: "more" },
  ];
  return (
    <nav className="v2-bottom-nav">
      {items.map(it => (
        <button key={it.id} className={"bn-btn " + ((normalized === it.id || normalized.startsWith(it.id + ":") || (root === it.id.split(":")[0] && it.id.indexOf(":") === -1)) ? "on" : "")} onClick={() => setRoute(it.id)}>
          <Icon name={it.icon} size={17}/>
          <span className="bn-label">{it.label}</span>
        </button>
      ))}
    </nav>
  );
}

// ─── Strategy controls ───────────────────────────────────────────────────
function StratControls({ s }) {
  const confirm = useConfirm();
  const doCmd = (cmd, payload) => {
    apiFetch("/api/v1/strategies/" + s.id + "/commands", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ command: cmd, payload: payload || {} }),
    }).then(() => { setTimeout(fetchAllData, 500); }).catch(e => console.warn("cmd error:", e));
  };
  return (
    <div className="flex gap-sm" style={{flexWrap:"wrap"}}>
      <button className="btn sm" onClick={async () => {
        const ok = await confirm({
          title: "Start strategy — " + (s.display_name || s.id),
          scope: (s.display_name || s.id),
          description: "Send a start command to the strategy.",
          severity: "low", confirmLabel: "Start",
        });
        if (ok) apiFetch("/api/v1/strategies/" + s.id + "/start", { method: "POST" }).then(() => setTimeout(fetchAllData, 500)).catch(e => alert(e.message || "Start failed"));
      }}><Icon name="resume" size={12}/> Start</button>
      <button className="btn sm" onClick={async () => {
        const ok = await confirm({
          title: "Pause entries — " + (s.display_name || s.id),
          scope: (s.display_name || s.id),
          description: "Stop opening new positions. Existing positions remain managed.",
          effects: ["Entry signals rejected","Existing positions continue to manage exits","Resume is a single click"],
          severity: "low", confirmLabel: "Pause entries",
        });
        if (ok) doCmd("pause");
      }}><Icon name="pause" size={12}/> Pause</button>
      <button className="btn sm" onClick={async () => {
        const ok = await confirm({
          title: "Force exit all — " + (s.display_name || s.id),
          scope: "All open positions",
          description: "Close every open position for this strategy at market.",
          effects: ["Market orders submitted for all positions","Unrealised PnL converts to realised","Strategy remains running"],
          severity: "med", confirmWord: "EXIT", confirmLabel: "Force exit",
        });
        if (ok) doCmd("force_exit", { tradeid: "all" });
      }}><Icon name="shield" size={12}/> Force exit</button>
      <button className="btn sm" onClick={async () => {
        const ok = await confirm({
          title: "Resume entries — " + (s.display_name || s.id),
          scope: (s.display_name || s.id),
          description: "Resume opening new positions after pause.",
          severity: "low", confirmLabel: "Resume",
        });
        if (ok) apiFetch("/api/v1/strategies/" + s.id + "/resume", { method: "POST" }).then(() => setTimeout(fetchAllData, 500));
      }}><Icon name="resume" size={12}/> Resume</button>
      <button className="btn sm" onClick={async () => {
        const ok = await confirm({
          title: "Stop strategy — " + (s.display_name || s.id),
          scope: (s.display_name || s.id),
          description: "Stop the strategy process. Docker will auto-restart if configured.",
          effects: ["Strategy process exits","Container restarts if restart policy set","Entries paused during restart window"],
          severity: "med", confirmLabel: "Stop",
        });
        if (ok) apiFetch("/api/v1/strategies/" + s.id + "/stop", { method: "POST" }).then(() => setTimeout(fetchAllData, 1000)).catch(e => alert(e.message || "Stop not supported"));
      }}><Icon name="stop" size={12}/> Stop</button>
      <button className="btn sm" onClick={async () => {
        const ok = await confirm({
          title: "Reset circuit breaker — " + (s.display_name || s.id),
          scope: (s.display_name || s.id),
          description: "Override the automatic circuit-breaker halt. Strategy will resume new entries immediately.",
          effects: ["Halt flag cleared","New entries allowed","Drawdown tracking continues from current equity"],
          severity: "med", confirmWord: "RESET", confirmLabel: "Reset halt",
        });
        if (ok) apiFetch("/api/v1/strategies/" + s.id + "/reset_halt", { method: "POST" }).then(() => setTimeout(fetchAllData, 500)).catch(e => alert(e.message || "Reset halt not supported"));
      }}><Icon name="refresh" size={12}/> Reset halt</button>
      <button className="btn sm" style={{borderColor:"color-mix(in oklab, var(--neg) 50%, var(--line))",color:"var(--neg)"}} onClick={async () => {
        const ok = await confirm({
          title: "KILL strategy — " + (s.display_name || s.id),
          scope: s.display_name || s.id,
          description: "Close all positions AND halt the strategy. Requires manual resume.",
          effects: ["All positions force-closed at market","Strategy halted","1h cooldown before resume"],
          severity: "high", confirmWord: "KILL", confirmLabel: "KILL",
        });
        if (ok) doCmd("kill");
      }}><Icon name="stop" size={12}/> Kill</button>
    </div>
  );
}

function PauseAllButton() {
  const confirm = useConfirm();
  return <button className="btn" onClick={async () => {
    const ok = await confirm({
      title: "Pause ALL strategies",
      scope: NTData.strategies.length + " strategies",
      description: "Stop opening new positions across every strategy.",
      effects: ["All strategies set to stopped_entries","Existing positions remain managed"],
      severity: "med", confirmLabel: "Pause all",
    });
    if (ok) {
      NTData.strategies.forEach(s => {
        apiFetch("/api/v1/strategies/" + s.id + "/pause", { method: "POST" }).catch(() => {});
      });
      setTimeout(fetchAllData, 1000);
    }
  }}><Icon name="pause" size={14}/> Pause all</button>;
}

function KillAllButton() {
  const confirm = useConfirm();
  return <button className="btn danger" onClick={async () => {
    const ok = await confirm({
      title: "KILL ALL — global kill switch",
      scope: NTData.strategies.length + " strategies · " + NTData.positions.length + " open positions",
      description: "Close every open position on every strategy at market, halt all strategies.",
      effects: ["All positions force-closed at market","All strategies halted","1h cooldown enforced"],
      severity: "high", confirmWord: "KILL ALL", confirmLabel: "KILL ALL",
    });
    if (ok) {
      NTData.strategies.forEach(s => {
        apiFetch("/api/v1/strategies/" + s.id + "/commands", {
          method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify({ command: "kill", payload: {} }),
        }).catch(() => {});
      });
      setTimeout(fetchAllData, 1000);
    }
  }}>KILL ALL</button>;
}

function ClosePositionBtn({ p }) {
  const confirm = useConfirm();
  return <button className="btn sm ghost" onClick={async () => {
    const ok = await confirm({
      title: "Close position — " + (p.pair || p.instrument_id || p.sym),
      scope: (p.strategy_id || p.strat) + " · " + (p.direction || p.dir),
      description: "Submit a market order to close this single position now.",
      severity: "med", confirmLabel: "Close position",
    });
    if (ok) {
      apiFetch("/api/v1/strategies/" + (p.strategy_id || p.strat) + "/forceexit", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({
          tradeid: p.trade_id || p.id || "all",
          symbol: p.symbol || p.pair || p.instrument_id || p.sym || null,
          allow_unmanaged: !String(p.nt_position_id || "").trim() || String(p.reason || "").toLowerCase() === "reconciliation_inserted",
        }),
      }).then(() => setTimeout(fetchAllData, 500)).catch(e => console.warn(e));
    }
  }}>Close</button>;
}

// ─── Loading wrapper ─────────────────────────────────────────────────────
function Loading() {
  return <div className="loading-wrap"><div className="loading-spin"></div>Loading data…</div>;
}

// ─── Dashboard Screen ────────────────────────────────────────────────────
function AggKpiLive({ strategies, positions, portfolio }) {
  const totalEq = _firstPresentNumber(portfolio.total_equity, strategies.reduce((a, s) => a + (_firstPresentNumber(s.equity, 0) || 0), 0)) || 0;
  const totalOpen = _firstPresentNumber(portfolio.total_open_pnl, strategies.reduce((a, s) => a + (_firstPresentNumber(s.open_pnl, 0) || 0), 0)) || 0;
  const totalR30 = (NTData.overview && Array.isArray(NTData.overview.strategies) ? NTData.overview.strategies : []).reduce((a, r) => a + (_firstPresentNumber(r.pnl_30d, 0) || 0), 0);
  const runningN = strategies.filter(s => statusClass(s.status) === "running").length;
  return (
    <div className="kpi-strip">
      <div className="kpi"><div className="k-l">Total equity</div><div className="k-v tnum">{$fmt.usd(totalEq, 0)}</div><div className="k-s">{strategies.length} strategies · {runningN} running</div></div>
      <div className="kpi"><div className="k-l">Open PnL</div><div className="k-v tnum" style={{color: totalOpen >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(totalOpen)}</div><div className="k-s">live unrealized</div></div>
      <div className="kpi"><div className="k-l">30D realized</div><div className="k-v tnum" style={{color: totalR30 >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(totalR30, 0)}</div><div className="k-s">overview aggregate</div></div>
      <div className="kpi"><div className="k-l">Open positions</div><div className="k-v tnum">{positions.length}</div><div className="k-s">all strategies</div></div>
      <div className="kpi"><div className="k-l">Stream</div><div className="k-v mono" style={{fontSize:18}}>{NTData.sseConnected ? "LIVE" : "RECONNECT"}</div><div className="k-s">events + polling</div></div>
    </div>
  );
}

function DashboardScreen({ setRoute }) {
  const strategies = NTData.strategies || [];
  const positions = NTData.positions || [];
  const portfolio = NTData.portfolio || {};
  const overviewRows = (NTData.overview && Array.isArray(NTData.overview.strategies)) ? NTData.overview.strategies : [];
  const overviewById = overviewRows.reduce(function(acc, row) {
    if (row && row.strategy_id) acc[row.strategy_id] = row;
    return acc;
  }, {});

  if (NTData.loading) return <Loading/>;

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="page-crumb">Overview</div>
          <div className="page-title">Portfolio</div>
        </div>
        <div className="flex gap-sm center">
          <span className={"chip " + (NTData.sseConnected ? "pos" : "warn")}>
            <span className={"dot " + (NTData.sseConnected ? "pos" : "warn")}></span>
            {NTData.sseConnected ? "Live feed connected" : "Reconnecting feed"}
          </span>
        </div>
      </div>

      <AggKpiLive strategies={strategies} positions={positions} portfolio={portfolio}/>

      <div className="sect">Strategies</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        <table className="row-tbl">
          <thead>
            <tr>
              <th>Strategy</th><th>Status</th><th className="r">Equity</th><th className="r">Open PnL</th><th className="r">30D</th><th className="r">Open</th><th className="r">Heartbeat</th><th className="r">Actions</th>
            </tr>
          </thead>
          <tbody>
            {strategies.map(s => {
              const ov = overviewById[s.id] || {};
              const r30 = _firstPresentNumber(ov.pnl_30d, s.pnl_30d);
              const nPos = Number.isFinite(Number(ov.n_positions)) ? Number(ov.n_positions) : positions.filter(p => p.strategy_id === s.id).length;
              const hbRaw = _firstPresentNumber(s.last_heartbeat, ov.last_heartbeat);
              const hbTs = hbRaw != null ? (hbRaw > 1e12 ? hbRaw : hbRaw * 1000) : null;
              return (
                <tr key={s.id} className="clickable" onClick={() => setRoute("strategy:" + s.id)}>
                  <td>
                    <div style={{display:"flex",alignItems:"center",gap:10}}>
                      <span className="mono dim" style={{fontSize:10,letterSpacing:"0.08em",width:72}}>{s.id}</span>
                      <div>
                        <div style={{fontWeight:500,fontSize:13.5}}>{s.display_name || s.id}</div>
                        <div className="dim" style={{fontSize:11,fontFamily:"var(--font-mono)"}}>{s.venue || "—"} · {s.mode || "—"}</div>
                      </div>
                    </div>
                  </td>
                  <td data-label="Status"><span className={"s-dot " + statusClass(s.status)}></span><span style={{fontSize:12}}>{statusLabel(s.status)}</span></td>
                  <td data-label="Equity" className="r mono tnum">{$fmt.usd(_firstPresentNumber(s.equity, 0) || 0, 0)}</td>
                  <td data-label="Open PnL" className="r mono tnum" style={{color: (_firstPresentNumber(s.open_pnl, 0) || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(_firstPresentNumber(s.open_pnl, 0) || 0)}</td>
                  <td data-label="30D" className="r mono tnum" style={{color: (r30 || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}>{r30 == null ? "—" : $fmt.signedUsd(r30, 0)}</td>
                  <td data-label="Open" className="r mono">{nPos}</td>
                  <td data-label="Heartbeat" className="r mono">{hbTs == null ? "—" : $fmt.ago(hbTs)}</td>
                  <td data-label="Actions" className="r" onClick={e => e.stopPropagation()}>
                    <div className="ibtn-row" style={{justifyContent:"flex-end"}}>
                      <button className="ibtn warn" title="Pause entries" onClick={() => apiFetch("/api/v1/strategies/"+s.id+"/pause",{method:"POST"}).then(()=>setTimeout(fetchAllData,500))}>Pause</button>
                      <button className="ibtn neg" title="Force exit all" onClick={() => apiFetch("/api/v1/strategies/"+s.id+"/forceexit",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({tradeid:"all"})}).then(()=>setTimeout(fetchAllData,500))}>Exit all</button>
                    </div>
                  </td>
                </tr>
              );
            })}
            {strategies.length === 0 && <tr><td colSpan={8} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No strategies available.</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="sect">Open positions (live)</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        <table className="row-tbl">
          <thead><tr><th>Symbol</th><th>Strategy</th><th>Side</th><th className="r">Qty</th><th className="r">Entry</th><th className="r">LTP</th><th className="r">PnL</th><th className="r">SL</th><th className="r">ATR</th></tr></thead>
          <tbody>
            {positions.slice(0, 40).map((p, i) => {
              const overlay = _positionOverlay(p);
              const pnl = _livePnlValue(p) || 0;
              const ltp = _livePriceValue(p);
              return (
                <tr key={i}>
                  <td className="mono" style={{fontWeight:500}}>{p.pair || p.symbol || p.instrument_id || "—"}</td>
                  <td><span className="chip" style={{fontSize:10}}>{p.strategy_id || "—"}</span></td>
                  <td><span className={"chip " + ((_normalizeDir(p.direction || p.trade_direction) === "long") ? "pos" : "neg")} style={{fontSize:10}}>{String(p.direction || p.trade_direction || "—").toUpperCase()}</span></td>
                  <td className="r mono">{_firstPresentNumber(p.amount, p.qty, 0) || 0}</td>
                  <td className="r mono">{_firstPresentNumber(p.entry_price, p.open_rate, 0) || 0}</td>
                  <td className="r mono">{ltp == null ? "—" : $fmt.px(ltp)}</td>
                  <td className="r mono" style={{color: pnl >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(pnl)}</td>
                  <td className="r mono">{overlay.sl == null ? "—" : $fmt.px(overlay.sl)}</td>
                  <td className="r mono">{overlay.atr == null ? "—" : $fmt.px(overlay.atr)}</td>
                </tr>
              );
            })}
            {positions.length === 0 && <tr><td colSpan={9} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No open positions.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ─── Positions Screen ────────────────────────────────────────────────────
function ReconciliationBadge({status}) {
  const s = (status || "pending").toLowerCase();
  const map = {
    confirmed: ["pos", "CONF"],
    reconciliation_inserted: ["", "NEW"],
    reconciled_closed: ["neg", "CLOSED"],
    quantity_corrected: ["", "QTY"],
    price_corrected: ["", "PX"],
    external_position: ["", "EXT"],
    unmanaged: ["neg pulse", "UNMGD"],
    pending: ["dim", "PEND"],
    cache_projected_recovered: ["", "RECOV"]
  };
  const cfg = map[s] || ["dim", s.slice(0, 8).toUpperCase()];
  return <span className={"chip " + cfg[0]} title={"Reconciliation: " + s}>{cfg[1]}</span>;
}

function PositionsScreen() {
  const positions = NTData.positions || [];
  const [filter, setFilter] = useState("all");

  if (NTData.loading) return <Loading/>;

  const strats = ["all", ...new Set(positions.map(p => p.strategy_id).filter(Boolean))];
  const filtered = filter === "all" ? positions : positions.filter(p => p.strategy_id === filter);
  const totalPnL = filtered.reduce((a, p) => a + (_livePnlValue(p) || 0), 0);
  const reconSummary = filtered.reduce((acc, p) => {
    const k = (p.recon_status || "pending").toLowerCase();
    acc[k] = (acc[k] || 0) + 1;
    return acc;
  }, {});
  const externalCount = reconSummary.external_position || 0;
  const unmanagedCount = reconSummary.unmanaged || 0;
  const conflictCount = (reconSummary.margin_conflict || 0) + (reconSummary.strategy_conflict || 0) + (reconSummary.phantom_position || 0);

  return (
    <div>
      <div className="flex between center mb">
        <div>
          <div className="display" style={{fontSize:26,letterSpacing:"-0.02em",fontWeight:500}}>Live positions</div>
          <div className="dim">{filtered.length} open · unrealized <span className={totalPnL >= 0 ? "pos" : "neg"}>{$fmt.signedUsd(totalPnL)}</span></div>
        </div>
        {strats.length > 2 && (
          <div className="seg">
            {strats.map(s => <button key={s} className={filter === s ? "on" : ""} onClick={() => setFilter(s)}>{s === "all" ? "All" : s}</button>)}
          </div>
        )}
      </div>

      {(externalCount > 0 || unmanagedCount > 0 || conflictCount > 0) && (
        <div className="card mb">
          <div className="flex gap-sm wrap center">
            <span className="chip" title="Open Binance positions not claimed by current strategy">External: {externalCount}</span>
            <span className="chip neg pulse" title="Open positions while strategy is not running">Unmanaged: {unmanagedCount}</span>
            <span className="chip neg" title="Phantom/strategy/margin reconciliation conflicts">Conflicts: {conflictCount}</span>
          </div>
        </div>
      )}

      <div className="card">
        <table className="tbl">
          <thead>
            <tr>
              <th>Symbol</th><th>Strategy</th><th>Side</th>
              <th>Recon</th><th className="r">Qty</th><th className="r">Entry</th><th className="r">LTP</th>
              <th className="r">LTP Age</th><th className="r">SL</th><th className="r">ATR</th>
              <th className="r">Unrealized</th><th className="r">Actions</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((p, i) => {
              const sym = p.pair || p.instrument_id || p.symbol || "—";
              const dir = p.direction || p.trade_direction || "—";
              const qty = _firstPresentNumber(p.amount, p.qty, 0) || 0;
              const entry = _firstPresentNumber(p.entry_price, p.open_rate, p.avg_px_open, p.entry, 0) || 0;
              const last = _livePriceValue(p) || 0;
              const pnl = _livePnlValue(p);
              const overlay = _positionOverlay(p);
              const quality = _positionDataQuality(p);
              const ltpTs = _safeParseTs(p.last_price_ts);
              const ltpAge = ltpTs ? $fmt.ago(ltpTs) : "—";
              return (
                <tr key={i}>
                  <td className="mono" style={{fontWeight:600}}>{sym}</td>
                  <td data-label="Strategy"><span className="chip">{p.strategy_id || "—"}</span></td>
                  <td data-label="Side">{dir === "long" || dir === "LONG" ? <span className="chip pos">LONG</span> : <span className="chip neg">SHORT</span>}</td>
                  <td data-label="Recon">
                    <span className="flex gap-sm center">
                      <ReconciliationBadge status={p.recon_status}/>
                      {!quality.ok && <span className="chip warn" title={quality.issues.join(", ")}>DATA</span>}
                    </span>
                  </td>
                  <td data-label="Qty" className="r mono">{qty < 1 ? qty.toFixed(3) : Number(qty).toLocaleString()}</td>
                  <td data-label="Entry" className="r mono tnum">{$fmt.px(entry)}</td>
                  <td data-label="LTP" className="r mono tnum">{$fmt.px(last)}</td>
                  <td data-label="LTP Age" className="r mono dim">{ltpAge}</td>
                  <td data-label="SL" className="r mono tnum">{overlay.sl != null ? $fmt.px(overlay.sl) : "—"}</td>
                  <td data-label="ATR" className="r mono tnum">{overlay.atr != null ? $fmt.px(overlay.atr) : "—"}</td>
                  <td data-label="PnL" className={"r mono tnum " + ((pnl == null || !quality.ok) ? "warn" : (pnl >= 0 ? "pos" : "neg"))}>
                    {(pnl == null || !quality.ok) ? "⚠ INCOMPLETE" : $fmt.signedUsd(pnl)}
                  </td>
                  <td data-label="Actions" className="r"><ClosePositionBtn p={p}/></td>
                </tr>
              );
            })}
            {filtered.length === 0 && (
              <tr><td colSpan={12} className="dim" style={{padding:30,textAlign:"center"}}>No open positions.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ─── PnL & Strategy Detail Screen ────────────────────────────────────────
function PnLScreen({ setRoute, subroute }) {
  if (subroute) {
    const s = NTData.strategies.find(x => x.id === subroute);
    if (s) return <StrategyDetail s={s} onBack={() => setRoute("pnl")}/>;
  }
  if (NTData.loading) return <Loading/>;

  return (
    <div>
      <div className="display mb" style={{fontSize:26,letterSpacing:"-0.02em",fontWeight:500}}>PnL & Strategies</div>
      <div className="grid g3">
        {NTData.strategies.map(s => (
          <div key={s.id} className="card card-pad" style={{cursor:"pointer"}} onClick={() => setRoute("pnl:" + s.id)}>
            <div className="flex between center">
              <div>
                <div className="strat-code">{s.id}</div>
                <div style={{fontWeight:500}}>{s.display_name || s.id}</div>
              </div>
              <Icon name="chev" size={16}/>
            </div>
            <div className="grid g3 mt" style={{gap:8}}>
              <div><div className="uc dim">Equity</div><div className="mono tnum">{$fmt.usd(_firstPresentNumber(s.equity, 0) || 0, 0)}</div></div>
              <div><div className="uc dim">Open PnL</div><div className={"mono " + ((_firstPresentNumber(s.open_pnl, 0) || 0) >= 0 ? "pos" : "neg")}>{$fmt.signedUsd(_firstPresentNumber(s.open_pnl, 0) || 0)}</div></div>
              <div><div className="uc dim">Status</div><div className="mono">{s.status || "—"}</div></div>
            </div>
          </div>
        ))}
        {NTData.strategies.length === 0 && (
          <div className="card card-pad dim" style={{gridColumn:"1/-1",textAlign:"center",padding:40}}>No strategies registered.</div>
        )}
      </div>
    </div>
  );
}

function StrategyDetail({ s, onBack }) {
  const [detail, setDetail] = useState(null);
  const [equity, setEquity] = useState([]);
  const [tab, setTab] = useState("overview");
  const [profit, setProfit] = useState(null);
  const [profitAll, setProfitAll] = useState(null);
  const [stats, setStats] = useState(null);
  const [perf, setPerf] = useState(null);
  const [daily, setDaily] = useState(null);
  const [weekly, setWeekly] = useState(null);
  const [monthly, setMonthly] = useState(null);
  const [logs, setLogs] = useState(null);
  const [logLevel, setLogLevel] = useState("ALL");
  const [metadata, setMeta] = useState(null);
  const [cmdHistory, setCmdHistory] = useState(null);
  const [locks, setLocks] = useState(null);
  const [balance, setBalance] = useState(null);
  const [count, setCount] = useState(null);
  const [stratHealth, setStratHealth] = useState(null);
  const [pnlDecomp, setPnlDecomp] = useState(null);
  const [regime, setRegime] = useState(null);
  const [execQual, setExecQual] = useState(null);
  const [entries, setEntries] = useState(null);
  const [exits, setExits] = useState(null);
  const [mixTags, setMixTags] = useState(null);
  const [lockPair, setLockPair] = useState("");
  const [lockUntil, setLockUntil] = useState("");
  const [lockReason, setLockReason] = useState("");
  const confirm = useConfirm();
  const positions = (NTData.positions || []).filter(p => p.strategy_id === s.id);

  useEffect(() => {
    apiFetch("/api/v1/strategies/" + s.id).then(r => r.json()).then(setDetail).catch(() => {});
    apiFetch("/api/v1/strategies/" + s.id + "/equity").then(r => r.json()).then(d => {
      if (Array.isArray(d)) setEquity(d.map(e => e.equity || e.value || 0));
    }).catch(() => {});
  }, [s.id]);

  // Lazy-load tab data
  useEffect(() => {
    if (tab === "profit" && !profit) {
      apiFetch("/api/v1/strategies/" + s.id + "/profit").then(r => r.json()).then(setProfit).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/profit_all").then(r => r.json()).then(setProfitAll).catch(() => {});
    }
    if (tab === "stats" && !stats) {
      apiFetch("/api/v1/strategies/" + s.id + "/stats").then(r => r.json()).then(setStats).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/performance").then(r => r.json()).then(setPerf).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/entries").then(r => r.json()).then(setEntries).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/exits").then(r => r.json()).then(setExits).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/mix_tags").then(r => r.json()).then(setMixTags).catch(() => {});
    }
    if (tab === "pnl" && !daily) {
      apiFetch("/api/v1/strategies/" + s.id + "/daily?timescale=30").then(r => r.json()).then(setDaily).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/weekly?timescale=12").then(r => r.json()).then(setWeekly).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/monthly?timescale=12").then(r => r.json()).then(setMonthly).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/pnl_decomposition").then(r => r.json()).then(setPnlDecomp).catch(() => setPnlDecomp({error:true}));
    }
    if (tab === "logs") {
      apiFetch("/api/v1/strategies/" + s.id + "/logs?limit=500&level=" + (logLevel === "ALL" ? "" : logLevel)).then(r => r.json()).then(setLogs).catch(() => {});
    }
    if (tab === "meta" && !metadata) {
      apiFetch("/api/v1/strategies/" + s.id + "/metadata").then(r => r.json()).then(setMeta).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/count").then(r => r.json()).then(setCount).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/balance").then(r => r.json()).then(setBalance).catch(() => {});
      apiFetch("/api/v1/strategies/" + s.id + "/health").then(r => r.json()).then(setStratHealth).catch(() => {});
    }
    if (tab === "commands" && !cmdHistory) {
      apiFetch("/api/v1/strategies/" + s.id + "/commands").then(r => r.json()).then(setCmdHistory).catch(() => setCmdHistory({error:true}));
    }
    if (tab === "locks" && !locks) {
      apiFetch("/api/v1/strategies/" + s.id + "/locks").then(r => r.json()).then(setLocks).catch(() => {});
    }
    if (tab === "regime" && !regime) {
      apiFetch("/api/v1/strategies/" + s.id + "/regime_timeline").then(r => r.json()).then(setRegime).catch(() => setRegime({error:true}));
    }
    if (tab === "execution" && !execQual) {
      apiFetch("/api/v1/strategies/" + s.id + "/execution_quality").then(r => r.json()).then(setExecQual).catch(() => setExecQual({error:true}));
    }
  }, [tab, s.id, logLevel]);

  const ret = equity.length > 1 ? ((equity[equity.length-1] - equity[0]) / equity[0]) * 100 : 0;
  const TABS = [
    {id:"overview",label:"Overview"},{id:"profit",label:"Profit"},{id:"stats",label:"Stats"},
    {id:"pnl",label:"PnL Periods"},{id:"regime",label:"Regime"},{id:"execution",label:"Execution"},
    {id:"logs",label:"Logs"},{id:"locks",label:"Locks"},{id:"commands",label:"Commands"},{id:"meta",label:"Metadata"},
  ];

  // Render helper for KV table
  const KVTable = ({data, title}) => {
    if (!data) return <div className="dim">Loading…</div>;
    const entries = Array.isArray(data) ? data.map((v,i)=>[i,v]) : Object.entries(data);
    return (
      <div className="card mb"><div className="card-head"><div className="card-title">{title}</div></div>
        <table className="tbl"><tbody>
          {entries.map(([k,v]) => <tr key={k}><td className="mono dim" style={{width:"40%"}}>{String(k).replace(/_/g," ")}</td><td className="mono">{typeof v === "object" ? JSON.stringify(v) : String(v ?? "—")}</td></tr>)}
          {entries.length === 0 && <tr><td colSpan={2} className="dim" style={{padding:20,textAlign:"center"}}>No data</td></tr>}
        </tbody></table>
      </div>
    );
  };

  return (
    <div>
      <div className="flex center gap-sm mb" style={{color:"var(--text-3)",cursor:"pointer"}} onClick={onBack}>
        <Icon name="chev-left" size={14}/><span style={{fontSize:13}}>Back to PnL & Strategies</span>
      </div>

      <div className="flex between center mb">
        <div>
          <div className="strat-code">{s.id} · {s.mode || "—"}</div>
          <div className="display" style={{fontSize:32,letterSpacing:"-0.025em",fontWeight:500}}>{s.display_name || s.id}</div>
        </div>
        <StratControls s={s}/>
      </div>

      <div className="grid g4 mb">
        <div className="card card-pad">
          <div className="uc dim">Equity</div>
          <div className="bignum tight tnum mt">{$fmt.usd(_firstPresentNumber(s.equity, 0) || 0, 0)}</div>
        </div>
        <div className="card card-pad">
          <div className="uc dim">Open PnL</div>
          <div className={"bignum tight tnum mt " + ((_firstPresentNumber(s.open_pnl, 0) || 0) >= 0 ? "pos" : "neg")}>{$fmt.signedUsd(_firstPresentNumber(s.open_pnl, 0) || 0)}</div>
          <div className="mono dim mt" style={{fontSize:12}}>{positions.length} open positions</div>
        </div>
        <div className="card card-pad">
          <div className="uc dim">Drawdown</div>
          <div className="bignum tight tnum mt neg">{(s.drawdown_pct || 0).toFixed(2)}%</div>
        </div>
        <div className="card card-pad">
          <div className="uc dim">Status</div>
          <div className="display mt" style={{fontSize:24}}>{s.status || "—"}</div>
          <div className="mono dim mt" style={{fontSize:12}}>Last heartbeat {s.last_heartbeat ? $fmt.ago(new Date(s.last_heartbeat).getTime()) : "—"}</div>
        </div>
      </div>

      {/* Tab bar */}
      <div className="seg mb" style={{display:"inline-flex",flexWrap:"wrap",gap:2}}>
        {TABS.map(t => <button key={t.id} className={tab === t.id ? "on" : ""} onClick={() => setTab(t.id)}>{t.label}</button>)}
      </div>

      {/* Overview tab */}
      {tab === "overview" && <>
        {(() => {
          const ov = (NTData.strategyOverlays && NTData.strategyOverlays[s.id]) || {};
          const strategyOv = ov.__strategy__ || {};
          const rawMeta = (NTData.strategyMeta && NTData.strategyMeta[s.id]) || {};
          const hasSl = strategyOv.sl != null;
          const hasAtr = strategyOv.atr != null;
          const metaCount = Object.keys(rawMeta).length;
          return (
            <div className="card mb">
              <div className="card-head">
                <div className="card-title">Strategy risk overlays</div>
                <div className="flex gap-sm">
                  <span className={"chip " + (hasSl ? "pos" : "warn")}>SL {hasSl ? "OK" : "MISSING"}</span>
                  <span className={"chip " + (hasAtr ? "pos" : "warn")}>ATR {hasAtr ? "OK" : "MISSING"}</span>
                </div>
              </div>
              <div className="grid g3" style={{padding:"0 16px 16px"}}>
                <div><div className="uc dim">Configured SL</div><div className="mono tnum">{strategyOv.sl != null ? $fmt.px(strategyOv.sl) : "—"}</div></div>
                <div><div className="uc dim">Configured ATR</div><div className="mono tnum">{strategyOv.atr != null ? $fmt.px(strategyOv.atr) : "—"}</div></div>
                <div><div className="uc dim">Source</div><div className="mono">strategy metadata ({metaCount} keys)</div></div>
              </div>
            </div>
          );
        })()}
        {equity.length > 1 && (
          <div className="card mb">
            <div className="card-head"><div><div className="card-title">Equity curve</div><div className="card-sub">Return <span className={ret>=0?"pos":"neg"}>{$fmt.pct(ret)}</span></div></div></div>
            <div style={{padding:18,color:ret >= 0 ? "var(--pos)" : "var(--neg)"}}><Spark values={equity} w={800} h={200}/></div>
          </div>
        )}
        {positions.length > 0 && (
          <div className="card">
            <div className="card-head"><div className="card-title">Open positions · {positions.length}</div></div>
            <table className="tbl">
              <thead><tr><th>Symbol</th><th>Side</th><th>Recon</th><th className="r">Qty</th><th className="r">Entry</th><th className="r">LTP</th><th className="r">LTP Age</th><th className="r">SL</th><th className="r">ATR</th><th className="r">PnL</th><th className="r">Actions</th></tr></thead>
              <tbody>
                {positions.map((p, i) => {
                  const sym = p.pair || p.instrument_id || p.symbol || "—";
                  const dir = p.direction || p.trade_direction || "—";
                  const pnl = _livePnlValue(p);
                  const last = _livePriceValue(p) || 0;
                  const overlay = _positionOverlay(p);
                  const quality = _positionDataQuality(p);
                  const ltpTs = _safeParseTs(p.last_price_ts);
                  const ltpAge = ltpTs ? $fmt.ago(ltpTs) : "—";
                  return (
                    <tr key={i}>
                      <td className="mono" style={{fontWeight:500}}>{sym}</td>
                      <td>{(dir==="long"||dir==="LONG") ? <span className="chip pos">L</span> : <span className="chip neg">S</span>}</td>
                      <td>
                        <span className="flex gap-sm center">
                          <ReconciliationBadge status={p.recon_status}/>
                          {!quality.ok && <span className="chip warn" title={quality.issues.join(", ")}>DATA</span>}
                        </span>
                      </td>
                      <td className="r mono">{(_firstPresentNumber(p.amount, p.qty, 0) || 0) < 1 ? (_firstPresentNumber(p.amount, p.qty, 0) || 0).toFixed(3) : Number(_firstPresentNumber(p.amount, p.qty, 0) || 0).toLocaleString()}</td>
                      <td className="r mono tnum">{$fmt.px(_firstPresentNumber(p.entry_price, p.open_rate, p.avg_px_open, 0) || 0)}</td>
                      <td className="r mono tnum">{$fmt.px(last)}</td>
                      <td className="r mono dim">{ltpAge}</td>
                      <td className="r mono tnum">{overlay.sl != null ? $fmt.px(overlay.sl) : "—"}</td>
                      <td className="r mono tnum">{overlay.atr != null ? $fmt.px(overlay.atr) : "—"}</td>
                      <td className={"r mono " + ((pnl == null || !quality.ok) ? "warn" : (pnl >= 0 ? "pos" : "neg"))}>
                        {(pnl == null || !quality.ok) ? "⚠ INCOMPLETE" : $fmt.signedUsd(pnl)}
                      </td>
                      <td className="r"><ClosePositionBtn p={p}/></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </>}

      {/* Profit tab */}
      {tab === "profit" && <>
        {!profit ? <Loading/> : (
          <div className="grid g3 mb">
            <div className="card card-pad"><div className="uc dim">Trades</div><div className="bignum tight tnum mt">{profit.trade_count || 0}</div><div className="mono dim mt" style={{fontSize:12}}>{profit.open_count || 0} open · {profit.closed_count || 0} closed</div></div>
            <div className="card card-pad"><div className="uc dim">Win Rate</div><div className="bignum tight tnum mt">{$fmt.pct((profit.win_rate || 0) * 100)}</div><div className="mono dim mt" style={{fontSize:12}}>{profit.win_count || 0}W / {profit.loss_count || 0}L</div></div>
            <div className="card card-pad"><div className="uc dim">Sharpe</div><div className={"bignum tight tnum mt " + ((profit.sharpe||0) >= 1 ? "pos" : (profit.sharpe||0) < 0 ? "neg" : "")}>{(profit.sharpe || 0).toFixed(3)}</div></div>
            <div className="card card-pad"><div className="uc dim">Total Profit</div><div className={"bignum tight tnum mt " + ((profit.total_profit_abs||0) >= 0 ? "pos" : "neg")}>{$fmt.signedUsd(profit.total_profit_abs || 0)}</div></div>
            <div className="card card-pad"><div className="uc dim">Avg Profit %</div><div className="mono mt">{$fmt.pct(profit.avg_profit_pct || 0)}</div></div>
            <div className="card card-pad"><div className="uc dim">Max Drawdown</div><div className="mono mt neg">{$fmt.signedUsd(profit.max_drawdown_abs || 0)}</div></div>
            <div className="card card-pad"><div className="uc dim">Best Trade</div><div className="mono mt pos">{$fmt.pct(profit.max_profit_pct || 0)}</div></div>
            <div className="card card-pad"><div className="uc dim">Worst Trade</div><div className="mono mt neg">{$fmt.pct(profit.max_loss_pct || 0)}</div></div>
            <div className="card card-pad"><div className="uc dim">Avg Hold</div><div className="mono mt">{(profit.avg_hold_bars || 0).toFixed(1)} bars</div></div>
            <div className="card card-pad"><div className="uc dim">Best Pair</div><div className="mono mt">{profit.best_pair || "—"}</div></div>
            <div className="card card-pad"><div className="uc dim">Worst Pair</div><div className="mono mt">{profit.worst_pair || "—"}</div></div>
          </div>
        )}
        {profitAll && <KVTable data={profitAll} title="Profit by direction"/>}
      </>}

      {/* Stats tab — exit reasons, per-pair, entry/exit tags */}
      {tab === "stats" && <>
        {stats && stats.exit_reasons && <KVTable data={stats.exit_reasons} title="Exit reason breakdown"/>}
        {perf && (
          <div className="card mb"><div className="card-head"><div className="card-title">Per-pair performance</div></div>
            <table className="tbl"><thead><tr><th>Pair</th><th className="r">Trades</th><th className="r">Win%</th><th className="r">Avg PnL%</th><th className="r">Total PnL</th></tr></thead>
              <tbody>{(Array.isArray(perf) ? perf : []).map((r,i) => (
                <tr key={i}><td className="mono">{r.symbol || r.pair || "—"}</td><td className="r mono">{r.count || r.trade_count || 0}</td><td className="r mono">{$fmt.pct((r.win_rate || 0)*100)}</td><td className="r mono">{$fmt.pct(r.avg_pnl_pct || r.avg_profit || 0)}</td><td className={"r mono " + ((r.total_pnl||0)>=0?"pos":"neg")}>{$fmt.signedUsd(r.total_pnl || r.profit || 0)}</td></tr>
              ))}{(!perf || (Array.isArray(perf) && perf.length===0)) && <tr><td colSpan={5} className="dim" style={{padding:20,textAlign:"center"}}>No data</td></tr>}</tbody>
            </table></div>
        )}
        {entries && <KVTable data={entries} title="Entry tag performance"/>}
        {exits && <KVTable data={exits} title="Exit reason performance"/>}
        {mixTags && <KVTable data={mixTags} title="Entry × Exit combos"/>}
      </>}

      {/* PnL Periods tab */}
      {tab === "pnl" && <>
        {[{d:daily,t:"Daily PnL (30d)"},{d:weekly,t:"Weekly PnL (12w)"},{d:monthly,t:"Monthly PnL (12m)"}].map(({d,t}) => d && d.data ? (
          <div key={t} className="card mb"><div className="card-head"><div className="card-title">{t}</div></div>
            <table className="tbl"><thead><tr><th>Period</th><th className="r">PnL</th><th className="r">Trades</th></tr></thead>
              <tbody>{d.data.map((r,i) => <tr key={i}><td className="mono">{r.date || r.period || r.week || r.month || "—"}</td><td className={"r mono " + ((r.pnl||r.profit||0)>=0?"pos":"neg")}>{$fmt.signedUsd(r.pnl || r.profit || 0)}</td><td className="r mono">{r.trades || r.count || 0}</td></tr>)}
              {d.data.length===0 && <tr><td colSpan={3} className="dim" style={{padding:20,textAlign:"center"}}>No data</td></tr>}</tbody>
            </table></div>
        ) : null)}
        {pnlDecomp && !pnlDecomp.error && <KVTable data={pnlDecomp} title="PnL Decomposition (alpha · fees · slippage · funding)"/>}
        {pnlDecomp && pnlDecomp.error && <div className="card card-pad dim">PnL decomposition requires PostgreSQL.</div>}
      </>}

      {/* Regime tab */}
      {tab === "regime" && <>
        {!regime ? <Loading/> : regime.error ? <div className="card card-pad dim">Regime timeline requires PostgreSQL.</div> : (
          <div className="card"><div className="card-head"><div className="card-title">Regime timeline ({regime.days || 90}d)</div></div>
            <table className="tbl"><thead><tr><th>Timestamp</th><th>State</th><th className="r">Long mult</th><th className="r">Short mult</th></tr></thead>
              <tbody>{(regime.rows || []).map((r,i) => {
                const stateColor = r.state === "A" ? "pos" : r.state === "B" ? "info" : r.state === "C" ? "warn" : r.state === "D" ? "neg" : "";
                return <tr key={i}><td className="mono dim" style={{fontSize:12}}>{r.ts || "—"}</td><td><span className={"chip " + stateColor}>{r.state}</span></td><td className="r mono">{r.long_mult ?? "—"}</td><td className="r mono">{r.short_mult ?? "—"}</td></tr>;
              })}{(regime.rows||[]).length === 0 && <tr><td colSpan={4} className="dim" style={{padding:20,textAlign:"center"}}>No regime data</td></tr>}</tbody>
            </table></div>
        )}
      </>}

      {/* Execution quality tab */}
      {tab === "execution" && <>
        {!execQual ? <Loading/> : execQual.error ? <div className="card card-pad dim">Execution quality requires PostgreSQL.</div> : <>
          {execQual.summary && (
            <div className="grid g3 mb">
              <div className="card card-pad"><div className="uc dim">Avg Slippage</div><div className="mono mt">{(execQual.summary.avg_slippage_bp || 0).toFixed(2)} bp</div></div>
              <div className="card card-pad"><div className="uc dim">Total Fills</div><div className="mono mt">{execQual.summary.total_fills || 0}</div></div>
              <div className="card card-pad"><div className="uc dim">Period</div><div className="mono mt">{execQual.period_days || 30}d</div></div>
            </div>
          )}
          <div className="card"><div className="card-head"><div className="card-title">Execution details</div></div>
            <table className="tbl"><thead><tr><th>Date</th><th>Symbol</th><th className="r">Slip (bp)</th><th className="r">Latency (ms)</th><th className="r">Fee err (bp)</th><th className="r">Fills</th></tr></thead>
              <tbody>{(execQual.rows || []).map((r,i) => <tr key={i}><td className="mono dim" style={{fontSize:12}}>{r.fill_date || "—"}</td><td className="mono">{r.symbol || "—"}</td><td className="r mono">{(r.avg_slippage_bp||0).toFixed(2)}</td><td className="r mono">{(r.avg_latency_ms||0).toFixed(0)}</td><td className="r mono">{(r.avg_fee_error_bp||0).toFixed(2)}</td><td className="r mono">{r.n_fills||0}</td></tr>)}
              {(execQual.rows||[]).length===0 && <tr><td colSpan={6} className="dim" style={{padding:20,textAlign:"center"}}>No execution data</td></tr>}</tbody>
            </table></div>
        </>}
      </>}

      {/* Logs tab */}
      {tab === "logs" && <>
        <div className="flex gap-sm mb center">
          <div className="seg">{["ALL","INFO","WARN","ERROR","DEBUG"].map(l => <button key={l} className={logLevel===l?"on":""} onClick={() => { setLogLevel(l); setLogs(null); }}>{l}</button>)}</div>
          <button className="btn sm" onClick={() => setLogs(null)}>Refresh</button>
        </div>
        {!logs ? <Loading/> : (
          <div className="card"><div className="term" style={{padding:"12px 18px",maxHeight:600,overflowY:"auto",fontSize:12}}>
            {(logs.logs || []).map((l,i) => {
              const lvlCls = l.level === "ERROR" ? "neg" : l.level === "WARN" || l.level === "WARNING" ? "warn" : "dim";
              return <div key={i} style={{padding:"3px 0",borderBottom:"1px solid var(--line)"}}><span className="dim" style={{marginRight:8}}>{l.ts ? new Date(l.ts*1000).toISOString().slice(11,19) : "—"}</span><span className={lvlCls} style={{marginRight:8,fontWeight:600}}>{l.level}</span><span>{l.message}</span></div>;
            })}
            {(logs.logs||[]).length === 0 && <div className="dim" style={{padding:20,textAlign:"center"}}>No log entries.</div>}
          </div></div>
        )}
      </>}

      {/* Locks tab */}
      {tab === "locks" && <>
        <div className="card mb">
          <div className="card-head"><div className="card-title">Active pair locks</div></div>
          {!locks ? <Loading/> : <>
            <table className="tbl"><thead><tr><th>Pair</th><th>Side</th><th>Until</th><th>Reason</th><th className="r">Actions</th></tr></thead>
              <tbody>{(locks.locks || []).map((l,i) => (
                <tr key={i}><td className="mono" style={{fontWeight:500}}>{l.pair}</td><td className="mono">{l.side || "both"}</td><td className="mono dim">{l.locked_until || "—"}</td><td className="dim">{l.reason || "—"}</td>
                  <td className="r"><button className="btn sm ghost" onClick={async () => {
                    const ok = await confirm({ title: "Remove lock — " + l.pair, scope: s.display_name || s.id, description: "Delete this pair lock and resume trading " + l.pair, severity: "low", confirmLabel: "Remove" });
                    if (ok) apiFetch("/api/v1/strategies/" + s.id + "/locks/" + l.id, { method: "DELETE" }).then(() => { setLocks(null); }).catch(e => alert(e.message));
                  }}>Remove</button></td></tr>
              ))}{(locks.locks||[]).length === 0 && <tr><td colSpan={5} className="dim" style={{padding:20,textAlign:"center"}}>No active locks</td></tr>}</tbody>
            </table>
          </>}
        </div>
        <div className="card card-pad">
          <div className="card-title mb">Add lock</div>
          <div className="grid g3" style={{gap:8}}>
            <div><div className="uc dim mb">Pair</div><input className="input" style={{width:"100%"}} value={lockPair} onChange={e => setLockPair(e.target.value)} placeholder="BTCUSDT"/></div>
            <div><div className="uc dim mb">Until (ISO)</div><input className="input" style={{width:"100%"}} value={lockUntil} onChange={e => setLockUntil(e.target.value)} placeholder="2026-12-31T23:59:59Z"/></div>
            <div><div className="uc dim mb">Reason</div><input className="input" style={{width:"100%"}} value={lockReason} onChange={e => setLockReason(e.target.value)} placeholder="manual"/></div>
          </div>
          <button className="btn mt" disabled={!lockPair || !lockUntil} onClick={() => {
            apiFetch("/api/v1/strategies/" + s.id + "/locks", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({pair:lockPair,until:lockUntil,reason:lockReason||"manual"}) })
            .then(() => { setLocks(null); setLockPair(""); setLockUntil(""); setLockReason(""); }).catch(e => alert(e.message));
          }}>Add lock</button>
        </div>
      </>}

      {/* Commands tab */}
      {tab === "commands" && <>
        {!cmdHistory ? <Loading/> : cmdHistory.error ? <div className="card card-pad dim">Command history requires PostgreSQL.</div> : (
          <div className="card"><div className="card-head"><div className="card-title">Command history</div></div>
            <table className="tbl"><thead><tr><th>Action</th><th>State</th><th>Payload</th><th>Created</th><th>Processed</th><th>Result</th></tr></thead>
              <tbody>{(cmdHistory.commands || []).map((c,i) => (
                <tr key={i}><td className="mono" style={{fontWeight:500}}>{c.action}</td>
                  <td><span className={"chip " + (c.state==="COMPLETED"?"pos":c.state==="FAILED"?"neg":c.state==="PENDING"?"warn":"")}>{c.state}</span></td>
                  <td className="mono dim" style={{fontSize:11,maxWidth:200,overflow:"hidden",textOverflow:"ellipsis"}}>{typeof c.payload === "object" ? JSON.stringify(c.payload) : c.payload || "—"}</td>
                  <td className="mono dim" style={{fontSize:11}}>{c.created_ts || "—"}</td>
                  <td className="mono dim" style={{fontSize:11}}>{c.processed_ts || "—"}</td>
                  <td className="mono dim" style={{fontSize:11,maxWidth:200,overflow:"hidden",textOverflow:"ellipsis"}}>{c.result_msg || "—"}</td></tr>
              ))}{(cmdHistory.commands||[]).length === 0 && <tr><td colSpan={6} className="dim" style={{padding:20,textAlign:"center"}}>No commands</td></tr>}</tbody>
            </table></div>
        )}
      </>}

      {/* Metadata tab */}
      {tab === "meta" && <>
        {count && (
          <div className="grid g4 mb">
            <div className="card card-pad"><div className="uc dim">Open count</div><div className="mono mt">{count.current || 0}</div></div>
            <div className="card card-pad"><div className="uc dim">Max long</div><div className="mono mt">{count.max_long ?? "—"}</div></div>
            <div className="card card-pad"><div className="uc dim">Max short</div><div className="mono mt">{count.max_short ?? "—"}</div></div>
            <div className="card card-pad"><div className="uc dim">Max total</div><div className="mono mt">{count.max_total ?? "—"}</div></div>
          </div>
        )}
        {balance && <KVTable data={balance} title="Balance"/>}
        {stratHealth && <KVTable data={stratHealth} title="Strategy health"/>}
        {metadata && (
          <div className="card"><div className="card-head"><div className="card-title">All metadata keys</div></div>
            <table className="tbl"><thead><tr><th>Key</th><th>Value</th><th>Updated</th></tr></thead>
              <tbody>{Object.entries(metadata).map(([k,v]) => (
                <tr key={k}><td className="mono" style={{fontWeight:500}}>{k}</td><td className="mono">{typeof v === "object" ? (v.value ?? JSON.stringify(v)) : String(v)}</td><td className="mono dim" style={{fontSize:11}}>{typeof v === "object" && v.updated_at ? $fmt.ago(v.updated_at * 1000) : "—"}</td></tr>
              ))}{Object.keys(metadata).length === 0 && <tr><td colSpan={3} className="dim" style={{padding:20,textAlign:"center"}}>No metadata</td></tr>}</tbody>
            </table></div>
        )}
      </>}
    </div>
  );
}

// ─── Health Screen ───────────────────────────────────────────────────────
function HealthScreen() {
  const [health, setHealth] = useState(NTData.health);
  const [refreshing, setRefreshing] = useState(false);
  const confirm = useConfirm();

  useEffect(() => {
    apiFetch("/api/v1/admin/health").then(r => r.json()).then(d => { NTData.health = d; setHealth(d); }).catch(() => {});
  }, []);

  const components = health.components || {};
  const items = Object.entries(components);

  return (
    <div>
      <div className="flex between center mb">
        <div>
          <div className="display" style={{fontSize:26,letterSpacing:"-0.02em",fontWeight:500}}>Health</div>
          <div className="dim" style={{fontSize:13}}>{items.length} components · status: {health.status || "unknown"}</div>
        </div>
        <button className="btn" onClick={() => {
          setRefreshing(true);
          apiFetch("/api/v1/admin/health").then(r => r.json()).then(d => { NTData.health = d; setHealth(d); setRefreshing(false); }).catch(() => setRefreshing(false));
        }} disabled={refreshing}>{refreshing ? "Refreshing…" : "Refresh"}</button>
      </div>

      <div className="card">
        <table className="tbl">
          <thead><tr><th>Component</th><th>Status</th><th>Detail</th></tr></thead>
          <tbody>
            {items.map(([name, info]) => {
              const ok = info.ok !== false && info.status !== "down";
              return (
                <tr key={name}>
                  <td className="mono" style={{fontWeight:500}}>{name}</td>
                  <td data-label="Status">
                    {ok ? <span className="chip pos"><span className="dot pos pulse"></span>OK</span> :
                           <span className="chip neg"><span className="dot neg"></span>FAIL</span>}
                  </td>
                  <td data-label="Detail" className="mono dim" style={{fontSize:12,maxWidth:400,overflow:"hidden",textOverflow:"ellipsis"}}>
                    {info.reason || info.detail || (typeof info === "string" ? info : JSON.stringify(info).slice(0, 120))}
                  </td>
                </tr>
              );
            })}
            {items.length === 0 && (
              <tr><td colSpan={3} className="dim" style={{padding:30,textAlign:"center"}}>Health data loading…</td></tr>
            )}
          </tbody>
        </table>
      </div>

      {/* System info */}
      <div className="card mt-lg card-pad">
        <div className="card-title mb">System</div>
        <div className="grid g3" style={{gap:8}}>
          <div><div className="uc dim">Manager uptime</div><div className="mono">{health.uptime_s ? Math.floor(health.uptime_s / 3600) + "h " + Math.floor((health.uptime_s % 3600)/60) + "m" : "—"}</div></div>
          <div><div className="uc dim">SSE clients</div><div className="mono">{health.sse_clients || 0}</div></div>
          <div><div className="uc dim">Status</div><div className="mono">{health.status || "—"}</div></div>
        </div>
      </div>

      {/* Sysinfo */}
      <HealthSysinfo/>

      {/* Command metrics */}
      <HealthCommandMetrics/>

      {/* Component health (PG) */}
      <HealthComponents/>

      {/* Instrument status (PG) */}
      <HealthInstruments/>

      {/* WS reconnect health */}
      <HealthWsReconnects/>

      {/* Live quotes (PG) */}
      <HealthQuotes/>
    </div>
  );
}

function HealthSysinfo() {
  const [sys, setSys] = useState(null);
  useEffect(() => { apiFetch("/api/v1/sysinfo").then(r => r.json()).then(setSys).catch(() => {}); }, []);
  if (!sys) return null;
  return (
    <div className="card mt-lg card-pad">
      <div className="card-title mb">Host resources</div>
      <div className="grid g3" style={{gap:8}}>
        <div><div className="uc dim">CPU</div><div className="mono">{sys.cpu_pct != null ? sys.cpu_pct.toFixed(1) + "%" : "N/A"}</div></div>
        <div><div className="uc dim">RAM</div><div className="mono">{sys.ram_pct != null ? sys.ram_pct.toFixed(1) + "%" : "N/A"}</div></div>
        {sys.note && <div><div className="uc dim">Note</div><div className="mono dim">{sys.note}</div></div>}
      </div>
    </div>
  );
}

function HealthCommandMetrics() {
  const [m, setM] = useState(null);
  useEffect(() => { apiFetch("/api/v1/admin/command_metrics").then(r => r.json()).then(setM).catch(() => {}); }, []);
  if (!m) return null;
  return (
    <div className="card mt-lg card-pad">
      <div className="card-title mb">Command reaper metrics</div>
      <div className="grid g3" style={{gap:8}}>
        {Object.entries(m).map(([k,v]) => (
          <div key={k}><div className="uc dim">{k.replace(/_/g," ")}</div><div className="mono">{typeof v === "object" ? JSON.stringify(v) : String(v ?? "—")}</div></div>
        ))}
      </div>
    </div>
  );
}

function HealthComponents() {
  const [data, setData] = useState(null);
  useEffect(() => { apiFetch("/api/v1/component-health").then(r => r.json()).then(setData).catch(() => {}); }, []);
  if (!data || !data.components || data.components.length === 0) return null;
  const sevMap = { green: "pos", yellow: "warn", red: "neg", blue: "info", grey: "dim" };
  return (
    <div className="card mt-lg">
      <div className="card-head"><div className="card-title">Component health (NT core)</div></div>
      <table className="tbl"><thead><tr><th>Component</th><th>Type</th><th>State</th><th>Trader</th></tr></thead>
        <tbody>{data.components.map((c,i) => (
          <tr key={i}><td className="mono" style={{fontWeight:500}}>{c.component_id || "—"}</td><td className="mono dim">{c.component_type || "—"}</td>
            <td><span className={"chip " + (sevMap[c.severity]||"")}>{c.state}</span></td><td className="mono dim">{c.trader_id || "—"}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function HealthInstruments() {
  const [data, setData] = useState(null);
  useEffect(() => { apiFetch("/api/v1/instrument-status").then(r => r.json()).then(setData).catch(() => {}); }, []);
  if (!data || !data.events || data.events.length === 0) return null;
  return (
    <div className="card mt-lg">
      <div className="card-head"><div className="card-title">Instrument status events</div></div>
      <table className="tbl"><thead><tr><th>Instrument</th><th>Status</th><th>Time</th></tr></thead>
        <tbody>{data.events.map((e,i) => (
          <tr key={i}><td className="mono">{e.instrument_id || "—"}</td><td className="mono">{e.status || e.action || "—"}</td><td className="mono dim" style={{fontSize:11}}>{e.created_at || "—"}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function HealthQuotes() {
  const [data, setData] = useState(null);
  useEffect(() => { apiFetch("/api/v1/quotes").then(r => r.json()).then(setData).catch(() => {}); }, []);
  if (!data || !data.quotes || data.quotes.length === 0) return null;
  return (
    <div className="card mt-lg">
      <div className="card-head"><div className="card-title">Live quotes</div></div>
      <table className="tbl"><thead><tr><th>Instrument</th><th className="r">Bid</th><th className="r">Ask</th><th className="r">Spread (bp)</th><th>Updated</th></tr></thead>
        <tbody>{data.quotes.map((q,i) => (
          <tr key={i}><td className="mono" style={{fontWeight:500}}>{q.instrument_id || "—"}</td>
            <td className="r mono tnum">{q.bid_price != null ? Number(q.bid_price).toFixed(q.bid_price < 1 ? 6 : 2) : "—"}</td>
            <td className="r mono tnum">{q.ask_price != null ? Number(q.ask_price).toFixed(q.ask_price < 1 ? 6 : 2) : "—"}</td>
            <td className="r mono">{q.spread_bps != null ? q.spread_bps.toFixed(2) : "—"}</td>
            <td className="mono dim" style={{fontSize:11}}>{q.updated_at || "—"}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function HealthWsReconnects() {
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setVersion(v => v + 1), 1500);
    return () => clearInterval(id);
  }, []);
  const rows = Object.values(NTData._wsHealthByComponent || {});
  if (!rows.length) return null;

  return (
    <div className="card mt-lg">
      <div className="card-head"><div className="card-title">WS reconnect health</div></div>
      <table className="tbl">
        <thead><tr><th>Component</th><th>Status</th><th>Severity</th><th>Duration</th><th>Window</th></tr></thead>
        <tbody>{rows.map((row, i) => (
          <tr key={String(row.component_id || i) + String(version)}>
            <td className="mono" style={{fontWeight:500}}>{row.component_id || "—"}</td>
            <td className="mono">{row.status || "—"}</td>
            <td className="mono">{row.severity || "—"}</td>
            <td className="mono">{row.reconnecting_for_secs != null ? String(row.reconnecting_for_secs) + "s" : "—"}</td>
            <td className="mono">
              {row.reconnect_count_window != null ? String(row.reconnect_count_window) : "—"}
              {row.window_secs != null ? "/" + String(row.window_secs) + "s" : ""}
            </td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

// ─── Audit Screen ────────────────────────────────────────────────────────
function AuditScreen() {
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch("/api/v1/audit?limit=100").then(r => r.json()).then(d => {
      if (Array.isArray(d)) setLogs(d);
      setLoading(false);
    }).catch(() => setLoading(false));
  }, []);

  if (loading) return <Loading/>;

  return (
    <div>
      <div className="display mb" style={{fontSize:26,letterSpacing:"-0.02em",fontWeight:500}}>Audit trail</div>
      <div className="card">
        <table className="tbl">
          <thead><tr><th>Time</th><th>Source</th><th>Action</th><th>Detail</th></tr></thead>
          <tbody>
            {logs.map((l, i) => (
              <tr key={i}>
                <td className="mono dim" style={{fontSize:12}}>{l.timestamp ? $fmt.ago(new Date(l.timestamp).getTime()) : "—"}</td>
                <td data-label="Source"><span className="chip">{l.source || l.strategy_id || "system"}</span></td>
                <td data-label="Action" className="mono" style={{fontWeight:500}}>{l.action || l.event_type || "—"}</td>
                <td data-label="Detail" className="mono dim" style={{fontSize:12,maxWidth:400,overflow:"hidden",textOverflow:"ellipsis"}}>
                  {l.detail || l.message || (l.payload ? JSON.stringify(l.payload).slice(0,120) : "—")}
                </td>
              </tr>
            ))}
            {logs.length === 0 && (
              <tr><td colSpan={4} className="dim" style={{padding:30,textAlign:"center"}}>No audit entries.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ─── Data Pipeline Screen ────────────────────────────────────────────────
function DataScreen() {
  const [metrics, setMetrics] = useState({});
  useEffect(() => {
    apiFetch("/api/v1/admin/upnl_stream_metrics").then(r => r.json()).then(setMetrics).catch(() => {});
  }, []);

  return (
    <div>
      <div className="display mb" style={{fontSize:26,letterSpacing:"-0.02em",fontWeight:500}}>Data pipeline</div>
      <div className="grid g3 mb">
        <div className="card card-pad">
          <div className="uc dim">uPnL stream</div>
          <div className="mono mt">{metrics.upnl ? "received: " + metrics.upnl.received + " · flushed: " + metrics.upnl.flushed : "—"}</div>
        </div>
        <div className="card card-pad">
          <div className="uc dim">Event stream</div>
          <div className="mono mt">{metrics.event_stream_metrics ? "received: " + metrics.event_stream_metrics.received + " · broadcast: " + metrics.event_stream_metrics.broadcast : "—"}</div>
        </div>
        <div className="card card-pad">
          <div className="uc dim">PG subscriber</div>
          <div className="mono mt">{metrics.pg_health ? (metrics.pg_health.connected ? "Connected" : "Disconnected") : "—"}</div>
        </div>
      </div>

      {/* Portfolio stats */}
      <DataPortfolioStats/>

      {/* AL-P3-DATA-003: Live trade tape */}
      <DataTradeTape/>

      {/* Component state transitions */}
      <DataComponentState/>
    </div>
  );
}

function DataTradeTape() {
  var tape = NTData._tradeTape || {};
  var instruments = Object.keys(tape).filter(function(k) { return tape[k] && tape[k].length > 0; });
  if (instruments.length === 0) return null;
  return (
    <div className="card mb">
      <div className="card-head"><div className="card-title">Live trade tape</div></div>
      <div style={{overflowX:"auto"}}>
        {instruments.map(function(iid) {
          var trades = tape[iid] || [];
          var sym = iid.split(".")[0];
          return (
            <div key={iid} style={{marginBottom:12}}>
              <div className="mono dim" style={{fontSize:11,padding:"4px 14px",borderBottom:"1px solid var(--line)"}}>{sym}</div>
              <table className="row-tbl">
                <thead><tr><th className="r">Price</th><th className="r">Qty</th><th>Side</th><th className="r">Time</th></tr></thead>
                <tbody>
                  {trades.slice(0, 20).map(function(t, i) {
                    var side = String(t.side || "").toUpperCase();
                    var isBuy = side === "BUY" || side === "BUYER";
                    return (
                      <tr key={i}>
                        <td className={"r mono tnum " + (isBuy ? "pos" : "neg")} style={{fontSize:12}}>{$fmt.px(t.px)}</td>
                        <td className="r mono tnum dim" style={{fontSize:12}}>{t.qty != null ? Number(t.qty).toFixed(4) : "—"}</td>
                        <td className={"mono " + (isBuy ? "pos" : "neg")} style={{fontSize:11}}>{isBuy ? "▲ buy" : "▼ sell"}</td>
                        <td className="r mono dim" style={{fontSize:11}}>{t.ts ? $fmt.ago(t.ts) : "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function DataPortfolioStats() {
  const [data, setData] = useState(null);
  useEffect(() => { apiFetch("/api/v1/stats").then(r => r.json()).then(setData).catch(() => {}); }, []);
  if (!data || !data.strategies || Object.keys(data.strategies).length === 0) return null;
  return (
    <div className="card mb">
      <div className="card-head"><div className="card-title">Portfolio statistics</div></div>
      <div style={{padding:18}}>
        {Object.entries(data.strategies).map(([sid, stats]) => (
          <div key={sid} className="mb" style={{borderBottom:"1px solid var(--line)",paddingBottom:12}}>
            <div className="mono" style={{fontWeight:600,marginBottom:8}}>{sid}</div>
            {stats.returns_stats && Object.keys(stats.returns_stats).length > 0 && (
              <div className="mb"><div className="uc dim mb">Returns</div>
                <div className="grid g3" style={{gap:6}}>
                  {Object.entries(stats.returns_stats).map(([k,v]) => (
                    <div key={k}><div className="dim" style={{fontSize:11}}>{k}</div><div className="mono" style={{fontSize:12}}>{v.value != null ? Number(v.value).toFixed(4) : "—"}</div></div>
                  ))}
                </div>
              </div>
            )}
            {stats.pnl_stats && Object.keys(stats.pnl_stats).length > 0 && (
              <div><div className="uc dim mb">PnL</div>
                <div className="grid g3" style={{gap:6}}>
                  {Object.entries(stats.pnl_stats).map(([k,v]) => (
                    <div key={k}><div className="dim" style={{fontSize:11}}>{k}</div><div className="mono" style={{fontSize:12}}>{v.value != null ? $fmt.usd(v.value) : "—"}</div></div>
                  ))}
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function DataComponentState() {
  const [data, setData] = useState(null);
  useEffect(() => { apiFetch("/api/v1/component-state").then(r => r.json()).then(setData).catch(() => {}); }, []);
  if (!data || !data.transitions || data.transitions.length === 0) return null;
  return (
    <div className="card">
      <div className="card-head"><div className="card-title">Component state transitions</div></div>
      <table className="tbl"><thead><tr><th>Component</th><th>Type</th><th>State</th><th>Trader</th><th>Time</th></tr></thead>
        <tbody>{data.transitions.slice(0, 50).map((t,i) => (
          <tr key={i}><td className="mono" style={{fontWeight:500}}>{t.component_id||"—"}</td><td className="mono dim">{t.component_type||"—"}</td>
            <td><span className={"chip " + (t.state==="RUNNING"?"pos":t.state==="FAULTED"?"neg":t.state==="DEGRADED"?"warn":"info")}>{t.state}</span></td>
            <td className="mono dim">{t.trader_id||"—"}</td><td className="mono dim" style={{fontSize:11}}>{t.created_at||"—"}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}

// ─── Config & Risk Screen ────────────────────────────────────────────────
function _riskChipClass(state) {
  const s = String(state || "").toUpperCase();
  if (s === "ACTIVE") return "pos";
  if (s === "REDUCING") return "warn";
  if (s === "HALTED") return "neg";
  return "dim";
}

function ConfigScreen() {
  const [riskStatus, setRiskStatus] = useState({ overall_state: "UNKNOWN", strategies: [] });
  const confirm = useConfirm();

  const refreshRiskStatus = () => {
    apiFetch("/api/v1/risk-status")
      .then(r => r.json())
      .then(setRiskStatus)
      .catch(() => {});
  };

  useEffect(() => {
    refreshRiskStatus();
    const timer = setInterval(refreshRiskStatus, 5000);
    return () => clearInterval(timer);
  }, []);

  const setRiskState = async (strategyId, targetState) => {
    const ok = await confirm({
      title: "Set risk state — " + strategyId,
      scope: strategyId,
      description: "Transition RiskEngine state to " + targetState + ".",
      effects: targetState === "HALTED"
        ? ["All new orders denied","Only manual recovery should resume trading"]
        : targetState === "REDUCING"
          ? ["Position-increasing orders denied","Reduce-only and cancels remain allowed"]
          : ["Normal trading permissions restored","New entries permitted"],
      severity: targetState === "HALTED" ? "high" : "med",
      confirmLabel: "Set " + targetState,
    });
    if (!ok) return;
    apiFetch("/api/v1/risk/set-state", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ strategy_id: strategyId, state: targetState }),
    })
      .then(() => {
        setTimeout(() => {
          refreshRiskStatus();
          fetchAllData();
        }, 500);
      })
      .catch(e => alert(e.message || "Risk state change failed"));
  };

  return (
    <div>
      <div className="display mb" style={{fontSize:26,letterSpacing:"-0.02em",fontWeight:500}}>Config & risk</div>
      {riskStatus && (
        <div className="card mb">
          <div className="card-head"><div className="card-title">Risk status</div></div>
          <div style={{padding:18}}>
            <div className="flex center gap-sm mb">
              <div className="uc dim">Overall state</div>
              <span className={"chip " + _riskChipClass(riskStatus.overall_state)}>
                {String(riskStatus.overall_state || "UNKNOWN").toUpperCase()}
              </span>
            </div>
            <table className="tbl">
              <thead>
                <tr>
                  <th>Strategy</th>
                  <th>State</th>
                  <th className="r">Drawdown</th>
                  <th className="r">Equity</th>
                  <th>Updated</th>
                  <th>Controls</th>
                </tr>
              </thead>
              <tbody>
                {(riskStatus.strategies || []).map((row, idx) => (
                  <tr key={idx}>
                    <td className="mono">{row.strategy_id || "—"}</td>
                    <td>
                      <span className={"chip " + _riskChipClass(row.trading_state)}>
                        {String(row.trading_state || "UNKNOWN").toUpperCase()}
                      </span>
                    </td>
                    <td className="r mono">{row.drawdown_pct != null ? Number(row.drawdown_pct).toFixed(2) + "%" : "—"}</td>
                    <td className="r mono">{row.equity != null ? $fmt.usd(row.equity, 0) : "—"}</td>
                    <td className="mono dim" style={{fontSize:11}}>
                      {row.updated_at ? new Date(Number(row.updated_at) * 1000).toLocaleString() : "—"}
                    </td>
                    <td>
                      <div className="flex gap-sm" style={{flexWrap:"wrap"}}>
                        <button className="btn sm" onClick={() => setRiskState(row.strategy_id, "ACTIVE")}>Active</button>
                        <button className="btn sm" onClick={() => setRiskState(row.strategy_id, "REDUCING")}>Reducing</button>
                        <button className="btn sm danger" onClick={() => setRiskState(row.strategy_id, "HALTED")}>Halted</button>
                      </div>
                    </td>
                  </tr>
                ))}
                {(!riskStatus.strategies || riskStatus.strategies.length === 0) && (
                  <tr><td colSpan="6" className="dim">No risk state rows yet.</td></tr>
                )}
              </tbody>
            </table>
            <div className="dim mt" style={{fontSize:12}}>
              Active = normal trading · Reducing = close-only · Halted = deny new orders
            </div>
          </div>
        </div>
      )}

      {/* Per-strategy config viewer */}
      <div className="card mb">
        <div className="card-head"><div className="card-title">Strategy configs</div></div>
        <div style={{padding:18}}>
          {NTData.strategies.map(s => (
            <div key={s.id} className="mb" style={{borderBottom:"1px solid var(--line)",paddingBottom:12}}>
              <div className="mono" style={{fontWeight:600,marginBottom:6}}>{s.display_name || s.id}</div>
              <div className="flex gap-sm">
                <button className="btn sm" onClick={() => {
                  apiFetch("/api/v1/strategies/" + s.id + "/show_config").then(r => r.json()).then(d => {
                    alert(JSON.stringify(d, null, 2));
                  }).catch(e => alert("Error: " + e.message));
                }}>View config</button>
                <button className="btn sm" onClick={() => {
                  apiFetch("/api/v1/strategies/" + s.id + "/reload_config", { method: "POST" }).then(() => {
                    alert("Config reload command sent");
                  }).catch(e => alert("Error: " + e.message));
                }}>Reload config</button>
              </div>
            </div>
          ))}
          {NTData.strategies.length === 0 && <div className="dim">No strategies registered.</div>}
        </div>
      </div>

      {/* Strategy comparison */}
      <ConfigComparison/>

      {/* Risk rejections */}
      <ConfigRejections/>

      {/* Funding rates */}
      <ConfigFunding/>

      {/* Account state */}
      <ConfigAccountState/>

      {/* Adapter config (AL-P3-ADPT-001) */}
      <ConfigAdapter/>
    </div>
  );
}

function ConfigComparison() {
  const [data, setData] = useState(null);
  useEffect(() => { apiFetch("/api/v1/comparison").then(r => r.json()).then(setData).catch(() => {}); }, []);
  if (!data || !Array.isArray(data) || data.length === 0) return null;
  return (
    <div className="card mb">
      <div className="card-head"><div className="card-title">Strategy comparison</div></div>
      <table className="tbl"><thead><tr><th>Strategy</th><th>Status</th><th className="r">Trades</th><th className="r">Win%</th><th className="r">Avg PnL%</th><th className="r">Sharpe</th><th className="r">Equity</th><th className="r">DD%</th></tr></thead>
        <tbody>{data.map(s => (
          <tr key={s.strategy_id}><td><div className="mono" style={{fontSize:11}}>{s.strategy_id}</div><div style={{fontWeight:500}}>{s.display_name}</div></td>
            <td><span className={"chip " + (s.status==="running"?"pos":s.status==="stopped"?"neg":"dim")}>{(s.status||"—").toUpperCase().slice(0,4)}</span></td>
            <td className="r mono">{s.trade_count||0}</td><td className="r mono">{$fmt.pct((s.win_rate||0)*100)}</td>
            <td className={"r mono " + ((s.avg_pnl||0)>=0?"pos":"neg")}>{$fmt.pct(s.avg_pnl||0)}</td>
            <td className={"r mono " + ((s.sharpe||0)>=1?"pos":(s.sharpe||0)<0?"neg":"")}>{(s.sharpe||0).toFixed(3)}</td>
            <td className="r mono tnum">{s.equity != null ? $fmt.usd(s.equity,0) : "—"}</td>
            <td className="r mono neg">{s.drawdown_pct != null ? s.drawdown_pct.toFixed(2) + "%" : "—"}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function ConfigRejections() {
  const [data, setData] = useState(null);
  useEffect(() => { apiFetch("/api/v1/risk/rejections").then(r => r.json()).then(setData).catch(() => {}); }, []);
  if (!data || !data.rejections || data.rejections.length === 0) return null;
  return (
    <div className="card mb">
      <div className="card-head"><div className="card-title">Order rejections</div></div>
      <table className="tbl"><thead><tr><th>Type</th><th>Strategy</th><th>Instrument</th><th>Side</th><th>Reason</th><th>Time</th></tr></thead>
        <tbody>{data.rejections.map((r,i) => (
          <tr key={i}><td><span className="chip neg">{r.event_type}</span></td><td className="mono dim">{r.strategy_id||"—"}</td><td className="mono">{r.instrument_id||"—"}</td>
            <td className="mono">{r.side||"—"}</td><td className="mono dim" style={{fontSize:11,maxWidth:300,overflow:"hidden",textOverflow:"ellipsis"}}>{r.reason||"—"}</td>
            <td className="mono dim" style={{fontSize:11}}>{r.created_at||"—"}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function ConfigFunding() {
  const [data, setData] = useState(null);
  useEffect(() => { apiFetch("/api/v1/risk/funding").then(r => r.json()).then(setData).catch(() => {}); }, []);
  if (!data) return null;
  return (
    <div className="card mb">
      <div className="card-head"><div className="card-title">Funding adjustments ({data.days||30}d)</div></div>
      {data.totals && data.totals.length > 0 && (
        <div style={{padding:18}}>
          <div className="grid g3 mb" style={{gap:8}}>
            {data.totals.map((t,i) => (
              <div key={i} className="card card-pad" style={{background:"var(--bg-3)"}}>
                <div className="uc dim">{t.strategy_id}</div>
                <div className={"mono mt " + ((t.total_funding||0)>=0?"pos":"neg")}>Funding: {$fmt.signedUsd(t.total_funding||0)}</div>
                <div className="mono dim" style={{fontSize:11}}>Commission: {$fmt.signedUsd(t.total_commission||0)} · {t.event_count||0} events</div>
              </div>
            ))}
          </div>
        </div>
      )}
      {(!data.totals || data.totals.length === 0) && <div className="dim" style={{padding:20,textAlign:"center"}}>No funding data (requires PostgreSQL)</div>}
    </div>
  );
}

function ConfigAccountState() {
  const [data, setData] = useState(null);
  useEffect(() => { apiFetch("/api/v1/account-state").then(r => r.json()).then(setData).catch(() => {}); }, []);
  if (!data || !data.strategies || Object.keys(data.strategies).length === 0) return null;
  return (
    <div className="card mb">
      <div className="card-head"><div className="card-title">Account state</div></div>
      <div style={{padding:18}}>
        {Object.entries(data.strategies).map(([sid, acct]) => (
          <div key={sid} className="mb" style={{borderBottom:"1px solid var(--line)",paddingBottom:12}}>
            <div className="mono" style={{fontWeight:600,marginBottom:6}}>{sid}</div>
            <div className="grid g3" style={{gap:6}}>
              {Object.entries(acct).filter(([k]) => !k.startsWith("_")).map(([k,v]) => (
                <div key={k}><div className="uc dim">{k}</div><div className="mono" style={{fontSize:12}}>{typeof v === "object" ? JSON.stringify(v) : String(v)}</div></div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function ConfigAdapter() {
  const [data, setData] = useState(null);
  useEffect(() => { apiFetch("/api/v1/adapter-config").then(r => r.json()).then(setData).catch(() => {}); }, []);
  if (!data || !data.strategies || Object.keys(data.strategies).length === 0) return null;
  return (
    <div className="card mb">
      <div className="card-head"><div className="card-title">Adapter config</div></div>
      <table className="tbl">
        <thead><tr><th>Strategy</th><th>Account type</th><th>OMS mode</th><th className="r">Rate limit</th></tr></thead>
        <tbody>
          {Object.entries(data.strategies).map(([sid, cfg]) => (
            <tr key={sid}>
              <td className="mono" style={{fontSize:11}}>{sid}</td>
              <td><span className="chip dim">{String(cfg.account_type || "—").toUpperCase()}</span></td>
              <td className="mono dim">{cfg.oms_type || "—"}</td>
              <td className="r mono">{cfg.rate_per_sec != null ? cfg.rate_per_sec + "/s" : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ─── Runbook Screen ──────────────────────────────────────────────────────
const RUNBOOK_CONTENT = {
  "RB-01": { title: "Container restart loop", severity: "high", rto: "< 5 min", symptoms: ["Container exits with non-zero status every <60s","docker ps shows restart count climbing","Health alerts in Telegram every minute"], steps: ["Pull last 200 log lines: docker logs <name> --tail 200","Identify import error / config parse error / missing secret","If secret missing: verify /run/secrets/<name> exists","If config parse: validate YAML with yq eval <file>","Apply fix, rebuild image if needed, then start_stack.sh","Confirm restart count = 0 after 5 minutes"], escalate: "If loop persists after 2 restart fixes, trigger kill-switch for that strategy and page on-call." },
  "RB-02": { title: "Container unhealthy", severity: "high", rto: "< 3 min", symptoms: ["Healthcheck failing but container running","/health endpoint returns non-200","No heartbeat in NautilusUI for >2 min"], steps: ["Check health-monitor feed in dashboard","Inspect container logs for the last heartbeat emit","If stuck event loop: docker restart <name>","Verify PG + Redis reachability from the container","If still failing, fall through to RB-01"], escalate: "If multiple containers go degraded simultaneously, suspect network." },
  "RB-03": { title: "Stuck order (pending > 2h)", severity: "med", rto: "< 10 min", symptoms: ["Order rows in PG with state=PENDING > 2h","Exchange shows no open order at same client_order_id"], steps: ["SELECT * FROM orders WHERE state='PENDING' AND created_at < now() - '2 hour'","Reconcile with exchange via /reconcile endpoint","If exchange never saw it: mark order FAILED, re-queue as retry","If exchange filled silently: mark FILLED, backfill fill row"], escalate: "If reconciliation fails >3 orders, freeze entries for that strategy." },
  "RB-04": { title: "Stale data (OHLCV/funding > 2h)", severity: "med", rto: "< 15 min", symptoms: ["Data freshness card showing red/warn","Strategy skipping signals: marketdata stale"], steps: ["Check at-binance-data-updater container logs","Verify Binance public API reachability","Kick manual fetch: python fetch_ohlcv.py --force","Validate row counts match expected universe size"], escalate: "If CoinGecko + CMC both stale, switch to backup feed (Tier 2)." },
  "RB-05": { title: "Drawdown alert", severity: "high", rto: "< 5 min", symptoms: ["Per-strategy drawdown < -15%","KILL_SWITCH_TRIGGERED fired in Telegram"], steps: ["Do NOT resume immediately. Let 1h cooldown finish","Confirm equity peak is legit (not stale, not 2x initial)","Audit last 20 fills for outlier slippage","If kill looks correct: page for strategy post-mortem","If false trigger (case D drift): correct peak_seeded_at"], escalate: "Do not override the 1h cooldown without second-operator sign-off." },
  "RB-06": { title: "Funding rate spike", severity: "med", rto: "< 10 min", symptoms: ["Funding rate > 0.08% per 8h on any open pair"], steps: ["Identify affected symbol via dashboard Alerts","If S7 C&C: this is the trade — verify rho_ann > threshold","If NOT S7: consider force-exit with /force_exit <sym>","Watch next funding tick to confirm normalized"], escalate: "If spike > 0.5% per 8h, auto force-exit via kill." },
  "RB-07": { title: "Calibration failed", severity: "low", rto: "< 15 min", symptoms: ["TRIGGER_CALIBRATION command no-ops","Calibration metrics missing in last log"], steps: ["Check _force_calibrate flag propagated from command bus","Re-issue calibration via NautilusUI controls","Inspect calibration output file for NaN / sentinel values"], escalate: "If 2 consecutive calibrations fail, pause entries for that strategy." },
  "RB-08": { title: "Circuit breaker active", severity: "high", rto: "< 5 min", symptoms: ["_halted=True in strategy_state","Entries silently rejected"], steps: ["Open Controls for affected strategy","Review trigger: drawdown, kill-switch, operator pause","To resume: /resume via Telegram OR UI resume","Capital truth source must match before resume"], escalate: "Do not resume if equity_peak was reset in last 10min." },
  "RB-09": { title: "Slippage anomaly (> 2%)", severity: "med", rto: "< 20 min", symptoms: ["Fill slippage > 2% vs signal price","Audit row flags slippage_anomaly=true"], steps: ["Open Audit Trail, filter by strategy + last hour","Compare mark price at signal-time vs fill price","If liquidity thin: enable use_post_only=True for pair","If exchange latency: check at-binance-data-updater lag"], escalate: "If anomaly persists across multiple symbols, suspect exchange issue; freeze entries." },
};

function RunbookScreen({ subroute, setRoute }) {
  if (subroute) {
    const rb = RUNBOOK_CONTENT[subroute];
    if (!rb) return <div className="dim">Runbook not found.</div>;
    return (
      <div>
        <div className="flex center gap-sm mb" style={{color:"var(--text-3)",cursor:"pointer"}} onClick={() => setRoute("runbook")}>
          <Icon name="chev-left" size={14}/>
          <span style={{fontSize:13}}>Back to Runbooks</span>
        </div>
        <div className="flex between center mb">
          <div>
            <div className="strat-code">{subroute} · RTO {rb.rto}</div>
            <div className="display" style={{fontSize:28,letterSpacing:"-0.02em",fontWeight:500}}>{rb.title}</div>
          </div>
          <span className={"chip " + (rb.severity === "high" ? "neg" : rb.severity === "med" ? "warn" : "info")}>{rb.severity.toUpperCase()}</span>
        </div>
        <div className="grid g2 mb">
          <div className="card"><div className="card-head"><div className="card-title">Symptoms</div></div><div style={{padding:18}}>{rb.symptoms.map((s,i) => <div key={i} style={{padding:"6px 0",fontSize:13}}>{"· " + s}</div>)}</div></div>
          <div className="card"><div className="card-head"><div className="card-title">Escalate</div></div><div style={{padding:18,fontSize:13}}>{rb.escalate}</div></div>
        </div>
        <div className="card">
          <div className="card-head"><div className="card-title">Steps</div></div>
          <div style={{padding:"8px 0"}}>
            {rb.steps.map((s,i) => (
              <div key={i} style={{padding:"12px 18px",borderBottom:"1px solid var(--line)",display:"flex",gap:12,alignItems:"flex-start"}}>
                <div className="mono" style={{minWidth:28,height:28,borderRadius:8,background:"var(--chip)",display:"grid",placeItems:"center",fontSize:12,fontWeight:600}}>{i+1}</div>
                <div style={{flex:1,fontSize:13,lineHeight:1.5}}>{s}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  }

  const codes = Object.keys(RUNBOOK_CONTENT);
  return (
    <div>
      <div className="display mb" style={{fontSize:26,letterSpacing:"-0.02em",fontWeight:500}}>Runbooks</div>
      <div className="dim mb" style={{fontSize:13}}>{codes.length} on-call scenarios. Click to open step-by-step.</div>
      <div className="grid g3">
        {codes.map(code => {
          const r = RUNBOOK_CONTENT[code];
          return (
            <div key={code} className="card card-pad" style={{cursor:"pointer"}} onClick={() => setRoute("runbook:" + code)}>
              <div className="flex between center">
                <div className="mono" style={{fontWeight:600,fontSize:13}}>{code}</div>
                <span className={"chip " + (r.severity === "high" ? "neg" : r.severity === "med" ? "warn" : "info")}>{r.severity.toUpperCase()}</span>
              </div>
              <div className="display mt" style={{fontSize:16,letterSpacing:"-0.01em"}}>{r.title}</div>
              <div className="mono dim mt" style={{fontSize:11}}>Target RTO {r.rto}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ─── Reports Screen ─────────────────────────────────────────────────────
function ReportsScreen() {
  const [tab, setTab] = useState("orders");
  const [orders, setOrders] = useState(null);
  const [fills, setFills] = useState(null);
  const [posRpt, setPosRpt] = useState(null);
  const [acctRpt, setAcctRpt] = useState(null);
  const [orderEvts, setOrderEvts] = useState(null);

  useEffect(() => {
    if (tab === "orders" && !orders) apiFetch("/api/v1/reports/orders").then(r => r.json()).then(setOrders).catch(() => setOrders({error:true}));
    if (tab === "fills" && !fills) apiFetch("/api/v1/reports/fills").then(r => r.json()).then(setFills).catch(() => setFills({error:true}));
    if (tab === "positions" && !posRpt) apiFetch("/api/v1/reports/positions").then(r => r.json()).then(setPosRpt).catch(() => setPosRpt({error:true}));
    if (tab === "account" && !acctRpt) apiFetch("/api/v1/reports/account").then(r => r.json()).then(setAcctRpt).catch(() => setAcctRpt({error:true}));
    if (tab === "events") apiFetch("/api/v1/reports/order-events").then(r => r.json()).then(setOrderEvts).catch(() => setOrderEvts({error:true}));
  }, [tab]);

  const _evtChip = t => {
    if (!t) return "dim";
    if (t === "FILLED") return "pos";
    if (["REJECTED","DENIED","CANCEL_REJECTED","MODIFY_REJECTED"].includes(t)) return "neg";
    if (["SUBMITTED","ACCEPTED"].includes(t)) return "info";
    return "dim";
  };

  return (
    <div>
      <div className="display mb" style={{fontSize:26,letterSpacing:"-0.02em",fontWeight:500}}>Reports</div>
      <div className="seg mb" style={{display:"inline-flex"}}>
        {["orders","fills","positions","account","events"].map(t => <button key={t} className={tab===t?"on":""} onClick={() => setTab(t)}>{t==="events"?"Order Events":t.charAt(0).toUpperCase()+t.slice(1)}</button>)}
      </div>

      {tab === "orders" && <>
        {!orders ? <Loading/> : orders.error ? <div className="card card-pad dim">Orders report requires PostgreSQL.</div> : (
          <div className="card"><div className="card-head"><div className="card-title">Orders ({(orders.orders||[]).length})</div></div>
            <table className="tbl"><thead><tr><th>Client Order ID</th><th>Strategy</th><th>Instrument</th><th>Side</th><th>Type</th><th className="r">Qty</th><th className="r">Price</th><th>Last Event</th></tr></thead>
              <tbody>{(orders.orders||[]).map((o,i) => (
                <tr key={i}><td className="mono" style={{fontSize:11}}>{o.client_order_id||"—"}</td><td className="mono dim">{o.strategy_id||"—"}</td><td className="mono">{o.instrument_id||"—"}</td>
                  <td>{o.side==="BUY"?<span className="chip pos">BUY</span>:<span className="chip neg">SELL</span>}</td><td className="mono dim">{o.order_type||"—"}</td>
                  <td className="r mono">{o.quantity||"—"}</td><td className="r mono tnum">{o.price||"—"}</td>
                  <td><span className={"chip " + (o.last_event==="FILLED"?"pos":o.last_event==="REJECTED"?"neg":"info")}>{o.last_event||"—"}</span></td></tr>
              ))}{(orders.orders||[]).length===0 && <tr><td colSpan={8} className="dim" style={{padding:20,textAlign:"center"}}>No orders</td></tr>}</tbody>
            </table></div>
        )}
      </>}

      {tab === "fills" && <>
        {!fills ? <Loading/> : fills.error ? <div className="card card-pad dim">Fills report requires PostgreSQL.</div> : (
          <div className="card"><div className="card-head"><div className="card-title">Fills ({(fills.fills||[]).length})</div></div>
            <table className="tbl"><thead><tr><th>Order</th><th>Strategy</th><th>Instrument</th><th>Side</th><th className="r">Last Qty</th><th className="r">Last Px</th><th className="r">Commission</th><th>Liq</th></tr></thead>
              <tbody>{(fills.fills||[]).map((f,i) => (
                <tr key={i}><td className="mono" style={{fontSize:11}}>{f.client_order_id||"—"}</td><td className="mono dim">{f.strategy_id||"—"}</td><td className="mono">{f.instrument_id||"—"}</td>
                  <td>{f.side==="BUY"?<span className="chip pos">BUY</span>:<span className="chip neg">SELL</span>}</td>
                  <td className="r mono">{f.last_qty||"—"}</td><td className="r mono tnum">{f.last_px||"—"}</td><td className="r mono">{f.commission||"—"}</td>
                  <td className="mono dim">{f.liquidity_side||"—"}</td></tr>
              ))}{(fills.fills||[]).length===0 && <tr><td colSpan={8} className="dim" style={{padding:20,textAlign:"center"}}>No fills</td></tr>}</tbody>
            </table></div>
        )}
      </>}

      {tab === "positions" && <>
        {!posRpt ? <Loading/> : posRpt.error ? <div className="card card-pad dim">Positions report requires PostgreSQL.</div> : (
          <div className="card"><div className="card-head"><div className="card-title">Positions ({(posRpt.positions||[]).length})</div></div>
            <table className="tbl"><thead><tr><th>Symbol</th><th>Strategy</th><th>Direction</th><th>Status</th><th className="r">Entry</th><th className="r">Exit</th><th className="r">PnL %</th></tr></thead>
              <tbody>{(posRpt.positions||[]).map((p,i) => (
                <tr key={i}><td className="mono" style={{fontWeight:500}}>{p.symbol||p.instrument_id||"—"}</td><td className="mono dim">{p.strategy_id||"—"}</td>
                  <td>{(p.direction||p.trade_direction||"—")==="long"?<span className="chip pos">L</span>:<span className="chip neg">S</span>}</td>
                  <td><span className={"chip " + (p.status==="open"?"info":"dim")}>{p.status||"—"}</span></td>
                  <td className="r mono tnum">{p.open_rate||p.avg_px_open||"—"}</td><td className="r mono tnum">{p.close_rate||p.avg_px_close||"—"}</td>
                  <td className={"r mono " + ((p.pnl_pct||0)>=0?"pos":"neg")}>{p.pnl_pct != null ? $fmt.pct(p.pnl_pct) : "—"}</td></tr>
              ))}{(posRpt.positions||[]).length===0 && <tr><td colSpan={7} className="dim" style={{padding:20,textAlign:"center"}}>No positions</td></tr>}</tbody>
            </table></div>
        )}
      </>}

      {tab === "account" && <>
        {!acctRpt ? <Loading/> : acctRpt.error ? <div className="card card-pad dim">Account report not available.</div> : (
          <div>{Object.entries(acctRpt.accounts || {}).map(([sid, data]) => (
            <div key={sid} className="card mb"><div className="card-head"><div className="card-title">{sid}</div></div>
              <table className="tbl"><tbody>{Object.entries(data).map(([k,v]) => (
                <tr key={k}><td className="mono dim" style={{width:"40%"}}>{k}</td><td className="mono">{String(v)}</td></tr>
              ))}</tbody></table></div>
          ))}{Object.keys(acctRpt.accounts || {}).length === 0 && <div className="card card-pad dim" style={{textAlign:"center"}}>No account data</div>}</div>
        )}
      </>}

      {tab === "events" && <>
        {!orderEvts ? <Loading/> : orderEvts.error ? <div className="card card-pad dim">Order events require PostgreSQL.</div> : (
          <div className="card"><div className="card-head"><div className="card-title">Order Lifecycle Events ({orderEvts.count||0})</div>
            <button className="btn-sm" onClick={() => { setOrderEvts(null); }}>↻ Refresh</button></div>
            <table className="tbl"><thead><tr><th>Event</th><th>Strategy</th><th>Instrument</th><th>Order ID</th><th>Side</th><th className="r">Qty</th><th className="r">Cum Qty</th><th className="r">Avg Px</th><th>Reason</th><th>Time</th></tr></thead>
              <tbody>{(orderEvts.events||[]).map((e,i) => (
                <tr key={i}>
                  <td><span className={"chip " + _evtChip(e.event_type)}>{e.event_type||"—"}</span></td>
                  <td className="mono dim" style={{fontSize:11}}>{e.strategy_id||"—"}</td>
                  <td className="mono" style={{fontWeight:500}}>{e.instrument_id||"—"}</td>
                  <td className="mono dim" style={{fontSize:10,maxWidth:120,overflow:"hidden",textOverflow:"ellipsis"}}>{e.client_order_id||"—"}</td>
                  <td>{e.side==="BUY"?<span className="chip pos">B</span>:e.side==="SELL"?<span className="chip neg">S</span>:<span className="dim">—</span>}</td>
                  <td className="r mono">{e.quantity||"—"}</td>
                  <td className="r mono">{e.cum_qty!=null?e.cum_qty:"—"}</td>
                  <td className="r mono tnum">{e.avg_px!=null?e.avg_px:"—"}</td>
                  <td className="dim" style={{maxWidth:160,overflow:"hidden",textOverflow:"ellipsis",fontSize:11}}>{e.reason||""}</td>
                  <td className="mono dim" style={{fontSize:11,whiteSpace:"nowrap"}}>{e.ts_event?new Date(e.ts_event/1e6).toISOString().slice(11,23):"—"}</td>
                </tr>
              ))}{(orderEvts.events||[]).length===0 && <tr><td colSpan={10} className="dim" style={{padding:20,textAlign:"center"}}>No order events</td></tr>}</tbody>
            </table></div>
        )}
      </>}
    </div>
  );
}

// ─── Telegram Screen ─────────────────────────────────────────────────────
function TelegramScreen() {
  const [feed, setFeed] = useState([]);
  const [config, setConfig] = useState({});
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("all");

  const loadFeed = () => {
    const qs = statusFilter !== "all" ? "?status=" + statusFilter + "&limit=100" : "?limit=100";
    apiFetch("/api/v1/notifications/feed" + qs).then(r => r.json()).then(d => {
      if (Array.isArray(d)) setFeed(d);
      setLoading(false);
    }).catch(() => setLoading(false));
  };

  useEffect(() => { loadFeed(); }, [statusFilter]);
  useEffect(() => {
    apiFetch("/api/v1/notifications/config").then(r => r.json()).then(setConfig).catch(() => {});
  }, []);

  const toggleNotif = (eventType, enabled) => {
    const body = {}; body[eventType] = enabled;
    apiFetch("/api/v1/notifications/config", {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify(body),
    }).then(r => r.json()).then(d => {
      setConfig(prev => Object.assign({}, prev, body));
    }).catch(e => console.warn("notif config error:", e));
  };

  const EVENT_TYPES = ["trade_open","trade_close","trade_forced","regime_change","strategy_down","strategy_up","error","command_ack"];
  const EVENT_ICONS = { trade_open: "play", trade_close: "stop", trade_forced: "shield", regime_change: "dashboard", strategy_down: "health", strategy_up: "health", error: "bell", command_ack: "config" };

  return (
    <div>
      <div className="display mb" style={{fontSize:26,letterSpacing:"-0.02em",fontWeight:500}}>Telegram & Notifications</div>
      <div className="grid" style={{gridTemplateColumns:"2fr 1fr",gap:16}}>
        {/* Feed column */}
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">Notification feed</div>
              <div className="card-sub">{feed.length} events</div>
            </div>
            <div className="flex gap-sm center">
              <div className="seg">
                {["all","sent","pending","failed"].map(s => (
                  <button key={s} className={statusFilter === s ? "on" : ""} onClick={() => setStatusFilter(s)}>{s}</button>
                ))}
              </div>
              <button className="btn sm" onClick={loadFeed}>Refresh</button>
            </div>
          </div>
          {loading ? <Loading/> : (
            <div className="term" style={{padding:"12px 18px",maxHeight:600,overflowY:"auto"}}>
              {feed.map((m, i) => {
                const statusCls = m.status === "sent" ? "pos" : m.status === "failed" ? "neg" : m.status === "pending" ? "warn" : "dim";
                const payload = m.payload || {};
                const summary = payload.symbol || payload.message || payload.strategy || m.event_type;
                return (
                  <div key={m.id || i} style={{padding:"6px 0",borderBottom:"1px solid var(--line)"}}>
                    <div className="flex between center">
                      <div className="flex center gap-sm">
                        <span className={"chip " + statusCls} style={{fontSize:10}}>{m.status}</span>
                        <span className="chip">{m.event_type}</span>
                        <span className="mono" style={{fontSize:12}}>{m.strategy_id}</span>
                      </div>
                      <span className="mono dim" style={{fontSize:11}}>{m.created_at ? $fmt.ago(m.created_at * 1000) : "—"}</span>
                    </div>
                    <div className="mono" style={{fontSize:12,marginTop:4,color:"var(--text-2)"}}>{summary}</div>
                  </div>
                );
              })}
              {feed.length === 0 && <div className="dim" style={{padding:20,textAlign:"center"}}>No notification events.</div>}
            </div>
          )}
        </div>

        {/* Config column */}
        <div>
          <div className="card card-pad mb">
            <div className="card-title mb">Notification channels</div>
            <div className="flex between" style={{fontSize:13,padding:"6px 0"}}><span className="dim">Telegram</span><span className={"chip " + (feed.some(f => f.status === "sent") ? "pos" : "info")}>{feed.some(f => f.status === "sent") ? "Active" : "Check config"}</span></div>
            <div className="dim mt" style={{fontSize:11}}>Set TELEGRAM_TOKEN and TELEGRAM_CHAT_ID in .env or Docker secrets.</div>
          </div>

          <div className="card card-pad">
            <div className="card-title mb">Event toggles</div>
            <div className="dim mb" style={{fontSize:12}}>Enable or disable notifications per event type.</div>
            {EVENT_TYPES.map(et => {
              const enabled = config[et] !== false;
              return (
                <div key={et} className="flex between center" style={{padding:"8px 0",borderBottom:"1px solid var(--line)"}}>
                  <div className="flex center gap-sm">
                    <Icon name={EVENT_ICONS[et] || "bell"} size={14}/>
                    <span className="mono" style={{fontSize:12}}>{et}</span>
                  </div>
                  <button className={"btn sm " + (enabled ? "primary" : "ghost")} onClick={() => toggleNotif(et, !enabled)}>
                    {enabled ? "ON" : "OFF"}
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}

// ─── V2 hub screens ───────────────────────────────────────────────────────
function PortfolioHubScreen({ subroute, setRoute }) {
  const [tab] = _splitRoute(subroute || "overview");
  return (
    <div>
      <div className="page-head">
        <div>
          <div className="page-crumb">Trading</div>
          <div className="page-title">Portfolio</div>
        </div>
      </div>
      <div className="sub-tabs">
        <button className={tab === "overview" ? "on" : ""} onClick={() => setRoute("portfolio:overview")}>Overview</button>
        <button className={tab === "positions" ? "on" : ""} onClick={() => setRoute("portfolio:positions")}>Positions</button>
        <button className={tab === "strategies" ? "on" : ""} onClick={() => setRoute("portfolio:strategies")}>Strategies</button>
      </div>
      {tab === "positions" ? <PositionsScreen/> : (tab === "strategies" ? <PnLScreen setRoute={setRoute}/> : <DashboardScreen setRoute={setRoute}/>)}
    </div>
  );
}

function LogsHubScreen({ subroute, setRoute }) {
  const [tab, detail] = _splitRoute(subroute || "reports");
  const setRunbookRoute = (next) => {
    const n = String(next || "");
    if (n === "runbook") { setRoute("logs:runbook"); return; }
    if (n.startsWith("runbook:")) { setRoute("logs:" + n); return; }
    setRoute(next);
  };
  return (
    <div>
      <div className="page-head">
        <div>
          <div className="page-crumb">Observability</div>
          <div className="page-title">Logs &amp; Reports</div>
        </div>
      </div>
      <div className="sub-tabs">
        <button className={tab === "reports" ? "on" : ""} onClick={() => setRoute("logs:reports")}>Reports</button>
        <button className={tab === "runbook" ? "on" : ""} onClick={() => setRoute("logs:runbook")}>Runbooks</button>
        <button className={tab === "telegram" ? "on" : ""} onClick={() => setRoute("logs:telegram")}>Telegram</button>
        <button className={tab === "data" ? "on" : ""} onClick={() => setRoute("logs:data")}>Data</button>
        <button className={tab === "audit" ? "on" : ""} onClick={() => setRoute("logs:audit")}>Audit</button>
        <button className={tab === "config" ? "on" : ""} onClick={() => setRoute("logs:config")}>Config</button>
      </div>
      {tab === "runbook" ? <RunbookScreen subroute={detail} setRoute={setRunbookRoute}/> :
       tab === "telegram" ? <TelegramScreen/> :
       tab === "data" ? <DataScreen/> :
       tab === "audit" ? <AuditScreen/> :
       tab === "config" ? <ConfigScreen/> :
       <ReportsScreen/>}
    </div>
  );
}

// ─── More Screen (mobile) ────────────────────────────────────────────────
function MoreScreen({ setRoute }) {
  const items = [
    { id: "portfolio:strategies", label: "PnL & Strategies", icon: "pnl" },
    { id: "logs:runbook", label: "Runbooks", icon: "runbook" },
    { id: "logs:telegram", label: "Telegram", icon: "telegram" },
    { id: "logs:data", label: "Data pipeline", icon: "data" },
    { id: "logs:reports", label: "Reports", icon: "report" },
    { id: "logs:audit", label: "Audit trail", icon: "audit" },
    { id: "logs:config", label: "Config & risk", icon: "config" },
  ];
  return (
    <div>
      <div className="display mb" style={{fontSize:26,fontWeight:500,letterSpacing:"-0.02em"}}>More</div>
      <div className="grid g2">
        {items.map(it => (
          <div key={it.id} className="card card-pad" onClick={() => setRoute(it.id)} style={{cursor:"pointer",display:"flex",alignItems:"center",gap:12}}>
            <Icon name={it.icon} size={20}/>
            <div style={{flex:1,fontWeight:500}}>{it.label}</div>
            <Icon name="chev" size={16}/>
          </div>
        ))}
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// App root
// ═══════════════════════════════════════════════════════════════════════════

function App() {
  const [route, setRoute] = useState(() => _normalizeRoute(localStorage.getItem("nt_route") || "portfolio:overview"));
  const [theme, setTheme] = useState(() => localStorage.getItem("nt_theme") || "paper-dark");
  const [, forceUpdate] = useState(0);

  // Register global force-update for SSE-driven re-renders
  useEffect(() => {
    window._ntForceUpdate = () => forceUpdate(c => c + 1);
    return () => { window._ntForceUpdate = null; };
  }, []);

  useEffect(() => { document.documentElement.setAttribute("data-theme", theme); localStorage.setItem("nt_theme", theme); }, [theme]);
  const setRouteSafe = (next) => setRoute(_normalizeRoute(next));
  useEffect(() => { localStorage.setItem("nt_route", _normalizeRoute(route)); }, [route]);

  let screen;
  const normalizedRoute = _normalizeRoute(route);
  const [root, sub] = _splitRoute(normalizedRoute);
  if (root === "portfolio") screen = <PortfolioHubScreen setRoute={setRouteSafe} subroute={sub}/>;
  else if (root === "strategy") screen = <PnLScreen setRoute={setRouteSafe} subroute={sub}/>;
  else if (root === "logs") screen = <LogsHubScreen setRoute={setRouteSafe} subroute={sub}/>;
  else if (root === "health") screen = <HealthScreen/>;
  else if (root === "more") screen = <MoreScreen setRoute={setRouteSafe}/>;
  else screen = <PortfolioHubScreen setRoute={setRouteSafe} subroute={"overview"}/>;

  return (
    <ConfirmProvider>
      <div className="app">
        <Topbar route={normalizedRoute} setRoute={setRouteSafe} theme={theme} setTheme={setTheme}/>
        <main className="main v2-main">{screen}</main>
        <V2BottomNav route={normalizedRoute} setRoute={setRouteSafe}/>
      </div>
    </ConfirmProvider>
  );
}

function _v2ToMs(raw) {
  if (raw == null) return null;
  var n = Number(raw);
  if (Number.isFinite(n)) return n > 1e12 ? n : (n > 1e9 ? n * 1000 : null);
  var p = Date.parse(String(raw));
  return Number.isFinite(p) ? p : null;
}

function _v2ShortSid(sid) {
  var s = String(sid || "").trim();
  if (!s) return "SYS";
  var lower = s.toLowerCase();
  var aliasMap = [
    { re: /(visiondonchian|s1_vd|vd_v12|vd_bidir)/, code: "S1" },
    { re: /(at_v11|adaptive[_-]?trend)/, code: "S6" },
    { re: /(ns4dca|dca_ctl)/, code: "S11" },
    { re: /(fundingcarry|fra_cnc|carryp1)/, code: "S7" },
  ];
  for (var i = 0; i < aliasMap.length; i++) {
    if (aliasMap[i].re.test(lower)) return aliasMap[i].code;
  }
  var m = s.match(/\b(s\d{1,2})\b/i);
  if (m) return m[1].toUpperCase();
  if (s.length <= 12) return s.toUpperCase();
  return (s.slice(0, 10) + "…").toUpperCase();
}

function _v2BrokerCapitalSummary() {
  var state = (NTData._accountState && NTData._accountState.strategies) || {};
  var out = {
    net: null,
    available: null,
    blocked: null,
    asOf: null,
    sources: [],
    dust: [],
  };
  // Multiple strategies share the same exchange wallet (e.g. all futures strategies
  // share one Binance USDT-M account). Deduplicate by account_type, keeping only
  // the freshest entry per wallet type to prevent n× multiplication.
  var byAccountType = {};
  Object.entries(state).forEach(function(entry) {
    var sid = entry[0];
    var acct = entry[1] || {};
    var accountType = String(acct.account_type || "futures");
    var asOf = _v2ToMs(_firstPresentNumber(acct.as_of_ms, acct._updated_at, null)) || 0;
    var prev = byAccountType[accountType];
    if (!prev || asOf > (prev.asOf || 0)) {
      byAccountType[accountType] = { sid: sid, acct: acct, asOf: asOf };
    }
  });
  Object.values(byAccountType).forEach(function(item) {
    var sid = item.sid;
    var acct = item.acct;
    var net = _firstPresentNumber(acct.net_capital_usdt, acct.balance_total, null);
    var available = _firstPresentNumber(acct.available_capital_usdt, acct.balance_free, null);
    var blocked = _firstPresentNumber(acct.blocked_capital_usdt, acct.margin_used, null);
    if (net != null) out.net = (out.net || 0) + net;
    if (available != null) out.available = (out.available || 0) + available;
    if (blocked != null) out.blocked = (out.blocked || 0) + blocked;
    if (item.asOf) out.asOf = Math.max(out.asOf || 0, item.asOf);
    out.sources.push({
      sid: sid,
      code: _v2ShortSid(sid),
      account: String(acct.account_type || "futures"),
      source: String(acct.source || "strategy_metadata"),
    });
    if (Array.isArray(acct.dust_positions)) {
      acct.dust_positions.forEach(function(d) {
        out.dust.push(Object.assign({ strategy_id: sid }, d));
      });
    }
  });
  return out;
}

function _v2BuildModel() {
  var overviewRows = (NTData.overview && Array.isArray(NTData.overview.strategies)) ? NTData.overview.strategies : [];
  var overviewById = {};
  overviewRows.forEach(function(r) { if (r && r.strategy_id) overviewById[r.strategy_id] = r; });
  var metaById = NTData.strategyMeta || {};
  var rawPositions = Array.isArray(NTData.positions) ? NTData.positions : [];
  var posCountsBySid = {};
  rawPositions.forEach(function(p) {
    var sid = String(p.strategy_id || "");
    if (!sid) return;
    var dir = _normalizeDir(p.direction || p.trade_direction || "");
    if (!posCountsBySid[sid]) posCountsBySid[sid] = { total: 0, long: 0, short: 0 };
    posCountsBySid[sid].total += 1;
    if (dir === "short") posCountsBySid[sid].short += 1;
    else posCountsBySid[sid].long += 1;
  });

  var strategyRows = (NTData.strategies || []).map(function(s) {
    var ov = overviewById[s.id] || {};
    var rawMeta = metaById[s.id] || {};
    var maxLong = _parseMetaNumber(rawMeta.config_max_long && rawMeta.config_max_long.value);
    var maxShort = _parseMetaNumber(rawMeta.config_max_short && rawMeta.config_max_short.value);
    var hb = _v2ToMs(_firstPresentNumber(s.last_heartbeat, ov.last_heartbeat));
    var equity = _firstPresentNumber(s.equity, ov.equity, 0) || 0;
    var pnlUnreal = _firstPresentNumber(s.open_pnl, ov.open_pnl, s.pnl_unrealized, 0) || 0;
    var pnlRealizedToday = _firstPresentNumber(s.pnl_realized_today, ov.pnl_realized_today, ov.realized_today, 0) || 0;
    var pnlToday = _firstPresentNumber(s.pnl_today, ov.pnl_today, (pnlRealizedToday + pnlUnreal), 0) || 0;
    var pnl7d = _firstPresentNumber(ov.pnl_7d, s.pnl_7d, 0) || 0;
    var pnl7dPct = equity > 0 ? (pnl7d / equity) * 100 : 0;
    var drawdownPct = _firstPresentNumber(s.drawdown_pct, ov.drawdown_pct, 0) || 0;
    var peakEquity = _firstPresentNumber(ov.peak_equity, equity, 0) || 0;
    var pc = posCountsBySid[s.id] || { total: 0, long: 0, short: 0 };
    return {
      id: s.id,
      code: _v2ShortSid(s.id),
      name: s.display_name || s.id,
      status: String(s.status || "stopped").toLowerCase(),
      venue: s.exchange || s.venue || "Binance",
      mode: s.mode || "live",
      container: s.container_name || s.id,
      equity: equity,
      initEquity: _firstPresentNumber(ov.init_equity, s.init_equity, equity - (_firstPresentNumber(ov.pnl_30d, s.pnl_30d, 0) || 0), equity) || equity,
      pnlToday: pnlToday,
      pnlRealisedToday: pnlRealizedToday,
      pnlUnrealised: pnlUnreal,
      pnl7d: pnl7d,
      pnl7dPct: pnl7dPct,
      pnl30d: _firstPresentNumber(ov.pnl_30d, s.pnl_30d, 0) || 0,
      openPositions: pc.total,
      openLong: pc.long,
      openShort: pc.short,
      maxLong: maxLong != null ? maxLong : 0,
      maxShort: maxShort != null ? maxShort : 0,
      drawdownPct: drawdownPct,
      lastSignal: _v2ToMs(_firstPresentNumber(ov.last_signal_ts, s.last_signal_ts, Date.now())) || Date.now(),
      trades: _firstPresentNumber(ov.n_trades, s.n_trades, 0) || 0,
      sharpe: _firstPresentNumber(ov.sharpe, s.sharpe, 0) || 0,
      mdd: _firstPresentNumber(ov.mdd, s.mdd, drawdownPct) || 0,
      calmar: _firstPresentNumber(ov.calmar, s.calmar, 0) || 0,
      peakEquity: peakEquity,
      description: String(ov.description || s.description || "Runtime strategy connected to Nautilus Trader execution and risk stack."),
      uptimeHrs: _firstPresentNumber(ov.uptime_hrs, s.uptime_hrs, 0) || 0,
      memMb: _firstPresentNumber(ov.mem_mb, s.mem_mb, 0) || 0,
      cpuPct: _firstPresentNumber(ov.cpu_pct, s.cpu_pct, 0) || 0,
      heartbeatMs: hb,
    };
  });

  var positions = (NTData.positions || []).map(function(p, i) {
    var sid = String(p.strategy_id || "");
    var sym = p.pair || p.symbol || p.instrument_id || "—";
    var dir = _normalizeDir(p.direction || p.trade_direction || "");
    var qty = _firstPresentNumber(p.amount, p.qty, p.quantity, 0) || 0;
    var entry = _firstPresentNumber(p.entry_price, p.open_rate, p.avg_px_open, p.entry, 0) || 0;
    var last = _livePriceValue(p);
    var pnl = _livePnlValue(p);
    var notional = (entry && qty) ? Math.abs(entry * qty) : 0;
    var pnlPct = (pnl != null && notional > 0) ? (pnl / notional) * 100 : 0;
    var ltpTs = _safeParseTs(p.last_price_ts);
    var overlay = _positionOverlay(p) || {};
    var quality = _positionDataQuality(p);
    var reason = String(p.reason || p.exit_reason || "").toLowerCase();
    var reconStatus = String(p.recon_status || "").toLowerCase();
    var ntPositionId = String(p.nt_position_id || "");
    var isReconciledVenueRow = reason === "reconciliation_inserted" || reconStatus.indexOf("reconc") >= 0;
    var isUnmanaged = !ntPositionId.trim() || isReconciledVenueRow;
    var isDust = notional > 0 && notional < 10;
    return {
      id: String(p.id || p.trade_id || (sid + "|" + sym + "|" + i)),
      strat: _v2ShortSid(sid),
      strategy_id: sid,
      sym: sym,
      ntPositionId: ntPositionId,
      reason: reason,
      reconStatus: reconStatus,
      isUnmanaged: isUnmanaged,
      dir: dir === "short" ? "short" : "long",
      qty: qty,
      entry: entry,
      last: last,
      pnl: pnl,
      pnlPct: pnlPct,
      notional: notional,
      isDust: isDust,
      stop: overlay.sl != null ? overlay.sl : null,
      atr: overlay.atr != null ? overlay.atr : null,
      age: ltpTs ? $fmt.ago(ltpTs) : "—",
      dataOk: quality.ok,
      qualityIssues: quality.issues || [],
    };
  });

  var totalEq = _firstPresentNumber(NTData.portfolio && NTData.portfolio.total_equity, 0) || 0;
  var totalOpenPnl = _firstPresentNumber(NTData.portfolio && NTData.portfolio.total_open_pnl, 0) || 0;
  var totalToday = strategyRows.reduce(function(a, s) { return a + (_firstPresentNumber(s.pnlToday, 0) || 0); }, 0);
  var total7d = strategyRows.reduce(function(a, s) { return a + (_firstPresentNumber(s.pnl7d, 0) || 0); }, 0);
  var total30d = strategyRows.reduce(function(a, s) { return a + (_firstPresentNumber(s.pnl30d, 0) || 0); }, 0);
  var brokerCapital = _v2BrokerCapitalSummary();

  var alerts = [];
  if (NTData._lastKillSwitch) {
    alerts.push({
      level: "warn",
      strat: "",
      title: "Kill switch event",
      body: "Kill switch acknowledged by runtime",
      t: _v2ToMs(NTData._lastKillSwitch.ts || Date.now()) || Date.now(),
    });
  }
  (NTData._componentAlerts || []).slice(0, 10).forEach(function(a) {
    alerts.push({
      level: (String(a.severity || "").toLowerCase() === "error") ? "err" : "warn",
      strat: a.strategy_id || a.component_id || "",
      title: a.alert_type || "Component alert",
      body: a.message || a.detail || "Component degradation detected",
      t: _v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now(),
    });
  });
  (NTData._instrumentAlerts || []).slice(0, 10).forEach(function(a) {
    alerts.push({
      level: "warn",
      strat: a.strategy_id || "",
      title: a.instrument_id || "Instrument alert",
      body: a.status || a.reason || "Market status changed",
      t: _v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now(),
    });
  });
  (brokerCapital.dust || []).slice(0, 10).forEach(function(d) {
    alerts.push({
      level: "info",
      strat: _v2ShortSid(d.strategy_id || ""),
      title: String(d.asset || "Asset") + " dust balance",
      body: "Venue balance is dust: qty " + (d.quantity || 0) + " ≈ " + $fmt.usd(d.value_usdt || 0, 4),
      t: brokerCapital.asOf || Date.now(),
    });
  });
  strategyRows.forEach(function(s) {
    if (s.heartbeatMs && (Date.now() - s.heartbeatMs > 120000)) {
      alerts.push({
        level: "warn",
        strat: s.code,
        title: "Heartbeat stale",
        body: "No heartbeat for " + $fmt.ago(s.heartbeatMs),
        t: Date.now(),
      });
    }
  });
  (NTData._cacheIntegrityFails || []).slice(0, 5).forEach(function(a) {
    alerts.push({
      level: "err",
      strat: _v2ShortSid(a.strategy_id || "sys"),
      title: "Cache integrity failure",
      body: a.message || a.detail || "NT cache state mismatch detected",
      t: _v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now(),
    });
  });
  (NTData._posCheckDiscrepancies || []).slice(0, 5).forEach(function(a) {
    alerts.push({
      level: "err",
      strat: _v2ShortSid(a.strategy_id || "sys"),
      title: "Position check discrepancy",
      body: (a.instrument_id || "position") + " · " + (a.detail || a.message || "NT vs venue mismatch"),
      t: _v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now(),
    });
  });
  (NTData._reconAlerts || []).slice(0, 5).forEach(function(a) {
    alerts.push({
      level: "warn",
      strat: _v2ShortSid(a.strategy_id || "sys"),
      title: a.alert_type || "Reconciliation alert",
      body: a.message || a.detail || "Recon discrepancy detected",
      t: _v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now(),
    });
  });
  (NTData._queueAlerts || []).slice(0, 3).forEach(function(a) {
    alerts.push({
      level: "warn",
      strat: _v2ShortSid(a.strategy_id || "sys"),
      title: "Message queue alert",
      body: a.message || a.detail || "Queue depth exceeded threshold",
      t: _v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now(),
    });
  });
  (NTData._heartbeatStaleEvents || []).slice(0, 5).forEach(function(a) {
    alerts.push({
      level: "warn",
      strat: _v2ShortSid(a.strategy_id || "sys"),
      title: "Heartbeat stale (bridge)",
      body: "Strategy heartbeat not received · " + (a.message || ""),
      t: _v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now(),
    });
  });
  if (!alerts.length) {
    alerts.push({
      level: NTData.sseConnected ? "info" : "warn",
      strat: "",
      title: NTData.sseConnected ? "Live feed connected" : "Live feed reconnecting",
      body: NTData.sseConnected ? "Streaming updates active" : "Polling fallback active",
      t: Date.now(),
    });
  }

  var fills = (NTData.fills || []).map(function(r, i) {
    var payload = r.payload;
    if (typeof payload === "string") {
      try { payload = JSON.parse(payload); } catch (_e) { payload = {}; }
    }
    payload = payload || {};
    var sym = payload.symbol || payload.pair || payload.instrument_id || r.strategy_id || "—";
    var side = String(payload.side || payload.direction || "n/a").toLowerCase();
    var px = _firstPresentNumber(payload.price, payload.entry_price, payload.last_price, 0) || 0;
    var qty = _firstPresentNumber(payload.qty, payload.quantity, payload.amount, 0) || 0;
    var fee = _firstPresentNumber(payload.fee, payload.commission, 0) || 0;
    return {
      id: String(r.id || i),
      t: _v2ToMs(r.ts || r.created_at || Date.now()) || Date.now(),
      strat: _v2ShortSid(r.strategy_id || "sys"),
      sym: sym,
      side: side || "n/a",
      kind: String(r.action || r.source || "event").toLowerCase(),
      px: px,
      qty: qty,
      fee: fee,
      lv: String(r.status || "info").toLowerCase(),
      msg: String(r.action || r.source || "event") + " · " + (r.result || r.status || "ok"),
    };
  });
  var liveLogs = [];
  fills.forEach(function(f) { liveLogs.push({ id:"audit-" + f.id, t:f.t, lv:f.lv || "info", strat:f.strat || "sys", msg:f.msg || "audit event", sym:f.sym || "" }); });
  (NTData._componentAlerts || []).forEach(function(a, i) {
    liveLogs.push({
      id: "comp-" + i + "-" + String(a.ts_ms || Date.now()),
      t: _v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now(),
      lv: String(a.severity || "warn").toLowerCase(),
      strat: _v2ShortSid(a.strategy_id || a.component_id || "sys"),
      msg: String(a.alert_type || "component_alert") + " · " + String(a.message || a.detail || ""),
      sym: "",
    });
  });
  (NTData._instrumentAlerts || []).forEach(function(a, i) {
    liveLogs.push({
      id: "instr-" + i + "-" + String(a.ts_ms || Date.now()),
      t: _v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now(),
      lv: "warn",
      strat: _v2ShortSid(a.strategy_id || "sys"),
      msg: String(a.instrument_id || "instrument") + " · " + String(a.status || a.reason || "status_update"),
      sym: String(a.instrument_id || ""),
    });
  });
  var failedEntries = (NTData._componentAlerts || []).filter(function(a) {
    var t = String(a.alert_type || "").toLowerCase();
    var m = String(a.message || a.detail || "").toLowerCase();
    return t.indexOf("reject") >= 0 || m.indexOf("reject") >= 0;
  }).slice(0, 50).map(function(a, i) {
    return {
      id: "rej-" + i + "-" + String(a.ts_ms || Date.now()),
      t: _v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now(),
      strat: _v2ShortSid(a.strategy_id || "SYS"),
      sym: a.instrument_id || "—",
      side: String(a.side || "n/a"),
      qty: _firstPresentNumber(a.qty, a.quantity, 0) || 0,
      px: _firstPresentNumber(a.px, a.price, 0) || 0,
      err: String(a.message || a.detail || "order rejected"),
      hint: String(a.reason || "retry after parameter/risk validation"),
    };
  });

  var subs = (NTData.health && NTData.health.subsystems && typeof NTData.health.subsystems === "object") ? NTData.health.subsystems : {};
  var subsystemRows = Object.keys(subs).map(function(k) {
    var v = subs[k] || {};
    return {
      name: k,
      status: v.ok === true ? "healthy" : (v.ok === false ? "degraded" : "unknown"),
      cpu: _firstPresentNumber(v.cpu_pct, v.cpu, 0) || 0,
      mem: _firstPresentNumber(v.ram_pct, v.mem, 0) || 0,
      uptime: v.uptime || "—",
      img: v.version || v.kind || "runtime",
      source: "subsystem",
      reason: v.reason || null,
    };
  });
  var strategyContainerRows = (NTData.strategies || []).map(function(s) {
    var sid = String(s.id || "");
    var state = String(s.status || "").toLowerCase();
    var status = (state === "running" || state === "online") ? "healthy" : ((state === "paused" || state === "degraded") ? "degraded" : "stopped");
    var hb = _v2ToMs(s.last_heartbeat);
    return {
      name: sid,
      status: status,
      cpu: _firstPresentNumber(s.cpu_pct, 0) || 0,
      mem: _firstPresentNumber(s.ram_pct, 0) || 0,
      uptime: hb ? ($fmt.ago(hb) + " heartbeat") : "—",
      img: "strategy",
      source: "strategy",
      reason: null,
    };
  });
  var containersByName = {};
  subsystemRows.concat(strategyContainerRows).forEach(function(row) {
    if (!row || !row.name) return;
    containersByName[row.name] = row;
  });
  var containers = Object.values(containersByName);

  var datafeeds = Object.entries(NTData._wsHealthByComponent || {}).map(function(entry) {
    var k = entry[0];
    var v = entry[1] || {};
    return {
      feed: k,
      interval: v.interval_s ? (String(v.interval_s) + "s") : "event",
      lastFetch: _v2ToMs(v.ts_ms || v.ts_event || Date.now()) || Date.now(),
      rows: _firstPresentNumber(v.rows, v.count, 0) || 0,
      status: v.is_healthy === false ? "degraded" : "ok",
    };
  });

  var rg = NTData.regime || {};
  var componentHealthRows = (NTData._componentHealth && Array.isArray(NTData._componentHealth.components))
    ? NTData._componentHealth.components
    : [];
  var quoteRows = (NTData._quotes && Array.isArray(NTData._quotes.quotes))
    ? NTData._quotes.quotes
    : [];
  var instrumentRows = (NTData._instrumentStatus && Array.isArray(NTData._instrumentStatus.events))
    ? NTData._instrumentStatus.events
    : [];
  return {
    summary: {
      aggEquity: totalEq,
      brokerNetCapital: brokerCapital.net,
      brokerAvailableCapital: brokerCapital.available,
      brokerBlockedCapital: brokerCapital.blocked,
      brokerCapitalAsOf: brokerCapital.asOf,
      brokerCapitalSources: brokerCapital.sources,
      brokerDustPositions: brokerCapital.dust,
      aggPnlToday: totalToday || totalOpenPnl,
      aggPnl7d: total7d,
      aggPnl30d: total30d,
    },
    strategies: strategyRows,
    positions: positions,
    alerts: alerts.sort(function(a, b) { return (b.t || 0) - (a.t || 0); }),
    fills: fills,
    failedEntries: failedEntries,
    logs: liveLogs.sort(function(a, b) { return (b.t || 0) - (a.t || 0); }),
    containers: containers,
    datafeeds: datafeeds,
    health: NTData.health || {},
    sysinfo: NTData._sysinfo || {},
    commandMetrics: NTData._commandMetrics || {},
    upnlStreamMetrics: NTData._upnlStreamMetrics || {},
    componentHealth: componentHealthRows,
    quotes: quoteRows,
    instrumentStatus: instrumentRows,
    venueSnapshots: NTData._venueSnapshots || {},
    reconAlerts: NTData._reconAlerts || [],
    reconStatus: NTData._reconStatus || {},
    riskStateByStrategy: NTData._riskStateByStrategy || {},
    externalOrders: NTData._externalOrders || [],
    cacheIntegrityFails: (NTData._cacheIntegrityFails || []).slice(0, 10),
    posCheckDiscrepancies: (NTData._posCheckDiscrepancies || []).slice(0, 10),
    regime: {
      state: rg.state || "—",
      stateLabel: rg.stateLabel || rg.state || "Unknown",
      btcPrice: _firstPresentNumber(rg.btcPrice, 0) || 0,
      // Preserve 0 (unknown) — do not coerce to 1 which renders as "$1.00" SMA200.
      btcSma200: (function() { var v = _firstPresentNumber(rg.btcSma200, null); return (v == null) ? 0 : v; })(),
      atrRank: _firstPresentNumber(rg.atrRank, 0) || 0,
      volThreshold: _firstPresentNumber(rg.volThreshold, 0) || 0,
      longMult: _firstPresentNumber(rg.longMult, 0) || 0,
      shortMult: _firstPresentNumber(rg.shortMult, 0) || 0,
      asOf: _v2ToMs(rg.asOf || Date.now()) || Date.now(),
      history: Array.isArray(rg.history) ? rg.history : [],
    },
  };
}

function _v2Cmp(a, b) {
  if (a == null && b == null) return 0;
  if (a == null) return 1;
  if (b == null) return -1;
  var na = Number(a), nb = Number(b);
  if (Number.isFinite(na) && Number.isFinite(nb)) return na - nb;
  return String(a).localeCompare(String(b));
}

function _v2SortRows(rows, key, dir) {
  var out = (rows || []).slice();
  out.sort(function(a, b) {
    var x = _v2Cmp(a && a[key], b && b[key]);
    return dir === "desc" ? -x : x;
  });
  return out;
}

function _v2NextSort(state, key) {
  if (!state || state.key !== key) return { key: key, dir: "desc" };
  return { key: key, dir: state.dir === "desc" ? "asc" : "desc" };
}

function _v2DownloadCsv(filename, headers, rows) {
  var esc = function(v) {
    var s = String(v == null ? "" : v);
    if (s.indexOf(",") >= 0 || s.indexOf("\"") >= 0 || s.indexOf("\n") >= 0) return "\"" + s.replace(/"/g, "\"\"") + "\"";
    return s;
  };
  var lines = [];
  lines.push(headers.map(esc).join(","));
  (rows || []).forEach(function(r) {
    lines.push(r.map(esc).join(","));
  });
  var blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  var url = URL.createObjectURL(blob);
  var a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function V2AggKpiStrip({ model }) {
  var sum = model.summary || {};
  var strategies = model.strategies || [];
  var runningN = strategies.filter(function(s) { return statusClass(s.status) === "running"; }).length;
  var openN = (model.positions || []).length;
  var unreal = strategies.reduce(function(a, s) { return a + (_firstPresentNumber(s.pnlUnrealised, 0) || 0); }, 0);
  var realized = strategies.reduce(function(a, s) { return a + (_firstPresentNumber(s.pnlRealisedToday, 0) || 0); }, 0);
  var rg = model.regime || {};
  var netCapital = _firstPresentNumber(sum.brokerNetCapital, sum.aggEquity, 0) || 0;
  var availableCapital = _firstPresentNumber(sum.brokerAvailableCapital, null);
  var blockedCapital = _firstPresentNumber(sum.brokerBlockedCapital, null);
  var capAge = sum.brokerCapitalAsOf ? $fmt.ago(sum.brokerCapitalAsOf) : "not published";
  var capSources = (sum.brokerCapitalSources || []).map(function(s) { return s.code + " " + s.account; }).join(" · ");
  return (
    <div className="kpi-strip">
      <div className="kpi"><div className="k-l">Net capital</div><div className="k-v tnum">{$fmt.usd(netCapital, 2)}</div><div className="k-s">{capSources || (model.strategies.length + " strategies · " + runningN + " running")} · {capAge}</div></div>
      <div className="kpi"><div className="k-l">Available capital</div><div className="k-v tnum">{availableCapital == null ? "—" : $fmt.usd(availableCapital, 2)}</div><div className="k-s">free after open-position capital</div></div>
      <div className="kpi"><div className="k-l">Blocked capital</div><div className="k-v tnum">{blockedCapital == null ? "—" : $fmt.usd(blockedCapital, 2)}</div><div className="k-s">open holdings / margin / locked</div></div>
      <div className="kpi"><div className="k-l">PnL today</div><div className="k-v tnum" style={{color:(sum.aggPnlToday || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(sum.aggPnlToday || 0)}</div><div className="k-s">realised {$fmt.signedUsd(realized || 0)} · unreal {$fmt.signedUsd(unreal || 0)}</div></div>
      <div className="kpi"><div className="k-l">PnL 7d</div><div className="k-v tnum" style={{color:(sum.aggPnl7d || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(sum.aggPnl7d || 0, 0)}</div><div className="k-s">rolling window</div></div>
      <div className="kpi"><div className="k-l">Open positions</div><div className="k-v tnum">{openN}</div><div className="k-s">across all strategies</div></div>
      <div className="kpi"><div className="k-l">BTC regime</div><div className="k-v" style={{fontFamily:"var(--font-mono)"}}>{rg.state || "—"} · {rg.stateLabel || "Unknown"}</div><div className="k-s">BTC {$fmt.usd(rg.btcPrice || 0, 0)} · ATR rank {((rg.atrRank || 0) * 100).toFixed(0)}%</div></div>
    </div>
  );
}

function V2RegimePanel({ model }) {
  var r = model.regime || {};
  var trendPct = r.btcSma200 ? ((r.btcPrice - r.btcSma200) / r.btcSma200) * 100 : 0;
  return (
    <div className="sect" style={{marginTop:20}}>
      <div style={{display:"flex",alignItems:"baseline",justifyContent:"space-between",flexWrap:"wrap",gap:8}}>
        <div>BTC regime</div>
        <div className="mono dim" style={{fontSize:11,textTransform:"none",letterSpacing:0}}>as of {$fmt.ago(r.asOf || Date.now())}</div>
      </div>
      <div className="hl-grid" style={{marginTop:4}}>
        <div className="hl-cell"><div className="h-l">State</div><div className="h-v">{r.stateLabel || "Unknown"}</div><div className="h-s">ID {r.state || "—"}</div></div>
        <div className="hl-cell"><div className="h-l">BTC price</div><div className="h-v mono">{$fmt.usd(r.btcPrice || 0, 2)}</div><div className="h-s">SMA200 {$fmt.usd(r.btcSma200 || 0, 2)}</div></div>
        <div className="hl-cell"><div className="h-l">Trend vs SMA200</div><div className="h-v" style={{color:trendPct >= 0 ? "var(--pos)" : "var(--neg)"}}>{trendPct >= 0 ? "+" : ""}{trendPct.toFixed(2)}%</div><div className="h-s">ATR rank {(100 * (r.atrRank || 0)).toFixed(0)}% · THR {(100 * (r.volThreshold || 0)).toFixed(0)}%</div></div>
        <div className="hl-cell"><div className="h-l">Multipliers</div><div className="h-v mono">{(r.longMult || 0).toFixed(1)}× / {(r.shortMult || 0).toFixed(1)}×</div><div className="h-s">long / short</div></div>
      </div>
      <div style={{border:"1px solid var(--line)",borderTop:"none",background:"var(--bg-2)",padding:"10px 14px"}}>
        <div className="uc dim" style={{fontSize:10,marginBottom:6}}>Recent history (12 cycles)</div>
        <div style={{display:"flex",gap:2}}>
          {(r.history || []).slice(-12).map(function(h, i) {
            var c = h.state === "A" ? "var(--pos)" : (h.state === "B" ? "var(--warn)" : (h.state === "C" ? "var(--info)" : "var(--neg)"));
            return <span key={i} title={(h.state || "—") + " · " + (h.t || "")} style={{display:"inline-block",width:14,height:16,background:c,opacity:0.85}}/>;
          })}
          {(!r.history || !r.history.length) && <span className="dim" style={{fontSize:12}}>No regime history available.</span>}
        </div>
      </div>
    </div>
  );
}

function V2PortfolioPage({ model, setRoute, onAction }) {
  var [sSort, setSSort] = useState({ key: "equity", dir: "desc" });
  var [pSort, setPSort] = useState({ key: "pnl", dir: "desc" });
  var strategies = _v2SortRows(model.strategies, sSort.key, sSort.dir);
  var positions = _v2SortRows(model.positions, pSort.key, pSort.dir);
  var failedEntries = model.failedEntries || [];
  var errorRows = (model.alerts || []).filter(function(a) { return a.level === "warn" || a.level === "err"; }).slice(0, 100);
  var venueSnapshots = model.venueSnapshots || {};
  var openKeySet = (function() {
    var m = {};
    (positions || []).forEach(function(p) { m[String(p.sym || "") + ":" + String(p.dir || "")] = true; });
    return m;
  })();
  var orphanRows = (function() {
    var out = [];
    Object.keys(venueSnapshots || {}).forEach(function(k) {
      var snap = venueSnapshots[k] || {};
      if (snap.available === false) return;
      var ts = Number(snap.ts_ms || 0) || 0;
      var age = ts ? $fmt.ago(ts) : "—";
      (snap.positions || []).forEach(function(p) {
        var sym = String(p.logical_symbol || p.symbol || p.venue_symbol || "").toUpperCase();
        if (!sym) return;
        var dir = String(p.direction || "long").toLowerCase();
        var key = sym + ":" + dir;
        if (openKeySet[key]) return;
        out.push({
          key: k + ":" + key,
          venue: String(snap.venue || "").toUpperCase() || k.split(":", 1)[0] || "BINANCE",
          account: String(snap.account_type || "").toLowerCase() || k.split(":")[1] || "futures",
          strat: snap.strategy_id,
          sym: sym,
          dir: dir,
          qty: p.quantity,
          entry: p.entry_price,
          mark: p.mark_price,
          upnl: p.unrealized_pnl,
          age: age,
          ts: ts,
        });
      });
    });
    out.sort(function(a, b) { return (b.ts || 0) - (a.ts || 0); });
    return out.slice(0, 200);
  })();
  var sortHdr = function(label, state, setState, key, cls) {
    return (
      <th className={cls || ""}>
        <button className="ibtn" style={{height:22,padding:"0 6px",fontSize:10}} onClick={function(){ setState(_v2NextSort(state, key)); }}>
          {label} {state.key === key ? (state.dir === "desc" ? "↓" : "↑") : ""}
        </button>
      </th>
    );
  };
  return (
    <>
      <div className="page-head">
        <div>
          <div className="page-crumb">Overview</div>
          <div className="page-title">Portfolio</div>
        </div>
        <div style={{display:"flex",gap:8,alignItems:"center"}}>
          <span className={"chip " + (NTData.sseConnected ? "pos" : "warn")}><span className={"dot " + (NTData.sseConnected ? "pos" : "warn")}></span>{NTData.sseConnected ? "live stream" : "reconnecting"}</span>
        </div>
      </div>
      <V2AggKpiStrip model={model}/>
      <V2RegimePanel model={model}/>

      <div className="sect">Strategies</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        <table className="row-tbl">
          <thead><tr>
            {sortHdr("Strategy", sSort, setSSort, "name")}
            {sortHdr("Status", sSort, setSSort, "status")}
            {sortHdr("Equity", sSort, setSSort, "equity", "r")}
            {sortHdr("PnL today", sSort, setSSort, "pnlToday", "r")}
            {sortHdr("Unreal", sSort, setSSort, "pnlUnrealised", "r")}
            {sortHdr("7d", sSort, setSSort, "pnl7d", "r")}
            {sortHdr("Positions", sSort, setSSort, "openPositions", "r")}
            {sortHdr("Trend", sSort, setSSort, "pnl7d", "c")}
            <th className="r">Actions</th>
          </tr></thead>
          <tbody>
            {strategies.map(function(s) {
              var stratAlerts = (model.alerts || []).filter(function(a) { return String(a.strat || "") === String(s.code || ""); });
              var topAlert = stratAlerts[0];
              var spark = [0, (s.pnl7d || 0) * 0.35, (s.pnl7d || 0) * 0.8, s.pnl7d || 0];
              return (
                <tr key={s.id} className="clickable" onClick={() => setRoute("strategy:" + s.id)}>
                  <td>
                    <div style={{display:"flex",alignItems:"center",gap:10}}>
                      <span className="mono dim row-code" style={{fontSize:10,letterSpacing:"0.08em"}} title={s.code}>{s.code}</span>
                      <div>
                        <div style={{fontWeight:500,fontSize:13.5,display:"flex",alignItems:"center",gap:8}}>
                          <span className="row-name" title={s.name}>{s.name}</span>
                          {stratAlerts.length > 0 && <span className={"row-alert " + (topAlert && topAlert.level === "err" ? "err" : "warn")} title={stratAlerts.map(function(a) { return a.title || "alert"; }).join(" · ")}>△ {stratAlerts.length} alert{stratAlerts.length > 1 ? "s" : ""}</span>}
                        </div>
                        <div className="dim" style={{fontSize:11,fontFamily:"var(--font-mono)"}}>{s.venue} · {s.mode}</div>
                      </div>
                    </div>
                  </td>
                  <td><span className={"s-dot " + statusClass(s.status)}></span><span style={{fontSize:12}}>{statusLabel(s.status)}</span></td>
                  <td className="r mono tnum">{$fmt.usd(s.equity || 0, 0)}</td>
                  <td className="r mono tnum" style={{color:(s.pnlToday || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(s.pnlToday || 0)}</td>
                  <td className="r mono tnum" style={{color:(s.pnlUnrealised || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(s.pnlUnrealised || 0)}</td>
                  <td className="r mono tnum" style={{color:(s.pnl7d || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(s.pnl7d || 0, 0)}</td>
                  <td className="r mono" title={"cap " + String(s.maxLong || 0) + "L/" + String(s.maxShort || 0) + "S"}>{s.openPositions}<span className="dim"> · {s.openLong}L/{s.openShort}S</span></td>
                  <td className="c"><div style={{display:"inline-block",color:(s.pnl7d || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}><Spark values={spark} w={90} h={22} area={false}/></div></td>
                  <td className="r" onClick={function(e){e.stopPropagation();}}>
                    <div className="ibtn-row" style={{justifyContent:"flex-end"}}>
                      {statusClass(s.status) === "running"
                        ? <button className="ibtn warn" onClick={() => onAction({ kind:"pause", sid:s.id, title:"Pause entries", scope:s.code + " · " + s.name, severity:"med", description:"Stop new entries for this strategy." })}>Pause</button>
                        : <button className="ibtn" onClick={() => onAction({ kind:"resume", sid:s.id, title:"Resume entries", scope:s.code + " · " + s.name, severity:"med", description:"Resume new entries for this strategy." })}>Resume</button>}
                      <button className="ibtn neg" onClick={() => onAction({ kind:"exit_all", sid:s.id, title:"Exit all positions", scope:s.code + " · " + s.openPositions + " open", severity:"high", confirmWord:"EXIT " + s.code, description:"Force exit all open legs for this strategy." })}>Exit all</button>
                    </div>
                  </td>
                </tr>
              );
            })}
            {model.strategies.length === 0 && <tr><td colSpan={9} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No strategies registered.</td></tr>}
          </tbody>
        </table>
      </div>

      {failedEntries.length > 0 && (
        <>
          <div className="sect">Failed entries · action required</div>
          <div style={{border:"1px solid color-mix(in oklab, var(--warn) 30%, var(--line))",background:"var(--bg-2)"}}>
            <table className="row-tbl">
              <thead><tr><th>When</th><th>Strategy</th><th>Symbol</th><th>Side</th><th className="r">Qty</th><th className="r">Px</th><th>Error</th><th className="r">Actions</th></tr></thead>
              <tbody>
                {failedEntries.map(function(e) {
                  return (
                    <tr key={e.id}>
                      <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(e.t || Date.now())}</td>
                      <td className="mono" style={{fontSize:12}}>{e.strat || "SYS"}</td>
                      <td className="mono">{e.sym || "—"}</td>
                      <td><span className={"chip " + (String(e.side || "").indexOf("sell") >= 0 ? "neg" : "pos")} style={{fontSize:10}}>{String(e.side || "n/a").toUpperCase()}</span></td>
                      <td className="r mono">{e.qty ? Number(e.qty).toLocaleString() : "—"}</td>
                      <td className="r mono">{e.px ? $fmt.px(e.px) : "—"}</td>
                      <td><div style={{fontSize:12,color:"var(--warn)",fontFamily:"var(--font-mono)"}}>{e.err || "rejected"}</div><div className="dim" style={{fontSize:11,marginTop:2}}>{e.hint || "check risk/config and retry"}</div></td>
                      <td className="r"><div className="ibtn-row" style={{justifyContent:"flex-end"}}><button className="ibtn">Retry</button><button className="ibtn">Modify…</button><button className="ibtn warn">Skip</button></div></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      <div className="sect">Open positions</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        <table className="row-tbl" style={{tableLayout:"fixed"}}>
          <thead><tr>
            {sortHdr("Symbol", pSort, setPSort, "sym")}
            {sortHdr("Strategy", pSort, setPSort, "strat")}
            {sortHdr("Side", pSort, setPSort, "dir")}
            {sortHdr("Qty", pSort, setPSort, "qty", "r")}
            {sortHdr("Entry", pSort, setPSort, "entry", "r")}
            {sortHdr("LTP", pSort, setPSort, "last", "r")}
            {sortHdr("PnL", pSort, setPSort, "pnl", "r")}
            {sortHdr("SL", pSort, setPSort, "stop", "r")}
            {sortHdr("ATR", pSort, setPSort, "atr", "r")}
            {sortHdr("LTP Age", pSort, setPSort, "age", "r")}
          </tr></thead>
          <tbody>
            {positions.map(function(p) {
              return (
                <tr key={p.id} className="clickable" onClick={() => setRoute("strategy:" + p.strategy_id + "?focus=" + encodeURIComponent(p.id))}>
                  <td className="mono" style={{fontWeight:500}}>{p.sym}</td>
                  <td><span className="chip" style={{fontSize:10}}>{p.strat || "—"}</span></td>
                  <td><span className={"chip " + (p.dir === "long" ? "pos" : "neg")} style={{fontSize:10}}>{p.dir.toUpperCase()}</span></td>
                  <td className="r mono">{p.qty < 1 ? Number(p.qty || 0).toFixed(3) : Number(p.qty || 0).toLocaleString()}</td>
                  <td className="r mono tnum">{p.entry ? $fmt.px(p.entry) : "—"}</td>
                  <td className="r mono tnum">{p.last != null ? $fmt.px(p.last) : "—"}</td>
                  <td className={"r mono tnum " + ((p.dataOk && p.pnl != null) ? ((p.pnl >= 0) ? "pos" : "neg") : "warn")} title={(!p.dataOk && p.qualityIssues && p.qualityIssues.length) ? ("Incomplete: " + p.qualityIssues.join(", ")) : ""}>
                    {(p.dataOk && p.pnl != null) ? $fmt.signedUsd(p.pnl) : "⚠ INCOMPLETE"}
                  </td>
                  <td className="r mono tnum">{p.stop != null ? $fmt.px(p.stop) : "—"}</td>
                  <td className="r mono tnum">{p.atr != null ? $fmt.px(p.atr) : "—"}</td>
                  <td className="r mono dim" style={{fontSize:11}}>{p.age}</td>
                </tr>
              );
            })}
            {positions.length === 0 && <tr><td colSpan={10} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No open positions.</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="sect">Orphan venue positions</div>
      <div className="card card-pad mb" style={{border:"1px solid var(--line)",background:"var(--bg-2)"}}>
        <div className="dim" style={{fontSize:12}}>
          Venue-truth snapshot published by strategy containers (manager has no Binance secrets). Rows here mean: venue reports an open position, but it is not present in the canonical open positions list (NT/PG).
        </div>
        {orphanRows.length === 0 ? (
          <div className="mono dim" style={{marginTop:10,fontSize:12}}>No orphan positions detected from the latest snapshots.</div>
        ) : (
          <div style={{marginTop:12,overflow:"hidden",border:"1px solid var(--line)"}}>
            <table className="row-tbl" style={{tableLayout:"fixed"}}>
              <thead><tr>
                <th>Venue</th>
                <th>Account</th>
                <th>Symbol</th>
                <th>Side</th>
                <th className="r">Qty</th>
                <th className="r">Entry</th>
                <th className="r">Mark</th>
                <th className="r">uPnL</th>
                <th className="r">Age</th>
                <th>Source</th>
              </tr></thead>
              <tbody>
                {orphanRows.map(function(r) {
                  var up = _parseMetaNumber(r.upnl);
                  return (
                    <tr key={r.key}>
                      <td className="mono">{r.venue}</td>
                      <td className="mono dim" style={{fontSize:11}}>{r.account}</td>
                      <td className="mono" style={{fontWeight:500}}>{r.sym}</td>
                      <td><span className={"chip " + (r.dir === "long" ? "pos" : "neg")} style={{fontSize:10}}>{r.dir.toUpperCase()}</span></td>
                      <td className="r mono tnum">{r.qty != null && r.qty !== "" ? String(r.qty) : "—"}</td>
                      <td className="r mono tnum">{r.entry && r.entry !== "0" ? $fmt.px(_parseMetaNumber(r.entry) || 0) : "—"}</td>
                      <td className="r mono tnum">{r.mark && r.mark !== "0" ? $fmt.px(_parseMetaNumber(r.mark) || 0) : "—"}</td>
                      <td className={"r mono tnum " + (up != null && up >= 0 ? "pos" : "neg")}>{up != null ? $fmt.signedUsd(up) : "—"}</td>
                      <td className="r mono dim" style={{fontSize:11}}>{r.age}</td>
                      <td className="mono dim" style={{fontSize:11}}>{r.strat || "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {(cacheIntegrityFails.length > 0 || posCheckDiscrepancies.length > 0) && (
        <>
          <div className="sect" style={{color:"var(--neg)"}}>Critical — NT Engine Integrity</div>
          <div style={{border:"1px solid var(--neg)",background:"var(--bg-2)",overflow:"hidden"}}>
            <table className="row-tbl">
              <thead><tr><th>When</th><th>Type</th><th>Strategy</th><th>Detail</th></tr></thead>
              <tbody>
                {cacheIntegrityFails.map(function(a, i) {
                  return (
                    <tr key={"ci-" + i}>
                      <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(_v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now())}</td>
                      <td><span className="chip neg" style={{fontSize:10}}>CACHE INTEGRITY</span></td>
                      <td className="mono dim">{_v2ShortSid(a.strategy_id || "sys")}</td>
                      <td>{a.message || a.detail || "NT cache state mismatch"}</td>
                    </tr>
                  );
                })}
                {posCheckDiscrepancies.map(function(a, i) {
                  return (
                    <tr key={"pd-" + i}>
                      <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(_v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now())}</td>
                      <td><span className="chip neg" style={{fontSize:10}}>POS DISCREPANCY</span></td>
                      <td className="mono dim">{_v2ShortSid(a.strategy_id || "sys")}</td>
                      <td>{(a.instrument_id || "") + " · " + (a.detail || a.message || "NT vs venue mismatch")}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      {Object.keys(reconStatus).length > 0 && (
        <>
          <div className="sect">Reconciliation Status</div>
          <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
            <table className="row-tbl">
              <thead><tr><th>Strategy</th><th>Status</th><th>Open/Venue</th><th>Matched</th><th>Unmatched</th><th>Last Check</th></tr></thead>
              <tbody>
                {Object.entries(reconStatus).map(function(entry) {
                  var sid = entry[0]; var r = entry[1] || {};
                  var ok = r.status === "ok" || r.matched_pct >= 100;
                  return (
                    <tr key={sid}>
                      <td className="mono">{_v2ShortSid(sid)}</td>
                      <td><span className={"chip " + (ok ? "pos" : "warn")} style={{fontSize:10}}>{String(r.status || "unknown").toUpperCase()}</span></td>
                      <td className="r mono">{r.open_count != null ? r.open_count : "—"} / {r.venue_count != null ? r.venue_count : "—"}</td>
                      <td className="r mono">{r.matched != null ? r.matched : "—"}</td>
                      <td className="r mono">{r.unmatched > 0 ? <span style={{color:"var(--neg)"}}>{r.unmatched}</span> : (r.unmatched != null ? r.unmatched : "—")}</td>
                      <td className="mono dim" style={{fontSize:11}}>{r.ts_ms ? $fmt.ago(_v2ToMs(r.ts_ms) || Date.now()) : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      {reconAlerts.length > 0 && (
        <>
          <div className="sect">Reconciliation Alerts · {reconAlerts.length}</div>
          <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
            <table className="row-tbl">
              <thead><tr><th>When</th><th>Strategy</th><th>Type</th><th>Detail</th></tr></thead>
              <tbody>
                {reconAlerts.map(function(a, i) {
                  return (
                    <tr key={"ra-" + i}>
                      <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(_v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now())}</td>
                      <td className="mono dim">{_v2ShortSid(a.strategy_id || "sys")}</td>
                      <td><span className="chip warn" style={{fontSize:10}}>{String(a.alert_type || "RECON").toUpperCase()}</span></td>
                      <td>{a.message || a.detail || "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      {Object.keys(riskStateByStrategy).length > 0 && (
        <>
          <div className="sect">Risk State · Drawdown HWM</div>
          <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
            <table className="row-tbl">
              <thead><tr><th>Strategy</th><th>Peak Equity</th><th>Current</th><th>Drawdown</th><th>Halted</th><th>Updated</th></tr></thead>
              <tbody>
                {Object.entries(riskStateByStrategy).map(function(entry) {
                  var sid = entry[0]; var r = entry[1] || {};
                  var dd = r.drawdown_pct != null ? Number(r.drawdown_pct) : null;
                  return (
                    <tr key={sid}>
                      <td className="mono">{_v2ShortSid(sid)}</td>
                      <td className="r mono tnum">{r.peak_equity != null ? $fmt.usd(r.peak_equity) : "—"}</td>
                      <td className="r mono tnum">{r.current_equity != null ? $fmt.usd(r.current_equity) : "—"}</td>
                      <td className={"r mono tnum " + (dd != null && dd < -5 ? "neg" : dd != null && dd < -2 ? "warn" : "")}>{dd != null ? dd.toFixed(2) + "%" : "—"}</td>
                      <td>{r.halted ? <span className="chip neg" style={{fontSize:10}}>HALTED</span> : <span className="chip pos" style={{fontSize:10}}>OK</span>}</td>
                      <td className="mono dim" style={{fontSize:11}}>{r.ts_ms ? $fmt.ago(_v2ToMs(r.ts_ms) || Date.now()) : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      {externalOrders.length > 0 && (
        <>
          <div className="sect">External Orders · {externalOrders.length}</div>
          <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
            <table className="row-tbl">
              <thead><tr><th>When</th><th>Strategy</th><th>Symbol</th><th>Side</th><th>Qty</th><th>Price</th><th>Source</th></tr></thead>
              <tbody>
                {externalOrders.map(function(a, i) {
                  var side = String(a.side || a.order_side || "").toLowerCase();
                  return (
                    <tr key={"eo-" + i}>
                      <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(_v2ToMs(a.ts_ms || a.ts_event || Date.now()) || Date.now())}</td>
                      <td className="mono dim">{_v2ShortSid(a.strategy_id || "sys")}</td>
                      <td className="mono" style={{fontWeight:500}}>{a.instrument_id || a.symbol || "—"}</td>
                      <td>{side ? <span className={"chip " + (side.indexOf("sell") >= 0 ? "neg" : "pos")} style={{fontSize:10}}>{side.toUpperCase()}</span> : "—"}</td>
                      <td className="r mono">{a.quantity != null ? a.quantity : "—"}</td>
                      <td className="r mono">{a.price != null ? $fmt.px(a.price) : "—"}</td>
                      <td className="mono dim" style={{fontSize:11}}>{a.source || "external"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      <div className="sect">Errors & Alerts</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        <table className="row-tbl">
          <thead><tr><th>When</th><th>Level</th><th>Scope</th><th>Title</th><th>Details</th></tr></thead>
          <tbody>
            {errorRows.map(function(e, i) {
              return (
                <tr key={i}>
                  <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(e.t || Date.now())}</td>
                  <td><span className={"chip " + (e.level === "err" ? "neg" : "warn")} style={{fontSize:10}}>{String(e.level || "warn").toUpperCase()}</span></td>
                  <td className="mono dim" style={{fontSize:11}}>{e.strat || "system"}</td>
                  <td style={{fontWeight:500}}>{e.title || "Alert"}</td>
                  <td className="dim">{e.body || "—"}</td>
                </tr>
              );
            })}
            {errorRows.length === 0 && <tr><td colSpan={5} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No active warnings.</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  );
}

function V2StrategyPage({ model, sid, setRoute, onAction }) {
  var sidRaw = String(sid || "");
  var sidOnly = sidRaw.split("?")[0];
  var focus = null;
  if (sidRaw.indexOf("?") >= 0) {
    try {
      var q = sidRaw.split("?")[1] || "";
      q.split("&").forEach(function(kv) {
        var parts = kv.split("=");
        if (parts[0] === "focus") focus = decodeURIComponent(parts.slice(1).join("=") || "");
      });
    } catch (e) {}
  }
  var s = model.strategies.find(function(x) { return x.id === sidOnly; }) || model.strategies[0];
  var [tab, setTab] = useState("overview");
  var [view, setView] = useState(localStorage.getItem("v2_strategy_view") || "compact");
  var [range, setRange] = useState("All");
  var [posSort, setPosSort] = useState({ key: "pnl", dir: "desc" });
  var [ordSort, setOrdSort] = useState({ key: "t", dir: "desc" });
  var [equity, setEquity] = useState([]);
  var [flashPos, setFlashPos] = useState(null);
  var positions = _v2SortRows(model.positions.filter(function(p) { return p.strategy_id === (s && s.id); }), posSort.key, posSort.dir);
  var orders = _v2SortRows(model.fills.filter(function(f) { return f.strat === (s && s.id); }).slice(0, 200), ordSort.key, ordSort.dir);
  var stratAlerts = (model.alerts || []).filter(function(a) { return String(a.strat || "") === String(s && s.code || ""); });

  useEffect(function() {
    if (!focus) return;
    setFlashPos(focus);
    setTimeout(function() { setFlashPos(null); }, 2500);
    setTimeout(function() {
      try {
        var el = document.getElementById("pos-" + focus);
        if (el && el.scrollIntoView) el.scrollIntoView({ behavior: "smooth", block: "center" });
      } catch (e) {}
    }, 50);
  }, [focus, sidOnly]);

  useEffect(function() {
    if (!s) return;
    apiFetch("/api/v1/strategies/" + s.id + "/equity").then(function(r) { return r.json(); }).then(function(rows) {
      var series = Array.isArray(rows) ? rows.map(function(e) { return _firstPresentNumber(e.equity, e.value, 0) || 0; }).filter(function(v) { return Number.isFinite(v); }) : [];
      setEquity(series);
    }).catch(function() { setEquity([]); });
  }, [s && s.id]);
  useEffect(function() { localStorage.setItem("v2_strategy_view", view); }, [view]);

  if (!s) return <div className="dim">No strategy selected.</div>;
  var eqSliced = (function() {
    var n = equity.length;
    if (!n) return [];
    if (range === "1W") return equity.slice(Math.max(0, n - 7));
    if (range === "1M") return equity.slice(Math.max(0, n - 30));
    if (range === "3M") return equity.slice(Math.max(0, n - 90));
    return equity;
  })();
  var sortHdr = function(label, state, setState, key, cls) {
    return (
      <th className={cls || ""}>
        <button className="ibtn" style={{height:22,padding:"0 6px",fontSize:10}} onClick={function(){ setState(_v2NextSort(state, key)); }}>
          {label} {state.key === key ? (state.dir === "desc" ? "↓" : "↑") : ""}
        </button>
      </th>
    );
  };
  // AL-P3-CFG-004: InstrumentClass conditional rendering
  // Derive account_type from published account state; default futures for backwards compat.
  var _acctState = (NTData._accountState && NTData._accountState.strategies && NTData._accountState.strategies[s.id]) || {};
  var isFutures = String(_acctState.account_type || "futures").toLowerCase() !== "spot";

  var cfg = (NTData.strategyMeta && NTData.strategyMeta[s.id]) || {};
  var cfgRows = Object.keys(cfg).map(function(k) {
    var row = cfg[k] || {};
    return { key: k, value: row.value, updated_at: row.updated_at };
  }).sort(function(a, b) { return a.key.localeCompare(b.key); });

  return (
    <>
      <div className="page-head">
        <div>
          <div className="page-crumb"><a onClick={() => setRoute("portfolio")}>← Portfolio</a> · {s.code}</div>
          <div className="page-title">{s.name}</div>
          <div className="dim" style={{fontSize:12,marginTop:4,fontFamily:"var(--font-mono)"}}>{s.container} · {s.venue} · {s.mode}</div>
        </div>
        <div style={{display:"flex",gap:10,alignItems:"center",flexWrap:"wrap"}}>
          <span><span className={"s-dot " + statusClass(s.status)}></span>{statusLabel(s.status)}</span>
          <div className="view-seg">
            <button className={view === "compact" ? "on" : ""} onClick={() => setView("compact")}>Compact</button>
            <button className={view === "detailed" ? "on" : ""} onClick={() => setView("detailed")}>Detailed</button>
          </div>
          <div className="ibtn-row">
            {statusClass(s.status) === "running"
              ? <button className="ibtn warn" onClick={() => onAction({ kind:"pause", sid:s.id, title:"Pause entries", scope:s.code, severity:"med", description:"Stop new entries for this strategy." })}>Pause</button>
              : <button className="ibtn" onClick={() => onAction({ kind:"resume", sid:s.id, title:"Resume entries", scope:s.code, severity:"med", description:"Resume entries for this strategy." })}>Resume</button>}
            <button className="ibtn neg" onClick={() => onAction({ kind:"exit_all", sid:s.id, title:"Exit all positions", scope:s.code + " · " + positions.length + " open", severity:"high", confirmWord:"EXIT " + s.code, description:"Force exit all legs for this strategy." })}>Exit all</button>
          </div>
        </div>
      </div>

      <div className="kpi-strip">
        <div className="kpi"><div className="k-l">Equity</div><div className="k-v tnum">{$fmt.usd(s.equity || 0, 0)}</div><div className="k-s">init {$fmt.usd(s.initEquity || s.equity || 0, 0)}</div></div>
        <div className="kpi"><div className="k-l">PnL today</div><div className="k-v tnum" style={{color:(s.pnlToday || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(s.pnlToday || 0)}</div><div className="k-s">realised {$fmt.signedUsd(s.pnlRealisedToday || 0)} · unreal {$fmt.signedUsd(s.pnlUnrealised || 0)}</div></div>
        <div className="kpi"><div className="k-l">PnL 7d</div><div className="k-v tnum" style={{color:(s.pnl7d || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}>{$fmt.signedUsd(s.pnl7d || 0, 0)}</div><div className="k-s">{Number.isFinite(s.pnl7dPct) ? $fmt.pct(s.pnl7dPct) : "—"}</div></div>
        <div className="kpi"><div className="k-l">Open legs</div><div className="k-v tnum">{positions.length}</div><div className="k-s">max {s.maxLong}L/{s.maxShort}S</div></div>
        <div className="kpi"><div className="k-l">Last signal</div><div className="k-v mono" style={{fontSize:18}}>{s.lastSignal ? $fmt.ago(s.lastSignal) : "—"}</div><div className="k-s">{s.trades || 0} trades total</div></div>
      </div>

      {stratAlerts.length > 0 && (
        <div className="strat-alerts">
          {stratAlerts.map(function(a, i) {
            return (
              <div key={i} className={"strat-alert " + (a.level === "err" ? "err" : "warn")}>
                <span className={"chip " + (a.level === "err" ? "neg" : "warn")} style={{fontSize:10}}>{String(a.level || "warn").toUpperCase()}</span>
                <span style={{fontWeight:500,fontSize:13}}>{a.title || "Alert"}</span>
                <span className="dim" style={{fontSize:12}}>{a.body || "—"}</span>
                <span className="mono dim" style={{fontSize:11,marginLeft:"auto"}}>{$fmt.ago(a.t || Date.now())}</span>
              </div>
            );
          })}
        </div>
      )}

      <div className="sub-tabs" style={{marginTop:20}}>
        <button className={tab === "overview" ? "on" : ""} onClick={() => setTab("overview")}>Positions</button>
        <button className={tab === "orders" ? "on" : ""} onClick={() => setTab("orders")}>Orders</button>
        <button className={tab === "actions" ? "on" : ""} onClick={() => setTab("actions")}>Actions</button>
        {view === "detailed" && <button className={tab === "risk" ? "on" : ""} onClick={() => setTab("risk")}>{isFutures ? "Risk & Funding" : "Risk"}</button>}
        {view === "detailed" && <button className={tab === "plan" ? "on" : ""} onClick={() => setTab("plan")}>Plan</button>}
        {view === "detailed" && <button className={tab === "config" ? "on" : ""} onClick={() => setTab("config")}>Config</button>}
      </div>

      {tab === "overview" && (
        <>
          <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",padding:16,marginBottom:16}}>
            <div style={{display:"flex",justifyContent:"space-between",alignItems:"center",marginBottom:8,flexWrap:"wrap",gap:8}}>
              <div className="uc dim">Equity curve</div>
              <div className="view-seg">
                {["1W","1M","3M","All"].map(function(rg){ return <button key={rg} className={range === rg ? "on" : ""} onClick={() => setRange(rg)}>{rg}</button>; })}
              </div>
            </div>
            <div style={{color:(s.pnl30d || 0) >= 0 ? "var(--pos)" : "var(--neg)"}}><Spark values={eqSliced} w={1000} h={220} area={true} responsive={true}/></div>
          </div>
          <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
            <table className="row-tbl">
              <thead><tr>
                {sortHdr("Symbol", posSort, setPosSort, "sym")}
                {sortHdr("Side", posSort, setPosSort, "dir")}
                {sortHdr("Qty", posSort, setPosSort, "qty", "r")}
                {sortHdr("Entry", posSort, setPosSort, "entry", "r")}
                {sortHdr("LTP", posSort, setPosSort, "last", "r")}
                {sortHdr("PnL", posSort, setPosSort, "pnl", "r")}
                {sortHdr("PnL %", posSort, setPosSort, "pnlPct", "r")}
                {sortHdr("SL", posSort, setPosSort, "stop", "r")}
                {sortHdr("ATR", posSort, setPosSort, "atr", "r")}
                <th className="r">Actions</th>
              </tr></thead>
              <tbody>
                {positions.map(function(p) {
                  return (
                    <tr key={p.id} id={"pos-" + p.id} className={flashPos && String(flashPos) === String(p.id) ? "row-flash" : ""}>
                      <td className="mono" style={{fontWeight:500}}>{p.sym}</td>
                      <td><span className={"chip " + (p.dir === "long" ? "pos" : "neg")} style={{fontSize:10}}>{p.dir.toUpperCase()}</span></td>
                      <td className="r mono">{p.qty < 1 ? Number(p.qty || 0).toFixed(3) : Number(p.qty || 0).toLocaleString()}</td>
                      <td className="r mono tnum">{p.entry ? $fmt.px(p.entry) : "—"}</td>
                      <td className="r mono tnum">{p.last != null ? $fmt.px(p.last) : "—"}</td>
                      <td className={"r mono tnum " + ((p.dataOk && p.pnl != null) ? ((p.pnl >= 0) ? "pos" : "neg") : "warn")}>{(p.dataOk && p.pnl != null) ? $fmt.signedUsd(p.pnl) : "⚠ INCOMPLETE"}</td>
                      <td className={"r mono tnum " + ((p.pnlPct || 0) >= 0 ? "pos" : "neg")}>{Number.isFinite(p.pnlPct) ? $fmt.pct(p.pnlPct) : "—"}</td>
                      <td className="r mono tnum">{p.stop != null ? $fmt.px(p.stop) : "—"}</td>
                      <td className="r mono tnum">{p.atr != null ? $fmt.px(p.atr) : "—"}</td>
                      <td className="r">
                        <div className="ibtn-row" style={{justifyContent:"flex-end"}}>
                          <button className="ibtn warn" disabled={p.isDust} title={p.isDust ? "Below Binance min notional; cannot submit a market exit. Reconcile or ignore as dust." : ""} onClick={() => onAction({ kind:"close_position", sid:s.id, tradeId:p.id, symbol:p.sym, ntPositionId:p.ntPositionId, allowUnmanaged:p.isUnmanaged, title:"Force-exit leg", scope:s.code + " · " + p.sym, severity:"high", confirmWord:"EXIT", description:(p.isUnmanaged ? "Close this venue-reconciled/unmanaged spot row at market using venue free quantity." : "Close this managed NT position at market.") })}>{p.isDust ? "Dust" : "Exit"}</button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {positions.length === 0 && <tr><td colSpan={10} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No open positions.</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      )}

      {tab === "orders" && (
        <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
          <table className="row-tbl">
            <thead><tr>
              {sortHdr("When", ordSort, setOrdSort, "t")}
              {sortHdr("Event", ordSort, setOrdSort, "kind")}
              {sortHdr("Symbol", ordSort, setOrdSort, "sym")}
              {sortHdr("Side", ordSort, setOrdSort, "side")}
              {sortHdr("Px", ordSort, setOrdSort, "px", "r")}
              {sortHdr("Qty", ordSort, setOrdSort, "qty", "r")}
              {sortHdr("Fee", ordSort, setOrdSort, "fee", "r")}
            </tr></thead>
            <tbody>
              {orders.map(function(f) {
                return (
                  <tr key={f.id}>
                    <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(f.t)}</td>
                    <td className="mono dim" style={{fontSize:11}}>{f.kind}</td>
                    <td className="mono" style={{fontWeight:500}}>{f.sym}</td>
                    <td><span className={"chip " + (String(f.side || "").indexOf("sell") >= 0 ? "neg" : "pos")} style={{fontSize:10}}>{String(f.side || "n/a").toUpperCase()}</span></td>
                    <td className="r mono">{f.px ? $fmt.px(f.px) : "—"}</td>
                    <td className="r mono">{f.qty ? Number(f.qty).toLocaleString() : "—"}</td>
                    <td className="r mono dim">{f.fee ? Number(f.fee).toFixed(4) : "—"}</td>
                  </tr>
                );
              })}
              {orders.length === 0 && <tr><td colSpan={7} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No order events found.</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      {tab === "actions" && (
        <div className="ctl-grid" style={{gridTemplateColumns:"1fr"}}>
          <div className="ctl-card">
            <h4>Strategy controls</h4>
            <div className="ctl-row"><div><div className="ctl-t">Pause entries</div><div className="ctl-d">Stop opening new positions. Existing legs remain managed.</div></div><button className="ibtn warn" onClick={() => onAction({ kind:"pause", sid:s.id, title:"Pause entries", scope:s.code, severity:"med", description:"Stop new entries for this strategy." })}>Pause</button></div>
            <div className="ctl-row"><div><div className="ctl-t">Resume entries</div><div className="ctl-d">Re-enable entry execution for this strategy.</div></div><button className="ibtn" onClick={() => onAction({ kind:"resume", sid:s.id, title:"Resume entries", scope:s.code, severity:"med", description:"Resume entry execution for this strategy." })}>Resume</button></div>
            <div className="ctl-row"><div><div className="ctl-t">Exit all positions</div><div className="ctl-d">Close all current legs at market and keep strategy alive.</div></div><button className="ibtn neg" onClick={() => onAction({ kind:"exit_all", sid:s.id, title:"Exit all positions", scope:s.code + " · " + positions.length + " open", severity:"high", confirmWord:"EXIT " + s.code, description:"Force exit all open positions at market." })}>Exit all</button></div>
            <div className="ctl-row"><div><div className="ctl-t">Reconcile now</div><div className="ctl-d">Trigger Binance position reconciliation cycle.</div></div><button className="ibtn" onClick={() => onAction({ kind:"reconcile", sid:s.id, title:"Reconcile now", scope:s.code, severity:"low", description:"Run reconciliation against Binance /fapi/v2/positionRisk." })}>Reconcile</button></div>
            <div className="ctl-row"><div><div className="ctl-t">Reload runtime config</div><div className="ctl-d">Apply hot-reloadable config keys without restart.</div></div><button className="ibtn" onClick={() => onAction({ kind:"reload_config", sid:s.id, title:"Reload config", scope:s.code, severity:"med", description:"Reload runtime config for this strategy." })}>Reload</button></div>
            <div className="ctl-row"><div><div className="ctl-t">Restart container</div><div className="ctl-d">Cooperative strategy restart via stop/start.</div></div><button className="ibtn warn" onClick={() => onAction({ kind:"restart_container", sid:s.id, title:"Restart container", scope:s.code, severity:"high", confirmWord:"RESTART", description:"Stop then start strategy process." })}>Restart</button></div>
            <div className="ctl-row"><div><div className="ctl-t">Stop container</div><div className="ctl-d">Stop strategy process. Positions remain on venue.</div></div><button className="ibtn neg" onClick={() => onAction({ kind:"stop_container", sid:s.id, title:"Stop container", scope:s.code, severity:"high", confirmWord:"STOP", description:"Stop strategy process." })}>Stop</button></div>
          </div>
        </div>
      )}

      {tab === "risk" && view === "detailed" && (
        <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
          <table className="row-tbl">
            <thead><tr><th>Metric</th><th className="r">Value</th><th>Notes</th></tr></thead>
            <tbody>
              <tr><td>Drawdown %</td><td className="r mono">{(s.drawdownPct || 0).toFixed(2)}%</td><td className="dim">from equity snapshots</td></tr>
              <tr><td>Open positions</td><td className="r mono">{positions.length}</td><td className="dim">live_trades open rows</td></tr>
              <tr><td>Max long / short</td><td className="r mono">{s.maxLong} / {s.maxShort}</td><td className="dim">strategy metadata config</td></tr>
              <tr><td>Open PnL</td><td className={"r mono " + ((s.pnlUnrealised || 0) >= 0 ? "pos" : "neg")}>{$fmt.signedUsd(s.pnlUnrealised || 0)}</td><td className="dim">live mark-to-market</td></tr>
              {!isFutures && (
                <tr><td>Instrument class</td><td className="r mono">SPOT</td><td className="dim">no funding, no margin</td></tr>
              )}
              {isFutures && (
                <tr><td>Instrument class</td><td className="r mono">SWAP / PERP</td><td className="dim">funding rate applies; see Config &amp; Risk → Funding</td></tr>
              )}
              {isFutures && (function() {
                var idxPrices = NTData._indexPrices || {};
                var rows = [];
                Object.keys(idxPrices).forEach(function(iid) {
                  var d = idxPrices[iid];
                  var bpct = Number(d.basis_pct || 0);
                  var bCls = "r mono " + (bpct > 0 ? "pos" : bpct < 0 ? "neg" : "");
                  rows.push(
                    <tr key={iid}>
                      <td className="mono dim" style={{fontSize:11}}>{iid.split(".")[0]}</td>
                      <td className="r mono" style={{fontSize:11}}>
                        {$fmt.px(d.index_price)} <span className={bCls} style={{fontSize:10}}>({bpct >= 0 ? "+" : ""}{bpct.toFixed(3)}%)</span>
                      </td>
                      <td className="dim" style={{fontSize:11}}>idx / basis vs mark</td>
                    </tr>
                  );
                });
                return rows.length > 0 ? rows : null;
              })()}
            </tbody>
          </table>
        </div>
      )}

      {tab === "plan" && view === "detailed" && (
        <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",padding:20}}>
          <div className="uc dim mb">Execution plan</div>
          <div style={{fontFamily:"var(--font-mono)",fontSize:12,lineHeight:1.8,color:"var(--text-2)"}}>
            <div>1. Read signal state from strategy runtime and metadata.</div>
            <div>2. Validate venue position state via reconciliation pipeline.</div>
            <div>3. Enforce risk caps before entry and maintain SL/ATR overlays.</div>
            <div>4. Emit orders via command bus and persist state to PostgreSQL.</div>
            <div>5. Refresh UI from SSE + periodic portfolio synchronization.</div>
          </div>
        </div>
      )}

      {tab === "config" && view === "detailed" && (
        <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
          <table className="row-tbl">
            <thead><tr><th>Key</th><th className="r">Value</th><th className="r">Updated</th></tr></thead>
            <tbody>
              {cfgRows.map(function(r, i) {
                return (
                  <tr key={i}>
                    <td className="mono" style={{fontWeight:500,fontSize:12}}>{r.key}</td>
                    <td className="r mono">{String(r.value)}</td>
                    <td className="r mono dim" style={{fontSize:11}}>{r.updated_at ? $fmt.ago(_v2ToMs(r.updated_at) || Date.now()) : "—"}</td>
                  </tr>
                );
              })}
              {cfgRows.length === 0 && <tr><td colSpan={3} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No strategy metadata rows found.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function V2LogsReportsPage({ model }) {
  var [kind, setKind] = useState("all");
  var [strat, setStrat] = useState("all");
  var [q, setQ] = useState("");
  var [logSort, setLogSort] = useState({ key: "t", dir: "desc" });
  var [repSort, setRepSort] = useState({ key: "t", dir: "desc" });
  var logs = _v2SortRows((model.logs || []).filter(function(r) {
    var byKind = (kind === "all") || (String(r.lv || "").toLowerCase() === kind);
    var byStrat = (strat === "all") || (String(r.strat || "") === strat);
    var byQ = !q || String(r.msg || "").toLowerCase().indexOf(q.toLowerCase()) >= 0 || String(r.sym || "").toLowerCase().indexOf(q.toLowerCase()) >= 0;
    return byKind && byStrat && byQ;
  }), logSort.key, logSort.dir);
  var reports = _v2SortRows((model.fills || []).filter(function(r) {
    var byStrat = (strat === "all") || (String(r.strat || "") === strat);
    var byQ = !q || String(r.sym || "").toLowerCase().indexOf(q.toLowerCase()) >= 0 || String(r.kind || "").toLowerCase().indexOf(q.toLowerCase()) >= 0;
    return byStrat && byQ;
  }), repSort.key, repSort.dir);
  var stratList = Array.from(new Set((model.logs || []).map(function(r) { return r.strat || "sys"; })));
  var sortHdr = function(label, state, setState, key, cls) {
    return (
      <th className={cls || ""}>
        <button className="ibtn" style={{height:22,padding:"0 6px",fontSize:10}} onClick={function(){ setState(_v2NextSort(state, key)); }}>
          {label} {state.key === key ? (state.dir === "desc" ? "↓" : "↑") : ""}
        </button>
      </th>
    );
  };
  return (
    <>
      <div className="page-head">
        <div><div className="page-crumb">Observability</div><div className="page-title">Logs &amp; Reports</div></div>
      </div>
      <div className="sect" style={{marginTop:0}}>Live events</div>
      <div className="filter-bar">
        <span className="lbl">level</span>
        {["all","info","warn","err","debug"].map(function(x){ return <button key={x} className={"chipf" + (kind === x ? " on" : "")} onClick={() => setKind(x)}>{x}</button>; })}
        <span className="lbl" style={{marginLeft:12}}>strategy</span>
        {["all"].concat(stratList).map(function(x){ return <button key={x} className={"chipf" + (strat === x ? " on" : "")} onClick={() => setStrat(x)}>{x}</button>; })}
        <input className="input search" placeholder="search…" value={q} onChange={(e) => setQ(e.target.value)}/>
        <button className="ibtn" onClick={() => _v2DownloadCsv("logs.csv", ["when","level","strategy","message"], logs.map(function(r){ return [new Date(r.t || Date.now()).toISOString(), r.lv || "info", r.strat || "sys", r.msg || ""]; }))}>Export logs CSV</button>
      </div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",maxHeight:360,overflow:"auto"}}>
        {logs.map(function(r) {
          var lv = String(r.lv || "").toLowerCase();
          return (
            <div key={r.id} className="log-line">
              <span className="dim">{$fmt.time(r.t || Date.now())}</span>
              <span className={"lv " + (lv === "error" ? "err" : lv)}>{String(lv || "info").toUpperCase().padEnd(4)}</span>
              <span className="dim strat" title={r.strat || "sys"}>{r.strat || "sys"}</span>
              <span className="msg" title={r.msg || "event"}>{r.msg || "event"}</span>
            </div>
          );
        })}
        {logs.length === 0 && <div style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No events match filters.</div>}
      </div>

      <div className="sect">Reports · Fills & Orders</div>
      <div className="filter-bar">
        <span className="lbl">strategy</span>
        {["all"].concat(stratList).map(function(x){ return <button key={x} className={"chipf" + (strat === x ? " on" : "")} onClick={() => setStrat(x)}>{x}</button>; })}
        <input className="input search" placeholder="symbol / kind…" value={q} onChange={(e) => setQ(e.target.value)}/>
        <button className="ibtn" onClick={() => _v2DownloadCsv("fills_orders.csv", ["when","strategy","symbol","side","kind","px","qty","notional","fee"], reports.map(function(r){ return [new Date(r.t || Date.now()).toISOString(), r.strat || "", r.sym || "", r.side || "", r.kind || "", r.px || "", r.qty || "", (r.px || 0) * (r.qty || 0), r.fee || 0]; }))}>Download CSV</button>
      </div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        <table className="row-tbl">
          <thead><tr>
            {sortHdr("When", repSort, setRepSort, "t")}
            {sortHdr("Strategy", repSort, setRepSort, "strat")}
            {sortHdr("Symbol", repSort, setRepSort, "sym")}
            {sortHdr("Side", repSort, setRepSort, "side")}
            {sortHdr("Kind", repSort, setRepSort, "kind")}
            {sortHdr("Px", repSort, setRepSort, "px", "r")}
            {sortHdr("Qty", repSort, setRepSort, "qty", "r")}
            <th className="r">Notional</th>
            {sortHdr("Fee", repSort, setRepSort, "fee", "r")}
          </tr></thead>
          <tbody>
            {reports.map(function(r) {
              return (
                <tr key={r.id}>
                  <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(r.t || Date.now())}</td>
                  <td className="mono dim" style={{fontSize:11}}>{r.strat || "sys"}</td>
                  <td className="mono" style={{fontWeight:500}}>{r.sym || "—"}</td>
                  <td><span className={"chip " + (String(r.side || "").indexOf("sell") >= 0 ? "neg" : "pos")} style={{fontSize:10}}>{String(r.side || "n/a").toUpperCase()}</span></td>
                  <td className="mono dim" style={{fontSize:11}}>{r.kind || "event"}</td>
                  <td className="r mono">{r.px ? $fmt.px(r.px) : "—"}</td>
                  <td className="r mono">{r.qty ? Number(r.qty).toLocaleString() : "—"}</td>
                  <td className="r mono">{(r.px && r.qty) ? $fmt.usd((r.px || 0) * (r.qty || 0), 0) : "—"}</td>
                  <td className="r mono dim">{r.fee ? Number(r.fee).toFixed(4) : "—"}</td>
                </tr>
              );
            })}
            {reports.length === 0 && <tr><td colSpan={9} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No fills/orders match filters.</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  );
}

function V2HealthPage({ model, onAction }) {
  var [cSort, setCSort] = useState({ key: "name", dir: "asc" });
  var [dSort, setDSort] = useState({ key: "lastFetch", dir: "desc" });
  var [hSort, setHSort] = useState({ key: "component_id", dir: "asc" });
  var health = model.health || {};
  var sysinfo = model.sysinfo || {};
  var commandMetrics = model.commandMetrics || {};
  var upnlMetrics = model.upnlStreamMetrics || {};
  var subsystems = (health && health.subsystems) ? health.subsystems : {};
  var pgProbe = subsystems.pg || {};
  var sqliteProbe = subsystems.sqlite || {};
  var pgUpnlProbe = subsystems.pg_upnl || {};
  var commandCounts = (commandMetrics.commands && commandMetrics.commands.counts) || {};
  var sseMetrics = commandMetrics.sse || {};
  var reaperMetrics = commandMetrics.reaper || {};
  var containers = _v2SortRows(model.containers || [], cSort.key, cSort.dir);
  var componentRows = _v2SortRows(model.componentHealth || [], hSort.key, hSort.dir);
  var datafeeds = _v2SortRows((model.datafeeds || []).concat(upnlMetrics.enabled != null ? [{
    feed: "upnl_stream",
    interval: upnlMetrics.flush_hz ? (Number(upnlMetrics.flush_hz).toFixed(2) + "Hz") : "event",
    lastFetch: upnlMetrics.upnl_metrics && upnlMetrics.upnl_metrics.last_emit_ts ? Number(upnlMetrics.upnl_metrics.last_emit_ts) * 1000 : Date.now(),
    rows: upnlMetrics.buffer_depth || 0,
    status: (pgUpnlProbe.ok === false) ? "degraded" : "ok",
  }] : []), dSort.key, dSort.dir);
  var quotes = model.quotes || [];
  var instrumentStatus = model.instrumentStatus || [];
  var reconStatusCounts = (model.positions || []).reduce(function(acc, p) {
    var st = String(p.recon_status || "ok");
    acc[st] = (acc[st] || 0) + 1;
    return acc;
  }, {});
  var unmanaged = reconStatusCounts.unmanaged || 0;
  var conflict = (reconStatusCounts.conflict || 0) + (reconStatusCounts.phantom || 0);
  var reconAlerts = (model.reconAlerts || []).slice(0, 20);
  var reconStatus = model.reconStatus || {};
  var riskStateByStrategy = model.riskStateByStrategy || {};
  var externalOrders = (model.externalOrders || []).slice(0, 20);
  var cacheIntegrityFails = model.cacheIntegrityFails || [];
  var posCheckDiscrepancies = model.posCheckDiscrepancies || [];
  var sortHdr = function(label, state, setState, key, cls) {
    return (
      <th className={cls || ""}>
        <button className="ibtn" style={{height:22,padding:"0 6px",fontSize:10}} onClick={function(){ setState(_v2NextSort(state, key)); }}>
          {label} {state.key === key ? (state.dir === "desc" ? "↓" : "↑") : ""}
        </button>
      </th>
    );
  };
  return (
    <>
      <div className="page-head">
        <div><div className="page-crumb">System</div><div className="page-title">Health</div></div>
        <div style={{display:"flex",gap:10,alignItems:"center",flexWrap:"wrap"}}>
          <span className={"chip " + (health.ok ? "pos" : "warn")}><span className={"dot " + (health.ok ? "pos" : "warn")}></span>{health.ok ? "All subsystems reporting" : "Degraded subsystem(s)"}</span>
          <span className={"chip " + (NTData.sseConnected ? "pos" : "warn")}>{NTData.sseConnected ? "SSE connected" : "SSE reconnecting"}</span>
          <button className="ibtn" onClick={function(){ fetchAllData(); }}>Refresh now</button>
        </div>
      </div>

      <div className="sect" style={{marginTop:0}}>System overview</div>
      <div className="hl-grid">
        <div className="hl-cell">
          <div className="h-l">Service</div>
          <div className="h-v">nautilus-manager</div>
          <div className="h-s">{model.strategies.length} strategies · {model.positions.length} open positions</div>
        </div>
        <div className="hl-cell">
          <div className="h-l">Command queue</div>
          <div className="h-v">{Number(commandCounts.pending || 0)} / {Number(commandCounts.processing || 0)}</div>
          <div className="h-s">pending / processing · oldest {Number(commandMetrics.commands && commandMetrics.commands.oldest_pending_age_s || 0).toFixed(0)}s</div>
        </div>
        <div className="hl-cell">
          <div className="h-l">Host resources</div>
          <div className="h-v">{sysinfo.cpu_pct != null ? Number(sysinfo.cpu_pct).toFixed(1) : "—"}% · {sysinfo.ram_pct != null ? Number(sysinfo.ram_pct).toFixed(1) : "—"}%</div>
          <div className="h-s">cpu / ram</div>
        </div>
        <div className="hl-cell">
          <div className="h-l">uPnL stream</div>
          <div className="h-v">{pgUpnlProbe.ok === false ? "Degraded" : "Healthy"}</div>
          <div className="h-s">last event age {pgUpnlProbe.last_event_age_s != null ? Number(pgUpnlProbe.last_event_age_s).toFixed(0) + "s" : "—"}</div>
        </div>
      </div>

      <div className="sect">Docker containers · {containers.length}</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        <table className="row-tbl">
          <thead><tr>
            {sortHdr("Container", cSort, setCSort, "name")}
            {sortHdr("Status", cSort, setCSort, "status")}
            {sortHdr("CPU", cSort, setCSort, "cpu", "r")}
            {sortHdr("Mem", cSort, setCSort, "mem", "r")}
            {sortHdr("Uptime", cSort, setCSort, "uptime")}
            {sortHdr("Source", cSort, setCSort, "source")}
            <th>Notes</th>
            <th className="r">Actions</th>
          </tr></thead>
          <tbody>
            {containers.map(function(c) {
              var dot = c.status === "healthy" ? "running" : (c.status === "degraded" ? "paused" : "stopped");
              var statusClass = c.status === "healthy" ? "ct-running" : (c.status === "degraded" ? "ct-degraded" : "ct-stopped");
              var isStrategy = String(c.source || "") === "strategy";
              return (
                <tr key={c.name}>
                  <td className="mono" style={{fontWeight:500,fontSize:12,maxWidth:240,overflow:"hidden",textOverflow:"ellipsis",whiteSpace:"nowrap"}} title={c.name}>{c.name}</td>
                  <td className={statusClass} style={{fontSize:12}}><span className={"s-dot " + dot}></span>{c.status}</td>
                  <td className="r mono">{Number(c.cpu || 0).toFixed(1)}%</td>
                  <td className="r mono">{Number(c.mem || 0).toFixed(1)}%</td>
                  <td className="mono dim" style={{fontSize:11}}>{c.uptime || "—"}</td>
                  <td className="mono dim" style={{fontSize:11}}>{c.source || "runtime"}</td>
                  <td className="health-note">{c.reason || c.img || "—"}</td>
                  <td className="r" onClick={function(e){e.stopPropagation();}}>
                    {isStrategy && onAction ? (
                      <div className="ibtn-row" style={{justifyContent:"flex-end"}}>
                        <button className="ibtn warn" onClick={() => onAction({ kind:"restart_container", sid:c.name, title:"Restart container", scope:_v2ShortSid(c.name), severity:"high", confirmWord:"RESTART", description:"Stop then start strategy process." })}>Restart</button>
                        <button className="ibtn neg" onClick={() => onAction({ kind:"stop_container", sid:c.name, title:"Stop container", scope:_v2ShortSid(c.name), severity:"high", confirmWord:"STOP", description:"Stop strategy process. Positions remain on venue." })}>Stop</button>
                      </div>
                    ) : (
                      <span className="dim">—</span>
                    )}
                  </td>
                </tr>
              );
            })}
            {containers.length === 0 && <tr><td colSpan={8} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No container telemetry available.</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="sect">Database · PostgreSQL</div>
      <div className="hl-grid">
        <div className="hl-cell">
          <div className="h-l">PostgreSQL status</div>
          <div className="h-v">{pgProbe.ok === false ? "Degraded" : (pgProbe.configured === false ? "Disabled" : "Healthy")}</div>
          <div className="h-s">{pgProbe.reason || "connected"}</div>
        </div>
        <div className="hl-cell">
          <div className="h-l">Writer freshness</div>
          <div className="h-v">{pgProbe.writer_age_s != null ? Number(pgProbe.writer_age_s).toFixed(0) + "s" : "—"}</div>
          <div className="h-s">max(age of live_trades.entry_ts)</div>
        </div>
        <div className="hl-cell">
          <div className="h-l">SQLite status</div>
          <div className="h-v">{sqliteProbe.ok === false ? "Degraded" : "Healthy"}</div>
          <div className="h-s">{sqliteProbe.reason || "local metadata db responsive"}</div>
        </div>
        <div className="hl-cell">
          <div className="h-l">Quotes / Instrument events</div>
          <div className="h-v">{Number(quotes.length || 0)} / {Number(instrumentStatus.length || 0)}</div>
          <div className="h-s">latest snapshot rows</div>
        </div>
      </div>

      <div className="ctl-grid" style={{marginTop:16}}>
        <div className="ctl-card">
          <h4>Control-plane health</h4>
          <div className="ctl-row"><div><div className="ctl-t">Pending / processing commands</div><div className="ctl-d">queue depth and in-flight execution</div></div><span className="chip">{Number(commandCounts.pending || 0)} / {Number(commandCounts.processing || 0)}</span></div>
          <div className="ctl-row"><div><div className="ctl-t">Oldest pending / processing age</div><div className="ctl-d">dispatch SLA and stuck-execution detector</div></div><span className="chip">{Number(commandMetrics.commands && commandMetrics.commands.oldest_pending_age_s || 0).toFixed(0)}s / {Number(commandMetrics.commands && commandMetrics.commands.oldest_processing_age_s || 0).toFixed(0)}s</span></div>
          <div className="ctl-row"><div><div className="ctl-t">SSE queue drops / subscribers dropped</div><div className="ctl-d">consumer backpressure monitor</div></div><span className={"chip " + (Number(sseMetrics.queue_drops_total || 0) > 0 ? "warn" : "pos")}>{Number(sseMetrics.queue_drops_total || 0)} / {Number(sseMetrics.subscribers_dropped_total || 0)}</span></div>
          <div className="ctl-row"><div><div className="ctl-t">Reaper runs / failures</div><div className="ctl-d">command lease reset sweep integrity</div></div><span className={"chip " + (Number(reaperMetrics.runs_failed || 0) > 0 ? "warn" : "pos")}>{Number(reaperMetrics.runs_total || 0)} / {Number(reaperMetrics.runs_failed || 0)}</span></div>
        </div>
        <div className="ctl-card">
          <h4>Reconciliation snapshot</h4>
          <div className="ctl-row"><div><div className="ctl-t">Open positions</div><div className="ctl-d">rows from live_trades where status=open</div></div><span className="chip">{model.positions.length}</span></div>
          <div className="ctl-row"><div><div className="ctl-t">Unmanaged positions</div><div className="ctl-d">open positions while owning strategy not running</div></div><span className={"chip " + (unmanaged > 0 ? "warn" : "pos")}>{unmanaged}</span></div>
          <div className="ctl-row"><div><div className="ctl-t">Conflict positions</div><div className="ctl-d">phantom/external/conflict reconciliation states</div></div><span className={"chip " + (conflict > 0 ? "warn" : "pos")}>{conflict}</span></div>
          <div className="ctl-row"><div><div className="ctl-t">Refresh reconciliation telemetry</div><div className="ctl-d">poll all health/data endpoints immediately</div></div><button className="ibtn" onClick={function(){ fetchAllData(); }}>Refresh</button></div>
        </div>
      </div>

      <div className="sect">NT component health</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        <table className="row-tbl">
          <thead><tr>
            {sortHdr("Component", hSort, setHSort, "component_id")}
            {sortHdr("Status", hSort, setHSort, "state")}
            {sortHdr("Last heartbeat", hSort, setHSort, "created_at", "r")}
            {sortHdr("Msg/s", hSort, setHSort, "msg_per_sec", "r")}
            <th>Notes</th>
          </tr></thead>
          <tbody>
            {componentRows.map(function(c, i) {
              var sev = String(c.severity || "").toLowerCase();
              var dot = (sev === "red") ? "stopped" : ((sev === "yellow") ? "paused" : "running");
              var hbTs = _v2ToMs(c.ts_event || c.created_at || Date.now());
              return (
                <tr key={String(c.component_id || i)}>
                  <td className="mono" style={{fontWeight:500,fontSize:12}}>{c.component_id || "—"}</td>
                  <td><span className={"s-dot " + dot}></span>{c.state || "UNKNOWN"}</td>
                  <td className="r mono dim" style={{fontSize:11}}>{hbTs ? $fmt.ago(hbTs) : "—"}</td>
                  <td className="r mono">{c.msg_per_sec != null ? Number(c.msg_per_sec).toFixed(1) : "—"}</td>
                  <td className="health-note">{[c.component_type, c.trader_id].filter(Boolean).join(" · ") || "—"}</td>
                </tr>
              );
            })}
            {componentRows.length === 0 && <tr><td colSpan={5} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No NT component health rows available.</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="sect">Data feeds</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        <table className="row-tbl">
          <thead><tr>
            {sortHdr("Feed", dSort, setDSort, "feed")}
            {sortHdr("Interval", dSort, setDSort, "interval")}
            {sortHdr("Last fetch", dSort, setDSort, "lastFetch", "r")}
            {sortHdr("Rows", dSort, setDSort, "rows", "r")}
            {sortHdr("Status", dSort, setDSort, "status")}
          </tr></thead>
          <tbody>
            {datafeeds.map(function(f, i) {
              var ok = String(f.status || "").toLowerCase();
              return (
                <tr key={i}>
                  <td className="mono" style={{fontSize:12}}>{f.feed}</td>
                  <td className="mono dim" style={{fontSize:11}}>{f.interval}</td>
                  <td className="r mono dim" style={{fontSize:11}}>{$fmt.ago(f.lastFetch || Date.now())}</td>
                  <td className="r mono">{Number(f.rows || 0).toLocaleString()}</td>
                  <td><span className={"chip " + ((ok === "ok" || ok === "healthy") ? "pos" : "warn")} style={{fontSize:10}}>{String(f.status || "unknown").toUpperCase()}</span></td>
                </tr>
              );
            })}
            {datafeeds.length === 0 && <tr><td colSpan={5} style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No feed telemetry yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  );
}

function V2NotifDrawer({ model, open, onClose }) {
  if (!open) return null;
  return (
    <div style={{position:"fixed",inset:0,background:"rgba(0,0,0,0.35)",zIndex:200}} onClick={onClose}>
      <div style={{position:"absolute",right:0,top:0,bottom:0,width:380,background:"var(--bg-2)",borderLeft:"1px solid var(--line)",padding:20,overflow:"auto"}} onClick={function(e){e.stopPropagation();}}>
        <div style={{display:"flex",justifyContent:"space-between",alignItems:"center",marginBottom:16}}>
          <div className="page-title" style={{fontSize:18}}>Alerts</div>
          <button className="ibtn" onClick={onClose}>Close</button>
        </div>
        {(model.alerts || []).map(function(a, i) {
          return (
            <div key={i} style={{padding:"12px 0",borderBottom:"1px solid var(--line)"}}>
              <div style={{display:"flex",justifyContent:"space-between",marginBottom:4}}>
                <span className={"chip " + (a.level === "warn" ? "warn" : (a.level === "err" ? "neg" : "info"))} style={{fontSize:10}}>{String(a.level || "info").toUpperCase()}</span>
                <span className="mono dim" style={{fontSize:11}}>{$fmt.ago(a.t || Date.now())}</span>
              </div>
              <div style={{fontWeight:500,fontSize:13}}>{a.title}</div>
              <div className="dim" style={{fontSize:12,marginTop:2}}>{a.body}</div>
              {a.strat && <div className="mono dim" style={{fontSize:11,marginTop:4}}>{a.strat}</div>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

async function _v2ExecuteAction(action, model) {
  if (!action || !action.kind) return;
  var sid = action.sid;
  if (!sid && action.scope) {
    var match = (model.strategies || []).find(function(s) { return String(action.scope).indexOf(s.code) >= 0 || String(action.scope).indexOf(s.name) >= 0; });
    sid = match && match.id;
  }
  if (action.kind === "pause" && sid) {
    await apiFetch("/api/v1/strategies/" + sid + "/pause", { method: "POST" });
    return;
  }
  if (action.kind === "resume" && sid) {
    await apiFetch("/api/v1/strategies/" + sid + "/resume", { method: "POST" });
    return;
  }
  if (action.kind === "reload_config" && sid) {
    await apiFetch("/api/v1/strategies/" + sid + "/reload_config", { method: "POST" });
    return;
  }
  if (action.kind === "reconcile" && sid) {
    await apiFetch("/api/v1/strategies/" + sid + "/commands", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "TRIGGER_CALIBRATION", payload: {} }),
    });
    return;
  }
  if (action.kind === "exit_all" && sid) {
    await apiFetch("/api/v1/strategies/" + sid + "/forceexit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tradeid: "all" }),
    });
    return;
  }
  if (action.kind === "restart_container" && sid) {
    await apiFetch("/api/v1/strategies/" + sid + "/stop", { method: "POST" });
    await new Promise(function(resolve) { setTimeout(resolve, 1000); });
    await apiFetch("/api/v1/strategies/" + sid + "/start", { method: "POST" });
    return;
  }
  if (action.kind === "stop_container" && sid) {
    await apiFetch("/api/v1/strategies/" + sid + "/stop", { method: "POST" });
    return;
  }
  if (action.kind === "close_position" && sid) {
    await apiFetch("/api/v1/strategies/" + sid + "/forceexit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tradeid: action.tradeId || "all",
        symbol: action.symbol || null,
        allow_unmanaged: !!action.allowUnmanaged || !String(action.ntPositionId || "").trim(),
      }),
    });
    return;
  }
}

function AppV2RuntimeCore() {
  var [route, setRoute] = useState(function() { return _normalizeRoute(localStorage.getItem("nt_route") || "portfolio"); });
  var [theme, setTheme] = useState(function() { return localStorage.getItem("nt_theme") || "paper-dark"; });
  var [tick, setTick] = useState(0);
  var [notifOpen, setNotifOpen] = useState(false);
  var confirm = useConfirm();

  useEffect(function() {
    window._ntForceUpdate = function() { setTick(function(v) { return v + 1; }); };
    return function() { window._ntForceUpdate = null; };
  }, []);

  useEffect(function() {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("nt_theme", theme);
  }, [theme]);

  var setRouteSafe = function(next) {
    var n = _normalizeRoute(next);
    setRoute(n);
    localStorage.setItem("nt_route", n);
  };

  var model = useMemo(function() { return _v2BuildModel(); }, [tick]);
  var normalizedRoute = _normalizeRoute(route);
  var parts = _splitRoute(normalizedRoute);
  var root = parts[0];
  var sub = parts[1];

  var onAction = async function(action) {
    var cfg = {
      title: action.title || "Confirm action",
      scope: action.scope || "",
      description: action.description || "Execute this action?",
      severity: action.severity || "low",
      confirmWord: action.confirmWord || undefined,
    };
    var ok = await confirm(cfg);
    if (!ok) return;
    try {
      await _v2ExecuteAction(action, model);
      setTimeout(fetchAllData, 400);
    } catch (e) {
      alert((e && e.message) ? e.message : "Action failed");
    }
  };

  var screen;
  if (root === "strategy") screen = <V2StrategyPage model={model} sid={sub} setRoute={setRouteSafe} onAction={onAction}/>;
  else if (root === "logs") screen = <V2LogsReportsPage model={model}/>;
  else if (root === "health") screen = <V2HealthPage model={model} onAction={onAction}/>;
  else if (root === "more") screen = <MoreScreen setRoute={setRouteSafe}/>;
  else screen = <V2PortfolioPage model={model} setRoute={setRouteSafe} onAction={onAction}/>;

  return (
    <div className="app">
      <Topbar route={normalizedRoute} setRoute={setRouteSafe} theme={theme} setTheme={setTheme} onNotif={() => setNotifOpen(true)} alertCount={(model.alerts || []).length}/>
      <AlertBanner alerts={model.alerts || []} onNotif={() => setNotifOpen(true)}/>
      <main className="v2-main">{screen}</main>
      <V2BottomNav route={normalizedRoute} setRoute={setRouteSafe}/>
      <V2NotifDrawer model={model} open={notifOpen} onClose={() => setNotifOpen(false)}/>
    </div>
  );
}

function AppV2Runtime() {
  return (
    <ConfirmProvider>
      <AppV2RuntimeCore/>
    </ConfirmProvider>
  );
}

try {
  ReactDOM.createRoot(document.getElementById("root")).render(<AppV2Runtime/>);
  window.__nuiReactRendered = true;
} catch (err) {
  window.__nuiReactRendered = false;
  showAppBootError(err);
}
</script>
</body>
</html>"""

"""
NautilusUI dashboard HTML template.

V3 (current):  Claude Design V3 — multi-theme, 8 themes, mobile-first.
               Served from static/v3/ files; HTML shell returned by _get_dashboard_html_v3().

V2 (Claude Design V2 — Paper Dark/Light) was retired by A4.T1 (AUD-003).
The /v2 endpoint and _get_dashboard_html_v2() inline shell are gone;
V3 is the only dashboard.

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


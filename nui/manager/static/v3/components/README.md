# V3 dashboard components

This directory holds the React JSX sources for the production V3 dashboard.
The build pipeline ([../package.json](../package.json) `npm run build`) compiles
them with `@babel/preset-react` into `../dist/*.js`. The Dockerfile rebuilds
`dist/` from these sources on every image build.

| File | Purpose |
|---|---|
| `v3_app.jsx` | Root app shell — Topbar, AlertBanner, page routing (Portfolio / Strategy / Logs & Reports / Health), confirm-dialog dispatcher, mobile nav |
| `v3_ext.jsx` | Extended pages and shared widgets — PerformanceTab, CommandsTab, OrdersTab, MetadataTab, ReconPanel, OrphanPanel, RunbooksPage, BellPopover, SessionChip, AuditLog, PositionsReport, AccountReport, LocksTable, DataPipelineSection, SystemStatus, SSEDot, CompStatesChips |

## Permanently excluded design-only components

### `tweaks-panel.jsx` — DO NOT PORT (operator decision 2026-04-25, INT-005)

The Anthropic Design source bundle (`/home/neelesh/Downloads/Nautilus Trader UI V3/components/tweaks-panel.jsx`)
contains a 419-line `TweaksPanel` component with four density / layout
toggles (density, table-lines, kpi-accent, mono). This file is a
**design-only feature** intended for use inside the Anthropic Design tool's
iframe parent (it activates only on a `__activate_edit_mode` postMessage
from a same-origin parent window).

**Operator decision:** the panel is permanently dropped from deployment.

- Do NOT copy `tweaks-panel.jsx` into this directory on future design refreshes.
- The previously-inlined `V3TweaksPanel` function inside `v3_ext.jsx` was
  removed in commit (INT-005). Removal touched three sites:
  `v3_ext.jsx` (function definition + V3 module export) and
  `v3_app.jsx` (mount in App return).
- The CSS rules in `ui_assets.py` that read `data-density`, `data-table-lines`,
  `data-kpi-accent`, `data-mono` attrs on `<html>` are preserved as harmless
  dead code. Nothing sets those attrs anymore so the rules never trigger.

If a future operator decision reverses this, re-introduce the panel
deliberately and update this README to remove the exclusion notice.

## Operator policy reminders

- **No mocks anywhere.** All UI data must come from the live backend.
  `data/mock.js` and `data/mock_ext.js` were deleted (INT-001).
- **Loading / empty / error states are required.** Render "—" or an
  explicit empty-state row when backend has not yet responded; never
  invent fallback values.
- **Static reference content is allowed inline** with a `// STATIC-DOC:`
  marker comment (e.g. runbooks in `data/nt_data.js:125-236`).

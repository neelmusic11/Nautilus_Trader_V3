# Changelog

All notable changes to NT-V3 are documented here.

Format: [Semantic Versioning](https://semver.org/)  
Dates: UTC

---

## [3.0.0] — 2026-04-24

Initial production release.

### Dashboard (NUI V3)

- React 18 dashboard with JWT authentication
- Real-time P&L via SSE + PostgreSQL NOTIFY pipeline (250 ms coalesced ticks)
- Positions table with stop price, ATR, liquidation price, and expandable fill history
- Risk circuit breaker chip: `normal` / `armed` / `tripped` states
- Portfolio aggregate KPIs: total value, win rate, Sharpe, max drawdown
- StrategyPlan panel with dynamic regime fields and show_config integration
- SignalPanel with last signal display
- PerformanceTab with extended statistics (returns_stats + pnl_stats merged)
- Index / basis / funding panels gated to futures accounts via `_isFuturesStrategy()`
- OrphanPanel: two-step workflow (mark-closed → purge with confirm guard)
- RunbooksPage: expandable operational runbook cards
- Self-hosted fonts: Inter Tight, Fraunces, JetBrains Mono (no Google CDN)
- Precompiled JSX via Babel (no @babel/standalone at runtime)
- Multi-stage Dockerfile: Node builder + Python runtime + committed dist/ fallback
- Heartbeat grace period: 300-second startup suppression with `never_received` flag
- Adapter config display in StrategyConfig tab
- MessageBus diagnostics footer strip
- Full ARIA labelling on interactive components

### Manager (FastAPI)

- 70+ REST endpoints covering strategies, trades, portfolio, admin, reports
- GET /api/v1/events — SSE stream with 10+ event types
- Admin: orphan trade management, container control, PG operations
- JWT access (15 min) + refresh (7 days) token flow
- Postgres LISTEN reconnect with exponential backoff

### Python SDK

- `NTClient`: wraps all REST endpoints with auto token refresh
- SSE streaming generator: `client.stream_events()` with auto-reconnect
- `modify_stop` canonical field: `new_sl` (with `stop_price` fallback)
- `start` strategy ack handler

### Bridge Actor

- `NuiBridgeActor`: NT Actor publishing to 14 PG NOTIFY channels
- Heartbeat startup grace period (configurable, default 300 s)
- `never_received` heartbeat flag for config/publisher-down alerting

### Infrastructure

- Docker Compose: manager + postgres + named volumes + secrets mount
- 21 Postgres init SQL migrations (idempotent)
- Vendored NautilusTrader 1.224.0 (Python layer; Rust extensions via PyPI)
- Cross-platform installers: Linux (apt/dnf), macOS (Homebrew), Windows (WSL2)
- Scripts: bootstrap, preflight, init-secrets, start, stop, build-frontend,
  db-migrate, pg-backup, smoke-test, check-upstream, upgrade-nautilus-core
- Makefile with 20+ operational shortcuts

### Documentation

- QUICKSTART.md: 0 → running in 10 minutes
- ARCHITECTURE.md: ASCII component diagrams, data flows, trust zones, failure modes
- DEPLOYMENT.md: production sizing, TLS, reverse proxy, HA, backup/DR
- OPERATIONS.md: runbooks, scheduled tasks, monitoring, log management
- SDK_INTEGRATION.md: both integration paths, command reference, SSE events
- API.md: full REST + SSE reference with request/response shapes
- TROUBLESHOOTING.md: symptom → fix for all common issues
- DOCKER_COMMANDS.md: Docker and Compose quick reference
- NAUTILUS_CORE.md: vendoring rationale, upgrade procedure, key concepts

### Examples

- `examples/integration_example.py`: complete SDK walkthrough (all 10 sections)
- `examples/minimal_strategy.py`: runnable bridge actor strategy (3 modes)

---

## Versioning policy

- **MAJOR**: breaking API changes or incompatible DB schema changes
- **MINOR**: new features, new endpoints, new dashboard panels
- **PATCH**: bug fixes, documentation updates, dependency bumps

NautilusTrader core upgrades are tracked separately in `nautilus_core/VERSION`
and `nautilus_core/VENDORED_FROM.md`.

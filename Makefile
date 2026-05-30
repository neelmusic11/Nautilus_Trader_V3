# NT-V3 — operational shortcuts
# Run `make help` for the full list.
.DEFAULT_GOAL := help
SHELL         := /bin/bash

# ── Colors ───────────────────────────────────────────────────────────────────
RED   := \033[0;31m
GRN   := \033[0;32m
YEL   := \033[0;33m
BLU   := \033[0;34m
RST   := \033[0m

# ── Compose files ────────────────────────────────────────────────────────────
COMPOSE_PROD := docker-compose.yml
COMPOSE_DEV  := docker-compose.dev.yml

.PHONY: help
help: ## Show this help
	@echo "$(BLU)NT-V3 Makefile$(RST) — common operations"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
	  awk 'BEGIN{FS=":.*?## "} {printf "  $(GRN)%-22s$(RST) %s\n", $$1, $$2}'
	@echo ""

# ── First-time setup ─────────────────────────────────────────────────────────
.PHONY: bootstrap
bootstrap: ## Install Docker + system deps on this machine (Linux only)
	@./scripts/bootstrap.sh

.PHONY: install
install: ## Cross-platform install dispatcher (Linux/macOS/Windows)
	@./installer/install.sh

.PHONY: secrets
secrets: ## Generate ./secrets/ files interactively (run once)
	@./scripts/init-secrets.sh

.PHONY: preflight
preflight: ## Pre-start sanity check (docker, ports, secrets, disk)
	@./scripts/preflight.sh

# ── Lifecycle ────────────────────────────────────────────────────────────────
.PHONY: up
up: preflight ## Start the production stack (manager + postgres)
	@./scripts/start.sh

.PHONY: down
down: ## Stop the production stack (keeps volumes / data)
	@./scripts/stop.sh

.PHONY: restart
restart: ## Rolling restart of the manager only
	@docker compose -f $(COMPOSE_PROD) restart manager

.PHONY: restart-fleet
restart-fleet: ## Sequential rolling restart of every strategy (150s gaps, Binance-safe)
	@./scripts/fleet-restart.sh

.PHONY: restart-fleet-fast
restart-fleet-fast: ## restart-fleet with shorter 60s gaps (use only if rate-limit window is known clear)
	@./scripts/fleet-restart.sh --gap 60 --first-settle 30

.PHONY: dev
dev: ## Start the dev stack (manager only, SQLite, debug logs)
	@docker compose -f $(COMPOSE_DEV) up --build

.PHONY: dev-down
dev-down: ## Stop the dev stack
	@docker compose -f $(COMPOSE_DEV) down

# ── Build ────────────────────────────────────────────────────────────────────
.PHONY: build
build: ## Rebuild manager image (frontend + python)
	@docker compose -f $(COMPOSE_PROD) build manager

.PHONY: build-frontend
build-frontend: ## Compile JSX → dist/ locally (no Docker)
	@./scripts/build-frontend.sh

# ── Verification ─────────────────────────────────────────────────────────────
.PHONY: test
test: ## Run smoke tests against a running stack
	@./scripts/smoke-test.sh

.PHONY: validate
validate: ## Validate compose files + Dockerfile syntax (no build)
	@docker compose -f $(COMPOSE_PROD) config -q && echo "$(GRN)✓ docker-compose.yml$(RST)"
	@docker compose -f $(COMPOSE_DEV)  config -q && echo "$(GRN)✓ docker-compose.dev.yml$(RST)"

# ── Logs / debugging ─────────────────────────────────────────────────────────
.PHONY: logs
logs: ## Tail manager logs
	@docker compose -f $(COMPOSE_PROD) logs -f manager

.PHONY: logs-pg
logs-pg: ## Tail postgres logs
	@docker compose -f $(COMPOSE_PROD) logs -f postgres

.PHONY: ps
ps: ## Show running containers
	@docker compose -f $(COMPOSE_PROD) ps

.PHONY: shell
shell: ## Open a shell in the manager container
	@docker compose -f $(COMPOSE_PROD) exec manager /bin/bash

.PHONY: psql
psql: ## Open psql against the bundled postgres
	@docker compose -f $(COMPOSE_PROD) exec postgres psql -U nt_trading_ops -d nt_trading

# ── NT core upgrades ─────────────────────────────────────────────────────────
.PHONY: nt-check
nt-check: ## Check upstream NautilusTrader for newer releases
	@./scripts/check-nautilus-updates.sh

.PHONY: nt-upgrade
nt-upgrade: ## Upgrade vendored NT core (use NT_VERSION=1.225.0 to pin a version)
	@./scripts/upgrade-nautilus-core.sh $(NT_VERSION)

# ── Cleanup ──────────────────────────────────────────────────────────────────
.PHONY: clean
clean: ## Remove build caches (keeps images, volumes, secrets)
	@find . -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
	@find . -name "*.pyc" -delete 2>/dev/null || true
	@rm -rf nui/manager/static/v3/node_modules
	@echo "$(GRN)✓ Cleaned __pycache__, *.pyc, node_modules$(RST)"

.PHONY: nuke
nuke: ## DANGER — removes containers, volumes, images, secrets. Asks first.
	@read -p "$(RED)This deletes all data + secrets. Type YES: $(RST)" c && [ "$$c" = "YES" ] || exit 1
	@docker compose -f $(COMPOSE_PROD) down -v --rmi local 2>/dev/null || true
	@docker compose -f $(COMPOSE_DEV)  down -v --rmi local 2>/dev/null || true
	@rm -rf secrets/ .env
	@echo "$(YEL)Containers, volumes, images, secrets, .env removed.$(RST)"

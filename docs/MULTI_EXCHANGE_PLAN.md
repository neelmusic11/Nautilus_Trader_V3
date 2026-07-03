# Multi-Exchange Integration Plan — NT-V3
**Version:** 1.0 | **Date:** 2026-05-09 | **Status:** PLANNING

---

## Phase 0 — Evidence Base (Complete)

All findings are evidence-backed from four parallel audits run on 2026-05-09.
Every file:line reference in this document has been verified against live source.

### Key Discoveries That Shape This Plan

| Discovery | Impact |
|---|---|
| Bybit + Hyperliquid + OKX adapters **all exist in v1.224** | No version upgrade needed to start |
| v1.226 has **breaking proxy field rename** (`http_proxy_url` + `ws_proxy_url` → `proxy_url`) on Bybit + HL configs | Phase 9 (version upgrade) is isolated, not a blocker |
| `venue` config field already exists in S1/S6/S11 strategy configs but is **decorative** (logging only) | Phase 6 wires it properly — no new field needed |
| `run.py` lives in **strategies repo** (`/home/neelesh/Nautilus_Strategies/strategies/run.py`), not NT-V3 | Changes to factory registration are in strategies repo |
| All strategies use `MarketOrder` + `IOC` | **Universally compatible** with Bybit and Hyperliquid — no order type porting needed |
| `reduce_only=True` used in S1 and S11 Futures | Bybit supports it in HEDGING mode; Hyperliquid supports it natively |
| `nui_bridge_actor.py:2761` hardcodes SQL literal `'BINANCE'` | Must be parameterized before any non-Binance strategy writes to DB |
| `nui/sdk/client.py:304-310` has hard if-check `if venue == "BINANCE"` | NUI SDK requires a registry pattern, not an if-chain |

### Confirmed API Signatures (Allowed APIs)

```python
# TradingNodeBuilder — live/node_builder.py:85,114
node.add_data_client_factory(name: str, factory: type[LiveDataClientFactory]) -> None
node.add_exec_client_factory(name: str, factory: type[LiveExecClientFactory]) -> None

# TradingNodeConfig — live/config.py:341-342
data_clients: dict[str, LiveDataClientConfig] = {}
exec_clients: dict[str, LiveExecClientConfig] = {}

# RoutingConfig — live/config.py:247-248
RoutingConfig(default: bool = False, venues: frozenset[str] | None = None)

# Multi-instance suffix-stripping — node_builder.py:162
# Key "BYBIT-LINEAR" → factory name "BYBIT" (partition on "-", take [0])

# BybitDataClientConfig — adapters/bybit/config.py:27-87
BybitDataClientConfig(
    api_key: str | None = None,
    api_secret: str | None = None,
    product_types: tuple[BybitProductType, ...] | None = None,  # None → BYBIT_ALL_PRODUCTS
    demo: bool = False,
    testnet: bool = False,
    http_proxy_url: str | None = None,   # renamed to proxy_url in v1.226
    ws_proxy_url: str | None = None,     # removed in v1.226
    ...
)

# BybitExecClientConfig — adapters/bybit/config.py:89-199
BybitExecClientConfig(
    api_key: str | None = None,
    api_secret: str | None = None,
    product_types: tuple[BybitProductType, ...] | None = None,
    futures_leverages: dict[str, PositiveInt] | None = None,
    position_mode: dict[str, BybitPositionMode] | None = None,
    margin_mode: BybitMarginMode | None = None,
    demo: bool = False,
    testnet: bool = False,
    ...
)

# HyperliquidDataClientConfig — adapters/hyperliquid/config.py:23-49
HyperliquidDataClientConfig(
    base_url_ws: str | None = None,
    http_proxy_url: str | None = None,   # renamed to proxy_url in v1.226
    ws_proxy_url: str | None = None,     # removed in v1.226
    testnet: bool = False,
    http_timeout_secs: PositiveInt = 10,
)

# HyperliquidExecClientConfig — adapters/hyperliquid/config.py:51-107
HyperliquidExecClientConfig(
    private_key: str | None = None,      # EVM private key — NOT api_key/secret
    vault_address: str | None = None,
    testnet: bool = False,
    normalize_prices: bool = True,       # auto-rounds to 5 sig figs
    http_timeout_secs: PositiveInt = 10,
    ...
)
```

### Anti-Patterns to Avoid
- Do NOT add `api_key`/`api_secret` to `HyperliquidExecClientConfig` — it uses `private_key` only
- Do NOT mix `SPOT` with `LINEAR`/`INVERSE` in a single `BybitExecClientConfig.product_types`
- Do NOT use `TIF.GTD` on Bybit (silently remapped to GTC); do NOT use GTD/FOK on Hyperliquid (rejected)
- Do NOT call `add_data_client_factory()` twice with the same name — `PyCondition.not_in` will throw
- Do NOT invent a `venue_id` parameter on NT core factory `.create()` — the signature is fixed

---

## Phase 1 — Secret & Compose Infrastructure

**Repo:** NT-V3 (`/home/neelesh/NT-V3/`)
**Risk:** Zero — no code changes, only config and secret files
**Dependency:** None

### 1.1 Add Secret Definitions to docker-compose.yml

**File:** `/home/neelesh/NT-V3/docker-compose.yml` — current secrets block at lines 74-81.

Add after line 81:
```yaml
  # Bybit
  bybit_mainnet_api_key:
    file: ./secrets/bybit_mainnet_api_key.secret
  bybit_mainnet_api_secret:
    file: ./secrets/bybit_mainnet_api_secret.secret
  bybit_demo_api_key:
    file: ./secrets/bybit_demo_api_key.secret
  bybit_demo_api_secret:
    file: ./secrets/bybit_demo_api_secret.secret
  bybit_testnet_api_key:
    file: ./secrets/bybit_testnet_api_key.secret
  bybit_testnet_api_secret:
    file: ./secrets/bybit_testnet_api_secret.secret

  # Hyperliquid — uses EVM private key, NOT api_key/secret
  hyperliquid_private_key:
    file: ./secrets/hyperliquid_private_key.secret
  hyperliquid_testnet_private_key:
    file: ./secrets/hyperliquid_testnet_private_key.secret

  # OKX (future)
  okx_live_api_key:
    file: ./secrets/okx_live_api_key.secret
  okx_live_api_secret:
    file: ./secrets/okx_live_api_secret.secret
  okx_live_passphrase:
    file: ./secrets/okx_live_passphrase.secret
```

### 1.2 Create Placeholder Secret Files

```bash
touch ./secrets/bybit_mainnet_api_key.secret
touch ./secrets/bybit_mainnet_api_secret.secret
touch ./secrets/bybit_demo_api_key.secret
touch ./secrets/bybit_demo_api_secret.secret
touch ./secrets/bybit_testnet_api_key.secret
touch ./secrets/bybit_testnet_api_secret.secret
touch ./secrets/hyperliquid_private_key.secret
touch ./secrets/hyperliquid_testnet_private_key.secret
```
Operators fill these before deploying a Bybit/HL strategy container.

### 1.3 Add Venue Mode Variables to .env

**File:** `/home/neelesh/NT-V3/.env` (current: `BINANCE_MODE=demo` at line 2)

Add:
```bash
# Per-venue environment mode
BINANCE_MODE=demo
BYBIT_MODE=mainnet       # mainnet | demo | testnet
HYPERLIQUID_MODE=mainnet # mainnet | testnet
```

### Verification Checklist — Phase 1
- [ ] `docker compose config 2>&1 | grep -i "bybit"` lists new secrets without errors
- [ ] `docker compose config 2>&1 | grep -i "hyperliquid"` same
- [ ] All secret files exist: `ls -la secrets/*.secret | grep -E "bybit|hyperliquid"`
- [ ] `docker compose config` exits 0 (no YAML parse errors)

---

## Phase 2 — Credential Loading & Environment Abstraction

**Repo:** Strategies (`/home/neelesh/Nautilus_Strategies/strategies/`)
**File:** `shared/environment_loader.py`
**Risk:** Low — additive only, no changes to existing functions
**Dependency:** Phase 1

### 2.1 Extend SECRETS Dict

**File:** `shared/environment_loader.py:87-94` — current SECRETS dict.

Add entries (additive, do not remove existing):
```python
SECRETS: dict[str, str] = {
    # existing Binance entries (lines 88-89, unchanged)
    "binance_api_key":    "binance_api_key",
    "binance_api_secret": "binance_api_secret",
    # ... existing pg/redis/telegram entries ...

    # Bybit
    "bybit_api_key":    "bybit_api_key",
    "bybit_api_secret": "bybit_api_secret",

    # Hyperliquid
    "hyperliquid_private_key": "hyperliquid_private_key",
}
```

### 2.2 Add BYBIT_ENVS and HYPERLIQUID_ENVS Dicts

After the existing `BINANCE_ENVS` dict (lines 59-76):
```python
BYBIT_ENVS: dict[str, dict[str, str]] = {
    "mainnet": {
        "http": "https://api.bybit.com",
        "ws_public": "wss://stream.bybit.com/v5/public",
        "ws_private": "wss://stream.bybit.com/v5/private",
    },
    "demo": {
        "http": "https://api-demo.bybit.com",
        "ws_public": "wss://stream-demo.bybit.com/v5/public",
        "ws_private": "wss://stream-demo.bybit.com/v5/private",
    },
    "testnet": {
        "http": "https://api-testnet.bybit.com",
        "ws_public": "wss://stream-testnet.bybit.com/v5/public",
        "ws_private": "wss://stream-testnet.bybit.com/v5/private",
    },
}

HYPERLIQUID_ENVS: dict[str, dict[str, str]] = {
    "mainnet": {
        "http": "https://api.hyperliquid.xyz",
        "ws": "wss://api.hyperliquid.xyz/ws",
    },
    "testnet": {
        "http": "https://api.hyperliquid-testnet.xyz",
        "ws": "wss://api.hyperliquid-testnet.xyz/ws",
    },
}
```

### 2.3 Extend ENV_VARS Dict

After existing entries (lines 109-122):
```python
    # Bybit
    "bybit_api_key":           "BYBIT_API_KEY",
    "bybit_api_secret":        "BYBIT_API_SECRET",
    "bybit_api_key_file":      "BYBIT_API_KEY_FILE",
    "bybit_api_secret_file":   "BYBIT_API_SECRET_FILE",
    "bybit_http_base_url":     "BYBIT_HTTP_BASE_URL",

    # Hyperliquid
    "hyperliquid_private_key":      "HYPERLIQUID_PK",
    "hyperliquid_private_key_file": "HYPERLIQUID_PK_FILE",
    "hyperliquid_http_base_url":    "HYPERLIQUID_HTTP_BASE_URL",
```

### 2.4 Extend SYMBOL_TEMPLATES Dict

Current at lines 146-149:
```python
SYMBOL_TEMPLATES: dict[tuple[str, str], str] = {
    ("binance", "spot"):    "{base}USDT.BINANCE",
    ("binance", "futures"): "{base}USDT-PERP.BINANCE",
    # Add:
    ("bybit", "linear"):    "{base}USDT.BYBIT",       # Bybit linear perp: e.g. BTCUSDT.BYBIT
    ("bybit", "spot"):      "{base}USDT.BYBIT",
    ("bybit", "inverse"):   "{base}USD.BYBIT",        # Bybit inverse: BTCUSD.BYBIT
    ("hyperliquid", "perp"): "{base}.HYPERLIQUID",    # HL perps use base-only: BTC.HYPERLIQUID
    ("hyperliquid", "spot"): "{base}.HYPERLIQUID",
}
```

### 2.5 Add read_bybit_credentials() and read_hyperliquid_credentials()

After `read_binance_credentials()` (lines 256-276):
```python
def read_bybit_credentials(mode: str = "mainnet") -> tuple[str, str, str]:
    """Return (api_key, api_secret, http_base_url) or ('','','') on miss."""
    key = read_secret(
        "bybit_api_key",
        env_file_fallback=env_var("bybit_api_key_file"),
        env_fallback=env_var("bybit_api_key"),
    )
    sec = read_secret(
        "bybit_api_secret",
        env_file_fallback=env_var("bybit_api_secret_file"),
        env_fallback=env_var("bybit_api_secret"),
    )
    if not key or not sec:
        return "", "", ""
    base = (
        os.environ.get(env_var("bybit_http_base_url"))
        or BYBIT_ENVS.get(mode, BYBIT_ENVS["mainnet"])["http"]
    )
    return key, sec, base


def read_hyperliquid_credentials() -> str:
    """Return EVM private key string or '' on miss."""
    return read_secret(
        "hyperliquid_private_key",
        env_file_fallback=env_var("hyperliquid_private_key_file"),
        env_fallback=env_var("hyperliquid_private_key"),
    )
```

### Verification Checklist — Phase 2
- [ ] `python -c "from shared.environment_loader import read_bybit_credentials; print(read_bybit_credentials())"` exits 0 (returns `('','','')` if no secrets yet — that's correct)
- [ ] `python -c "from shared.environment_loader import read_hyperliquid_credentials; print(read_hyperliquid_credentials())"` exits 0
- [ ] `python -c "from shared.environment_loader import SYMBOL_TEMPLATES; print(SYMBOL_TEMPLATES)"` shows all 7 entries
- [ ] No existing tests broken: run the strategies test suite

### Anti-Pattern Guards — Phase 2
- Do NOT remove or rename any existing SECRETS/ENV_VARS keys — Binance strategies must remain unchanged
- Do NOT change `read_binance_credentials()` signature — it's called from `run.py:1274`
- Do NOT use `api_key`/`api_secret` for Hyperliquid — it uses `private_key`

---

## Phase 3 — run.py Venue Factory Registry

**Repo:** Strategies (`/home/neelesh/Nautilus_Strategies/strategies/`)
**File:** `run.py`
**Risk:** Medium — changes the core node construction path; Binance path must be preserved exactly
**Dependency:** Phase 2

### 3.1 Add VENUE_FACTORIES Registry

Find the imports section at top of `run.py` (around line 1228 where `TradingNode` is imported).
Add imports and registry after existing Binance imports:

```python
# Existing (lines ~1483-1486, keep unchanged):
from nautilus_trader.adapters.binance import BinanceLiveDataClientFactory
from nautilus_trader.adapters.binance import BinanceLiveExecClientFactory

# New imports:
from nautilus_trader.adapters.bybit import (
    BybitLiveDataClientFactory,
    BybitLiveExecClientFactory,
    BybitDataClientConfig,
    BybitExecClientConfig,
    BybitProductType,
    BybitMarginMode,
)
from nautilus_trader.adapters.hyperliquid import (
    HyperliquidLiveDataClientFactory,
    HyperliquidLiveExecClientFactory,
    HyperliquidDataClientConfig,
    HyperliquidExecClientConfig,
)

# Venue factory registry:
VENUE_DATA_FACTORIES: dict[str, type] = {
    "BINANCE":      BinanceLiveDataClientFactory,
    "BYBIT":        BybitLiveDataClientFactory,
    "HYPERLIQUID":  HyperliquidLiveDataClientFactory,
}
VENUE_EXEC_FACTORIES: dict[str, type] = {
    "BINANCE":      BinanceLiveExecClientFactory,
    "BYBIT":        BybitLiveExecClientFactory,
    "HYPERLIQUID":  HyperliquidLiveExecClientFactory,
}
```

### 3.2 Add Venue Detection Helper

Add a new function before the existing `_build_data_clients()`:
```python
def _get_venue() -> str:
    """Read VENUE env var; default to 'BINANCE' for backward compatibility."""
    venue = os.environ.get("VENUE", "BINANCE").strip().upper()
    if venue not in VENUE_DATA_FACTORIES:
        raise ValueError(
            f"Unknown VENUE={venue!r}. Supported: {list(VENUE_DATA_FACTORIES)}"
        )
    return venue
```

### 3.3 Refactor Factory Registration (lines 1489-1493)

**Current code (lines 1489-1493) — DO NOT DELETE, replace:**
```python
# OLD:
for venue_key in data_clients:
    node.add_data_client_factory(venue_key, BinanceLiveDataClientFactory)
if not dry_run:
    for venue_key in exec_clients:
        node.add_exec_client_factory(venue_key, BinanceLiveExecClientFactory)
```

**Replace with:**
```python
venue = _get_venue()
data_factory = VENUE_DATA_FACTORIES[venue]
exec_factory = VENUE_EXEC_FACTORIES[venue]

# Register unique factory names (handles BYBIT-LINEAR, BYBIT-SPOT etc.)
registered_data: set[str] = set()
for venue_key in data_clients:
    factory_name = venue_key.partition("-")[0]  # strip suffix per node_builder.py:162
    if factory_name not in registered_data:
        node.add_data_client_factory(factory_name, data_factory)
        registered_data.add(factory_name)

if not dry_run:
    registered_exec: set[str] = set()
    for venue_key in exec_clients:
        factory_name = venue_key.partition("-")[0]
        if factory_name not in registered_exec:
            node.add_exec_client_factory(factory_name, exec_factory)
            registered_exec.add(factory_name)
```

### 3.4 Refactor _build_data_clients() to be Venue-Aware

The existing `_build_data_clients()` (lines 1010-1087) hardcodes `BinanceDataClientConfig`
and instrument suffix `.BINANCE`. Replace the config construction logic:

```python
def _build_data_clients(
    venue: str,
    account: str,
    mode: str,
    symbols: list[str],
    symbol_map: dict[str, str],
) -> dict[str, Any]:
    """Build data_clients dict for the given venue."""
    if venue == "BINANCE":
        return _build_binance_data_clients(account, mode, symbols, symbol_map)
    elif venue == "BYBIT":
        return _build_bybit_data_clients(account, mode, symbols, symbol_map)
    elif venue == "HYPERLIQUID":
        return _build_hyperliquid_data_clients(account, mode, symbols, symbol_map)
    else:
        raise ValueError(f"Unsupported venue: {venue!r}")
```

The existing `_build_data_clients()` body becomes `_build_binance_data_clients()` — rename it,
do not change its internal logic. Then add:

```python
def _build_bybit_data_clients(
    account: str,
    mode: str,
    symbols: list[str],
    symbol_map: dict[str, str],
) -> dict[str, Any]:
    from shared.environment_loader import read_bybit_credentials, SYMBOL_TEMPLATES
    api_key, api_secret, _ = read_bybit_credentials(mode)
    product_type = BybitProductType.LINEAR if account == "futures" else BybitProductType.SPOT
    # Cannot mix SPOT + LINEAR in one config — see BybitExecClientConfig docstring
    cfg = BybitDataClientConfig(
        api_key=api_key or None,
        api_secret=api_secret or None,
        product_types=(product_type,),
        demo=(mode == "demo"),
        testnet=(mode == "testnet"),
    )
    venue_key = "BYBIT"
    return {venue_key: cfg}


def _build_hyperliquid_data_clients(
    account: str,
    mode: str,
    symbols: list[str],
    symbol_map: dict[str, str],
) -> dict[str, Any]:
    cfg = HyperliquidDataClientConfig(
        testnet=(mode == "testnet"),
    )
    return {"HYPERLIQUID": cfg}
```

### 3.5 Refactor _build_exec_clients() Similarly

Mirror the same pattern for `_build_exec_clients()` (lines 1145-1197):
- Rename existing body to `_build_binance_exec_clients()`
- Add `_build_bybit_exec_clients()` using `BybitExecClientConfig`
- Add `_build_hyperliquid_exec_clients()` using `HyperliquidExecClientConfig`

For Hyperliquid exec:
```python
def _build_hyperliquid_exec_clients(account: str, mode: str) -> dict[str, Any]:
    from shared.environment_loader import read_hyperliquid_credentials
    private_key = read_hyperliquid_credentials()
    cfg = HyperliquidExecClientConfig(
        private_key=private_key or None,
        testnet=(mode == "testnet"),
        normalize_prices=True,  # enforces 5-sig-fig constraint
    )
    return {"HYPERLIQUID": cfg}
```

### 3.6 InstrumentId Suffix by Venue in run.py

The instrument list building at lines 1013/1034/1053/1072 hardcodes `.BINANCE`.
Replace with template lookup:
```python
from shared.environment_loader import SYMBOL_TEMPLATES

def _instrument_id_str(venue: str, account_type: str, base: str) -> str:
    key = (venue.lower(), account_type.lower())
    tmpl = SYMBOL_TEMPLATES.get(key)
    if tmpl is None:
        raise ValueError(f"No symbol template for venue={venue}, account={account_type}")
    return tmpl.format(base=base)
```

### Verification Checklist — Phase 3
- [ ] `VENUE=BINANCE python run.py --config <any_yaml> --dry-run` exits 0, same behavior as before
- [ ] `VENUE=BYBIT python run.py --config <bybit_yaml> --dry-run` reaches node.build() without factory errors
- [ ] `VENUE=HYPERLIQUID python run.py --config <hl_yaml> --dry-run` same
- [ ] `VENUE=FOO python run.py ...` raises `ValueError: Unknown VENUE='FOO'`
- [ ] Grep check: `grep -n "BinanceLiveDataClientFactory" run.py` — factory should now only appear in VENUE_DATA_FACTORIES dict, not in factory registration loop

### Anti-Pattern Guards — Phase 3
- Do NOT change the Binance `_build_binance_data_clients()` internal logic — only rename and dispatch
- Do NOT register the same factory name twice — the dedup set in Phase 3.3 handles this
- Bybit: do NOT mix SPOT + LINEAR product types in one exec config — use separate clients with `-` suffix

---

## Phase 4 — strategies.d Template & Overlay Updates

**Repo:** NT-V3 (`/home/neelesh/NT-V3/`)
**Files:** `strategies.d/`
**Risk:** Low — only Compose YAML, no runtime code
**Dependency:** Phase 1

### 4.1 Update Template with VENUE Env Var

**File:** `strategies.d/_TEMPLATE_DO_NOT_RUN.yml.example`

Add to the `environment:` block (after existing entries, around line 57):
```yaml
  VENUE:    "BINANCE"    # BINANCE | BYBIT | HYPERLIQUID | OKX
  # For Bybit: also set BYBIT_MODE (mainnet | demo | testnet)
  BYBIT_MODE: ${BYBIT_MODE:-mainnet}
  # For Hyperliquid: also set HYPERLIQUID_MODE (mainnet | testnet)
  HYPERLIQUID_MODE: ${HYPERLIQUID_MODE:-mainnet}
```

Update the secrets block (lines 67-76) to be venue-conditional:
```yaml
  # Binance (set VENUE=BINANCE):
  # - source: binance_${BINANCE_MODE:-demo}_api_key
  #   target: binance_api_key
  # - source: binance_${BINANCE_MODE:-demo}_api_secret
  #   target: binance_api_secret

  # Bybit (set VENUE=BYBIT):
  # - source: bybit_${BYBIT_MODE:-mainnet}_api_key
  #   target: bybit_api_key
  # - source: bybit_${BYBIT_MODE:-mainnet}_api_secret
  #   target: bybit_api_secret

  # Hyperliquid (set VENUE=HYPERLIQUID):
  # - source: hyperliquid_private_key
  #   target: hyperliquid_private_key
```

Update the `nautilus.venue` label (line 80) to use env var:
```yaml
  nautilus.venue: "${VENUE:-BINANCE}"
```

### 4.2 Update All Existing Strategy Overlays (Backward Compat)

For each of the 4 live overlays, add `VENUE: "BINANCE"` to their environment block so they remain
unchanged in behavior while becoming explicit:

- `strategies.d/ns4dca-ctl.yml` — add `VENUE: "BINANCE"` to env section
- `strategies.d/at-v11-ho.yml` — same
- `strategies.d/s1-vd.yml` — same
- `strategies.d/s1-vd-v12-bidir.yml` — same

Also update `STRATEGY_MODE: ${BINANCE_MODE:-demo}` → `STRATEGY_MODE: ${BINANCE_MODE:-demo}` (keep as-is
for Binance overlays — `STRATEGY_MODE` is the canonical mode var for run.py and read_binance_credentials).

### 4.3 Create Bybit Strategy Overlay Template

**New file:** `strategies.d/TEMPLATE_bybit.yml.example`
```yaml
# Bybit strategy template — copy and rename for each Bybit strategy
version: "3.9"
services:
  your-strategy-name:
    image: ${RUNNER_IMAGE:-nt-v3-nautilus-runner:latest}
    command: >
      python /app/strategies/run.py
      --config /app/strategies/<PATH_TO_YOUR_CONFIG>.yaml
    networks:
      - nautilus-net
      - strategy-net
    environment:
      PYTHONPATH:              /app
      PYTHONDONTWRITEBYTECODE: "1"
      PYTHONUNBUFFERED:        "1"
      VENUE:                   "BYBIT"
      BYBIT_MODE:              ${BYBIT_MODE:-mainnet}
      STRATEGY_MODE:           ${BYBIT_MODE:-mainnet}
      NAUTILUS_UI_STRATEGY_ID: REPLACE_ME_strategy_id
      POSTGRES_DSN_FILE:       /run/secrets/pg_strategy_dsn
      TRADING_OPS_DSN_FILE:    /run/secrets/trading_ops_dsn
      REDIS_HOST:              nt-v3-redis
      REDIS_PORT:              "6379"
    secrets:
      - source: bybit_${BYBIT_MODE:-mainnet}_api_key
        target: bybit_api_key
      - source: bybit_${BYBIT_MODE:-mainnet}_api_secret
        target: bybit_api_secret
      - source: pg_dsn
        target: pg_strategy_dsn
      - trading_ops_dsn
      - telegram_bot_token
    labels:
      nautilus.monitor:     "true"
      nautilus.strategy_id: "REPLACE_ME_strategy_id"
      nautilus.venue:       "BYBIT"
      nautilus.engine:      "nautilus_trader"
    deploy:
      resources:
        limits:
          cpus: "0.5"
          memory: "512M"
```

### 4.4 Create Hyperliquid Strategy Overlay Template

**New file:** `strategies.d/TEMPLATE_hyperliquid.yml.example`
```yaml
# Hyperliquid strategy template
version: "3.9"
services:
  your-hl-strategy-name:
    image: ${RUNNER_IMAGE:-nt-v3-nautilus-runner:latest}
    command: >
      python /app/strategies/run.py
      --config /app/strategies/<PATH_TO_YOUR_CONFIG>.yaml
    networks:
      - nautilus-net
      - strategy-net
    environment:
      PYTHONPATH:              /app
      PYTHONDONTWRITEBYTECODE: "1"
      PYTHONUNBUFFERED:        "1"
      VENUE:                   "HYPERLIQUID"
      HYPERLIQUID_MODE:        ${HYPERLIQUID_MODE:-mainnet}
      STRATEGY_MODE:           ${HYPERLIQUID_MODE:-mainnet}
      NAUTILUS_UI_STRATEGY_ID: REPLACE_ME_strategy_id
      POSTGRES_DSN_FILE:       /run/secrets/pg_strategy_dsn
      TRADING_OPS_DSN_FILE:    /run/secrets/trading_ops_dsn
      REDIS_HOST:              nt-v3-redis
      REDIS_PORT:              "6379"
    secrets:
      - source: hyperliquid_private_key
        target: hyperliquid_private_key
      - source: pg_dsn
        target: pg_strategy_dsn
      - trading_ops_dsn
      - telegram_bot_token
    labels:
      nautilus.monitor:     "true"
      nautilus.strategy_id: "REPLACE_ME_strategy_id"
      nautilus.venue:       "HYPERLIQUID"
      nautilus.engine:      "nautilus_trader"
```

### Verification Checklist — Phase 4
- [ ] `docker compose -f docker-compose.yml -f strategies.d/ns4dca-ctl.yml config` exits 0
- [ ] `docker compose -f docker-compose.yml -f strategies.d/TEMPLATE_bybit.yml.example config 2>&1 | grep "VENUE"` shows `VENUE: BYBIT`
- [ ] All existing overlays still pass `docker compose config` without error
- [ ] `grep "nautilus.venue" strategies.d/*.yml` shows parameterized values for new templates

---

## Phase 5 — Shared Mixin Decoupling

**Repo:** Strategies (`/home/neelesh/Nautilus_Strategies/strategies/`)
**Files:** `shared/nui_bridge_actor.py`, `shared/futures_risk.py`, `shared/position_recovery.py`
**Risk:** Medium — touches shared code used by all live strategies; must not break Binance path
**Dependency:** Phase 2

### 5.1 Parameterize SQL Venue Literal in nui_bridge_actor.py

**File:** `shared/nui_bridge_actor.py`

At line 2469, venue is resolved from config:
```python
venue_name = str(getattr(self.config, "venue", "BINANCE") or "BINANCE").upper()
```
This is correct — `venue_name` is already dynamic. The problem is downstream SQL at line 2761.

**Find all hardcoded `'BINANCE'` literals in SQL strings** (grep: `grep -n "'BINANCE'" shared/nui_bridge_actor.py`).

For each SQL INSERT/SELECT with `'BINANCE'`:
- Replace `'BINANCE'` with `%s` parameter and pass `self._venue_name` (or `venue_name`) as the bind variable.

Example fix for line 2761:
```python
# OLD:
cursor.execute("""
    INSERT INTO live_trades (... venue ...) VALUES (%s, %s, 'BINANCE', %s, %s, ...)
""", (...))

# NEW:
cursor.execute("""
    INSERT INTO live_trades (... venue ...) VALUES (%s, %s, %s, %s, %s, ...)
""", (..., self._venue_name, ...))
```

Also check lines 3085, 3628 for the same pattern.

**Store venue_name as instance variable at init:**
```python
# In __init__ or on_start:
self._venue_name: str = str(getattr(self.config, "venue", "BINANCE") or "BINANCE").upper()
```

### 5.2 Extract Binance Error Codes in futures_risk.py

**File:** `shared/futures_risk.py:146`

Current: `_BINANCE_MARGIN_TYPE_NO_CHANGE = -4046`

Extend to a per-venue registry:
```python
# Exchange-specific error codes
_EXCHANGE_ERROR_NO_MARGIN_CHANGE: dict[str, int] = {
    "BINANCE": -4046,
    "BYBIT":   110012,   # Bybit: "Set margin mode failed" when no change
    # Hyperliquid does not use margin mode changes — no error code needed
}

def _margin_mode_already_set_error(venue: str) -> int | None:
    """Return the exchange error code for 'margin mode already set', or None."""
    return _EXCHANGE_ERROR_NO_MARGIN_CHANGE.get(venue.upper())
```

Replace all direct references to `_BINANCE_MARGIN_TYPE_NO_CHANGE` with
`_margin_mode_already_set_error(self._venue)` — check against `None` instead of `-4046` directly.

### 5.3 Parameterize position_recovery.py Venue Suffix

**File:** `shared/position_recovery.py` — lines 89, 106, 210 hardcode `.BINANCE`.

```python
# OLD (line 89):
claim_list.append(InstrumentId.from_str(f"{sym}USDT-PERP.BINANCE"))

# NEW:
from shared.environment_loader import SYMBOL_TEMPLATES
def _build_instrument_id(venue: str, account: str, base: str) -> InstrumentId:
    key = (venue.lower(), account.lower())
    tmpl = SYMBOL_TEMPLATES.get(key, f"{{base}}USDT-PERP.{venue.upper()}")
    return InstrumentId.from_str(tmpl.format(base=base))
```

All three call sites (89, 106, 210) must be updated to pass `venue` from caller context.
The caller (nui_bridge_actor or strategy) reads venue from `self.config.venue`.

### Verification Checklist — Phase 5
- [ ] `grep -n "'BINANCE'" shared/nui_bridge_actor.py` returns zero SQL-context matches (only non-SQL references allowed)
- [ ] `grep -n "_BINANCE_MARGIN_TYPE_NO_CHANGE" shared/futures_risk.py` returns zero (replaced by registry)
- [ ] `grep -n "\.BINANCE" shared/position_recovery.py` returns zero (replaced by template lookup)
- [ ] Existing Binance integration tests still pass (`VENUE=BINANCE` path in nui_bridge_actor)
- [ ] `venue_name` in nui_bridge_actor logs correctly for Binance containers (should still log "BINANCE")

### Anti-Pattern Guards — Phase 5
- Do NOT remove the `"BINANCE"` default fallback in `_venue_name` resolution — existing containers
  without `VENUE` env var must still work
- Do NOT change the PG schema (add/remove columns) in this phase — schema migration is Phase 8

---

## Phase 6 — Strategy InstrumentId Wiring

**Repo:** Strategies (`/home/neelesh/Nautilus_Strategies/strategies/`)
**Files:** S1, S6, S11 strategy Python files
**Risk:** Low per strategy — the `venue` config field already exists, just wire it
**Dependency:** Phases 2, 5

For each strategy, the change is the same pattern:

### 6.1 S1 VisionDonchianV1_2_NT.py

**File:** `S1/S1_VisionDonchian_Binance/VisionDonchianV1_2_NT.py`

**Current (line 145):**
```python
iid = InstrumentId.from_str(f"{futures_base}USDT-PERP.BINANCE")
```

**Replace with:**
```python
from shared.environment_loader import SYMBOL_TEMPLATES
venue = (self._cfg.venue or "binance").lower()
account = "futures"  # S1 is always futures
key = (venue, account)
tmpl = SYMBOL_TEMPLATES.get(key, f"{{base}}USDT-PERP.{venue.upper()}")
iid = InstrumentId.from_str(tmpl.format(base=futures_base))
```

The `self._cfg.venue` already exists (line 82: `venue: str = "binance"`).
The YAML config for a Bybit version would set `venue: "bybit"`.

### 6.2 S6 AdaptiveTrendV11_NT.py

**File:** `S6/S6_AdaptiveTrend_V11_HO_Binance/AdaptiveTrendV11_NT.py`

Same pattern at the InstrumentId construction site (~line 600):
- Read `self._cfg.venue` (line 71: `venue: str = "binance"`)
- Use `SYMBOL_TEMPLATES[(venue, "futures")]` to build suffix
- Apply to all symbols in the universe loop

**Important:** S6 also loads funding rates from PG at boot:
```python
# Current: WHERE venue='BINANCE'
# New: WHERE venue=%s  ... (self._cfg.venue.upper(),)
```
The funding_rates query must pass the venue dynamically — find the query in `_load_funding_rates()`.

**Warning:** Hyperliquid funding rates have different data availability.
Add a guard: if venue is "HYPERLIQUID" and funding data returns empty, log a warning and continue
(do not crash — funding gate should be optional or Hyperliquid-aware).

### 6.3 S11 ns4dca_Binance_NT.py (Spot) and ns4dca_Futures variant

**Files:** `S11/S11_ns4dca_Binance/Newstrategy4dcaCTL_NT.py` and `...Futures.py`

Same venue wire-up. Special cases:
- Spot S11 uses `("venue", "spot")` template
- Futures S11 uses `("venue", "futures")` or `("venue", "linear")` for Bybit
- S11 calls `query_binance_open_futures_symbols()` — this is Binance-specific and must be
  guarded with a venue check; for other venues, instrument loading comes from the adapter's
  instrument provider at node start

### Verification Checklist — Phase 6
- [ ] `VENUE=BINANCE` — all strategies construct identical InstrumentIds as before (regression check)
- [ ] `grep -rn "USDT-PERP\.BINANCE" strategies/S1 strategies/S6 strategies/S11` returns zero after wiring
- [ ] `grep -rn "USDT\.BINANCE" strategies/S11` returns zero after wiring
- [ ] Dry-run with a Bybit config YAML shows `BTCUSDT.BYBIT` in logs (not `.BINANCE`)

### Anti-Pattern Guards — Phase 6
- Do NOT port the S6 funding rate gate to other venues without data confirmation — wrap in try/except
  and log warning rather than crash
- Do NOT change strategy class names (they're referenced in config YAMLs by importable path)
- S1 reduce_only behavior is correct on both Bybit and Hyperliquid — do NOT remove it

---

## Phase 7 — NUI/SDK Venue Adapter Layer

**Repo:** NT-V3 (`/home/neelesh/NT-V3/`)
**Files:** `nui/sdk/`, `nui/manager/manager.py`
**Risk:** Medium — NUI is operator-facing; Binance path must not regress
**Dependency:** Phase 2

### 7.1 Create venue_bybit.py

**New file:** `nui/sdk/venue_bybit.py`

Minimum viable implementation (mirrors structure of `venue_binance.py`):
```python
"""Bybit venue adapter for NUI SDK."""

MAINNET_HTTP = "https://api.bybit.com"
DEMO_HTTP = "https://api-demo.bybit.com"
TESTNET_HTTP = "https://api-testnet.bybit.com"


def load_credentials(
    api_key_path: str | None = "/run/secrets/bybit_api_key",
    api_secret_path: str | None = "/run/secrets/bybit_api_secret",
    api_key_env: str = "BYBIT_API_KEY",
    api_secret_env: str = "BYBIT_API_SECRET",
) -> tuple[str, str] | None:
    """Load api-key + api-secret from Docker secret paths or env."""
    import os
    key = _read_secret(api_key_path) or os.environ.get(api_key_env, "").strip()
    sec = _read_secret(api_secret_path) or os.environ.get(api_secret_env, "").strip()
    if not key or not sec:
        return None
    return key, sec


def fetch_account_summary(mode: str = "mainnet", **kwargs) -> dict | None:
    """Stub — implement Bybit account summary fetch via /v5/account/wallet-balance."""
    # TODO: Implement using Bybit REST API
    return None
```

### 7.2 Create venue_hyperliquid.py

**New file:** `nui/sdk/venue_hyperliquid.py`

```python
"""Hyperliquid venue adapter for NUI SDK."""

MAINNET_HTTP = "https://api.hyperliquid.xyz"
TESTNET_HTTP = "https://api.hyperliquid-testnet.xyz"


def load_credentials(
    pk_path: str | None = "/run/secrets/hyperliquid_private_key",
    pk_env: str = "HYPERLIQUID_PK",
) -> str | None:
    """Load EVM private key from Docker secret or env. Returns None on miss."""
    import os
    pk = _read_secret(pk_path) or os.environ.get(pk_env, "").strip()
    return pk or None


def fetch_account_summary(mode: str = "mainnet", **kwargs) -> dict | None:
    """Stub — implement via Hyperliquid /info clearinghouseState endpoint."""
    # TODO: Implement
    return None
```

### 7.3 Refactor nui/sdk/client.py Venue Registry

**File:** `nui/sdk/client.py:304-310`

**Current:**
```python
venue = str(self.venue or "").strip().upper()
if venue == "BINANCE":
    try:
        from .venue_binance import fetch_account_summary
    ...
```

**Replace with registry pattern:**
```python
_VENUE_ADAPTERS: dict[str, str] = {
    "BINANCE":     ".venue_binance",
    "BYBIT":       ".venue_bybit",
    "HYPERLIQUID": ".venue_hyperliquid",
}

venue = str(self.venue or "BINANCE").strip().upper()
adapter_module = _VENUE_ADAPTERS.get(venue)
if adapter_module is None:
    return None
try:
    import importlib
    mod = importlib.import_module(adapter_module, package=__package__)
    return mod.fetch_account_summary(mode=self.mode, **kwargs)
except Exception:
    return None
```

### 7.4 Update manager.py Venue Handling

**File:** `nui/manager/manager.py:3070`

**Current:**
```python
venue = (os.environ.get("NAUTILUS_UI_BTC_VENUE") or "BINANCE").strip().upper()
```

This is correct behavior — it reads from env, defaults to BINANCE. No change needed to this line.

**However**, the BTC regime query at lines 3084-3112 should use the parameterized `venue` variable
(already set on line 3070) rather than any remaining hardcoded `'BINANCE'` literals in that block.

**Grep and fix:** `grep -n "'BINANCE'" nui/manager/manager.py` — replace any hardcoded literal
in the regime query block (lines 3084-3112) with the `venue` variable.

### Verification Checklist — Phase 7
- [ ] `python -c "from nui.sdk.venue_bybit import load_credentials; print(load_credentials())"` exits 0
- [ ] `python -c "from nui.sdk.venue_hyperliquid import load_credentials; print(load_credentials())"` exits 0
- [ ] `grep -n "'BINANCE'" nui/manager/manager.py` — zero matches in regime query block
- [ ] NUI dashboard still shows Binance account data correctly (regression test)

---

## Phase 8 — Database Schema Migration

**Repo:** NT-V3 (`/home/neelesh/NT-V3/`)
**Risk:** High — touches live trading data; requires migration script + rollback plan
**Dependency:** Phase 5

### 8.1 Audit Current Schema

Run against live `nt_trading` DB:
```sql
-- Check live_trades schema
SELECT column_name, data_type, character_maximum_length
FROM information_schema.columns
WHERE table_name = 'live_trades' AND table_schema = 'public'
ORDER BY ordinal_position;

-- Check if venue column already exists and what values it contains
SELECT DISTINCT venue, count(*) FROM live_trades GROUP BY venue;

-- Check funding_rates table
SELECT DISTINCT venue FROM funding_rates;
```

### 8.2 If venue Column is Missing or Hardcoded

If `live_trades.venue` is a hardcoded literal in INSERT statements (not a real column),
or if the column exists but is always `'BINANCE'`, create a migration:

```sql
-- Migration 001: ensure venue column is parameterized (already is a column)
-- If it's a column, all INSERTs in Phase 5 already parameterize it — no DDL needed.
-- If it's missing, add it:
ALTER TABLE live_trades ADD COLUMN IF NOT EXISTS venue VARCHAR(32) NOT NULL DEFAULT 'BINANCE';
ALTER TABLE funding_rates ADD COLUMN IF NOT EXISTS venue VARCHAR(32) NOT NULL DEFAULT 'BINANCE';

-- Backfill existing rows (already Binance):
UPDATE live_trades SET venue = 'BINANCE' WHERE venue IS NULL;
UPDATE funding_rates SET venue = 'BINANCE' WHERE venue IS NULL;
```

### 8.3 Add Venue Index

```sql
CREATE INDEX IF NOT EXISTS idx_live_trades_venue ON live_trades(venue);
CREATE INDEX IF NOT EXISTS idx_funding_rates_venue ON funding_rates(venue);
```

### Verification Checklist — Phase 8
- [ ] `SELECT DISTINCT venue FROM live_trades` — returns `'BINANCE'` only (no NULLs)
- [ ] After Bybit dry-run: `SELECT DISTINCT venue FROM live_trades` — returns both `'BINANCE'` and `'BYBIT'`
- [ ] Rollback: `UPDATE live_trades SET venue = 'BINANCE' WHERE venue = 'BYBIT'` works cleanly

---

## Phase 9 — NT Core Version Upgrade to v1.226 (Independent / Optional)

**Risk:** Medium — two confirmed breaking changes for Bybit + Hyperliquid configs
**Dependency:** None — can be done before or after other phases; does NOT block testnet testing

### 9.1 Breaking Change 1: Proxy Field Rename

In `BybitDataClientConfig`, `BybitExecClientConfig`, `HyperliquidDataClientConfig`, `HyperliquidExecClientConfig`:
- **Remove:** `http_proxy_url` and `ws_proxy_url` fields
- **Add:** single `proxy_url` field

**Impact:** Only affects configs that use proxies. If `http_proxy_url=None` (default), no behavior change.
**Fix:** After upgrading, any code that passes `http_proxy_url=...` must change to `proxy_url=...`.

### 9.2 Breaking Change 2: Bybit Factory Signature

In `bybit/factories.py`:
- **Old:** `get_cached_bybit_http_client(demo=True, testnet=False)`
- **New:** `get_cached_bybit_http_client(environment=BybitEnvironment.DEMO)`

This is an internal factory function — only affects our code if we call it directly.
Run.py uses `BybitLiveDataClientFactory.create()` which abstracts this — likely no change needed.
**Verify:** `grep -rn "get_cached_bybit_http_client" strategies/` — if zero matches, no change needed.

### 9.3 Strict Config Parsing

v1.226 rejects unknown fields. Before upgrading:
```bash
python -c "
from nautilus_trader.adapters.bybit import BybitDataClientConfig
# Will raise if any unknown fields are passed
c = BybitDataClientConfig()
print('OK:', c)
"
```

### 9.4 Dockerfile Version Upgrade

**File:** `runner/Dockerfile:80` (vendor mode fallback pin):
```
# OLD:
python -m pip install --no-cache-dir nautilus_trader==1.224.0
# NEW:
python -m pip install --no-cache-dir nautilus_trader==1.226.0
```

For `local` build mode (default): replace the vendored `nautilus_core/` tree:
```bash
git -C nautilus_core fetch --tags
git -C nautilus_core checkout v1.226.0
```
Then rebuild: `docker compose build runner`

### Verification Checklist — Phase 9
- [ ] `docker run --rm nt-v3-nautilus-runner python -c "import nautilus_trader; print(nautilus_trader.__version__)"` returns `1.226.0`
- [ ] `VENUE=BINANCE` dry-run still works (Binance adapter not affected by proxy rename)
- [ ] `VENUE=BYBIT` dry-run with `BybitDataClientConfig()` (no proxy fields) works
- [ ] `grep -rn "http_proxy_url\|ws_proxy_url" strategies/shared/ nui/` — zero matches after upgrade

---

## Phase 10 — Bybit Testnet Smoke Test

**Dependency:** Phases 1–6 complete; Bybit testnet API keys available

### 10.1 Prepare Bybit Testnet Config

1. Create testnet keys at https://testnet.bybit.com
2. Write to `./secrets/bybit_testnet_api_key.secret` and `bybit_testnet_api_secret.secret`
3. Create strategy YAML:
```yaml
# strategies/S6/S6_AdaptiveTrend_V11_HO_Bybit/at_v11_ho_bybit_testnet_config.yaml
strategy_id: "at_v11_ho_bybit_testnet"
venue: "bybit"
account: "futures"        # maps to LINEAR product type
symbols: ["BTC", "ETH"]  # small universe for smoke test
timeframe: "1h"
# ... rest of S6 config params
```

4. Create strategy overlay:
```bash
cp strategies.d/TEMPLATE_bybit.yml.example strategies.d/at-v11-bybit-testnet.yml
# Edit: BYBIT_MODE=testnet, NAUTILUS_UI_STRATEGY_ID, config path
```

### 10.2 Run Smoke Test (Dry-Run First)

```bash
VENUE=BYBIT BYBIT_MODE=testnet docker compose \
  -f docker-compose.yml \
  -f strategies.d/at-v11-bybit-testnet.yml \
  run --rm at-v11-bybit-testnet \
  python /app/strategies/run.py \
  --config /app/strategies/S6/.../at_v11_ho_bybit_testnet_config.yaml \
  --dry-run
```

### 10.3 Verification Checklist — Phase 10
- [ ] Dry-run logs show `InstrumentId` with `.BYBIT` suffix (not `.BINANCE`)
- [ ] Bybit testnet account connects successfully (API auth succeeds)
- [ ] Instrument provider loads BTCUSDT.BYBIT from Bybit testnet
- [ ] No `KeyError` or `ValueError` in factory registration
- [ ] Existing Binance containers still running and healthy (no regression)

---

## Phase 11 — Hyperliquid Testnet Smoke Test

**Dependency:** Phases 1–6 complete; Hyperliquid testnet EVM private key available

### 11.1 Key Differences from Binance/Bybit

| Aspect | What to verify |
|---|---|
| Auth | EVM private key in `/run/secrets/hyperliquid_private_key` |
| MARKET orders | Converted to slippage-limit (0.5%) — check logs |
| Price precision | 5 sig figs enforced — verify no `InvalidOrderPrice` |
| TIF | Only GTC and IOC — strategies use IOC (correct) |
| reduce_only | Supported — verify S1/S11 behavior |

### 11.2 Minimal Hyperliquid Config

```yaml
# strategies/hyperliquid_smoke_test_config.yaml
strategy_id: "hl_smoke_test"
venue: "hyperliquid"
account: "perp"
symbols: ["BTC", "ETH"]
testnet: true
```

### 11.3 Verification Checklist — Phase 11
- [ ] Container starts with `VENUE=HYPERLIQUID HYPERLIQUID_MODE=testnet`
- [ ] Instrument provider loads `BTC.HYPERLIQUID` and `ETH.HYPERLIQUID`
- [ ] MARKET order submission logs show slippage-limit conversion
- [ ] `normalize_prices=True` — no precision errors on order submission
- [ ] `live_trades` INSERT has `venue='HYPERLIQUID'` (Phase 5 parameterization confirmed)

---

## Phase 12 — Full Verification & Documentation

**Dependency:** All previous phases

### 12.1 Regression Checklist
- [ ] All 4 live Binance strategy containers (`ns4dca-ctl`, `at-v11-ho`, `s1-vd`, `s1-vd-v12-bidir`) are running and healthy
- [ ] `SELECT DISTINCT venue FROM live_trades ORDER BY 1` — returns expected venues
- [ ] NUI dashboard shows all strategies by venue correctly
- [ ] `grep -rn "\.BINANCE" strategies/S1 strategies/S6 strategies/S11` — zero in InstrumentId construction sites (only in comments or config defaults)

### 12.2 Multi-Venue Concurrency Test
- [ ] Run Bybit testnet strategy alongside Binance live strategies simultaneously
- [ ] Verify no shared state pollution (Redis namespacing, PG venue column isolation)
- [ ] Verify NUI shows both venues correctly

### 12.3 Documentation Updates
- [ ] Update `docs/STRATEGY_DEPLOYMENT.md` — add Bybit/Hyperliquid deployment sections
- [ ] Update `docs/QUICKSTART.md` — add venue configuration step
- [ ] Update `strategies.d/README.md` — document VENUE env var
- [ ] Update `nui/sdk/README.md` (if exists) — document venue adapter pattern

---

## Execution Order Summary

```
Phase 1  →  Phase 2  →  Phase 3  ← sequential (build on each other)
                ↓
         Phase 4 (parallel with Phase 3 — no code dep)
                ↓
         Phase 5  →  Phase 6  ← sequential (mixin before strategy wiring)
                ↓
         Phase 7 (NUI — parallel with Phase 6)
                ↓
         Phase 8 (DB migration — after Phase 5)
                ↓
         Phase 9 (version upgrade — independent, any time)
                ↓
         Phase 10 → Phase 11 → Phase 12
```

**Minimum to run first Bybit testnet strategy:** Phases 1, 2, 3, 4, 6 (can skip 5, 7, 8 initially; venue SQL literal in Phase 5 is only needed before first non-Binance live trade hits DB)

**Critical path to production Bybit:** All phases 1–8 complete, plus Phase 10 smoke test passing.

---

## Risk Register

| Risk | Phase | Severity | Mitigation |
|---|---|---|---|
| Existing Binance strategies broken by run.py refactor | 3 | HIGH | `_get_venue()` defaults to `"BINANCE"`; full regression test before merge |
| SQL venue literal causes duplicate/wrong rows in live_trades | 5 | HIGH | Phase 5 must be deployed before any non-Binance strategy writes live data |
| Bybit SPOT+LINEAR mix crashes exec client | 3 | MEDIUM | `_build_bybit_exec_clients()` enforces single product type per client |
| Hyperliquid slippage-limit triggers strategy risk guard | 11 | MEDIUM | Monitor fill prices vs expected; tune `max_slippage_bps` |
| S6 funding gate fails silently on HL (no funding data) | 6 | MEDIUM | Wrap in try/except; log warning; continue without gate |
| v1.226 proxy field rename breaks existing proxy configs | 9 | LOW | Only affects proxy users; most deployments use `http_proxy_url=None` |
| Strategy League strategies not covered | ongoing | LOW | Phase 6 pattern applies equally; update SL configs in a follow-up |

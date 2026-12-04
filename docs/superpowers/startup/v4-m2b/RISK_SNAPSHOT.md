# V4 M2B Risk Snapshot

## Risk Classification

- Level: `critical`
- Reason: incorrect market-data semantics, indicator/gate drift, fill ordering,
  state recovery, or accounting characterization could later authorize unsafe
  trading behavior even though M2B itself is non-live.

## Primary Risks and Controls

| Risk | Required control |
|---|---|
| Futures 1h data silently seeds a Spot strategy | Market type is explicit and only Binance Spot 5m/1h is accepted |
| A partial symbol failure appears successful | Per-symbol result ledger and nonzero final status for every unresolved item |
| Missing bars are mistaken for pre-listing periods | First-available evidence, exact expected-slot calculation, and fail-closed unresolved classification |
| Configured universe drifts from downloaded universe | Resolve from hash-bound S11 YAML and seal ordered set plus hash |
| Archive data is replaced upstream | Retain source URL, upstream checksum bytes, downloaded hash, retrieval time, and immutable run receipt |
| Timestamp unit changes corrupt ordering | Explicit millisecond/microsecond detection and interval-alignment validation |
| Strategy math is reimplemented inconsistently | The selected actor remains sole calculator/decision owner; a non-returning observer records already-computed stages and enabled/disabled behavior must be byte-identical |
| Validation code becomes an S11-only fork | Keep provider/catalog/orchestration contracts strategy-neutral; select source-locked strategy adapters through an explicit registry and prove a second fake/reference adapter in tests |
| Premature generic indicator DSL changes strategy behavior | Reuse pinned strategy-owned calculations behind typed feature/signal/gate interfaces; promote a primitive to shared code only with byte/exact parity evidence |
| Backtest hidden defaults change results | Serialize engine, fill, fee, instrument, bar-order, and seed configuration |
| Restart test claims Redis cache durability | Test strategy save/load and native cache reconciliation explicitly; do not claim Redis cache persistence |
| Active deployment delta is confused with approved baseline | Separate baseline and deployment-delta identities, traces, and conclusions |
| Full dataset exhausts disk | HEAD/size inventory, staged-size estimate, 25 GB post-run floor, and refusal before writes |
| Public download phase leaks into simulation | Network-enabled acquisition is separate from no-egress simulation |

## Stop Conditions

- Available bytes are below `25,000,000,000` before worktree/download creation.
- The task cannot identify an exact platform or strategy source identity.
- A configured instrument selector cannot be mapped unambiguously by the
  selected provider adapter to the required Binance Spot instrument. The
  generic kernel never assumes USDT or concatenates quote currencies.
- A checksum, coverage, duplicate-conflict, OHLCV, timestamp, or catalog proof
  remains unresolved.
- Any command would touch a production service, database, credential, account,
  exchange-authenticated endpoint, or pre-existing dirty worktree.
- A strategy behavior change is required to make the characterization pass.

## Deferred Risks

- Live execution, paper exchange connectivity, production state migration,
  release signing, images, deployment, and cutover remain outside M2B.
- Existing global warmup counting, permissive 1h neutral defaults, and the
  explicit-universe blacklist representation are characterized, not changed.
- This milestone builds the reusable contracts and one S11 adapter; migrating
  other production strategies or rewriting their alpha into a universal DSL is
  deferred until each strategy has its own source-locked validation task.

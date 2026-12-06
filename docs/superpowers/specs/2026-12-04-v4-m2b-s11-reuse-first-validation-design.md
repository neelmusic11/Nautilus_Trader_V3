# V4 M2B Modular Reuse-First Validation Design — S11 First Adapter

**Status:** Written specification and modularity amendment independently approved;
trusted-source/completion-gate amendment approved by the user on 2026-12-06
**Decision:** C1 plus strategy-neutral modularity approved by the user on
2026-12-04, narrowly amended by
[`2026-12-06-v4-m2b1-trusted-source-completion-and-github-sync-amendment.md`](../plans/2026-12-06-v4-m2b1-trusted-source-completion-and-github-sync-amendment.md)
**Milestone:** `V4-2B.1` and `V4-2B.2` only
**Risk:** Critical, hard-gated, non-live

## 1. Objective

Build reusable, strategy-neutral non-live validation infrastructure and qualify
S11 as its first source-locked adapter. The result:

1. derives universe, streams, warmup, simulation, feature, signal, and gate
   requirements from a selected source-locked strategy adapter;
2. acquires a configurable one-year-by-default dataset through a provider
   adapter (Binance public Spot 5m and 1h for the initial S11 binding);
3. proves data origin, integrity, exact coverage, and deterministic catalog
   materialization;
4. drives the selected strategy's real pinned calculations and gates through
   NautilusTrader without putting strategy names or thresholds in the kernel;
5. emits reviewable golden traces for subscriptions, signals, sizing, orders,
   fills, positions, and accounting;
6. proves restart/data-readiness behavior using only disposable resources; and
7. separately reports the current deployed accounting integration delta without
   treating that unmerged commit as the controlled golden authority.

This is validation infrastructure. It does not enable exchange connectivity,
release eligibility, deployment, or production operation.

## 2. Authority and non-goals

### 2.1 In scope

- `V4-2B.1`: S11 simulation/non-live integration.
- `V4-2B.2`: data readiness, crash/restart, state reconciliation, stale/missing
  warmup, duplicate/out-of-order input, and persisted desired pause.
- Public Binance Spot market data only.
- Current executable configuration, presently 155 tradable pairs plus BTC.
- Configurable UTC window with a default `P1Y` lookback.
- Native NautilusTrader `v1.224.0` catalog and backtest APIs.
- Source-controlled fixtures, manifests, receipts, tests, documentation, and CI
  wiring that do not require the full external dataset.
- A versioned provider/strategy/component adapter contract, explicit registry,
  and a non-S11 test adapter proving the kernel is not coupled to S11 symbols,
  intervals, indicator names, signal count, gate order, or BTC.

### 2.2 Out of scope

- Authenticated Binance endpoints or any exchange credential.
- Live or paper execution, production services, production databases, or
  production data.
- V4 schema rollout, release images/wheels, tags, releases, deployment, cutover,
  V4-2C, or any later milestone.
- Changing S11 indicators, signals, priorities, entry/exit gates, sizing, or
  risk semantics merely to make a test pass.
- Migrating another production strategy, creating a universal alpha DSL, or
  promoting strategy-owned math into a shared library without a separate
  source-lock and exact-parity decision.
- Treating current Redis message-bus persistence as Nautilus cache durability.
- Committing the full one-year market-data corpus to Git.

## 3. Source and behavior bindings

### 3.1 Platform

- Remote: `https://github.com/neelmusic11/Nautilus_Trader_V3.git`
- Revalidated `main`: `31176d2b5eba2296f90227227a68d0dce847a92f`
- Existing plan SHA-256:
  `af71207ae647c598447723f9329092dd16350ba19d934cd4949dd92c08098c35`
- Nautilus base: `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb`

These values are planning anchors, not permission to reuse a stale checkout.
Implementation must re-fetch and revalidate remote refs before creating its
isolated worktree.

### 3.2 Controlled S11 golden baseline

- Remote: `https://github.com/neelmusic11/Nautilus_Strategies.git`
- Approved `main`: `69db9b679cea0276ddbf13fb6698cf4cd9ca93fa`
- Tree: `0ebbf73b986cea75a1b0ce65f458b1af63641dc8`

The initial exact S11 material bindings are:

| Material | SHA-256 |
|---|---|
| `Newstrategy4dcaCTL_NT.py` | `a76e41cbf0119e6477cbfad58c6bc2dc63edc903ccb162ccd9f1f34b849d823e` |
| `ns4dca_ctl_nt_config.yaml` | `216d981e70427cdc9e47d348148c8238a722b75e773509871dee21ec06f5284f` |
| `core/config.py` | `dbec659dc45d0231429898095115eafc2e51fe4c102978c6813f452c95328939` |
| `core/indicators.py` | `f67f3a120525512abd5665a617849cd090f425e7afbdd257a5e99b960bcfb9b6` |
| `core/signals.py` | `0df22fde79b40ee6c3aa42c79fb7ee87d0492c111c74f982e843235d856b2b08` |
| `strategies/shared/catalog_utils.py` | `092332f658d7b79afafa0c74801212e50a3084d72d887cd754d5eb826a7341da` |

The approved YAML resolves to 156 unique symbols, contains BTC exactly once,
uses `initial_equity: 400.0`, `max_open_trades: 15`, `g1_enabled: false`, and
`g9_enabled: true`.

The existing V4 fleet lock selects S1/V1C. M2B must add a separate, explicit
`validation_targets.s11_ns4dca`-style binding rather than silently replacing the
selected future S1 strategy or claiming S11 is already locked. The binding
must include repository commit/tree, all six files above, the ordered resolved
universe and its digest, and the exact runtime/backtest configuration.

### 3.3 Deployed accounting delta

- Commit: `0aa85dae7a3764c57eda2b80b9249b105c8dabec`
- Tree: `2a350f7351397bdc22f96a7e935d3c5fdb703f2a`
- Role: comparison only, not golden authority
- Current material differences include the main strategy executable/config and
  capital-reservation/accounting integration; its YAML uses
  `max_open_trades: 10`.
- The calculation modules `core/config.py`, `core/indicators.py`, and
  `core/signals.py` have the same hashes as the controlled baseline.

The same dataset and trace schema will be used to produce a structured
baseline-versus-deployed report. Expected differences are reported by field;
they are not converted into a blanket parity pass. Release or V4 parity cannot
bind to this commit unless it is later merged or separately approved and
source-locked.

## 4. Architecture

```mermaid
flowchart LR
    M["Validation manifest"] --> AR["Explicit adapter registry"]
    AR --> SA["Source-locked strategy adapter"]
    SA --> DR["Data and simulation requirements"]
    DR --> PA["Market-data provider adapter"]
    PA --> D["Archive and repair acquisition"]
    D --> N["Generic normalizer and coverage validator"]
    N --> REC["Canonical acquisition receipt"]
    N --> P["Native Nautilus ParquetDataCatalog"]
    P --> B["Generic deterministic BacktestEngine runner"]
    SA --> IP["Indicator pipeline"]
    SA --> SP["Signal pipeline"]
    SA --> GP["Entry-gate pipeline"]
    IP --> B
    SP --> B
    GP --> B
    B --> G["Canonical decision and financial trace"]
    P --> X["Disposable restart/readiness harness"]
    SA --> X
    X --> Q["Restart equivalence and failure evidence"]
    G --> V["Checked summary/manifests; raw data stays external"]
    Q --> V
```

Acquisition is the only phase allowed outbound public-network access.
Normalization, catalog materialization, simulation, restart testing, and golden
comparison run with network disabled.

### 4.1 Strategy-neutral kernel

The platform implementation is an importable `ntv4.validation` package with
four dependency directions:

1. canonical schemas, storage, coverage, engine orchestration, trace, and
   restart code depend only on versioned contracts;
2. provider adapters depend on those contracts and public provider protocols,
   never on a strategy module;
3. strategy adapters depend on contracts plus their exact source-locked
   strategy modules; and
4. CLI/configuration code selects adapters only through an explicit reviewed
   registry.

Generic modules may not import `strategies.S11`, mention S11 signal/gate names,
assume BTC, assume ten signals, or assume 5m/1h. A static import-boundary test
and a synthetic non-S11 adapter with a different universe, interval set,
indicator names, signal count, and gate order enforce this rule. The synthetic
adapter proves contract portability only; it is not a second production
strategy qualification.

The registry maps a versioned `adapter_id` to a trusted, reviewed,
source-locked project factory. Configuration may select an ID but may not
provide a Python import path, entry point, code string, package name,
executable path, or arbitrary constructor arguments. Unknown, duplicate, or
source-lock-mismatched adapters fail closed, and supported factories honor
their declared fresh-product contract in a clean CLI process.

This registry is an allowlist and integrity boundary, not a same-process Python
sandbox. V4-2B.1 does not accept arbitrary or third-party adapter code and does
not promise safety after trusted code or interpreter state is maliciously
mutated in-process. Existing deterministic defense-in-depth checks may remain,
but speculative closure/global/metaclass/descriptor/import/object-graph attacks
cannot create new acceptance requirements. A future untrusted-plugin milestone
requires OS process/container isolation and separate approval.

### 4.2 Provider and data-requirement contracts

`StrategyValidationAdapter.data_requirements()` returns an immutable,
canonical `DataRequirements` value with one fixed, versioned common view. The
view contains strategy/provider/source identities, provider capability, venue,
market type, ordered typed instrument selectors and roles, typed streams and
durations, reference roles, warmup/staleness per stream, cutoff alignment, and
required metadata field IDs. Each selector may carry a schema-registered
provider-selector payload, and one separately hashed strategy extension may
carry data the provider never reads. A provider consumes only the fixed common
view and its own registered selector payload; it never parses a strategy
extension or a strategy-specific requirements schema. The downloader consumes
only this value plus the generic window/storage policy; it never reads a
strategy YAML directly and never adds a strategy-specific symbol.

`MarketDataProviderAdapter` exposes versioned plan, fetch, repair, metadata, and
normalization capabilities. `binance_spot_public/v1` is the first provider and
implements the archive/checksum/REST behavior in section 6. A later provider or
market type requires a new adapter and source review, not conditional branches
inside the Binance adapter. Canonical bars, coverage results, receipts,
publication, and catalog materialization remain provider-neutral.

The synthetic adapter varies common-view values, not the common schema. It uses
a different provider ID, selector payload schema, instrument roles, and 15m
stream. Contract tests pass its common view to the generic coordinator and its
fixture provider without importing or branching on the synthetic strategy.

### 4.3 Indicator, signal, entry-gate, and observation contracts

Every strategy adapter supplies three separately versioned *descriptors*:

- `IndicatorPipelineDescriptor`: named input streams, warmup, configuration
  digest, ordered feature IDs, output schema, and the exact strategy-owned
  implementation identity;
- `SignalPipelineDescriptor`: required feature IDs, ordered signal IDs,
  priority/fallback semantics, configuration digest, output schema, and exact
  strategy-owned implementation identity; and
- `EntryGatePipelineDescriptor`: ordered gate IDs, typed dependencies,
  `PASS`/`BLOCK`/`NOT_APPLICABLE` outcome schema, final-decision schema, and the
  exact actor implementation identity.

These descriptors are contracts and provenance; they are not a second
execution path. During a simulation, the selected strategy actor is the sole
owner of indicator, signal, gate, decision, and strategy state. It invokes each
real component exactly once in its original control flow. The generic kernel
must never call, mirror, or independently re-evaluate a component for the same
input group.

A non-returning `ValidationObserver` receives one immutable canonical stage
envelope *after* each real actor evaluation, using values already computed by
the actor. The observer cannot return a decision, mutate actor/engine state, or
change control flow. Each envelope binds:

- `evaluation_id = (input_total_order_key, strategy_instance_id,
  evaluation_ordinal)` and an ordered `stage_ordinal`;
- component kind, ID, version, implementation/config/input digests;
- output payload schema and digest;
- actor state-before and state-after projection digests;
- stage outcome and final decision/reason when applicable; and
- causation and trace-sequence identities.

The adapter declares the allowed stage order. A missing, duplicated,
out-of-order, schema-invalid, or digest-inconsistent envelope is fatal. A trace
sink failure fails the validation run but never substitutes a decision. Pure
component unit tests may invoke functions directly outside a simulation, but
simulation and restart qualification use only the actor-owned path.

The generic kernel handles registry selection, descriptor validation, envelope
ordering, canonical trace storage, and comparison. It does not contain
formulas, thresholds, signal names, gate order, or strategy defaults. Component
parameters come from the source-locked strategy configuration and are included
in the adapter binding; validation configuration cannot silently override
alpha/risk parameters.

For S11, the adapter binds the exact pinned `compute_all_5m`, `compute_all_1h`,
`compute_entry_signals`, and actor gate control flow. A source-locked validation
overlay may add only non-returning observer calls at the already-computed stage
boundaries. The controlled `69db9b...` tree remains the behavior oracle, and
observer-disabled versus observer-enabled fixtures must produce byte-identical
orders, fills, actor projections, and final state. If the required envelopes
cannot be emitted without changing behavior or evaluating any calculation or
gate twice, implementation stops for design review. Copying S11 formulas or
thresholds into the adapter or generic modules is forbidden.

This milestone establishes reusable contracts plus the S11 adapter. A pure
indicator/signal/gate primitive may move to a shared strategy library only
after at least two source-locked strategy implementations prove exact input,
output, numeric, warmup, and edge-case parity; such promotion is not implicit
in M2B.

## 5. Configuration contract

The implementation will introduce a proposed configuration with this logical
shape; exact repository path is fixed in the implementation plan:

```yaml
schema_version: nt-v4-validation/v1

strategy:
  adapter_id: s11_ns4dca/v1
  binding_ref: validation_targets.s11_ns4dca
  config_ref: approved_default

data:
  provider_adapter_id: binance_spot_public/v1
  acquisition_policy_ref: binance_archive_daily_rest/v1

window:
  start: null
  end_exclusive: null
  lookback: P1Y
  timezone: UTC
  end_policy: last_fully_closed_bar
  settle_buffer_seconds: 5

storage:
  generation_root: null
  minimum_free_after_bytes: 25000000000

```

Rules:

1. `adapter_id` and `provider_adapter_id` resolve only through the explicit
   source-locked registries in section 4. The strategy adapter parses its own
   `binding_ref`/`config_ref`, verifies the bound bytes, and emits the universe,
   streams, window alignment, warmup, simulation, indicator, signal, and gate
   contracts. The
   generic manifest cannot provide a filesystem import/config path or restate
   or override those values.
2. `acquisition_policy_ref` is a source-locked provider policy, not a set of
   operator booleans. For the initial Binance adapter it mandates the exact
   monthly archive -> daily archive -> REST repair precedence in section 6 and
   cannot be disabled or reordered by validation configuration. A provider
   adapter rejects an incompatible policy reference.
3. `start` and `end_exclusive` are optional only when `lookback` can resolve
   them. `P1Y` means one UTC calendar year. A 29 February end resolves the
   previous-year boundary deterministically to the last valid day.
4. Explicit dates override the default lookback only through a validated
   mutually exclusive mode; ambiguous combinations fail configuration.
5. Resolution captures one `resolution_time_utc`. `DataRequirements` supplies
   one positive `cutoff_alignment_ns` compatible with every declared stream.
   In lookback mode, `end_exclusive` is the greatest UTC boundary on that grid
   not later than `resolution_time_utc - settle_buffer_seconds`; `start` is one
   UTC calendar year before that boundary. Explicit mode accepts RFC 3339 UTC
   instants only; both boundaries must satisfy
   `epoch_ns % cutoff_alignment_ns == 0`, and `start < end_exclusive`. The
   initial S11 requirements set `cutoff_alignment_ns=300_000_000_000` (5m).
   The exact resolved
   `[start, end_exclusive)`, resolution time, and settle buffer are written to
   the receipt before acquisition and are never recomputed during that run.
6. A bar is accepted only when its entire half-open interval
   `[open_time, open_time + interval)` lies within the resolved window. This
   gives every declared stream one shared cutoff while excluding forming bars;
   the initial S11 requirements happen to declare 5m and 1h.
7. The symbol list is read by the selected adapter from the hash-bound strategy
   config. No runtime count
   or list of 155/156 symbols exists in downloader or operator configuration.
8. The resolver has no separate BTC or gate-symbol setting and never inserts,
   removes, or mutates a symbol. The initial validation-target binding records
   the derived fact that the selected S11 configuration contains BTC exactly
   once because that strategy currently uses it as a gate dependency. A later
   reviewed strategy/configuration may change that fact only by producing a new
   hash-bound universe and validation-target binding, never through downloader
   code or an operator override.
9. Duplicate symbols, provider-incompatible names, and inactive configured
   instruments fail closed. They are not silently skipped.
10. The validation-target binding stores the ordered resolved universe, its
   SHA-256 digest, and the derived count. For the initial approved baseline the
   derived count is 156. A config change must deliberately produce and review a
   new binding; the old number is never a second runtime authority.
11. `generation_root` is one filesystem authority for raw bytes, REST evidence,
   catalog, receipt, trace, and commit marker. M2B does not support separately
   mounted publication roots because they cannot be promoted atomically.
12. The 25 GB value is an inherited safety floor. A task may raise it; lowering
   it requires separate approval rather than an ordinary config edit.

## 6. Acquisition and provenance

### 6.1 Provider-neutral planning and the initial Binance adapter

The generic acquisition coordinator accepts only a canonical
`DataRequirements` document and calls the selected
`MarketDataProviderAdapter.plan()` operation. It treats provider instrument
codes, interval tokens, endpoint layout, archive availability, and listing
semantics as opaque, versioned provider output. It never concatenates quote
currencies, assumes USDT, limits intervals to 5m/1h, or constructs a provider
URL itself.

For the initial `binance_spot_public/v1` adapter, each canonical instrument
selector is resolved through the bound Spot `exchangeInfo` response to one
exact Binance provider symbol. The adapter rejects rather than rewrites an
incompatible selector or interval. Its advertised capability includes the 5m
and 1h streams required by the initial S11 binding. The synthetic portability
adapter instead uses a checked fixture provider, a non-USDT identifier, and a
15m stream, with no network access.

For every provider-resolved Binance symbol and requested supported interval,
the Binance planner enumerates monthly files fully contained in the window and
daily files for uncovered boundary or not-yet-published monthly periods. It
records every expected URL before any download. Source precedence is mandatory:

1. use a verified monthly archive for every fully covered month when both ZIP
   and checksum exist;
2. for a boundary month or a monthly `404`, try every applicable verified daily
   archive;
3. use REST only for a settled tail whose daily archive is evidenced `404`, or
   for exact missing slots discovered after verified monthly/daily normalization
   (trying an available daily archive before REST); and
4. record the selected source and fallback reason per slot/range.

Timeout, 429, 5xx, malformed content, checksum mismatch, archive conflict, or
validation failure is retried under the bounded policy and then fails; it never
silently falls through to a lower-precedence source. REST may not replace a
verified archive wholesale.

Official Binance public-data semantics are authoritative:

- Spot klines come from `/api/v3/klines`.
- 5m and 1h archives are supported.
- Each ZIP has a sibling `.CHECKSUM` file.
- Spot archive timestamps from 2025-01-01 onward use microseconds.

The primary external references are Binance's public-data repository
(`https://github.com/binance/binance-public-data`) and public market-data API
documentation. The implementation plan must pin the documentation/repository
commit or retrieval evidence used for qualification rather than assuming these
mutable upstream statements remain unchanged. Network access is HTTPS-only and
allowlisted to `data.binance.vision` for archive ZIP/checksum paths and
`api.binance.com` for the existing public `/api/v3/klines` and
`/api/v3/exchangeInfo` client. Redirects are disabled; any redirect or final
host/path outside this exact allowlist is fatal.

Binance archive URLs have no userinfo, non-default port, query, fragment, or
percent encoding, and match exactly one of these templates, where
`PROVIDER_SYMBOL` is the uppercase alphanumeric symbol returned by the bound
Binance metadata, `PROVIDER_INTERVAL` is a requested interval advertised by
this adapter (5m or 1h for the initial S11 binding), and date fields are
zero-padded/valid:

```text
/data/spot/monthly/klines/{PROVIDER_SYMBOL}/{PROVIDER_INTERVAL}/{PROVIDER_SYMBOL}-{PROVIDER_INTERVAL}-{YYYY}-{MM}.zip
/data/spot/daily/klines/{PROVIDER_SYMBOL}/{PROVIDER_INTERVAL}/{PROVIDER_SYMBOL}-{PROVIDER_INTERVAL}-{YYYY}-{MM}-{DD}.zip
```

The only permitted checksum path is the exact selected ZIP path plus the
literal suffix `.CHECKSUM`. The repeated symbol/interval components must match
byte-for-byte; path normalization or an extra member is rejected.

The downloader fetches and validates the sibling checksum before extracting a
ZIP. A valid checksum file is ASCII/UTF-8 without a BOM and contains exactly one
nonblank POSIX `sha256sum` record:

```text
<64 lowercase hexadecimal characters><two spaces or space-asterisk><ZIP basename>
```

The bound filename must equal the planned ZIP basename byte-for-byte, may not
contain a path separator, and may not be absolute. Extra records, comments,
uppercase/non-SHA-256 digests, malformed encoding, missing checksum responses,
or a digest mismatch are fatal source-integrity errors. The checksum response
bytes and ZIP bytes are stored unchanged and hashed before parsing. Extraction
starts only after the ZIP digest matches. The ZIP must contain exactly the
planned CSV member and no unsafe path, link, or extra data member. A checksum
or ZIP mismatch is never repaired by REST. An archive `404` is evidence only
for the exact requested object and activates the precedence rules above; it is
not itself success.

### 6.2 REST repair

The existing direct Binance fetcher supplies credential-free repair behavior:

- bounded retries and exponential backoff;
- active Spot symbol resolution;
- paginated klines with progress guards;
- closed/settled-bar filtering; and
- OHLCV normalization.

M2B wraps it in a stricter result contract. Every symbol/interval returns an
explicit success, no-data-with-evidence, or failure record. Each page retains
the exact HTTP response-body bytes before parsing, plus canonical request URL
and query parameters, request sequence, status, `Content-Type`, `Date`, and
`ETag` when present. Body bytes are content-addressed by SHA-256; the receipt
binds their order and parsed row range. Retries retain each response, not only
the final parsed JSON. Any unresolved fetch/insert/parse failure makes the
overall command nonzero. The current log-and-continue-success behavior is not
accepted for dataset qualification.

### 6.3 Timestamp and row normalization

One normalized stream declares a positive duration `D_ns` in its canonical
`DataRequirements` payload. For the initial S11 adapter these values are
`300_000_000_000` and `3_600_000_000_000` nanoseconds; the kernel has no
enumerated interval list. For a Binance row whose open time converts exactly to
`o_ns`, the canonical bar covers `[o_ns, o_ns + D_ns)` and uses:

- `source_open_ns = o_ns`;
- `source_close_inclusive_ns`, validated against Binance's supplied close time;
- `ts_event = o_ns + D_ns`; and
- `ts_init = ts_event` because the qualified offline dataset models zero source
  latency.

The `BarDataWrangler` input index is this close-exclusive `ts_event`, so the
Nautilus event/init timestamps are intentional rather than inherited from an
ambiguous dataframe index. Each row becomes a typed record containing at least:

- `instrument_id`, `venue`, `market_type`, and `interval`;
- UTC nanosecond source-open, canonical close-exclusive event/init timestamps,
  and the supplied source-close/source-unit provenance;
- decimal-preserving open, high, low, close, and volume;
- source artifact identity and source row number.

Validation rejects:

- unrecognized or implausible timestamp units;
- interval misalignment;
- nonpositive OHLC or negative volume;
- `low > min(open, close)` or `high < max(open, close)`;
- forming/unsettled bars;
- nonmonotonic rows within an artifact;
- conflicting duplicates across monthly, daily, and REST sources.

Timestamp units are selected from the documented millisecond/microsecond epoch
forms by exact magnitude/range checks; both open and close fields must agree.
An interval boundary is valid only when `o_ns % D_ns == 0` and the supplied
inclusive close equals `o_ns + D_ns - source_unit_ns`, where source-unit is
exactly one millisecond or one microsecond as detected for that row. Identical
overlap is deduplicated and recorded. Conflicting overlap is fatal.

### 6.4 Exact coverage

Coverage is calculated from exact expected interval slots over the resolved
window, not from a recent-window percentage. For interval duration `D_ns`,
define `first_D = ceil_UTC(start_ns / D_ns) * D_ns`. The expected open-time set
is:

```text
E_D = { t | t = first_D + n*D_ns, n >= 0, and t + D_ns <= end_exclusive_ns }
```

Its count is zero if `first_D + D_ns > end_exclusive_ns`; otherwise it is
`floor((end_exclusive_ns - D_ns - first_D) / D_ns) + 1`. The formula is used for
every declared fixed-duration stream. For the initial S11 requirements, the
shared 5m-aligned cutoff may legitimately exclude the final forming 1h bar;
this is adapter data, not kernel behavior.

For a symbol first listed inside the requested window, the first public kline
is obtained through a credential-free Binance query whose exact response bytes
are bound into the receipt. Per interval, the first expected slot becomes the
later of `first_D` and the first aligned public open proven by that response.
Earlier slots may be classified `pre_listing`; they are not counted as gaps.
Missing leading data without first-kline evidence remains an error. A configured
symbol inactive at the run boundary is an unresolved universe/config mismatch
unless an explicit reviewed policy says otherwise.

For every symbol and interval the receipt records:

- expected and observed first/last timestamps;
- expected, observed, identical-overlap, repaired, and missing row counts;
- pre-listing classification and evidence, if applicable;
- every REST-repaired interval; and
- final coverage status.

Qualification requires zero unresolved missing slots and zero conflicting
duplicates.

### 6.5 Receipt, canonical encoding, and atomic publication

All machine receipts, commit markers, manifests, restart envelopes, and traces
use one canonical encoding contract:

- UTF-8 RFC 8785 JSON Canonicalization Scheme bytes, with no BOM or trailing
  newline and duplicate keys rejected before canonicalization;
- timestamps and any other 64-bit quantities as unsigned base-10 strings with
  no sign or leading zero (except `"0"`), because epoch nanoseconds exceed the
  interoperable JSON/IEEE-754 integer range;
- JSON integer fields only for bounded counts/sequences proven not to exceed
  `2^53 - 1`;
- money, price, quantity, fee, and decimal configuration values as normalized
  fixed-point strings without exponent notation. Source text is parsed directly
  as arbitrary-precision decimal, never through binary floating point; NaN and
  infinity are rejected. Numeric zero, including negative or padded zero, is
  encoded as `"0"`. Otherwise the encoding has no leading plus, no exponent,
  no redundant leading integer zero, no trailing fractional zero, and no
  decimal point when the fractional part is empty. It must match
  `^-?(0|[1-9][0-9]*)(\.[0-9]*[1-9])?$`. Instrument/currency precision remains
  separate metadata and is not expressed through redundant trailing zeros;
- calculated binary floating-point values as lowercase Python `float.hex()`
  strings; NaN and infinity are rejected unless a schema field explicitly
  enumerates them; and
- an exact `schema_version`; unknown fields are rejected and a schema change
  requires a new version rather than reinterpretation in place.

The canonical JSON receipt includes:

- schema version and run ID;
- platform/strategy/Nautilus source identities;
- configuration bytes and hash;
- ordered resolved universe and digest;
- resolved UTC window;
- every source URL, retrieval timestamp, HTTP result, checksum bytes, ZIP hash,
  uncompressed member hash, size, and row count;
- REST repair requests and returned ranges;
- coverage classifications;
- catalog inventory and hashes; and
- tool versions and terminal status.

A pre-acquisition `data_requirements_document` is the strategy/provider-neutral
authority and uses fixed schema `nt-v4-validation-data-requirements/v1`. It has
exactly:

- schema version, strategy adapter ID/version, source binding ID, provider
  adapter ID/version, provider capability ID, venue, and market type;
- an ordered `instrument_selectors` array. Each fixed-shape record contains
  `instrument_key`, ordered unique `roles`, `selector_schema_version`,
  `selector_payload_sha256`, and `selector_payload`. Only the selected provider
  interprets its registered selector payload;
- an ordered `streams` array. Each fixed-shape record contains `stream_id`,
  `instrument_key`, `data_kind`, positive `duration_ns`, price/aggregation type,
  and required provider capability ID;
- an ordered `warmup` array of `stream_id`, minimum observations, and positive
  staleness limit; one positive `cutoff_alignment_ns`; and ordered unique
  required metadata field IDs; and
- one `strategy_extension` record containing schema version, payload SHA-256,
  and payload. The kernel validates this registered schema, but acquisition and
  provider adapters are forbidden to read it.

Unknown common fields are rejected. References must resolve, arrays are
duplicate-free, every `duration_ns % cutoff_alignment_ns` must equal zero, and
the selected provider must advertise every required capability and selector
schema before planning. Define:

```text
data_requirements_id = SHA256(
  "nt-v4-validation-data-requirements/v1\0" || JCS(data_requirements_document)
)
```

For initial S11, the common values contain Binance Spot provider capability,
5m/1h streams, ordered instrument selectors/roles, BTC reference role, and
warmup. Its strategy extension contains only S11-owned data that acquisition
does not consume. The synthetic adapter changes common values and uses a
different provider-selector and strategy-extension schema while the fixed
document shape stays unchanged.

A pre-acquisition `request_lock_document` contains exactly its schema version,
strategy adapter ID/version, provider adapter ID/version, source binding ID,
`data_requirements_id`, resolved window and settle policy,
`acquisition_policy_ref`, and normalization schema version. Define:

```text
request_lock_id = SHA256(
  "nt-v4-validation-request-lock/v1\0" || JCS(request_lock_document)
)
```

This ID is the lock key; retrieval time and run ID are deliberately absent so
two writers for the same logical request cannot race.

The logical content preimage is exact and transitively closed. Each normalized
bar is a `nt-v4-validation-normalized-bar/v1` JCS object with exactly these
fields: `schema_version`, `data_requirements_id`, `provider_adapter_id`,
`instrument_id`, `venue`, `market_type`, `bar_interval_ns`, `source_open_ns`,
`ts_event_ns`, `ts_init_ns`, `open`, `high`, `low`, `close`, and `volume`.
Provider/market values and the positive interval duration come from the bound
requirements, never from kernel constants. Duration/timestamp fields use the
unsigned decimal-string grammar above and OHLCV fields use the normalized
fixed-point grammar above. The supplied inclusive close, provider interval
token, detected source unit, source artifact identity, and source row number
remain in the provenance receipt, not the logical row. Conflict/deduplication
compares the canonical close-exclusive logical row, so two provider encodings
of the same market fact do not change its hash.

Series are ordered by `(instrument_id UTF-8 lexical, numeric bar_interval_ns
ascending)` and rows within a series by numeric `source_open_ns`. Each row byte
sequence is `JCS(normalized_bar)`. Its series digest is:

```text
row_stream_sha256 = SHA256(
  "nt-v4-validation-row-stream/v1\0" ||
  concat(uint64_be(len(row_bytes)) || row_bytes)
)
```

The length prefix is unsigned 64-bit big-endian. An empty series is invalid,
and duplicate row keys are rejected before hashing.

Instrument data uses a generic `nt-v4-validation-instrument-set/v1` envelope
with exactly: schema version; `data_requirements_id`; provider adapter
ID/version; provider payload schema, SHA-256, and payload; strategy adapter
ID/version; and strategy payload schema, SHA-256, and payload. Each nested
payload is validated by its registered schema. The first Binance payload,
`binance-spot-instrument-metadata/v1`, contains ordered provider symbol,
currency, status, precision, filter, increment, quantity, and notional records
derived from the bound `exchangeInfo` bytes. The first S11 payload,
`s11-ns4dca-instrument-overrides/v1`, contains the source-locked maker/taker fee
and any other strategy simulation overrides. Thus exchange metadata and
strategy fee authority cannot be conflated, and generic schemas do not name
Binance or S11 fields. Missing or unrecognized required provider filters are
fatal. Exact raw metadata response bytes remain bound in the retrieval receipt
and generation inventory. Define:

```text
instrument_set_id = SHA256(
  "nt-v4-validation-instrument-set/v1\0" || JCS(instrument_set_document)
)
```

After normalization, `dataset_content_document` has exactly its schema version,
strategy adapter ID/version, provider adapter ID/version,
`data_requirements_id`, `request_lock_id`, normalized-row schema version,
`instrument_set_id`, and an ordered `series` array. Each series record has
exactly `instrument_id`, `bar_interval_ns`, `row_count`,
`first_source_open_ns`, `last_source_open_ns`, and `row_stream_sha256`. Array
order and scalar encodings are those defined above. Define:

```text
dataset_content_id = SHA256(
  "nt-v4-validation-dataset-content/v1\0" || JCS(dataset_content_document)
)
```

This stable ID compares logical dataset content across independent retrievals.
It excludes retrieval timestamps, run ID, Parquet layout, and trace output.

Under the single `generation_root`, work occurs in
`staging/<run-id>/{raw,rest,catalog,receipt,trace}`. After all outputs are final,
the publisher creates a `commit_body` containing exactly its schema version,
`request_lock_id`, `dataset_content_id`, run ID, and SHA-256/size pairs for the
receipt, catalog inventory, trace manifest, and complete raw/REST artifact
inventory. Define:

```text
generation_id = SHA256("nt-v4-validation-generation/v1\0" || JCS(commit_body))
```

`COMMITTED.json` is the JCS object `{generation_id, commit_body}`; the
`generation_id` field is excluded from its own preimage. The publisher verifies
that staging and `generations/` share one device, fsyncs every file and
directory, writes and fsyncs `COMMITTED.json` last, atomically renames staging to
`generations/<generation_id>`, and then fsyncs the destination parent directory
before releasing the request lock.

Readers ignore staging and accept only a final directory whose commit marker,
receipt, inventories, and hashes cross-verify. A missing/malformed marker is an
unpublished generation. Readers recompute all three IDs and every bound hash.
An existing final generation ID with a different marker or bound byte is a
collision/corruption error; an exact marker/byte match is an idempotent retry.
An independent refetch may share `dataset_content_id` while having a different
generation ID because its receipt/run evidence differs. Failed staging remains
quarantined for evidence until an explicit task-owned cleanup decision; it is
never promoted. B.2 qualification generations use the same protocol with their
own schema/domain separators and bind the immutable B.1 generation ID.

## 7. Disk and lifecycle controls

Before creating a worktree or downloading bytes, preflight computes:

1. current free bytes;
2. remote archive content lengths where available;
3. conservative ZIP expansion;
4. catalog and receipt estimates;
5. simultaneous staging/final-generation overhead; and
6. the required post-run 25 GB floor.

The run refuses to start if the estimate cannot preserve the floor. Downloaded
parts are content-addressed and resumable, but a resumed item is trusted only
after its checksum passes. No broad Docker, Git, cache, or filesystem cleanup
is authorized. Cleanup may target only verified task-owned paths.

Raw artifacts and receipts are retained independently of the native catalog.
No retention/deletion feature is needed for M2B; existing verify-before-destroy
patterns are reused for any later lifecycle work.

## 8. Native catalog materialization

The validated records are converted with the pinned NautilusTrader
`BarDataWrangler`/catalog APIs and written to `ParquetDataCatalog` with:

- exact adapter-resolved Nautilus instrument identities;
- the validated provider metadata and strategy-override payloads bound by
  `instrument_set_id`;
- one bar type for every duration declared by `DataRequirements`;
- deterministic partition and row order; and
- a catalog inventory containing file hashes, row counts, first/last timestamps,
  and instrument/bar-type coverage.

For the initial S11 adapter these resolve to Binance Spot identities such as
`BTCUSDT.BINANCE`, Binance precision/lot/minimum-notional metadata, and separate
5m/1h bar types. Those examples are adapter outputs, not materializer defaults.

The materializer is idempotent for an identical receipt. Re-running against a
different receipt never mutates an existing qualified generation in place; it
creates a new content-addressed generation.

PostgreSQL is not the authoritative M2B simulation input. If B.2 uses a
PostgreSQL copy for readiness tests, it is disposable, explicitly records
`market_type=spot`, and is populated only from the qualified catalog/receipt.

## 9. Strategy-adapter simulation and golden traces

### 9.1 Engine binding

The generic runner uses the pinned NautilusTrader core and the selected
source-locked strategy adapter. The adapter emits a typed
`SimulationRequirements`; the runner validates, passes, and records every field
rather than relying on defaults. `SimulationRequirements` is the sole authority
for seed, account, engine, fill, fee, latency, and input-order settings; the
operator manifest cannot restate them. The runner rejects requirements that are
incompatible with the selected `DataRequirements` or instrument payloads.
Network-disabled execution is a harness invariant, not an operator toggle.

The strategy actor is the sole calculation and decision executor described in
section 4.3. The runner injects a non-returning observer supplied by the
registered adapter and validates the emitted envelopes; it never calls an
indicator, signal, gate, or decision pipeline itself. For the initial S11
adapter the `SimulationRequirements` contract is:

- venue/account: `BINANCE`, `OmsType.NETTING`, `AccountType.CASH`, base currency
  `USDT`, one starting `USDT` balance equal to the configuration's exact
  `initial_equity`, no leverage, `allow_cash_borrowing=false`, and
  `frozen_account=false`;
- identifiers/routing: deterministic venue IDs (`use_random_ids=false`),
  position IDs enabled, routing disabled, reduce-only honored, and internal
  message queue enabled;
- bars: external `LAST` bars, `bar_execution=true`,
  `bar_adaptive_high_low_ordering=false` (fixed Open, High, Low, Close),
  `trade_execution=false`, `liquidity_consumption=false`, and queue-position
  simulation disabled;
- fills: `FillModel(prob_fill_on_limit=1.0, prob_slippage=0.0,
  random_seed=0)`, no probabilistic slippage, no price protection, and
  `use_market_order_acks=false`;
- fees: `MakerTakerFeeModel`, with both instrument maker and taker fees set from
  the adapter's hash-bound S11 `fee` value (`0.001` initially). Market IOC orders are
  taker fills; commission is exact quote-currency notional times fee and is
  rounded only by Nautilus `Money` currency precision; and
- latency: an explicit `LatencyModel` with base/insert/update/cancel latency all
  zero nanoseconds.

With Nautilus' loop, the simulated exchange processes the complete external bar
before S11 receives that bar. An S11 market IOC submitted from the 5m callback
therefore executes immediately against the current simulated 5m-close L1 level.
Available quantity is the pinned engine's close-level bar liquidity: the order
fills up to that quantity at the close, any IOC residual is cancelled, and no
fill produces a native rejection. Account/risk/instrument precision or balance
validation may reject before execution. Thus partial IOC fills are permitted
only through deterministic bar-volume exhaustion; no random partial-fill or
one-tick-slippage model is added. Full-fill, partial-fill-plus-cancel, and
no-fill/reject fixtures must pin this behavior. Reservation and rejection
outcomes are traced from the native CASH account/risk/execution engines.
Strategy-local equity/fee accounting and Nautilus account/commission accounting
are emitted as separate fields and may not be silently conflated.

At equal event timestamps, the initial S11 adapter requires a closed 1h bar
before the corresponding 5m decision bar so its gates consume newly closed 1h
state deterministically. Across its inputs, the canonical total order is
`(ts_init, interval_priority, instrument_id, source_sequence)`, where 1h has
priority 0, 5m has priority 1, instrument IDs sort lexically, and source sequence
is the normalized row sequence. Exchange processing, the S11 callback, risk and
execution messages, and resulting fills are settled synchronously before the
next input key. A focused test must prove this ordering and close-price fill
semantics. If pinned Nautilus semantics differ, implementation stops for review
rather than reordering events invisibly.

### 9.2 Reuse boundary

The generic harness imports only contracts and registry factories. The S11
adapter imports and exercises the pinned S11 implementation and shared
calculation modules directly. It does not copy formulas into the platform.

The S11 validation overlay adds behavior-neutral observer hooks only. A focused
characterization test runs identical inputs with observation disabled and
enabled and requires byte-identical order, fill, actor-projection, and final
state outputs. It also requires exactly one complete ordered envelope sequence
per real actor evaluation. This prevents both hidden duplicate calculation and
an observer from becoming a second strategy implementation.

Other adapters may provide different stream requirements, component IDs, and
simulation settings through the same contracts. They cannot inherit S11
defaults implicitly. Every adapter must bind its config bytes, component
implementations, ordered requirements, and output schemas in the fleet lock.

Existing parity infrastructure is reused for BacktestEngine setup, instrument
registration, trace comparison, PnL/equity reporting, and artifact emission.
The retired S11 parity test is not an acceptance gate because it stubs
`_check_entry` and `_check_exit`; the M2B path must execute real indicators,
signals, gates, orders, and fills.

### 9.3 Golden trace schema and comparison

The trace is append-only, uses the canonical encoding in section 6.5, and has
tagged-union schema `nt-v4-validation-trace/v1`. Every variant shares one exact
envelope: schema version, monotonically increasing `trace_sequence`,
`record_type`, `record_variant`, strategy adapter ID/version, `ts_event_ns`,
`ts_init_ns`, scope, input total-order key or JSON null, causation ID or JSON
null, payload schema version, payload SHA-256, and payload.

`record_variant="actor_stage"` requires a non-null `stage_context` and a null
`event_context`. The stage context has exactly `evaluation_id`,
`stage_ordinal`, component kind/ID/version, implementation/config/input
digests, output payload schema/digest, state-before/state-after projection
digests, stage outcome, and final decision/reason or JSON null when the stage is
not final. `record_variant="lifecycle_event"` requires `stage_context=null` and
a non-null `event_context` containing exactly a type-specific deterministic
`event_id`, event ordinal, and `causal_evaluation_id` (JSON null when no actor
evaluation caused it). Unknown variants/fields and absent instead of required
JSON nulls are rejected. Each `record_type` has one registered payload schema;
configuration, subscription, order, fill, position, accounting, and recovery
are lifecycle events, while readiness, indicator, signal, gate, decision, and
sizing may be actor stages only when declared by the adapter descriptor.

Native nondeterministic UUIDs are mapped to deterministic ordinal aliases while
the original values remain in a separately hashed diagnostic map that is
excluded from equality. The initial S11 adapter payload schemas record:

- configuration, source, universe, dataset, instrument, and engine identities;
- requested and accepted subscriptions;
- skipped/rejected instruments with reason;
- per-symbol buffer/readiness state;
- selected indicator outputs needed to diagnose signal decisions;
- all ten entry-signal booleans and selected priority tag;
- pause, warmup, G1, G9, S13, S14, liquidity, capacity, recovery, precision,
  minimum-quantity, and minimum-notional gate outcomes;
- fallback signal selection;
- sizing inputs, computed quantity, quantized quantity, desired capital, and
  active configuration values;
- submitted/cancelled/rejected orders;
- fills, fees, position transitions, realized/unrealized PnL, equity, and final
  accounting metrics; and
- ordered exit reason evaluation.

Large per-bar traces remain external, content-addressed artifacts. Git stores a
small deterministic fixture trace, schema, summary, manifest, and cryptographic
digests for the full characterization.

Same-source repeated runs and uninterrupted-versus-restarted comparisons are
byte-exact after canonicalization. Exact fields include source/config/universe
identities, subscriptions, readiness, signals, gates, priorities, order intent,
quantities, prices, fees, positions, timestamps, and all fixed-point values.
Calculated binary floats compare by their exact `float.hex()` representation
under the pinned platform/dependency set. No economic tolerance can turn a
different decision, order, fill, or account result into a pass. The
baseline-versus-deployed accounting report is informational and classifies each
field as equal/changed/not-comparable; it has no parity threshold.

### 9.4 Characterization versus behavior change

M2B characterizes the following current behaviors without silently fixing them:

- the global processed-bar warmup counter plus per-symbol 220-bar requirement;
- neutral 1h scalar fallback below 480 bars;
- G9 evaluation only after one full day;
- explicit-universe/blacklist representation behavior;
- G1 disabled and G9 enabled in the approved YAML; and
- approved-main `max_open_trades: 15` versus deployed-delta value `10`.

Any proposed hardening of those strategy semantics must be a separately
approved strategy change with its own golden comparison.

## 10. Restart and readiness proof

The restart harness is strategy-neutral. A versioned
`RestartProjection` supplied by the selected strategy adapter declares native
save/load keys, protected-state projection, readiness predicate, reconciliation
result, desired-control semantics, and deterministic allocator projection. The
generic harness owns journaling, checkpoints, crash injection, full-prefix
replay, deduplication, comparison, and atomic qualification generations. It
does not name S11 fields. The S11 adapter is the first concrete projection;
the synthetic adapter proves the generic replay lifecycle without making a
production qualification claim.

### 10.1 Truth model

Redis message-bus persistence is not labeled cache persistence. Restart proof
uses outer schema `nt-v4-validation-restart-envelope/v1` and five ordered
authorities:

1. the committed catalog/receipt is immutable market-input truth;
2. a durable canonical event journal is order/fill/position/account truth;
3. a durable desired-control record is strategy-control truth;
4. the selected adapter's schema-validated actor-state payload is auxiliary
   strategy metadata only; and
5. process-local cache and message transport are never durable truth.

The generic restart envelope contains exactly: schema version; strategy and
provider adapter IDs/versions; adapter restart-projection schema/version;
`data_requirements_id`, `request_lock_id`, `dataset_content_id`,
`instrument_set_id`, engine-manifest ID, and source-binding ID; checkpoint ID;
last completed input-group key; per-stream replay watermarks; highest durable
journal and observer-trace sequences; desired-control version; generic engine,
portfolio, cache, and allocator projection digests; and one adapter payload
record `{schema_version, payload_sha256, payload}`. The outer harness treats the
adapter payload as opaque, validates it with the registered projection schema,
and never names strategy fields.

The generic event journal contains canonical records for input, order command,
order event, fill, position transition, balance/commission change, desired
control, observer stage envelope, and recovery decision. The projection binds
actor pipeline state and the observer's last complete evaluation/stage sequence.
Recovery may not re-evaluate any settled input group merely to rebuild trace.

Every journal record has one common envelope: schema/version, monotonically
increasing durable `journal_sequence`, `record_type`, completed-or-interrupted
input-group key, deterministic `record_ordinal_within_group`, causation IDs,
type-specific natural identity, payload schema, payload SHA-256, and the
canonical payload object itself. The record verifier rejects unknown payload
fields, recomputes the SHA-256 from the JCS payload bytes, and validates the
registered payload schema before use. Journal records and any separately
inventoried content-addressed payload blob are immutable members of the atomic
B.2 qualification generation; a hash with missing bytes is fatal. Natural
identities are exact for every durable type:

- input/bar: `(stream_id, instrument_id, bar_type, ts_event_ns,
  input_ordinal)`;
- order command: `(client_order_id, command_type, command_ordinal)`;
- order event: `(client_order_id, event_type, event_ordinal)`;
- fill: `(venue, account_id, instrument_id, trade_id, fill_ordinal)`;
- position transition: `(position_id, transition_ordinal)`;
- balance change: `(account_id, currency, input_group_key, balance_ordinal)`;
- commission change: `(account_id, currency, causal_fill_identity,
  commission_ordinal)`;
- desired control: `(strategy_instance_id, monotonically increasing version)`;
- observer stage: `(evaluation_id, stage_ordinal)`; and
- recovery decision: `(checkpoint_id, recovery_phase, recovery_ordinal)`.

The journal identity is `(record_type, natural_identity)`; no identity can be
shared by two types. Within an uninterrupted group, ordinal allocation follows
the same deterministic engine/actor/observer ordering used by the trace. Reuse
of an identity with different bytes, a changed ordinal, a missing expected
regenerated identity, or an unexpected extra identity is fatal. A nonduplicate
input at or below a stream watermark is out-of-order and fatal; inputs after
the watermark must follow section 9's total order without gaps.

Replay separates two responsibilities. A `ReplayStateGate` owns an in-memory
applied-identity set for the fresh reconstruction: the first verified record in
the replay sequence advances the fresh engine/actor economic state exactly
once, including records already durable before the crash. A repeated identical
delivery after that application is intercepted before a second state mutation
and recorded as a deduplicated delivery; a different payload is fatal. A
separate `JournalPersistenceSink` compares regenerated records with durable
canonical bytes. For the already durable prefix it verifies exact identity,
ordinal, schema, payload bytes, and hash and suppresses only a second *append*;
it does not suppress the first state application in the fresh process.
Interrupted-group recovery replays from the last complete group, applies and
verifies the matched durable prefix exactly once, then applies and atomically
appends only the not-yet-durable deterministic suffix before declaring the
group complete.

M2B recovery is explicitly a deterministic full-prefix replay, not cache-only
rehydration and not a claim that Nautilus exposes a complete portable snapshot.
A fresh process creates the bound engine, instruments, venue/account model,
starting balances, clocks, and selected adapter configuration from the same
initial manifest, then replays the canonical market-data and desired-control
timeline from run origin through the last complete checkpoint group. The
journal and observer sinks are in verify/deduplicate mode: every regenerated
command/event/envelope must match the stored natural identity and payload hash,
and neither appends a second copy.

This prefix replay must reconstruct and include in one checkpoint state digest:

- simulated exchange/matching book and last market state;
- adapter-declared account balances, commissions, and starting-balance identity;
- portfolio, risk engine, execution engine, timers, open orders, positions, and
  operational cache;
- the adapter-declared actor pipeline/readiness/position metadata and current
  desired controls; and
- next deterministic client-order, venue-order, trade, position, and trace alias
  allocator values.

`use_random_ids=false`, the bound seed, initial allocator values, and the exact
prefix event order are part of the engine manifest. Allocator values are not
guessed or independently reset at checkpoint: replay advances them, and the
next values plus full state digest must equal the persisted envelope before any
post-checkpoint input is accepted. Any generated ID/transcript mismatch fails
recovery.

At the replayed checkpoint, the reconstructed adapter projection must be
byte-identical to the persisted adapter payload. The replayed actor is the
fresh-process actor and is retained; it is never replaced with an empty
instance. At the clean group boundary the harness quiesces that actor without
resetting the engine, cache, order factory, or native portfolio, captures the
adapter-declared protected-state digest, and applies persisted auxiliary bytes
through the adapter's bound public load lifecycle to that same actor. The
protected projection must be byte-identical before and after load. The next
allocator values must equal those predicted by replay; independent counter
reset or guessing is forbidden.

Loaded auxiliary state may not create, remove, resize, or close a position.
The adapter's reconciliation projection compares all strategy position/control
metadata against native/journal truth. Missing or conflicting metadata leaves
the adapter's recovery-readiness predicate false and blocks entries. Only after
protected-state equality and reconciliation succeed may the same
replay-advanced actor resume post-checkpoint input. If a selected adapter cannot
load and reconcile without erasing replayed pipeline or allocator state, B.2
stops for design review rather than substituting a mock or transferring partial
state into another actor.

The durable desired-control timeline is replayed at its original versions and
input-group boundaries. Its latest record is loaded before strategy recovery
completes and overrides serialized or local-default control state. For the
initial S11 adapter, `PAUSED` blocks entries but never blocks risk exits.

The journal and control files are task-owned validation artifacts in a separate
atomic B.2 qualification generation that hash-references the immutable B.1
dataset generation. B.2 never appends to or rewrites B.1. A disposable
PostgreSQL projection may exercise existing reconciliation readers and Redis
may exercise transport, but neither replaces the canonical journal/control
authority and neither establishes a production cache-adapter claim.

#### 10.1.1 Initial S11 restart projection

The S11 adapter payload uses schema `nt-v4-s11-restart-projection/v1`. It binds
every native `on_save` key as `{base64, sha256}` plus S11 buffer/readiness,
position metadata, equity/peak/trailing, desired-pause, reconciliation, and
pipeline-state projections. For S11 specifically:

- the replayed `on_save` map must equal the persisted map byte-for-byte;
- protected state includes bar buffers, warmup counters/readiness, native
  positions/open orders, timers, and client-order/order-list counters;
- loaded state is auxiliary peak/trailing/tag metadata only;
- reconciliation compares every S11 position key with native/journal truth and
  retains `_recovery_complete=false` on disagreement; and
- the public `on_load` lifecycle must preserve the replayed buffers and
  allocators or qualification stops.

These names and rules live only in the S11 projection. The synthetic adapter
uses a deliberately smaller, differently named projection to prove the outer
restart envelope and replay algorithm do not depend on S11 state.

### 10.2 Reference and restarted runs

For every restart scenario:

1. Run an uninterrupted reference over a fixture/catalog slice.
2. Run to an exact checkpoint and persist the journal, desired-control record,
   selected adapter projection, observer sequence, and restart envelope.
3. Destroy the process-local engine/cache.
4. Start a new operating-system process, verify every bound hash, perform the
   deterministic full-prefix replay above, verify the complete checkpoint
   digest/allocators/transcript, retain and load that replayed selected actor,
   verify its adapter-declared protected projection, reconcile, and only then process
   post-checkpoint inputs.
5. Compare decisions, orders, fills, positions, accounting, and final state to
   the uninterrupted reference.

Clean checkpoints occur only after the full group for one input total-order key
has settled: callback stack empty, risk/execution queues drained, and all
resulting journal records fsynced. The checkpoint watermark is the last such
group. Crash-injection scenarios may cut execution at the durable transitions
`intent_recorded`, `order_submitted`, `fill_recorded`, or
`position_applied`; they are not mislabeled clean checkpoints. Recovery replays
through the last clean group, reprocesses the interrupted group, and uses the
journal identities above to finish or deduplicate the incomplete transition.
It must converge to the uninterrupted trace and the same next allocator values.

The comparison must detect duplicate replay, missed events, conflicting
positions, premature entries, changed accounting, incorrect pause precedence,
or any attempt to trust a process-local object after destruction.

### 10.3 Required scenarios

- restart before warmup completion;
- restart immediately after warmup;
- restart with no position;
- restart with an open position and peak/trailing state;
- restart around entry submission/fill and exit submission/fill boundaries;
- missing and stale 5m warmup;
- missing and stale pair/configured-gate-symbol 1h warmup (BTC for the initial
  bound S11 configuration);
- duplicate identical bar/event;
- conflicting duplicate bar/event;
- out-of-order bar/event;
- desired entries-paused state survives restart while exits remain allowed;
- cache/strategy metadata disagreement blocks entries until reconciliation;
- tampered or incompatible saved-state schema fails closed;
- identical replay is deduplicated, while same-identity/different-payload replay
  fails; and
- stale desired-control versions cannot override the latest durable pause.

All PostgreSQL/Redis/catalog resources used for these scenarios are isolated,
disposable, task-labeled, non-egress, and contain generated/qualified test data
only.

## 11. Error handling and stable outcomes

The implementation exposes stable outcome classes, with exact numeric exit
codes finalized in the implementation plan:

- invalid configuration/window/universe;
- source identity or binding mismatch;
- acquisition/network unavailable;
- checksum or source-artifact mismatch;
- timestamp/OHLCV/duplicate/coverage failure;
- catalog materialization or inventory mismatch;
- simulation/golden mismatch;
- restart/readiness mismatch; and
- internal/unexpected failure.

Errors identify symbol, interval, source artifact, expected value, observed
value, and evidence path without printing credentials or environment secrets.
No outer command reports success when any required child item failed.

## 12. Security and isolation

- Acquisition uses only Binance public market-data hosts.
- No API key, account identifier, signing function, user-data stream, order
  endpoint, production DSN, or production secret mount is present.
- Simulation and restart phases run without external network.
- The qualified catalog is immutable input; simulations cannot update it.
- No running V3 container, database, Redis instance, worktree, or archive is
  modified.
- Logs and receipts redact query values if a future URL could contain sensitive
  material, even though the approved endpoints are public.
- CI uses only small checked fixtures; it never downloads the full market-data
  corpus or depends on a live Binance response.

## 13. Test strategy

### 13.1 Unit and contract tests

- registry rejects raw import paths, unknown/duplicate IDs, and source-lock
  mismatches;
- generic modules have no strategy imports or S11/BTC/signal-name constants;
- generic identity/domain schemas contain adapter/provider IDs and registered
  payload digests, not S11, Binance, USDT, or fixed-interval literals;
- a synthetic non-S11 adapter completes requirements, acquisition fixture,
  catalog, indicator, signal, gate, simulation, and trace contracts using a
  different interval set and no reference symbol;
- the synthetic adapter uses a fixture provider with a non-USDT instrument and
  15m stream, proving symbol construction and interval support stay inside the
  provider adapter;
- adapter component schemas reject missing dependencies, unknown outputs,
  reordered gates, and configuration-digest drift;
- actor observation emits one ordered envelope sequence without a second
  indicator/signal/gate call, and observation enabled/disabled is behavior
  identical;
- provider acquisition consumes only canonical `DataRequirements` and does not
  read a strategy configuration;
- two different strategy extensions with the same fixed common requirements
  view produce the same provider plan, and provider access to an extension is
  rejected;
- configuration mutual exclusion and UTC resolution;
- leap-day `P1Y` resolution;
- ordered universe derivation, initial-binding BTC inclusion, duplicates,
  derived count, and hash;
- archive URL planning and monthly/daily overlap;
- checksum parsing and replacement/tamper detection;
- millisecond/microsecond timestamp normalization;
- OHLCV and interval alignment;
- identical versus conflicting duplicate handling;
- first-kline/pre-listing classification;
- exact expected-slot coverage;
- per-item failure aggregation and nonzero terminal result;
- receipt canonicalization and duplicate-key rejection;
- trace tagged-union nullability, actor-stage ordering, lifecycle causation,
  and unknown-field rejection;
- exact REST response-byte retention and parsed-range binding;
- atomic promotion, interrupted staging, resume, and lock contention;
- catalog idempotency and inventory/hash validation; and
- source/fleet-lock tamper cases.

### 13.2 Simulation tests

- real indicator and signal outputs on deterministic fixtures;
- ten-signal priority and S13/S14 fallback selection;
- pause, warmup, G1, G9, liquidity, capacity, recovery, and venue gates;
- 1h-before-5m tie ordering;
- sizing, quantization, minimum notional, orders, fills, positions, fees, and
  accounting traces;
- explicit CASH/NETTING balance, fee-rounding, zero-latency, full-fill,
  partial-fill-plus-cancel, no-fill/reject, and 5m-close execution semantics;
- deterministic repeat run; and
- intentional golden tamper failure.

### 13.3 Restart tests

All scenarios in section 10.3 run against an uninterrupted reference. Tests
must prove both positive equivalence and fail-closed negative behavior. The
synthetic adapter must also persist/replay its differently shaped projection,
proving the outer envelope, journal, observer watermark, and replay algorithm
do not depend on S11 `on_save` keys or field names. Each durable journal record
type has identical-replay dedupe, same-identity/different-payload failure,
missing/extra ordinal failure, and interrupted-prefix completion coverage.
Tests prove that an already durable prefix is applied exactly once to a fresh
engine while causing zero new appends, and that a repeated delivery in the same
reconstruction causes neither a second state mutation nor a second append.

### 13.4 Fixture-only CI gate

The required exact-SHA CI job is named `m2b-fixture-contract`. It runs only
checked, synthetic, small fixtures and validates schemas, canonicalization,
registry/import boundaries, source-lock bindings, the synthetic adapter,
archive/REST parsers, exact coverage math, catalog materialization, real S11
calculations/gates, engine semantics, trace equality, and restart failure modes.
Its output must state `external_p1y_qualified=false`.
A green fixture CI job is never presented as proof that Binance supplied or the
system processed the full one-year corpus. It can, together with the remaining
offline gates, establish `development_complete`; it cannot establish
`external_qualification_complete` or `release_eligible`.

### 13.5 External full-dataset qualification

The complete configurable `P1Y` run over the config-derived universe (156
symbols for the initial binding) is a separately named mandatory gate:
`m2b-p1y-qualification`. It is local/on-demand because it downloads public
Binance data and produces large external artifacts. Its reviewed, checked
summary binds the external receipt, catalog inventory, trace artifact, source
identities, exact code SHA and command, runtime, disk measurements, and hashes.
This separately authorized gate is required for
`external_qualification_complete` and `release_eligible`, even if fixture CI is
green. It does not block fixture-based development completion, scoped commits,
or normal feature-branch synchronization.

## 14. Acceptance criteria

### Completion-state vocabulary

- `development_complete`: Tasks 1–12 and offline Task 14A are green on exact
  local SHAs; external qualification and release eligibility remain false.
- `external_qualification_complete`: the development state plus separately
  authorized, independently reviewed, sealed Task 13 evidence.
- `release_eligible`: the external qualification state plus exact-remote-SHA
  protected CI, required integration/repository review, and explicit user
  approval.

Status reports must use these exact labels. Repository privacy does not change
the labels or permit raw market data, secrets, candidates/review bodies,
catalogs, or large traces to enter Git.

### V4-2B.1

- The strategy-neutral kernel, provider adapter interface, component pipeline
  interfaces, and explicit registry are versioned and contain no S11-specific
  imports, thresholds, names, stream assumptions, or gate ordering.
- The synthetic non-S11 adapter passes the same core contract without BTC,
  ten signals, or 5m/1h, proving extension does not require a pipeline fork.
- S11-specific config parsing, data requirements, indicator/signal functions,
  gate projection, and trace payloads exist only in the source-locked S11
  adapter.
- The real selected actor is the sole calculation/decision state owner; generic
  observation is non-returning, evaluates no component twice, and is proven
  behavior-neutral.
- Canonical data, instrument, trace, and restart envelopes bind versioned
  adapter payload schemas but contain no S11/Binance-specific outer fields or
  hash-domain names.
- S11 source/config/core/universe are explicitly locked without replacing the
  existing S1 selection.
- The run is public-data-only and non-live.
- Every configured symbol has qualified Spot 5m/1h coverage or the run fails.
- The initial universe count 156 is derived from the bound S11 config and
  ordered-universe digest; it is not an independently configurable downloader
  expectation.
- The native catalog inventory matches the sealed receipt.
- Real S11 subscriptions, indicators, signals, gates, sizing, orders, fills,
  positions, fees, PnL, equity, and accounting are traced deterministically.
- Repeated execution over identical inputs produces identical canonical trace
  and summary hashes.
- `m2b-fixture-contract` succeeds without claiming external qualification and
  may establish `development_complete`; the separately reviewed
  `m2b-p1y-qualification` must succeed over the full configured window/universe
  before `external_qualification_complete` or `release_eligible`.
- The deployed accounting delta report is separate and accurately identifies
  expected configuration/sizing/accounting differences.

### V4-2B.2

- Missing/stale warmup and unresolved duplicates/out-of-order inputs fail
  closed or follow an explicitly tested deterministic policy.
- A fresh process reconstructs/reconciles native state before entries can
  resume.
- Restart envelopes, journal identities, replay watermarks, and desired-control
  versions enforce the authority and precedence rules in section 10.
- A differently shaped synthetic restart projection passes the generic
  checkpoint/replay lifecycle without adding a strategy-specific branch.
- Desired pause survives restart and continues to block entries while exits
  remain available.
- Restarted and uninterrupted outcomes match for every approved equivalence
  scenario.
- Disposable resources are exactly inventoried and safely removed; qualified
  receipts remain.

### Milestone-wide

- Focused and combined tests pass on the exact reviewed SHA.
- Independent review has no unresolved Critical/Important findings.
- Exact-SHA required CI checks succeed.
- Canonical schema comparisons are exact; no tolerance hides a changed gate,
  order, fill, position, fee, or account result.
- Documentation and memory identify what passed, what remains external, and
  that release/deployment/live eligibility remains false.

## 15. Implementation decomposition

After this written spec is approved, produce two implementation plans:

1. **V4-2B.1 plan — strategy-neutral contracts/registry, Binance public-data
   provider, acquisition/provenance/native catalog, reusable
   indicator/signal/entry-gate pipeline interfaces, S11 first adapter, and S11
   golden simulation.** This is independently testable and delivers a
   qualified simulation artifact without restart infrastructure.
2. **V4-2B.2 plan — strategy-neutral restart projection contract plus S11
   restart/native-cache reconciliation, readiness, persistent pause, and
   adversarial event ordering.** This consumes the B.1 catalog and trace
   contract.

Both plans use isolated worktrees, TDD, exact-path staging, frequent scoped
commits, bounded evidence-based independent review, and exact-SHA CI. B.2
cannot begin until the user accepts B.1's external qualification and separately
authorizes B.2.

## 16. Rollback and cleanup

- Before publication, discard only the task-owned staging generation.
- After publication, never mutate a qualified generation; fixes create a new
  receipt/catalog generation.
- Code rollback reverts scoped commits but retains receipts and review evidence.
- Disposable PostgreSQL/Redis/Compose resources are removed only by exact
  project labels/names after inspection.
- No cleanup command may target a workspace root, shared cache, existing
  worktree, running V3 resource, or unknown Docker object.

## 17. Open gate

The historical implementation-start gate below was satisfied on 2026-12-04.
Current completion, external-qualification, and integration gates are defined by
the 2026-12-06 amendment. The original start conditions were:

1. this independently approved modularity amendment remains byte-identical to
   the reviewed specification;
2. the user-approved written-file and modularity decisions remain accurately
   recorded;
3. both detailed implementation plans are written and reviewed;
4. fresh remote/source checks pass;
5. free disk is at least `25,000,000,000` bytes and the dataset headroom
   calculation passes; and
6. isolated worktrees are created without touching existing work.

Before that gate passed, the planning copy was intentionally not committed
because the disk gate prohibited creating the required isolated worktree. Once
the gate passed, the approved specification was placed at
`docs/superpowers/specs/2026-12-04-v4-m2b-s11-reuse-first-validation-design.md`
and committed as the first scoped documentation change. That historical
restriction no longer prohibits use of the existing isolated worktrees.

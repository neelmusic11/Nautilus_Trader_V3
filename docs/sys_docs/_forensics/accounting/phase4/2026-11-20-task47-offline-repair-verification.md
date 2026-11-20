# Task 4.7 offline source-settlement repair verification

Date: 2026-11-20
Scope: offline source verification only; no image build, migration, deploy, restart, account reset, order action, mode change, or enforcement change.

## Exact reviewed sources

- NT HEAD: `5097bb13e49e8cd470621047de703585993483ad`
- NT tree: `1520598bdb8601b7b3e23307162d707061459cfb`
- Strategies HEAD: `1f40e1b779cff9789bec382081040adf329f483e`
- Strategies tree: `100ac0143a533046fe49ecb6199ce525006684c6`
- Phase4 build-input tree SHA256: `bbec80e16a24ae017f439883b7378e28cf0d5bb6e7632bfcb35eab7bfe22280c`
- Persistent verification interval: `2026-11-20T14:20:09.894714794Z` through `2026-11-20T14:51:11.757194002Z`
- Raw bundle: `task47-offline-repair-verification/`
- Corrected bundle index SHA256: `560ff9d641defd3ed2db7042b34e5ffa20b3b64537357b4eed89608a6b111df6`
- Bundle inventory: 38 indexed non-index files plus `index.json`; 726,933 bytes at handoff creation.
- `index.json` records every raw file's semantic role, command/section, UTC timing basis, cwd, exit status, byte count, and SHA256. Every record is chronologically valid (`started_at_utc <= completed_at_utc`); matching xtrace sections provide actual starts, while two sub-millisecond pipeline cases use the next xtrace event as an explicitly labeled conservative completion bound.

## Verification results

All commands ran in one fail-fast persistent shell. Exact raw output and exit evidence are retained in the indexed bundle.

| Boundary | Result | Raw evidence SHA256 |
|---|---:|---|
| Focused Task4.7 backend/accounting | 395 passed, 1 known warning, 480.39s | `df9113548c19a66d90a6990b83742b79566331243c93d09c3a7f7b5eb9bbc78a` |
| Full `tests/accounting` | 1,087 passed, 1 known warning, 933.49s | `5511e676262c000cd1a4a92d567d0ed717a9c81cd353a643edbe31b2ba3b4dec` |
| Strategies main boundary | 614 passed | `a43d8d1a787d7b488b00417d9a6513a047df495cdea28c7f1b8a47376038d40c` |
| Strategies isolated S3 boundary | 4 passed | `ce22630fc7c34a988df630b4a92fb58d299903bc888dd68e961f12bfa2af1024` |
| Deterministic frontend build | 2 files compiled; tracked diff empty | `6138e630f044aa2113f85dda7d1f1b7f3ed1ecc8a524e999d7a52d923102916a` |
| Frontend/API contracts | 116 passed, 1 intentional skip | `1ccd860c7f6ebdd8c85aa45557adf105473d420ba987bd7775815c4e36c0f420` |
| Full UI protocol | 47 passed in 2.3m | `1f62ce43e013b24ee36ccc392c2aad4dbaaf30a6841a3186ac5b106a8a33a348` |
| Default-off/settings boundary | 10 passed | `9f39cddcde6d5038bc8db373a34293a3515b328cecc2daba891c67c410dc2cb2` |
| Planned manifest | PASS, empty stdout | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| Build-input verification | PASS; exact tree hash above | `9ae03f9de7d518ac84d9d465b489fa7a682d7fe09d1ce64945df70388e3904dd` |
| Full persistent transcript | exit 0 | `02dd5d0498841fab10d05653e49584b5bf937622b27792e566643cb9313eea91` |

The single warning in the two backend selections is the existing Telegram `datetime.utcnow()` deprecation at `ops/telegram-relay/daily_summary.py:47`; it is not a Task4.7 behavioral failure.

Static/fail-closed checks also passed: configured Ruff across all changed NT Python; fatal Ruff plus `py_compile` across all nine changed Strategies Python files; full configured Ruff across the new shared Strategies seam and two Task4.7 tests; NT `py_compile`; Node syntax; release-script Bash syntax; `git diff --check`; empty pre/post tracked and index states; no labelled disposable database containers; and no build clients.

## UI protocol evidence

- 47 Playwright tests passed.
- 46 unique flow directories retained.
- 389 PNGs retained with gap-free numbering.
- Exactly two expected error frames exist, both pre-reviewed insufficient-capital cases:
  - `task45_insufficient_house/014_error_insufficient_house.png`
  - `task45_insufficient_strategy_free_capital/014_error_insufficient_strategy_free_capital.png`
- The four Task4.7 flows each contain the complete ten-frame click protocol: visit, fill, Unlock before/after, Portfolio before/after, Logs & Reports before/after, Account before/after.
- No external reference images exist for these deterministic data-state flows; the retained frames prove behavior/state, not pixel-reference parity.
- Private Playwright 1.65.0 runtime provenance is retained; all four temporary root links, the private runtime, its pointer, and repository `test-results` were removed after verification.

Manual inspection passed for all four Portfolio frame 006 and Account frame 010 pairs. Portfolio shows the exact blocking reason, all six dependent strategy-money KPIs as em dashes, and the known-realized subtotal as an em dash. Account shows all four authoritative headline values as em dashes.

| Task4.7 state | Portfolio frame 006 | Account frame 010 |
|---|---|---|
| pending settlement | `e3a44e7a365b9488a8b7ab63ca1af5a76b8306643edf5403cbe20fbfb8f0849b` | `ae0f214a2ed21718c4bd356769bd0bd9334d825daac2d746a2c420ca1301e494` |
| expired settlement | `512c356bd95df5ba658d3164aab73ec71eb506e721a6417577a4f65b3924d90e` | `3b57d6441fc418769356cb86e95c507c0eafb49e8176a77e5e4dd28a4271a22a` |
| signed-margin contradiction | `aa42e1f6f80c05946e11362ba288da73209df1ce13c075ded3838048e685a015` | `176c5e12935e52bef49069b9abc646f6c66f0b35c73abe444733b13948944e33` |
| healthy settlement, incomplete attribution | `beff0d46188be0dd06e7cdc5bb9a4b349d191efbdb63c55edd811a1e372dfe72` | `e1a5ce0bfaeb3a2f83d29b58d592a2891f24dac6ce0de6dc33e79044426871ee` |

The complete 389-frame digest list is `screenshot-sha256.txt` (SHA256 `23731ac12ece6c66479abba4b128e04382ff70e34bcf1af4d631b47828b547ef`).

## Immutable migrations

Revisions 014, 015, and 016 matched before and after verification byte-for-byte and by Git object:

| Revision | Git object | SHA256 |
|---|---|---|
| 014 | `b0435d02eaaa342c4d9f142be551a86600712fab` | `17ff8bd3145c6ac1465c5c02d72ad18d2f5b3e9f25c2ca74aaffc701a1c79312` |
| 015 | `55e67a3b1e922aabbbf3a40d936082865d82e029` | `f0cbf7368ad78c803c0a116eeb28e142f42464aa92e309285d51f0a6485c3685` |
| 016 | `111ebfe0746fbe96928a529958dabeb508896c95` | `2d6d98a5fe7017d90e91c278682d0a0f01ca15bd884e8a47a0e1c89456e8e330` |

## Runtime boundary and remaining rollout blockers

This handoff verifies source only. The deployed `4c4a7fd` demo runtime and the independent read-only observation were not changed.

The deployed runtime still has the two confirmed blockers that motivated this repair until separately reviewed artifacts are built and deployed:

1. shadow/observe does not durably persist ENTRY_INTENT evidence, so funding, commission, and realized economics can remain HOUSE/UNATTRIBUTED;
2. income ingestion can race wallet reconciliation, producing transient Futures BROKEN cycles and resetting the observation window.

Spot also remains intentionally fail-closed until opening cost basis is known. The default 5,000 USDC remains HOUSE/unallocated unless the user explicitly selects a USDC market. The reviewed limits remain $400 fixed capital per strategy, Futures 3x/$1,200 maximum exposure, and S11 $400 unleveraged Spot.

No enforce-canary readiness is claimed here. Task4.7 remains stopped before image build, migration, deployment, restart, reset, mode change, order action, or enforcement. A separate explicit checkpoint is required.

# Task 4.7 post-reset verification

## Status and stop boundary

The Binance demo reset is confirmed and its signed read-only proof is clean.
The parser corrections, policy packet, exact-head release artifacts and reuse
proof are complete at NT `0d8fa973a3206b9c9375a2a44dcd64b56eee816c`
and Strategies `ce0fbe1493e8d48c902c8fb8a63047376f696900`.

This is not deployment authorization. PostgreSQL backup, revisions 015/016,
overlay mutation, service recreation, epoch activation, mode changes and
orders remain stopped pending a separate operator checkpoint after fresh
specification and quality/security reviews.

## User capital policy

- S3/S4/S5/S6/S8 receive `400 USDT` fixed capital and remain bounded to `3x`,
  so each Futures gross ceiling is `1200 USDT`.
- S11 receives `400 USDT` Spot capital and remains unleveraged.
- Total fixed capital is `2400 USDT`; residual signed USDT belongs to HOUSE.
- The default `5000 USDC` demo balance is not strategy capital. It remains
  `HOUSE/UNALLOCATED_ASSETS` and is usable only after a future explicit user
  choice of a USDC trading market and a separately reviewed allocation.

## Signed read-only reset proof

The redacted structured record is
`task47-demo-reset/post-reset-signed-proof.json`. It contains hashes and
normalized facts only; no API key, secret, raw response or account UID.

- Environment: `demo`.
- Account fingerprint: `04180adf684965f8f4d792362acf0890c508ded95d0653d0ab786efed2cde7c3`.
- Account UID SHA-256: `cb3596a0c372a1bcc63578174e2f67aeba9a59aa36f32e29b4f1f701aa4d6d53`.
- Futures: `5000.00000000 USDT` wallet/available/margin, `0E-8` uPnL,
  single-asset hedge mode, zero non-flat positions and zero open orders.
- Spot: `5000.00000000 USDT` free, zero locked, zero open orders.
- Spot default inventory: `5000.00000000 USDC`, zero locked, owned by
  `HOUSE/UNALLOCATED_ASSETS`, excluded from strategy capital.
- Combined signed USDT cash: `10000.00000000`; every reset proof gate passed.

The first post-reset source read exposed two Binance demo response shapes that
the strict parser previously rejected: missing `marginType` with signed
leverage, and flat placeholder rows carrying leverage `0`. TDD corrections are
separate commits `d9ad21c` and `58c48be`; non-flat zero leverage and
`marginType` without leverage still fail closed. The USDC ownership policy is
recorded separately in `0d8fa97`.

## Final-head tests

- Full `tests/accounting`: `1011 passed`, one known `datetime.utcnow()`
  deprecation warning, `723.03s`. Exact output is retained at
  `task47-demo-reset/post-reset-full-accounting.log`, SHA-256
  `5adfe9f9d1234017510a07439242fd5883b5af9db0d70b1e9e5e60000fc61291`.
- Phase4 settings/release `146`; reuse ownership `1`; fixed-capital PG `163`;
  SDK `168`; manager backend `135`; frontend `115 passed / 1 skipped`;
  Playwright `43`; Strategies `578`; Task8 `228`; installed-wheel
  `486 passed / 1 skipped`.
- Phase3 exact-image reuse: contract `21`; schema `64`; SDK `176`;
  attribution `39`; wallet `141`; reset `49`; UI contracts
  `68 passed / 1 skipped`; Playwright `43`; runner core `453`;
  Strategies `187`.
- Final screenshot protocol: 42 flow directories, 349 PNGs and exactly two
  expected insufficient-capital error frames. Critical Portfolio frame 006
  SHA-256 is `cfaa8a3d387eaaf7e4e51f73d43c5a43b1bead35f1d721896e654ac517882b32`;
  visual inspection confirms all strategy-dependent money cards are em dashes.

## Exact artifacts

All images bind revision `0d8fa973a3206b9c9375a2a44dcd64b56eee816c`
and input-tree SHA-256
`ff7890dd59d0c0d2494f126c057a45575759d47eb6c673fbe9631fd3e98f8985`.
All have zero container references.

| Component | Source | Image ID |
|---|---|---|
| runner | `accounting-phase4-task46` | `sha256:06b2a38888c0d4c422cc05956d250424b583fb2fc0217fb6b80e446872b84ad6` |
| manager | `accounting-phase4-task46` | `sha256:a3bec5028ace3291c18d45a1f196cb2bf81870a32cabf5026d432654f79070af` |
| Telegram relay | `accounting-phase4-task46` | `sha256:1e881d0069bef869dc49e9202db1911ebb6f04bd81b8557231b1fdae9eba635c` |
| accounting coordinator | `accounting-phase4-task47` | `sha256:9bbc369335be86b3bb9bfde4778f45dd4854c39b4d382c98a964129c3e23c29a` |

The runner contains the sole release wheel, SHA-256
`c123c853b7a8500478b37b982d6e08dd53a81424a1d73be472563dd0f2cc8bf9`,
with materials SHA-256
`1a4773e4c3780274888ef1fec64d785ef11f9057271769b1332470923352c4b8`.
Installed imports originated under `/opt/ntv3-venv/.../site-packages`; execution
messages resolved to the compiled CPython `.so`. Manager, relay and coordinator
offline construction smokes passed with network disabled. Closure hashes are:

- manager pip `b06efcd79436bec2066c5793c64d526f0b479d7d60e7a036e8e9fbdd7798f3bc`;
- manager dpkg `332a1a093daa14d9250cd77167017e36702f3a8f4d685caa0cb68163af5ae950`;
- relay pip `e2e73567d7d1ca0f70863fdf2b362617c29aaab29f297478d448157f9c74d132`;
- coordinator pip `6a7cd9eb8cb593decbb1a62d9811ee5684a2e3c0dd7897b2f97655ae8fa35984`;
- coordinator dpkg `8ec1ed15bedce5bf88855eef1190af82d270e27cf75844261c08490872686198`.

Canonical captured evidence:

- Phase4 `2026-11-19T09-59-12Z-0d8fa973a320.md`, SHA-256
  `03bca2f1715898e3cbef211e938299a6b065b0a86912eee512b0e759c9c97628`;
- Phase3 reuse `2026-11-19T10-22-10Z-0d8fa973a320.md`, SHA-256
  `ab4d619f5b65eb371884d3947f43c6c552ef7a3e957d5c650fdd3621fdc133dd`;
- coordinator `2026-11-19T10-27-44Z-0d8fa973a320.md`, SHA-256
  `3f1b0d46b1b2cdd2624d04229d22fc136f452f329debffe4bad67e88c5abb4cd`.

The generated Phase4 and Phase3 headers label the Strategies reference as
“not yet tested” because that header is emitted before child commands run.
Their immutable captured output later records `578 passed` and `187 passed`;
those final child results, not the initial header annotation, are authoritative.

## Cleanup and runtime preservation

- The six named strategy containers remain stopped with exit code `0`; their
  container IDs and operational runner image `sha256:3fdcf7ab...` are unchanged.
- Operational `latest` images are unchanged: runner `3fdcf7ab...`, manager
  `a0ab4e81...`, relay `904caf1b...`, coordinator `06f0bf8f...`.
- The isolated Playwright runtime/four-link shim and release contexts are absent.
- Builder cache is `0B`; dangling image prune reclaimed `0B`; disk has about
  `92GB` available after cleanup.
- Both repositories are tracked/index clean. No backup, database migration,
  overlay write, service recreation, retag, epoch activation, mode transition,
  order or deployment occurred.

## Next checkpoint

Fresh sequential reviews are clean. Specification review reconciled the exact
six-strategy vector, S11 exception, USDC opt-in boundary, signed flat/orderless
state, parser TDD, build cardinality, Phase3 reuse and all stop conditions.
Quality/security review re-ran the 32 account-source tests and 12 focused
Task47/release tests, inspected strict finite Decimal parsing, confirmed
non-flat zero leverage still fails closed, scanned the evidence for secrets,
and independently verified unchanged operational image IDs and stopped-only
strategy scope.

After the scoped evidence commit, request explicit operator approval for the
backup/migration/deployment packet. Do not proceed directly from this document.

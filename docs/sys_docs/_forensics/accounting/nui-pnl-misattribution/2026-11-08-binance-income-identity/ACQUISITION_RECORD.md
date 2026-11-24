# Binance Demo income-identity evidence acquisition record

## Authorization and hard gate

- Authorization recorded at: `2026-11-08T18:16:12Z`
- Approver: active task operator/thread owner
- Authorization text: `approved everything`
- Authorized evidence action: at most two signed, read-only Binance Demo calls to
  the single fixed scope below.
- Implementation worktree authorized by the controller:
  `/home/neelesh/.config/superpowers/worktrees/NT-V3/accounting-income-identity-investigation`
  at initial HEAD `04cd1557f3482ad724b7570bf411175f3ce4f2f5`.
- This record and its tested capture tool do **not** constitute a signed call.
  Status at record creation: no signed call made, no container started or
  restarted, and no runtime/database state changed.

The coordinator restart and every trading/order-lifecycle action remain separate
operator checkpoints. This acquisition does not authorize either.

## Fixed acquisition scope

| Field | Approved value |
|---|---|
| Environment | Binance Demo |
| Futures base URL | `https://demo-fapi.binance.com` |
| Account namespace | `ntv3-demo-primary` |
| Pool label | `binance-futures-usdt` |
| Endpoint | `/fapi/v1/income` |
| Inclusive start UTC | `2026-10-29T02:52:08.248Z` |
| Inclusive start milliseconds | `1793242328248` |
| Inclusive end UTC | `2026-10-29T02:57:18.863Z` |
| Inclusive end milliseconds | `1793242638863` |
| Requested limit | `1000` |
| Maximum signed HTTP calls | `2` |
| Per-call timeout | `10` seconds |

The start is the last successful income cursor
`2026-10-29T02:57:08.248Z` minus the coordinator's exact five-minute overlap.
The end is one millisecond after the first retained conflict warning at
`2026-10-29T02:57:18.862343987Z`. The scope must never be widened, bisected,
shifted, or paginated during this acquisition.

## Retained-evidence classification

- The stopped coordinator emitted 374
  `conflicting rows shared an income identity` warnings from
  `2026-10-29T02:57:18.862343987Z` through
  `2026-10-29T03:45:19.907699410Z`.
- Its last successful income watermark is
  `2026-10-29T02:57:08.248Z`; last successful fetch is
  `2026-10-29T02:57:08.717Z`.
- Retained logs, docs, fixtures, and reset forensics contain the warning but not
  the two raw response rows.
- The persisted database contains zero duplicate income identities and zero
  identities with conflicting stored raw hashes; the failing response was never
  persisted.

Therefore a bounded signed read is required to classify the source behavior.
No source normalization, identity, persistence, or schema change is justified
before that fixture exists.

## Call 1 result and classification

Call 1 completed and its durable stopped state was recorded at
`2026-11-08T19:18:49.251116795Z`. The capture state is:

- status: `stopped`;
- calls made / reserved: `1 / 1`;
- call 2 eligible: `false`;
- stop reason: `conflicting_pair_reproduced`;
- canonical capture-state SHA-256:
  `b2c2e99454b117d7c091c93ba3ba1e6bfe78c7b07646269841005ee098776e90`;
- sanitized-pair SHA-256:
  `fb02f3cf4a9f3340495f77fd5d2443ebfde18f202bcb4557f50559d78e621417`.

The response reproduced two materially different rows under the same documented
identity `ntv3-demo-primary + TRANSFER + tranId 0`. Their canonical raw hashes
are `d78e326020303080b59a542e20d0d97ff1ef5379fc816d6a91f7e5277ad61654`
and `79dd9aa756f703664299f9c73c5ad5a32d49f1451f141de002bc8a2ecd0461e2`;
the only differing response fields are `income` and `time`.

This proves a source conflict, not two safely distinguishable accounting events.
The existing account-scoped identity and fail-closed result are preserved. No
semantic normalization, identity split, persistence/schema/migration change, or
second economics effect is authorized. Call 2 is permanently ineligible for
this acquisition. Chunk 2 evidence steps 1 and 2 are complete; step 3 requires
the exact sanitized-fixture regression and safe field-name-only diagnostic to
pass review.

## Capture implementation and credential source

The tested tool is:

`scripts/capture_binance_income_identity_evidence.py`

It imports and reuses the existing SDK `load_credentials`, `_make_signer`,
`_source_signed_get`, and pure `_parse_futures_income_event` functions. It does
not implement another HTTP client, signer, or competing income parser.
Credentials are loaded by file path from the same Binance Demo Docker secret
source files already mounted into the running manager:

- API key source:
  `/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration/secrets/binance_demo_api_key.secret`
- API secret source:
  `/home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration/secrets/binance_demo_api_secret.secret`

The files are read-only inputs to the existing loader. Their values must never
be printed, copied into Git, placed in state, or included in evidence. The tool
passes deliberately disabled environment-variable names to `load_credentials`,
so it cannot silently switch to ordinary runtime credential environment
variables. Execution hard-binds the resolved authorization path to this exact
record and the two credential arguments to the exact absolute source paths
listed above. It also hard-binds the state and evidence directories to the
exact approved absolute paths below, resolving them safely even before a new
state directory exists. A copied authorization record, directory alias,
alternate capture directory, or alternate credential path is rejected before
locking or credential loading; call-1 raw-capture symlinks are also rejected
before call 2.

Every existing path component is traversed with directory file descriptors and
`O_NOFOLLOW`; the state leaf must be current-user mode 0700 and the repository
evidence leaf must match its mode-0775 policy. Symlinked, non-directory,
wrong-owner, world-writable-component, or mode-drifted paths are rejected
without path-based chmod. The exact authorization leaf is a current-user-owned,
non-symlink regular file matching repository mode 0664. Both credential leaves
are current-user-owned, non-symlink mode-0600 regular files. Credential
descriptors are pinned across the existing loader call and their inode/metadata
is rechecked immediately afterward, before signing or transport. The comparison
includes device, inode, owner, mode, byte size, nanosecond mtime, and nanosecond
ctime, so an in-place truncate/rewrite is rejected even when the inode remains
the same. No credential bytes or credential-derived hash are emitted.

The transport captures only the decoded response body. It never captures or
emits the request URL, query string, HTTP headers, API key, secret, signature,
or signing timestamp.

## Local state, raw capture, and sanitized evidence

Call state and raw response bodies remain outside Git under mode-0700 directory:

`/home/neelesh/.local/state/nt-v3-forensics/2026-11-08-binance-income-identity/`

Files are mode 0600:

- `capture-state.json`
- `raw-response-call-01.json`
- `raw-response-call-02.json` only if call 2 becomes eligible

An exclusive task-specific lock lives in the stable, already-existing
current-user directory `/home/neelesh/.local/state` rather than under the
replaceable capture-state leaf:

`/home/neelesh/.local/state/.nt-v3-binance-income-identity-2026-11-08.lock`

Its directory descriptor and file lock are held for the entire acquisition, so
renaming/replacing the state leaf cannot create a second lock namespace. Only
after taking that lock may the tool create the state hierarchy. Every successful
directory `mkdir` is followed immediately by an fsync of the containing parent;
an `EEXIST` race is securely reopened but is not recorded as this process's
creation. The exact state-directory inode is pinned and revalidated before
credential loading and again immediately before transport.

The call reservation is durably written before transport. An interrupted or failed
reservation stops the tool rather than risk an uncounted retry. The decoded raw
response is shape-checked and checked for forbidden request/credential metadata,
then captured losslessly as canonical JSON before conflict sanitization.
If capture state is absent while either raw-response path or the sanitized-pair
path already exists, the tool treats it as orphan evidence and stops before
credentials or transport; it never grants a fresh call budget over remnants.
All lock and JSON writes use no-follow directory-relative opens, descriptor
metadata checks, and descriptor-based `fchmod`. Atomic state replacement fsyncs
the replacement file and parent state directory after `os.replace`, making the
reservation rename crash-durable.

### Threat model

These controls prevent accidental reruns, crash-recovery call-budget loss,
ordinary concurrent tool processes, and state-path replacement during normal
single-user operation. They fail closed on detected path or metadata drift. A
malicious process running as the same UID with permission to mutate arbitrary
filesystem entries, file descriptors, or process state is outside scope: no
same-UID filesystem lock can be absolute against that actor.

Persisted state is accepted only when all of these invariants hold:

- `calls_made <= calls_reserved <= 2` and both are non-boolean integers;
- `call_2_eligible` is a boolean;
- `authorized` means exactly `0/0/false` with no stop reason;
- `awaiting_optional_second_call` means exactly `1/1/true` with no stop reason;
- `call_reserved` is always treated as an unresolved prior attempt and stops;
- `stopped` means false eligibility, one or two reserved calls, coherent made
  and reserved counts, and a nonempty stop reason.

The state file itself is accepted only after the same secure-open checks as raw
capture: current-user ownership, mode 0600, regular-file type, directory-FD
non-symlink `O_NOFOLLOW` open, and matching pre/post-open device/inode metadata.
Artifact consistency is state-bound before credential loading:

- `authorized` permits no raw-01, raw-02, or sanitized-pair artifact;
- `awaiting_optional_second_call` requires one securely valid raw-01 and
  forbids raw-02 and a sanitized pair;
- `call_reserved` and `stopped` permit no further signed call.

Before call 2 can load credentials, call 1's raw capture must still be a
mode-0600, current-user-owned, non-symlink regular file. Its decoded rows must
pass the same shape/metadata validation, contain fewer than 1000 rows, and have
no conflict on their own. Call 2 is compared against the combined call-1 and
call-2 rows, so a same identity that changes only across responses is captured.
The 1000-row bound is enforced independently for each response; it is not
incorrectly applied to the combined comparison set. Thus two individually
valid responses may total up to 1998 rows when call 2 was eligible.

Every row is passed through the production futures-income parser before raw
capture or comparison. The tool therefore uses the same canonical
`incomeType`, finite Decimal-string `income`, nonempty `asset`, string `symbol`,
nonnegative integer `time`/`tranId`, and optional digit-valued `tradeId`
semantics as production, and rejects rows outside the exact fixed start/end
window. Production does not semantically interpret `info`; the capture requires
that field to be present but preserves any JSON value without normalization so
it remains part of the immutable raw hash. Valid raw fields are not dropped, and
the production raw hash must equal the capture's canonical hash.

If a conflict is reproduced, the only Git-eligible fixture is:

`docs/sys_docs/_forensics/accounting/nui-pnl-misattribution/2026-11-08-binance-income-identity/sanitized-conflicting-pair.json`

Each sanitized row preserves every response field, including the mandatory
`symbol`, `incomeType`, `income`, `asset`, `info`, `time`, `tranId`, and
`tradeId` fields, plus a SHA-256 hash of the complete canonical raw row. The
fixture names differing fields but never request or credential material.

## Call eligibility and stop conditions

1. Call 1 is the only initially eligible call.
2. If call 1 reproduces a same-namespace, same-`incomeType`, same-`tranId` pair
   with different canonical raw hashes, capture that pair and stop. Call 2 is
   ineligible.
3. If call 1 succeeds with fewer than 1000 rows and no conflict, call 2 becomes
   eligible. It must use the identical scope.
4. If call 2 does not reproduce the pair, stop evidence-only. Do not broaden the
   window or make another signed read.
5. Stop immediately and make call 2 ineligible on any of:
   - a response of exactly 1000 rows, because completeness is unproven; if that
     response also proves a conflict, preserve the sanitized pair before
     stopping with the combined conflict/completeness reason;
   - demo base URL, namespace, endpoint, bounds, or limit drift;
   - rate limit, HTTP, signing, timeout, or response-shape failure;
   - forbidden request/credential metadata in the response object;
   - missing mandatory identity/hash-relevant fields;
   - unresolved prior call reservation or mismatched persisted state;
   - a missing, invalid, permission-drifted, symlinked, or conflicting call-1
     raw capture before call 2.

## Commands

Default dry-run; this must not load credentials, create state, or call Binance:

```bash
cd /home/neelesh/.config/superpowers/worktrees/NT-V3/accounting-income-identity-investigation
python3 scripts/capture_binance_income_identity_evidence.py
```

Historical call-1 command, retained only for forensic reproducibility. The
stopped state makes this command ineligible and it must not be rerun:

```bash
cd /home/neelesh/.config/superpowers/worktrees/NT-V3/accounting-income-identity-investigation
python3 scripts/capture_binance_income_identity_evidence.py \
  --execute-signed-read \
  --authorization-record /home/neelesh/.config/superpowers/worktrees/NT-V3/accounting-income-identity-investigation/docs/sys_docs/_forensics/accounting/nui-pnl-misattribution/2026-11-08-binance-income-identity/ACQUISITION_RECORD.md \
  --state-dir /home/neelesh/.local/state/nt-v3-forensics/2026-11-08-binance-income-identity \
  --evidence-dir /home/neelesh/.config/superpowers/worktrees/NT-V3/accounting-income-identity-investigation/docs/sys_docs/_forensics/accounting/nui-pnl-misattribution/2026-11-08-binance-income-identity \
  --api-key-file /home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration/secrets/binance_demo_api_key.secret \
  --api-secret-file /home/neelesh/.config/superpowers/worktrees/NT-V3/universal-reconciliation-identity-repair-integration/secrets/binance_demo_api_secret.secret
```

Call 1 reported `call_2_eligible: false`; no second call is permitted. The
persistent stopped state rejects every further call.

## TDD evidence before any signed read

RED:

```text
python3 -m pytest -q tests/accounting/test_binance_income_identity_evidence.py
11 failed, 1 passed
```

The failures proved the missing secret rejection, dry-run entry point, existing
signer/transport seam, persistent call gate, exact demo guard, and full-limit
stop behavior.

The documented direct-script command then exposed a separate entry-point RED:
`ModuleNotFoundError: No module named 'nui'`. A focused subprocess test reproduced
that exact operator command before its repository-root bootstrap was added.

Final GREEN:

```text
python3 -m pytest -q tests/accounting/test_binance_income_identity_evidence.py
37 passed
```

The synthetic conflicting pair differs in `info`. The test proves the differing
field and an unknown future response field survive sanitization, both canonical
raw hashes are retained, credential/request sentinels never reach output, the
documented direct command works, and concurrent acquisition is rejected before
credentials or transport.

The acquisition spec-review RED added 23 cases for malformed state, a conflict
inside a full 1000-row response, a conflict split across calls, missing/invalid/
symlinked call-1 raw capture, and alternate authorization/credential paths. The
final GREEN proves those cases stop at the required boundary without making a
real signed call or reading real credential contents.

```text
Spec-review RED: 26 failed, 10 passed
Spec-review GREEN: 37 passed
Full Task 8 lane: 168 passed
```

The second spec-review RED added 12 cases covering alternate state/evidence
directories, orphan raw/pair files, capture-state mode/symlink/type drift,
individually valid 600+600 and 999+999 response comparisons, and a second
response of exactly 1000 rows both with and without a cross-response conflict.
One file-type case already stopped safely; the remaining 11 failures precisely
identified the missing guards and combined-limit error.

```text
Second spec-review RED: 11 failed, 38 passed
Second spec-review GREEN: 49 passed
Final full Task 8 lane: 180 passed
```

The quality-review RED added path-leaf/component and metadata-drift cases,
authorization/credential secure-leaf and inode-swap cases, the complete
state-to-artifact matrix, production-parser/fixed-window parity cases, and a
parent-directory fsync assertion. It isolated 27 missing protections while 51
prior cases stayed green.

```text
Quality-review RED: 27 failed, 51 passed
Quality-review focused GREEN: 79 passed
Quality-review full Task 8 lane: 210 passed
```

The RED initially treated a non-string `info` value as malformed. Direct
inspection of `_parse_futures_income_event` proved production does not interpret
that field. The final parity test therefore requires `info` to be present for
raw evidence while preserving and hashing an arbitrary JSON value; it does not
invent a stricter venue semantic.

The acquisition-architecture re-review added nested-directory durability,
`EEXIST` race, same-inode credential rewrite, stable-lock state-replacement,
and state-inode pre-credential/pre-transport tests.

```text
Architecture RED: 5 failed, 79 passed
Architecture focused GREEN: 86 passed
Architecture full Task 8 lane: 217 passed
```

## Post-acquisition regression and review closeout

The captured fixture first produced the intended diagnostic RED: the source
still returned unavailable, but both exact-fixture and hostile-field-name tests
failed because the warning did not name the differing fields. The minimal GREEN
preserved fail-closed behavior and added only sorted, JSON-escaped field names;
it never logs field values, raw payloads, hashes, credentials, signatures,
queries, or headers. The coordinator regression proved two repeated attempts
produce no income insert, durable income source, journal/rebuild/reconciliation
effect, cursor, or watermark advance.

A pre-review formatting command caused unrelated legacy-file formatting churn.
That tracked diff was fully reversed and the narrow semantic hunks were
reapplied; the acquisition tool and evidence were not reverted or overwritten.

Quality review then found that Python equality treated valid JSON `1` and `1.0`
as equal even though their canonical raw encodings and hashes differ. RED tests
reproduced an empty differing-field list in both the source and capture tool,
while missing-versus-present coverage remained correct. The final comparison
uses explicit presence plus canonical JSON value encoding, preserving immutable
raw hashes and reporting only field names.

Final verification:

```text
Diagnostic RED: 2 failed
Canonical-JSON RED: 1 failed / 1 passed in each focused suite
Final GREEN: 224 passed
Spec review: CLEAN (independently reproduced 220 pre-quality tests)
Quality review: P2 canonical-JSON diagnostic gap, then CLEAN on re-review
Static checks: py_compile, Ruff, new-file format-check, and diff-check clean
```

Call 2 remains ineligible and was not made. No coordinator/container restart,
deployment, order or position action, credential disclosure, identity change,
semantic normalization, persistence/repository change, schema/migration change,
or runtime/database mutation occurred.

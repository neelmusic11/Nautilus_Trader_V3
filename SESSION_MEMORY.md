# SESSION_MEMORY

## Current state

- Timestamp: `2026-12-03T14:45:02+04:00` (`Asia/Dubai`).
- Task: separately authorized `V4-2A.7` GitHub governance, in progress.
- Gate classification: hard gate; migration; critical risk; inspect first.
- Coordinating agent and sole Git writer: `/root`.
- Platform worktree:
  `/home/neelesh/.config/superpowers/worktrees/NT-V3/nt-v4-github-governance`.
- Platform branch: `codex/nt-v4-github-governance`; committed HEAD and remote
  target both equal `405f931279a473e9825f0f5ef5ec36e533857e68` before the
  current evidence-only delta.
- Platform `main`: `31176d2b5eba2296f90227227a68d0dce847a92f`.
- Frozen V3 source: `maintenance/v3@b73eb8a54ec4bf3be64b240f77292366b5d72886`.
- Strategy governance source/tree:
  `69db9b679cea0276ddbf13fb6698cf4cd9ca93fa` /
  `0ebbf73b986cea75a1b0ce65f458b1af63641dc8`.
- Nautilus upstream: `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb`.

## Authority and exclusions

- Original M2A authority file was read completely before action:
  `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/NEXT_SESSION_M2A_DEVELOPMENT_PROMPT.md`,
  SHA-256
  `21fcbff1d6c5d350543c60d9701c9aa2b5f60cc9474317ece2bac7004a225135`.
- The user later explicitly authorized `V4-2A.7` and approved proceeding with
  the reviewed governance implementation, including the named GitHub settings
  and normal protected PR/merge workflow.
- `V4-2B`, every `V4-2C` task, later phases, real release tags, GitHub
  Releases, wheels, images, packages, deployment, V4 DDL, exchange/credential
  access, and production service/data operations remain unauthorized.
- No real `v3.*` or `v4.*` tag may be used for a governance drill. No release,
  tag, wheel, image, package, deployment, exchange, credential, production
  service, or production data action has occurred.
- Release eligibility remains false. Governance protection is not release
  authority.

## Source-controlled governance

- Platform source includes exact-SHA-pinned CI/release Actions, a workflow
  dependency lock, CODEOWNERS, API-ready branch/tag ruleset payloads,
  release-environment materialization contracts, governance bootstrap state,
  fail-closed source-lock governance evidence, and tests.
- Strategy governance source is accepted on strategy `main` at `69db9b...`.
  Strategy maintenance PR `#98` remains open at `9e7f8ec...`, targets
  `maintenance/v3`, and has `reviewDecision=REVIEW_REQUIRED`; a real approval
  by the independent reviewer is required and cannot be fabricated.
- Platform exact-SHA run `47083355794` succeeded at `405f931...`. Required job
  conclusions are all `success`:
  `Classify baseline v2 CI route`, `Lint scripts + compose`,
  `Migration test suite`, and `Accounting release contract`.
- The platform feature branch also contains the reviewed accounting-reset UI
  authority fix: successful reset revokes the old capital summary, refreshes
  the new target vector, and requires reservation-health/reconciliation epoch
  equality. Its DB-backed Playwright regression proved a second immediate
  preview uses the changed target. Independent review returned `READY`.

## Live GitHub bootstrap state

- Repository visibility is public. Platform repository ID is `1220550993`.
- Designated deployer: `neelmusic11`, GitHub user ID `212898828`, admin.
- Independent reviewer: `msaineelesh`, GitHub user ID `360517431`, write.
- Bootstrap branch ruleset ID `28648676` is active with no bypass actors and
  `current_user_can_bypass=never`.
- Its protected branch patterns are exactly `main`, `maintenance/v3`,
  `release/v3.*`, and `release/v4.*`. It rejects deletion and non-fast-forward
  updates, requires one code-owner approval, stale-review dismissal,
  last-push approval, resolved threads, and the four Actions checks from app
  integration ID `15368`.
- Bootstrap required checks retain `do_not_enforce_on_create=true` only for the
  bounded transition; the reviewed final ruleset disables that exception.
- Live readback proves `main@31176d2...` and `maintenance/v3@b73eb8a...` are
  protected. The maintenance ref did not move during protection.
- The exact server response and ref identities are exported to
  `docs/sys_docs/_evidence/2026-12-03-v4-2a7/github-governance-bootstrap-after.json`.
  `.github/governance/governance-bootstrap.json` binds its SHA-256 and ruleset
  ID; `config/v4/fleet.lock.yaml` binds both files.
- Final repository/Actions/merge/security settings, immutable Releases, the
  release environment, permanent tag rulesets, the disposable non-release
  governance drill, and final after-evidence have not yet been applied.

## Current evidence-only delta

- `.github/governance/governance-bootstrap.json`
- `AGENT_MEMORY.md`
- `CHANGELOG.md`
- `SESSION_MEMORY.md`
- `config/v4/fleet.lock.yaml`
- `docs/sys_docs/_evidence/2026-12-03-v4-2a7/github-governance-bootstrap-after.json`
- `tests/v4/test_github_governance.py`

The bootstrap transition followed TDD: its focused contract failed first on
the old pending state, passed after the exact evidence update, and the portable
source-lock contract separately failed on stale hashes before the exact repin.
Fresh governance plus source-lock suites pass `117` tests. The real development
verifier passes; `--require-release` correctly returns exit `6`. The final
canonical digest is reported externally because this memory file is itself a
hash-bound input.

Static checks are clean: Ruff fatal selectors, JSON parsing, fleet overlay
verification, `git diff --check`, and remote/ancestry checks. Free space at the
latest recorded gate is `27149262848` bytes, above the `25000000000`-byte
validation threshold. No dependency installation, Rust/native build, image
build/pull, broad cleanup, or production resource operation was performed.

## Independent review and next gates

- The fresh read-only reviewer is checking the seven-path evidence delta
  against live ruleset `28648676`, the exact protected refs, fleet hashes,
  focused tests, development verification, and expected release denial.
- After `READY`: stage only the seven named paths; commit with `V4-2A.7`,
  platform-base, strategy-source, and plan-hash trailers; normally push the
  explicit feature branch; require all four named jobs on that exact SHA.
- Then use the protected PR flow to backport the reviewed source/governance
  candidate to `maintenance/v3`, obtain a real independent approval, verify the
  protected ref remains on the pinned source before merge, and require the same
  four checks on the final backport commit.
- Only after those prerequisites may the bootstrap ruleset be updated in place
  to the reviewed final ruleset and the remaining repository settings be
  applied. Every live change must be read back and exported; the disposable
  drill must use only `refs/tags/governance-drill/*` and must remove its exact
  recorded ref/ruleset.
- Stop at the next approval gate with release eligibility still false and a
  complete exact-SHA handoff. Do not proceed into `V4-2B` or `V4-2C`.

## Canonical planning evidence

- Plan:
  `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/NT_V4_V3_MODERNISATION_PLAN.md`,
  SHA-256
  `af71207ae647c598447723f9329092dd16350ba19d934cd4949dd92c08098c35`.
- Operations guide:
  `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/NT_V4_IMPLEMENTATION_OPERATIONS_GUIDE.md`,
  SHA-256
  `f2373c7c7d504b8578332ffeaf02781b7b220816ac87473c8a741bdbc60ccf59`.
- Planning workspace remains immutable. Protected legacy checkouts and running
  `nt-v3` services remain untouched.

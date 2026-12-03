# SESSION_MEMORY

## Current state

- Snapshot timestamp: `2026-12-03T18:53:21+04:00` (`Asia/Dubai`).
- Authorized task: `V4-2A.7` GitHub governance; live controls and the bounded
  drill are complete. This checked candidate records the final evidence.
- Coordinating agent and sole Git writer: `/root`.
- Isolated finalization worktree:
  `/home/neelesh/.config/superpowers/worktrees/NT-V3/nt-v4-github-governance-finalize`.
- Branch: `codex/nt-v4-github-governance-finalize`; base
  `maintenance/v3@d68654aa328a0f9445b8b2926b1f37630a091e4a`.
- Platform `main` remains
  `31176d2b5eba2296f90227227a68d0dce847a92f`.
- Accepted strategy source/tree remain
  `69db9b679cea0276ddbf13fb6698cf4cd9ca93fa` /
  `0ebbf73b986cea75a1b0ce65f458b1af63641dc8`.
- Nautilus upstream remains
  `v1.224.0@076fe374f769ab65654aa5d472f8970ae47607eb`.

## Authority and exclusions

- Original M2A authority file was read completely before action:
  `/home/neelesh/Workspace/nt-v4-planning/2026-12-02-a644a941/NEXT_SESSION_M2A_DEVELOPMENT_PROMPT.md`,
  SHA-256
  `21fcbff1d6c5d350543c60d9701c9aa2b5f60cc9474317ece2bac7004a225135`.
- The user separately authorized `V4-2A.7`, repository settings, the named
  reviewer/deployer identities, normal protected merges, and the disposable
  non-release governance drill.
- `V4-2B`, every `V4-2C` task, later phases, real `v3.*`/`v4.*` tags, GitHub
  Releases, wheels, images, packages, deployment, V4 DDL, exchange or
  credential access, and production service/data operations remain
  unauthorized and were not performed.
- Release eligibility remains false. Governance protection is not release
  authority.

## Protected source delivery

- Strategy PR `#98` received a real `msaineelesh` approval on exact candidate
  `9e7f8ecedf8c0ff3ff19082021095aa1457c59d2`, then merged normally to
  `maintenance/v3@f3a6429f727a638028903244aacf3c619032609c` with tree
  `0ebbf73b986cea75a1b0ce65f458b1af63641dc8`. Candidate run
  `47030714086` and merge run `47110143304` passed
  `source-config-security` from GitHub Actions app `15368`.
- Platform PR `#154` received a real `msaineelesh` approval on exact candidate
  `bf7460a6d1f9adc00cde29478a1a86d526e3bdb7`, then merged normally from
  source `b73eb8a54ec4bf3be64b240f77292366b5d72886` to
  `maintenance/v3@d68654aa328a0f9445b8b2926b1f37630a091e4a`.
- Exact merge run `47110195929` passed all four required jobs:
  `Classify baseline v2 CI route`, `Lint scripts + compose`,
  `Migration test suite`, and `Accounting release contract`.

## Applied GitHub governance

- Both repositories are public. Platform repository ID is `1220550993`;
  strategy repository ID is `1207710335`.
- Designated deployer `neelmusic11` is GitHub user `212898828` with platform
  admin authority. Independent reviewer `msaineelesh` is user `360517431`
  with write authority and is the sole platform CODEOWNER.
- Platform branch ruleset `28648676` is active with no bypass and protects
  `main`, `maintenance/v3`, `release/v3.*`, and `release/v4.*`. It requires
  code-owner review, one approval, stale-review dismissal, last-push approval,
  resolved threads, strict checks, and the four exact app-`15368` contexts.
- Platform tag-creation ruleset `28659982` is active for `v3.*` and `v4.*`
  with only exact User `212898828` as creation bypass. Tag-integrity ruleset
  `28659991` is active with no bypass and rejects deletion/update while
  requiring verified target commits.
- Repository merge, Actions allow-list/SHA pinning, workflow permissions,
  secret scanning/push protection, immutable Releases, and deletion-on-merge
  settings match checked policy.
- Release environment `29436650470` requires reviewer `360517431`, prevents
  self-review, disallows administrator bypass, and has custom tag deployment
  policy `69355297` for `v3.*`. The fail-closed admin-bypass setting was
  independently detected, corrected through the environment API, and read
  back as `can_admins_bypass=false` without changing the reviewer or policy.
- Live refs read back protected at
  `main@31176d2b5eba2296f90227227a68d0dce847a92f` and
  `maintenance/v3@d68654aa328a0f9445b8b2926b1f37630a091e4a`.

## Disposable governance drill

- Temporary ruleset `28660045` covered only
  `refs/tags/governance-drill/*` and gave sole bypass to exact User
  `212898828`; permanent rulesets were not modified.
- Authenticated reviewer `msaineelesh` attempted
  `refs/tags/governance-drill/20261203T132439Z` at unsigned candidate
  `bf7460a6...`; GitHub denied it with HTTP `422`, message
  `Reference update failed`, request ID
  `9A80:FFBFF:CC8E36:13461AE:6B117A33`. The response does not itself embed
  actor identity, so the evidence labels identity as operator-authenticated
  rather than claiming server-embedded attribution.
- Designated owner `neelmusic11` then created the same ref at verified merge
  `d68654aa...` with HTTP `201`, and readback matched exactly.
- The exact ref and only the temporary ruleset were deleted with HTTP `204`;
  both return `404`, the permanent three-ruleset set is unchanged, and no
  workflow run was observed from the drill namespace.

## Evidence and release boundary

- Strict fail-closed governance evidence:
  `.github/governance/evidence/github-governance-after.json`.
- Dated platform handoff:
  `docs/sys_docs/_evidence/2026-12-03-v4-2a7/github-governance-final-after.json`.
- Dated strategy external handoff:
  `docs/sys_docs/_evidence/2026-12-03-v4-2a7/strategy-github-governance-after.json`.
- Fleet authorities and protected refs are now configured and hash-bound.
  Release remains blocked by: annotated-tag signature proof, unbuilt OCI
  images, absent OCI SBOM/attestation trust roots, and an unconfigured release
  manifest signer.
- Strategy evidence separately records three limits: no retained historical
  post-protection GET response, immutable Releases as an extra live control
  outside the checked strategy policy, and no strategy-repository drill.

## Verification and next gate

- TDD RED was recorded for the old pending bootstrap, missing dated evidence,
  unconfigured fleet authorities, and the omitted administrator-bypass
  contract. Focused GREEN now rejects a resealed `can_admins_bypass=true`
  policy/evidence pair and binds the live false readback. Fresh governance
  and source-lock tests pass `120`; the ordinary-route V4/build/release scope
  passes `178`.
- The real development verifier passes with pre-ledger canonical digest
  `ae36bedcb67c3af6d888b8445c56094b536f00202280e7ef98aa5159a4277d9c`;
  `--require-release` fails closed with exit `6`. The real patch audit reports
  `34` modified, `6` fork-only, `93` pruned, total `133`, delta
  `636d709426c5ac4ea13ff05e58ab046f22f297c290f5add0b5760469516890e1`.
- Ruff fatal selectors, duplicate-safe JSON parsing, sorted/unique 43-file
  fleet overlay, static Compose rendering, and `git diff --check` pass.
- A deliberately over-broad diagnostic that also invoked the legacy
  baseline-v2 static-route governance module produced `192` passes and `5`
  expected failures because that module freezes the pre-transition accounting
  release-lane hash. The workflow classifier does not execute those five
  static-route assertions on this ordinary V4 governance route; the frozen
  legacy authority was not rewritten.
- Free space was `26192637952` bytes, above the `25000000000`-byte gate. The
  exact task-created Ruff cache was moved to trash after verification.
- This source snapshot intentionally does not claim its own future branch
  push, CI run, PR approval, or merge. Those delivery facts belong in the
  external final handoff after they occur; mutating this checked candidate
  afterward would create a new candidate.
- After independent `READY`, stage only the exact reviewed finalization paths,
  commit with `V4-Task`, `Platform-Base`, `Strategy-Source`, and `Plan-SHA256`
  trailers, push the explicit branch, require all four exact-SHA jobs, and use
  a normal protected PR with real reviewer approval into `maintenance/v3`.
- Stop after the verified merge at the approval gate before `V4-2B`.

## Canonical planning evidence

- Plan SHA-256:
  `af71207ae647c598447723f9329092dd16350ba19d934cd4949dd92c08098c35`.
- Operations-guide SHA-256:
  `f2373c7c7d504b8578332ffeaf02781b7b220816ac87473c8a741bdbc60ccf59`.
- Planning workspace, protected legacy checkouts, and running `nt-v3`
  services remain untouched.

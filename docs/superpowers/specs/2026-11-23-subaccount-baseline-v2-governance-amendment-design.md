# Subaccount Baseline V2 Governance Amendment Design

## Status and authority

This document is the focused design amendment for the
`Subaccount Baseline V2 Canonical Recovery and Qualification Plan`. It resolves the
context-correctness and adversarial findings recorded against canonical plan content
SHA-256 `a8beafeae2a5c7997b216ae129f239ca79d753907021b9a408cfbdd86bcc6d1e`.
The canonical plan remains the sole executable task sequence; this amendment defines
the requirements that the plan must implement.

The amendment is documentation and governance work only. It authorizes no image,
wheel, container, frontend, release, accounting compatibility, venue, runtime,
deployment, migration, or trading action. The deployed system and its supported data
cadence remain unchanged and are not requalified by this amendment.

## Problem statement

The baseline history and repository facts are correct, but the prior plan does not
fully enforce its own fail-closed claims:

1. the current canonical plan is not content-addressed by a separate authority lock;
2. a failed GitHub Actions classifier would skip dependent jobs, while GitHub treats a
   skipped required check as successful;
3. neither the pull-request route nor the first-main-push route is bound to the exact
   reviewed authority, base, manifest anchor, or changed-path contract;
4. the frozen-manifest test validates a self-hash without validating the normative
   per-ID contract;
5. raw remote output can expose credentials before redaction, and the named-pattern
   scanner covers too few credential forms;
6. the repository cannot currently enforce branch protection or required checks on its
   private-repository plan, while merge, squash, and rebase methods are enabled; and
7. the wording that every post-deployment change follows the failure manifest conflicts
   with the necessary governance-document bootstrap.

## Goals

- Bind the amended design and plan by path, SHA-256, Git blob ID, source commit, and
  source tree before qualification begins.
- Preserve the existing recovered history without rebase, squash, amend, force-push,
  or copied implementation from the superseded branch.
- Make classifier failure, missing output, skipped prerequisites, and ambiguous events
  produce failed existing check names rather than skipped-success conclusions.
- Select the reduced static route only for the exact reviewed baseline change.
- Prove the initial failure manifest matches the seven normative contracts before its
  immutable projection is anchored.
- Prevent credential-bearing values from reaching terminal output or accepted evidence.
- Represent GitHub enforcement capability truthfully and stop before merge when the
  platform cannot enforce the required policy.
- Keep the qualification static-only and preserve the existing no-runtime boundary.

## Non-goals

- No Task-0, architecture-authority reconstruction, or later migration work.
- No runtime, venue, strategy, accounting, database, or trading-behavior change.
- No Docker build, image pull, container execution, wheel build, release mode,
  Playwright, npm, or frontend build.
- No branch-protection purchase, repository visibility change, permission change,
  merge, or ready-for-review transition.
- No correction of the seven baseline failures in this design amendment itself.

## Amendment architecture

### 1. Content-addressed authority lock

Qualification introduces
`docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_AUTHORITY_LOCK.json`
before any RED execution or corrective edit. The lock contains exactly:

- `schema_version` equal to `1`;
- `lineage` equal to `codex/subaccount-baseline-v2`;
- `runtime_authority` equal to `false`;
- exact GitHub-main and deployed-anchor commit/tree tuples;
- the authority-source commit and tree that contain the reviewed amendment design and
  canonical plan;
- both document paths, SHA-256 values with a `sha256:` prefix, and Git blob IDs; and
- the exact sorted post-deployed qualification changed-path contract (the diff from the
  locked deployed anchor, not the much larger recovered `main..deployed` range) and its
  canonical SHA-256 digest.

The authority-source commit is the reviewed documentation commit immediately preceding
the lock-introducing commit. The lock never claims to contain its own commit ID. Starting
from the current qualification head, the anchor resolver must enumerate the ancestry
path from the locked authority-source commit, select commits for which the lock path is
absent from the sole parent and present in the commit, and require exactly one candidate.
That candidate must have exactly one parent, its parent must be the authority-source
commit, and its lock blob must equal the current lock blob. Zero candidates, multiple
candidates, a merge introduction, a non-direct parent, or differing bytes is a hard
failure. The unique introducing commit is recorded in the startup record and used as the
immutable external anchor. Governance tests load the original lock with
`git show <lock-introducing-commit>:<path>`, require current bytes to match, recompute
both document hashes and blob IDs, and require the authority-source commit/tree to
match the lock.

The future main-push marker copies the authority-source tuple, lock-introducing commit,
lock digest, both document digests, and changed-path digest. A copied or regenerated
marker whose values differ from the anchored lock is invalid.

### 2. Exact event and scope classifier

The classifier has three internal results: `static`, `ordinary`, and `blocked`. It emits
the job output `static_route=true` only for `static`, `static_route=false` only for
`ordinary`, and exits nonzero without a route output for `blocked`.

A baseline pull request is `static` only when all of these predicates hold:

- event is an internal pull request to `main`;
- base SHA is the locked GitHub-main commit;
- head ref is exactly `codex/subaccount-baseline-v2`;
- base is an ancestor of head and their merge base is exactly the locked base;
- deployed anchor, authority-source commit, and lock-introducing commit are ancestors
  of head;
- current authority lock, amendment design, canonical plan, marker, manifest immutable
  projection, safe-node allowlist, and AST inventory match their anchors; and
- `deployed-anchor...head` has exactly the locked post-deployed qualification path set,
  while the exact deployed anchor commit/tree binds the recovered range, with no runtime,
  migration, Dockerfile, compose, release-script, strategy, venue, or trading path.

The current qualification does not enable a static first-`main`-push route. Until a
separately authorized merge amendment creates a content-addressed merge-authorization
record, every candidate first `main` push is `blocked`. That later record must bind at
least the exact repository and PR number, reviewed PR head commit and tree, base commit,
four successful governance-check run IDs and conclusions for that head, approving review
ID and reviewed commit, post-deployed qualification-path digest, and
authorization-record digest. The main-push classifier must query authoritative GitHub
PR, review, and check-run metadata
and require an exact match to that record; branch names, commit messages, or a locally
constructed merge are not evidence of association.

The authorization record's `authorization_record_sha256` is not a recursive self-hash.
It is SHA-256 over canonical UTF-8 JSON with sorted keys and compact separators after
removing only `authorization_record_sha256`; the stored value uses the `sha256:` prefix.
The later amendment must independently anchor the exact full record bytes and reject a
missing field, a second excluded field, or any projection/digest mismatch.

Only after that separate amendment may the first `main` push be `static`, and then all
pull-request authority predicates that apply to the pushed tree must hold and:

- `before` equals the locked GitHub-main commit;
- `after` is a two-parent merge commit whose first parent equals `before`;
- the second parent and its tree equal the authorized reviewed PR head and tree;
- GitHub reports the bound PR as merged with `merge_commit_sha` equal to `after`, the
  locked base, the exact internal head repository and ref, the bound approving review on
  the authorized head, and the bound successful check runs on that same head;
- the marker is added exactly once in `before..after`, with anchored bytes;
- `deployed-anchor...authorized-second-parent` has exactly the locked post-deployed
  qualification path set; and
- no additional parent, commit range, path, or marker mutation is present.

Missing merge authorization, base drift, missing history, direct pushes, octopus merges,
rebased/squashed history, PR/head/tree/review/check mismatch, marker modification, extra
paths, stale authority, or classifier error is `blocked`.
A later valid `main` push that does not touch the marker is `ordinary` and retains the
existing heavy route.

### 3. Existing check names fail closed

`lint`, `test`, and `accounting-contract` depend on `baseline-route` and use job-level
`if: ${{ always() }}`. Each starts with a no-checkout dependency gate:

- `lint` fails unless `baseline-route.result == 'success'` and the route output is
  exactly `true` or `false`;
- `test` and `accounting-contract` additionally fail unless `lint.result == 'success'`;
- no checkout, installation, test, upload, or heavy step runs before that gate; and
- every later step requires the relevant successful dependency result plus its exact
  static or ordinary route condition.

This converts missing outputs and failed prerequisites into failures under the existing
check names instead of skipped conclusions. The separate classifier remains a fourth
governance-required check.

### 4. GitHub enforcement capability boundary

Startup records the branch-protection API result, repository-ruleset capability, allowed
merge methods, and whether each governance-required check is actually server-enforced.
The current observed state is `ENFORCEMENT_UNAVAILABLE`: the private repository returns
HTTP 403 for protection/ruleset capability and permits merge, rebase, and squash.

A draft PR may be opened and its four checks observed, but the plan must call them
`governance-required` until GitHub enforcement is proven. Merge authorization remains
disabled while enforcement is unavailable. Enabling protection, changing repository
visibility or subscription, changing merge methods, or installing an external enforcing
integration requires separate user authorization and a plan amendment.

### 5. Normative manifest contracts

The governance test defines one exact immutable contract per ID. Each constant includes
the ID, command identifier, failed predicate, affected paths, allowed paths, and initial
disposition. The test compares the introduced manifest against those constants; a digest
computed from the manifest itself is not sufficient.

Initial-state tests load the manifest from its introducing commit and require:

- the exact seven contracts in sorted order;
- `CORRECT_IN_SCOPE` for the five repository-local entries;
- `STOP_FOR_AMENDMENT` for the two companion-repository entries; and
- empty resolution and GREEN evidence fields.

Current-state tests separately permit only `disposition`, `resolution`,
`green_exit_status`, `green_evidence_path`, and `green_sha256` to transition. Every other
field, entry order, and initial value remains protected by the introducing-commit anchor.

### 6. Pre-output sanitation and no-echo scanning

No command that can expose credentials may stream raw stdout, stderr, shell tracing, or
exception text to the terminal. Such commands run with tracing disabled and stdout and
stderr captured in memory (or in a mode-`0600` quarantine file when bounded memory cannot
be proven). A standard-library sanitizer and scanner process the capture before any
terminal emission or evidence acceptance. On a match they emit only a safe command ID,
pattern ID, and quarantine reference, then block. Sanitized exceptions must omit command
arguments, environment values, response bodies, and raw URLs.

Remote inspection follows that universal rule. The sanitizer emits only remote name,
transport, host, and a SHA-256 of the path after removing user information, password,
query, and fragment. Raw values are never written to accepted evidence or echoed to the
operator. Other potentially sensitive inspections—including GitHub API responses,
environment-derived configuration, and subprocess failures—use the same capture-first,
scan-before-emission boundary.

The no-echo scanner retains the existing private-key, AWS-access-key, GitHub-token, and
Slack-token identifiers and adds:

- DSA and PGP private-key markers;
- GitLab tokens;
- JWT-shaped bearer values;
- credential-bearing URL user information;
- assignment-shaped password, token, API-key, API-secret, secret-key, and private-key
  values, including Binance-labelled variables; and
- authorization and cookie header assignments.

The scanner prints only safe pattern IDs and paths. A match quarantines the candidate
and blocks acceptance without printing the matching value. Both successful and failed
command captures are scanned before any content is displayed; accepted evidence is
scanned again before it is referenced by a tracked record.

### 7. Bootstrap and manifest wording

The manifest boundary applies to corrective source, test, workflow, and operational
documentation changes. The reviewed amendment design, canonical plan, authority lock,
startup records, governance test skeleton, frozen manifest, marker, safe-node allowlist,
and evidence index are the explicitly enumerated governance bootstrap. They may precede
corrective changes but are themselves path-locked, reviewed, and content-addressed.

## Validation strategy

The amended plan must require:

- exact live-remote comparison without mutating remote-tracking refs;
- document, lock, marker, and manifest fixed-point tests;
- pure classifier tests for all static, ordinary, and blocked event classes;
- workflow-structure tests proving failed dependencies cannot yield skipped existing
  checks;
- exact post-deployed locked-path equality for the PR head and any later authorized
  first-main-push second parent, with the recovered range bound by its exact anchor;
- no-echo scanner positive and negative fixtures that contain synthetic credentials;
- Bash syntax, in-memory Python syntax, cache-disabled Ruff/pytest, diff, immutable
  migration, storage, and residual checks; and
- sequential read-only architecture/specification and code/test/safety reviews.

No validation command may build, pull, run, start, stop, or remove a container; build a
wheel, image, frontend, or release artifact; contact a venue; or execute a strategy.

## Failure, rollback, and completion

Any authority mismatch, remote-base drift, unsupported enforcement claim, skipped check,
extra path, secret match, manifest-contract mismatch, missing companion authority, or
prohibited command stops without fallback. Before merge, rollback remains branch
abandonment. After a future separately authorized merge, rollback is an additive revert
of correction commits; recovered history is never rewritten.

The documentation amendment is complete when this design and the canonical plan agree,
independent document reviews approve them, their hashes are reported, and the branch is
clean. Baseline qualification implementation, authority-lock creation, draft-PR creation,
and all builds remain later work.

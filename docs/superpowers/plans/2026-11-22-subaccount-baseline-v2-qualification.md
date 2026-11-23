# Subaccount Baseline V2 Canonical Recovery and Qualification Plan

> **Canonical authority:** This document combines the approved baseline-v2 recovery design and its executable qualification plan. Use `superpowers:executing-plans` to implement it. Read-only reviewers are permitted, but the primary remains the only implementation writer before the later PLAN-T00 GENESIS. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Qualify the exact deployed NT-V3 source revision on a clean GitHub branch, correct only reproduced governance/portability defects, and produce a reviewable draft baseline PR without changing runtime or trading behavior.

**Architecture:** Preserve `82c903c..4c4a7fd` as recovered historical lineage and place every new change after `4c4a7fd` behind a frozen, content-addressed failure manifest. Keep the existing required-check names, but give the baseline-v2 pull request and its later separately authorized, ancestry-preserving first merge push a static-only route that cannot build images, wheels, containers, or frontend bundles. Resolve repository-local defects additively; fail closed on the private companion-repository gate until an exact remote revision and CI read authorization exist.

**Tech Stack:** Git/GitHub Actions, Python 3.12 standard library, pytest, existing PyYAML/Ruff dependencies, Bash static syntax checks, Markdown/JSON governance records.

---

## Canonical Recovery Authority

### Status and rationale

This is the single authoritative document for the new subaccount development lineage.
It governs recovery from the last merged GitHub baseline to the exact deployed source
revision, qualification of that revision, and later reconstruction of architecture
authority on clean history. It does not redesign the approved subaccount product
architecture.

The repository has three distinct states, recorded exactly under **Verified starting
facts** below: merged `main`, the deployed-source anchor 220 commits ahead, and a
superseded architecture lineage another 56 commits ahead. Neither starting from `main`
alone nor merging the old architecture branch preserves both deployed provenance and a
reviewable authority boundary. Treating them as interchangeable would erase provenance
and create an implicit stacked change.

This document does not authorize deployment, process/container restart, venue access,
account mutation, trading, image or wheel build, release execution, migration edits,
PLAN-T00 implementation, marking a PR ready, or merging a PR. Each requires its own
explicit authorization and passing gates.

### Settled decisions

1. The replacement lineage is `codex/subaccount-baseline-v2`, created from exact
   GitHub `main` and advanced by fast-forward only to deployed revision
   `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6`.
2. All 220 intervening commits remain intact. They are not rebased, squashed,
   cherry-picked, amended, or reconstructed.
3. `codex/subaccount-architecture-audit`, its commits, and closed draft PR #149 remain
   preserved forensic evidence; they are not current authority and are never rewritten
   or deleted by this plan.
4. The 56 post-deployment commits are excluded from baseline v2. They may be read for
   explicitly identified forensic comparison but may not enter this lineage by merge,
   cherry-pick, patch application, or copied implementation without separate review.
5. Baseline defects are corrected only by small additive commits after a complete
   failure/scope inventory is reproduced and frozen on the exact v2 baseline. No test,
   validator, invariant, or stop condition may be weakened.
6. Qualification never changes the running system. The source branch is provenance for
   the deployed revision, not authority to redeploy it.
7. Architecture authority is reconstructed only after this baseline is accepted and
   merged. PLAN-T00 may start only after that separate authority is revalidated and
   merged with new commit, tree, document, audit, and reciprocal-contract hashes.

### Serial recovery architecture

```mermaid
flowchart LR
    MAIN["Merged GitHub main\n82c903c"] -->|"preserved fast-forward history"| DEPLOYED["Baseline v2\n4c4a7fd"]
    DEPLOYED -->|"additive qualification fixes"| BASEPR["Baseline reconciliation PR"]
    BASEPR -->|"separate merge authorization"| AUTH["Fresh architecture-authority branch"]
    AUTH -->|"new hashes + reciprocal audit"| AUTHPR["Architecture authority PR"]
    AUTHPR -->|"merge required"| T00["Fresh PLAN-T00 branch"]
    OLD["Old branch / PR #149"] -. "forensic evidence only" .-> AUTH
```

- **Phase A — baseline reconciliation:** inventory provenance, image labels/digests,
  recovered paths and immutable migrations, repository-local and cross-repository
  assumptions, reproduced static CI failures, storage, secrets, and scope. Freeze the
  content-addressed failure manifest before correction. Review evidence separates
  recovered history `82c903c..4c4a7fd` from corrections `4c4a7fd..baseline-tip`.
- **Phase B — architecture-authority reconstruction:** after Phase A merges, start a
  fresh non-stacked branch from the resulting `main`; compare preserved forensic
  evidence explicitly, retain settled product decisions, update provenance, recompute
  every authority and reciprocal-contract hash, rerun the whole-system audit, obtain
  independent architecture/specification review, and merge through its own PR.
- **Phase C — PLAN-T00:** only after Phase B merges, create a fresh Task-0 branch from
  the exact merged authority. PLAN-T00 retains its hard gate, GENESIS, evidence,
  receipt, state-machine, and Phase A/B requirements.

### Qualification invariants

- Provenance binds full commit/tree IDs, merge-base and ahead/behind counts, the old
  preserved tip/tree, image IDs/digests and revision labels, collection commands, and
  redacted evidence hashes. Image labels are supporting evidence, never proof that an
  entire running filesystem equals a Git tree; unresolved drift is recorded.
- Evidence uses a `0700` root and `0600` files. Acceptance requires redaction, no-echo
  secret scanning, and independent SHA-256 verification. A detected secret is
  quarantined and blocks progress.
- Each correction requires a reproduced RED/static predicate, the smallest demonstrated
  change, and focused GREEN evidence using repository code and existing dependencies.
  The frozen manifest cannot be narrowed and every entry needs an evidence-backed final
  disposition.
- Required `Nautilus_Strategies` checks use a declared exact revision and CI-provisioned
  checkout or a separately approved content-addressed fixture. Operator-specific paths,
  silent skips, and moving refs are prohibited.
- Accepted validation is limited to provenance/history/scope checks, focused and
  affected static tests, Bash syntax, in-memory Python syntax, cache-disabled Ruff and
  pytest, secret/diff/immutable-source checks, independent reviews, and draft-PR CI.
  A clean CI runner is the portability authority; hosted differences are fixed through
  secure provisioning, never bypassed.
- No live/demo venue, runtime, build, release, image, wheel, container, strategy, or
  accounting-mode command may run. Trading, order, position, lifecycle, accounting,
  capital, settlement, reconciliation, drawdown, and recovery behavior remain unchanged.
- Before storage-bearing work, measure each affected filesystem and conservatively
  estimate peak growth. Less than 10 GiB projected free or unknown large-operation peak
  stops work. No automatic cleanup, pruning, cache deletion, broad recursive deletion,
  or residual removal is permitted.
- Before merge, rollback is branch abandonment. After a future merge, rollback is an
  additive revert of corrective commits; recovered deployed history is never rewritten.

**No-loop retry rule:** never retry an unchanged failed command. Preserve its command,
status, redacted output, and evidence digest; retry only after recording the material
input or state change that could alter the outcome. Repeated unchanged failure is a
blocker, not a repair loop.

### Whole-recovery exit criteria

The recovery is complete only after baseline provenance and corrections are independently
reviewed; every frozen-manifest entry is resolved; required CI passes without bypasses;
no prohibited runtime/build/trading/migration action occurred; the baseline PR is merged
through separately authorized normal review; a fresh architecture-authority PR is
revalidated and merged; and PLAN-T00 starts from that resulting exact merged authority.
Until then, PLAN-T00 and all later migration tasks remain disabled.

## Chunk 1: Qualification, Corrections, and Draft-PR Gate

### Verified starting facts

- GitHub `main`: commit `82c903c940788573a5a4fbfd79d31b1a532bffe2`, tree `ef639624f19466d796faf17327d0e8162ef1d032`.
- Deployed source anchor: commit `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6`, tree `8e30117f9974fb59b35c587cd131dcca64252c17`, 220 commits ahead of `main`.
- Canonical recovery origin commit: `146c6c048b7421b447c8a4334f07460983d8c467`, parent `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6`, tree `1e4cea6d087fb89910e0dcc45e0aa96ea9e7607b`; its design content is consolidated into this canonical document.
- Superseded authority: commit `964fa955bed25995c0f820ac4dfae73fdf0ad632`, tree `b9a3bafc1aa16366ebd92eb94c277a83984343b2`; draft PR #149 is closed and its branch is preserved.
- Current v2 branch: `codex/subaccount-baseline-v2`; it has no remote branch or PR at plan-writing time.
- Existing pull-request CI invokes `scripts/test-accounting-release.sh phase1` and `phase2`; those modes build Docker images and run containers after their static sections. They are prohibited for this baseline qualification.
- `neelmusic11/Nautilus_Strategies` is private. The local Phase-4 integration heads `0aa85dae7a3764c57eda2b80b9249b105c8dabec` and `1f40e1b779cff9789bec382081040adf329f483e` are not present as their expected GitHub branches. Cross-repository CI therefore has neither a resolvable remote ref nor proven read authorization.

### Locked file map

**Create:**

- `tests/test_subaccount_baseline_v2_governance.py` — exact lineage, manifest, CI no-build route, and exit-readiness contracts.
- `docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md` — sanitized provenance, evidence hashes, Git/PR state, and exact recovery boundary.
- `docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json` — frozen failure inventory and per-entry disposition.
- `docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt` — frozen explicit allowlist of accounting release-lane tests proven not to invoke a release mode.
- `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json` — immutable one-shot marker for the first `main` push that adds this exact file.
- `docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md` — implementation and stop-gate checklist.
- `docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md` — risk, prohibitions, rollback, and residual blockers.

**Modify only after a matching frozen manifest entry exists:**

- `.github/workflows/ci.yml` — preserve the existing job/check, but use a static-only baseline-v2 PR route and one-shot first-merge route with a secure pytest base directory.
- `tests/test_s1_strategy_plugin_layout.py` — classify the existing Spot accounting coordinator as a platform service.
- `tests/test_b3_s2_build_anywhere.py` — assert the current hash-locked local-core install contract semantically rather than requiring the stale one-command spelling.
- `README.md` — link every non-exempt committed Markdown document, including this canonical baseline-v2 document.
- `tests/accounting/test_release_lane.py` — remove workstation paths only after the companion-repository gate supplies an exact remote revision and CI checkout path.
- The new startup records — transition entries and record checkpoints only with evidence hashes.

**Never modify in this plan:** `docker-compose.yml`, runtime Python/JavaScript, Dockerfiles, shell release/build logic, migrations, strategy code, venue code, accounting logic, trading logic, or the preserved old authority branch.

### Task 1: Establish the restrictive evidence run and revalidate the hard gate

**Files:**

- Create: `docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md`
- Create: `docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md`
- Create: `docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md`
- Local evidence only: a unique `0700` directory outside the tracked tree; every evidence file is `0600`

- [ ] **Step 1: Recheck the exact Git tuple and clean worktree**

Run:

~~~bash
git status --porcelain=v1
git rev-parse HEAD HEAD^{tree} origin/main origin/main^{tree}
git merge-base --is-ancestor origin/main 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6
git rev-list --left-right --count origin/main...4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6
git merge-base --is-ancestor 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6 HEAD
git merge-base --is-ancestor 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6 codex/subaccount-architecture-audit
~~~

Expected: status is empty; deployed anchor versus `origin/main` is `0 220`; every ancestor check exits 0. Any mismatch stops without edits.

- [ ] **Step 2: Resolve and measure every affected filesystem before evidence creation**

Resolve the worktree, Git common directory, current user's home (the parent of the
secure pytest root), Docker root, and—after authorization—the companion checkout
parent. Reject an empty, relative, or nonexistent resolved target. Run `df` against
every unique resolved filesystem, not just the worktree:

~~~bash
set -euo pipefail
WORKTREE="$(git rev-parse --show-toplevel)"
GIT_COMMON="$(git rev-parse --path-format=absolute --git-common-dir)"
USER_HOME="$(python3 -c 'from pathlib import Path; print(Path.home().resolve())')"
DOCKER_ROOT="$(docker info --format '{{.DockerRootDir}}')"
for target in "$WORKTREE" "$GIT_COMMON" "$USER_HOME" "$DOCKER_ROOT"; do
  [[ "$target" = /* && -e "$target" ]]
done
printf '%s\0' "$WORKTREE" "$GIT_COMMON" "$USER_HOME" "$DOCKER_ROOT" \
  | sort -zu \
  | xargs -0 df -B1 --output=source,fstype,size,used,avail,pcent,target
git count-objects -vH
docker system df --format '{{json .}}'
~~~

Before **each** later storage-bearing operation—creating evidence, creating the secure pytest root, installing binary-only CI dependencies, creating an authorized companion checkout, committing, and pushing—repeat `df` for every affected unique filesystem, inventory retained Git/Docker/evidence objects, and write a conservative peak-growth estimate. Before companion checkout creation, include its resolved parent. Expected: every affected filesystem retains at least 10 GiB after the peak estimate. Docker growth projection is exactly zero because this plan performs no build, pull, run, or container operation. All Docker commands in this plan are read-only inventory commands. Unknown peak or less than 10 GiB stops without cleanup.

- [ ] **Step 3: Create the evidence and secure pytest directories without exposing a broad target**

Choose one unique UTC run ID. Resolve the absolute Git common directory first:

~~~bash
git rev-parse --path-format=absolute --git-common-dir
~~~

Create only `<git-common-dir>/baseline-v2-evidence/<run-id>` and
`$HOME/.cache/ntv3-baseline-pytest/<run-id>` with mode `0700`. Export the latter as
`NTV3_BASELINE_SECURE_PYTEST_ROOT` for every local pytest command in this plan. Verify
both resolved paths are absolute, owned by the current effective user, non-symlinks,
and mode `0700`. Do not use `rm`, `git clean`, pruning, or cache deletion. Create
evidence files via `apply_patch` only after tool output is redacted; set each accepted
evidence file to `0600`. Both retained directories are residuals and must be reported;
this plan never deletes them automatically.

- [ ] **Step 4: Capture and bind Git/GitHub/storage evidence**

Capture exact outputs and exit statuses from:

~~~bash
git status --short --branch
git worktree list --porcelain
git remote -v
git rev-parse codex/subaccount-architecture-audit codex/subaccount-architecture-audit^{tree}
git merge-base origin/main 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6
git diff --name-status origin/main..4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6
git ls-tree -r --full-tree 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6 -- \
  alembic/versions nautilus_core/schema/sql MIGRATION/schema_audit
git ls-remote --heads origin main codex/subaccount-baseline-v2 codex/subaccount-architecture-audit
gh repo view --json nameWithOwner,defaultBranchRef,isFork,parent,url
gh pr list --state all --head codex/subaccount-baseline-v2 --json number,state,isDraft,headRefOid,baseRefName,url
gh pr view 149 --json number,state,isDraft,headRefName,headRefOid,baseRefName,url
docker image ls --no-trunc --digests --format '{{json .}}'
~~~

For each locally present Docker image ID returned by the inventory, run read-only `docker image inspect <exact-image-id>` and retain only its immutable ID, repository digests, created timestamp, and source/revision labels after redaction. Do not inspect container environments, pull images, or infer equivalence. Record the image-label boundary explicitly: labels are provenance evidence only; any label/source drift that cannot be tied to `4c4a7fd` remains unresolved and is not treated as source truth.

Redact credential-bearing URLs if any. Before the manifest exists, invoke the Task-7 named-pattern scanner with the explicit absolute evidence root and explicit candidate paths; do not ask it to discover inputs from a manifest or Git diff. It may print only a safe pattern ID and path, never a matching line or value. Its pre-manifest candidate set is every regular file beneath `<git-common-dir>/baseline-v2-evidence/<run-id>` plus each explicit startup file that exists. Quarantine and stop on any result. Store each accepted object under the unique `0700` evidence root with mode `0600`; hash it with SHA-256 and independently recompute and compare the digest. The startup record binds the old branch tip/tree, exact merge-base object, recovered-range changed-path inventory digest, immutable-migration inventory digest, Docker image IDs/digests/source-label evidence digest, and any unresolved image-label drift.

- [ ] **Step 5: Write the startup records**

`PROJECT_STARTUP_RECORD.md` must state:

~~~markdown
- gate_mode: hard-gate
- project_type: existing critical trading-system baseline recovery
- risk_level: critical
- current_task: baseline-v2 qualification only; PLAN-T00 disabled
- implementation_allowed: repository-local static corrections only
- runtime_allowed: no
- build_container_wheel_release_allowed: no
- exact_main_commit/tree: ...
- exact_deployed_anchor_commit/tree: ...
- exact_canonical_recovery_origin/current_commits: ...
- exact_old_branch_tip/tree: ...
- exact_main_to_deployed_merge_base: ...
- recovered_range_changed_paths_sha256: ...
- immutable_migration_inventory_sha256: ...
- docker_image_provenance_sha256: ...
- image_label_boundary_or_unresolved_drift: ...
- old_pr_149: CLOSED; branch preserved; non-authoritative
- evidence_run_id: ...
- storage_headroom_bytes: ...
- next_action: freeze FAILURE_SCOPE_MANIFEST.json before corrective edits
~~~

`RISK_SNAPSHOT.md` must include the current CI build hazard, missing private companion refs/authorization, no-live-runtime boundary, rollback to branch abandonment/additive revert, and the 10 GiB stop threshold.

- [ ] **Step 6: Verify and commit startup records**

Run `git diff --check`, then run the no-echo scanner with these explicit arguments (the scanner body and named patterns are exactly the Task-7 implementation, but its candidates come only from `sys.argv` and the explicit evidence root):

~~~bash
set -euo pipefail
RUN_ID="${NTV3_BASELINE_RUN_ID:?export the Task-1 immutable run ID}"
[[ "$RUN_ID" =~ ^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}$ ]]
GIT_COMMON="$(git rev-parse --path-format=absolute --git-common-dir)"
EVIDENCE_ROOT="${GIT_COMMON}/baseline-v2-evidence/${RUN_ID}"
[[ -d "$EVIDENCE_ROOT" && ! -L "$EVIDENCE_ROOT" ]]
python3 - "$EVIDENCE_ROOT" \
  docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md \
  docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md \
  docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md <<'PY'
import re
import sys
from pathlib import Path

patterns = {
    "private_key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "aws_access_key": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "github_token": re.compile(rb"\b(?:ghp|github_pat)_[A-Za-z0-9_]{30,}\b"),
    "slack_token": re.compile(rb"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
}
evidence_root = Path(sys.argv[1]).resolve()
assert evidence_root.is_dir()
candidates = [path for path in sorted(evidence_root.iterdir()) if path.is_file()]
candidates.extend(Path(name) for name in sys.argv[2:] if Path(name).is_file())
blocked = False
for path in candidates:
    payload = path.read_bytes()
    for pattern_id, pattern in patterns.items():
        if pattern.search(payload):
            print(f"secret_scan=BLOCKED path={path} pattern={pattern_id}")
            blocked = True
if blocked:
    raise SystemExit(1)
print("secret_scan=PASS")
PY
~~~

Independently hash and retain that scanner result. Then run this explicit expected-no-match path guard:

~~~bash
if rg -n '/home/neelesh' docs/superpowers/startup/subaccount-baseline-v2; then
  echo 'operator_path_scan=BLOCKED'
  exit 1
else
  echo 'operator_path_scan=PASS'
fi
~~~

Expected: every check exits 0. The secret scanner never echoes matching content. Commit only the three startup Markdown files:

~~~bash
git add docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md \
  docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md \
  docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md
git commit -m "docs(governance): record baseline v2 startup gate"
~~~

### Task 2: Freeze a machine-checkable failure and scope manifest

**Files:**

- Create: `docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json`
- Create: `docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt`
- Create: `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json`
- Create: `tests/test_subaccount_baseline_v2_governance.py`

- [ ] **Step 1: Write the failing governance tests first**

Create the test with these complete manifest contracts; workflow and accounting-node contracts are added in Task 3:

~~~python
import hashlib
import json
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = (
    ROOT
    / "docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json"
)
DEPLOYED = "4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6"
DEPLOYED_TREE = "8e30117f9974fb59b35c587cd131dcca64252c17"
MAIN = "82c903c940788573a5a4fbfd79d31b1a532bffe2"
MAIN_TREE = "ef639624f19466d796faf17327d0e8162ef1d032"
EXPECTED_IDS = {
    "CI-SAFE-001",
    "CI-MIG-001",
    "CI-MIG-002",
    "CI-MIG-003",
    "CI-ACC-001",
    "CI-XREPO-001",
    "CI-XREPO-002",
}
FINAL_DISPOSITIONS = {"CORRECTED", "DEMONSTRABLY_IRRELEVANT"}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
TOP_LEVEL_FIELDS = {
    "schema_version",
    "frozen",
    "baseline",
    "evidence_run_id",
    "safe_nodeids_sha256",
    "ast_inventory_path",
    "ast_inventory_sha256",
    "entries",
}
ENTRY_FIELDS = {
    "id",
    "command",
    "failed_predicate",
    "affected_paths",
    "allowed_paths",
    "red_exit_status",
    "red_evidence_path",
    "red_sha256",
    "disposition",
    "resolution",
    "green_exit_status",
    "green_evidence_path",
    "green_sha256",
    "contract_sha256",
}
IMMUTABLE_FIELDS = (
    "id",
    "command",
    "failed_predicate",
    "affected_paths",
    "allowed_paths",
)


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def _manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _contract_sha(entry: dict) -> str:
    payload = {name: entry[name] for name in IMMUTABLE_FIELDS}
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def test_recovered_history_tuple_is_exact() -> None:
    assert _git("rev-parse", f"{DEPLOYED}^{{tree}}") == DEPLOYED_TREE
    assert _git("rev-parse", f"{MAIN}^{{tree}}") == MAIN_TREE
    assert _git("rev-list", "--left-right", "--count", f"{MAIN}...{DEPLOYED}") == "0\t220"


def test_failure_manifest_is_frozen_and_complete() -> None:
    manifest = _manifest()
    assert set(manifest) == TOP_LEVEL_FIELDS
    assert manifest["schema_version"] == 1
    assert manifest["frozen"] is True
    assert manifest["baseline"] == {
        "main_commit": MAIN,
        "main_tree": MAIN_TREE,
        "deployed_commit": DEPLOYED,
        "deployed_tree": DEPLOYED_TREE,
    }
    entries = manifest["entries"]
    ids = [entry["id"] for entry in entries]
    assert len(ids) == len(EXPECTED_IDS)
    assert len(ids) == len(set(ids))
    assert set(ids) == EXPECTED_IDS
    assert ids == sorted(ids)
    assert re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", manifest["evidence_run_id"])
    assert DIGEST.fullmatch(manifest["safe_nodeids_sha256"])
    assert manifest["ast_inventory_path"] == "accounting_static_ast_inventory.json"
    assert DIGEST.fullmatch(manifest["ast_inventory_sha256"])
    for entry in entries:
        assert set(entry) == ENTRY_FIELDS
        assert isinstance(entry["command"], str) and entry["command"]
        assert entry["failed_predicate"]
        assert entry["affected_paths"] and entry["allowed_paths"]
        assert entry["affected_paths"] == sorted(set(entry["affected_paths"]))
        assert entry["allowed_paths"] == sorted(set(entry["allowed_paths"]))
        assert isinstance(entry["red_exit_status"], int)
        assert entry["red_exit_status"] != 0
        assert Path(entry["red_evidence_path"]).name == entry["red_evidence_path"]
        assert DIGEST.fullmatch(entry["red_sha256"])
        assert entry["contract_sha256"] == _contract_sha(entry)


def test_failure_manifest_is_exit_ready() -> None:
    entries = _manifest()["entries"]
    for entry in entries:
        assert entry["disposition"] in FINAL_DISPOSITIONS
        assert entry["resolution"]
        assert entry["green_exit_status"] == 0
        assert Path(entry["green_evidence_path"]).name == entry["green_evidence_path"]
        assert DIGEST.fullmatch(entry["green_sha256"])


def test_baseline_pr_route_is_static_only() -> None:
    import yaml

    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    jobs = workflow["jobs"]
    expected_static_condition = "${{ env.NTV3_BASELINE_STATIC_ROUTE == 'true' }}"
    expected_heavy_condition = "${{ env.NTV3_BASELINE_STATIC_ROUTE != 'true' }}"
    for job_name, heavy_names in {
        "test": {"Install pytest", "Run static-only migration tests"},
        "accounting-contract": {
            "Install Python test dependencies",
            "Install Playwright test dependencies",
            "Assert accounting source and schema reuse boundaries",
            "Run the accounting release lane",
            "Run the Phase 2 accounting release lane",
        },
    }.items():
        steps = {step.get("name"): step for step in jobs[job_name]["steps"]}
        assert all(steps[name].get("if") == expected_heavy_condition for name in heavy_names)
        assert any(step.get("if") == expected_static_condition for step in steps.values())
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "BASELINE_V2_MAIN_PUSH_MARKER.json" in text
    assert "codex/subaccount-baseline-v2" in text
~~~

- [ ] **Step 2: Run the focused RED**

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -x -q \
  tests/test_subaccount_baseline_v2_governance.py
~~~

Expected: FAIL because the manifest does not yet exist. Preserve the exact command, output, and nonzero status in restrictive evidence.

- [ ] **Step 3: Complete the pre-freeze static inventory**

Do not run a phase wrapper in execution mode. First run the complete existing migration suite, both safe list-only accounting commands, and accounting collection:

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_a1_no_v2_paths.py tests/test_s1_strategy_plugin_layout.py \
  tests/test_b2_health_monitor.py tests/test_b3_s2_build_anywhere.py \
  tests/test_b4_docker_socket_proxy.py tests/test_portability_fresh_clone.py \
  tests/test_a6_a7_endpoints_ports.py tests/test_c_migrate_v2_data.py \
  tests/test_l_release_pipeline.py tests/test_e_ops_scripts.py \
  tests/test_h_schema_rollbacks.py tests/test_i_installer_and_docs.py \
  tests/test_nt004_no_v1_imports.py
bash scripts/test-accounting-release.sh --list phase1
bash scripts/test-accounting-release.sh --list phase2
set -o pipefail
for file in scripts/*.sh installer/*.sh; do bash -n "$file"; done
docker compose config --quiet
docker compose -f docker-compose.yml -f docker-compose.dev.yml config --quiet
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider --collect-only -q \
  tests/accounting/test_release_lane.py \
  tests/accounting/test_binance_income_identity_evidence.py
~~~

Capture every result, not only the first failure. The expected migration failures are the three listed below. Any additional failure is an unplanned predicate and stops for plan amendment before the manifest or a corrective file is written.

Statically inspect every collected function in `tests/accounting/test_release_lane.py`.
Build a same-module call graph from each test through every reachable helper and inspect
every reachable AST/source segment. Treat `subprocess.run`, `subprocess.Popen`,
`subprocess.call`, `subprocess.check_call`, `subprocess.check_output`, `os.system`,
`os.spawn*`, and equivalent process launchers as unsafe unless the full literal argv is
statically resolved to an approved read-only command. The only release-script argv
forms eligible for approval are `test-accounting-release.sh --list <phase>` and
`test-accounting-release.sh --check-planned <phase>`; dynamic argv is excluded. Reject
Docker/Compose execution, wheel/image/build commands, network/venue commands, dynamic
imports, shell strings, external helper calls with unproved effects, or any call graph
whose safety cannot be proved.

Explicitly exclude `test_ntcore_wheel_builder_isolates_parallel_exports` and the
currently known phase execution-mode call sites near lines 1637, 1660, 2005, 2035,
2079, 2115, 2142, 2182, 2800, 2830, 2855, 2882, 2908, 2934, and 2960. Explicitly
include—only after transitive classifier approval—the existing source/schema selections
`test_hard_do_not_create_registry`, `test_phase3_hard_do_not_create_registry`, and
`test_designated_reuse_seams_remain_canonical`, because the original baseline
source/schema workflow step will be disabled on this route. Store the sorted call-graph
inventory, per-node disposition, classifier version, and classifier hash as the
mode-`0600` evidence object `accounting_static_ast_inventory.json` beneath the run root.
Write only the sorted, unique, fully qualified proven-safe node IDs to
`ACCOUNTING_STATIC_NODEIDS.txt`; manually compare it with `--collect-only` output before
acceptance.

Run only that candidate safe set plus the evidence module, never the complete release-lane file:

~~~bash
set -euo pipefail
SECURE_PYTEST_ROOT="${NTV3_BASELINE_SECURE_PYTEST_ROOT:?export the Task-1 secure pytest root}"
[[ "$SECURE_PYTEST_ROOT" = /* && -d "$SECURE_PYTEST_ROOT" && ! -L "$SECURE_PYTEST_ROOT" ]]
[[ "$(stat -c '%u:%a' "$SECURE_PYTEST_ROOT")" = "$(id -u):700" ]]
mapfile -t safe_nodeids < \
  docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider \
  --basetemp "$SECURE_PYTEST_ROOT" -q \
  "${safe_nodeids[@]}" \
  tests/accounting/test_binance_income_identity_evidence.py
~~~

- [ ] **Step 4: Reproduce all seven exact-baseline predicates before freezing**

Run the three focused migration failures individually. Reproduce `CI-SAFE-001` with the focused governance RED. Reproduce `CI-ACC-001` on the exact baseline without creating a path: call `_open_secure_directory(Path('/tmp/ntv3-baseline-v2-must-not-exist'), create=True, ...)` with the exception unhandled, require a nonzero status caused by `unsafe directory component`, and separately prove the candidate leaf still does not exist. This is new exact-baseline evidence; PR #149 is context only and is not accepted as the reproducer.

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_subaccount_baseline_v2_governance.py::test_baseline_pr_route_is_static_only
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_s1_strategy_plugin_layout.py::test_compose_has_no_strategy_services
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_b3_s2_build_anywhere.py::test_s2_runner_defaults_to_local_nt_core_build
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_i_installer_and_docs.py::test_every_committed_doc_referenced_in_readme
RUN_ID="${NTV3_BASELINE_RUN_ID:?export the Task-1 immutable run ID}"
[[ "$RUN_ID" =~ ^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}$ ]]
UNSAFE_CANDIDATE="/tmp/ntv3-baseline-v2-${RUN_ID}-must-not-exist"
export UNSAFE_CANDIDATE
test ! -e "$UNSAFE_CANDIDATE"
python3 - <<'PY'
import os
from pathlib import Path
from scripts.capture_binance_income_identity_evidence import _open_secure_directory

_open_secure_directory(
    Path(os.environ["UNSAFE_CANDIDATE"]),
    label="baseline v2 unsafe ancestor reproducer",
    leaf_mode=0o700,
    create=True,
)
PY
test ! -e "$UNSAFE_CANDIDATE"
~~~

Expected: each pytest command and the Python unsafe-ancestor command exits nonzero for its named predicate; both `test ! -e` guards exit zero. If the candidate leaf already exists, stop without deleting it and select a new unique leaf name before the reproducer is recorded.

Reproduce the two cross-repository failures with deterministic static/remote predicates, not with tests that may pass merely because an operator's local worktree happens to exist. First capture:

~~~bash
gh repo view neelmusic11/Nautilus_Strategies \
  --json nameWithOwner,visibility,defaultBranchRef,url
GH_PROMPT_DISABLED=1 gh api \
  repos/neelmusic11/Nautilus_Strategies/git/ref/heads/codex/binance-accounting-phase4-integration
GH_PROMPT_DISABLED=1 gh api \
  repos/neelmusic11/Nautilus_Strategies/git/ref/heads/codex/task47-entry-intent-settlement
python3 - <<'PY'
from pathlib import Path

source = Path("tests/accounting/test_release_lane.py").read_text(encoding="utf-8")
for forbidden in ("/home/neelesh", ".config/superpowers/worktrees"):
    assert forbidden not in source, f"operator-specific path remains: {forbidden}"
PY
python3 - <<'PY'
from pathlib import Path

workflow = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
assert "repository: neelmusic11/Nautilus_Strategies" in workflow
assert "STRATEGIES_COMMIT" in workflow
PY
~~~

Expected: `gh repo view` exits zero first, independently proving authenticated repository visibility. Each exact-ref API command then exits nonzero with a not-found classification; if repository visibility itself fails, stop for missing authority rather than misclassifying it as a missing ref. Run the two Python predicates independently even after the ref probes: the first exits nonzero because developer paths remain and the second exits nonzero because CI provisioning is absent. Retain separate command/output/status evidence for repository authorization, each missing ref, the developer-path predicate, and the workflow predicate; bind the relevant packet digests to the two cross-repository entries. Never use one failure to short-circuit another and never retry unchanged input.

- [ ] **Step 5: Write and freeze the manifest**

Use schema version 1 with the exact baseline tuple and these seven entries:

| ID | Predicate | Initial disposition | Allowed paths |
|---|---|---|---|
| `CI-SAFE-001` | Baseline PR or its first merge push can reach build/container/wheel/release commands | `CORRECT_IN_SCOPE` | `.github/workflows/ci.yml`, `tests/test_subaccount_baseline_v2_governance.py`, `docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt`, `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json` |
| `CI-MIG-001` | Spot coordinator absent from exact platform set | `CORRECT_IN_SCOPE` | `tests/test_s1_strategy_plugin_layout.py` |
| `CI-MIG-002` | Stale one-command pip assertion rejects hash-locked local build | `CORRECT_IN_SCOPE` | `tests/test_b3_s2_build_anywhere.py` |
| `CI-MIG-003` | Non-exempt Markdown is not linked in README | `CORRECT_IN_SCOPE` | `README.md` |
| `CI-ACC-001` | Hosted pytest ancestry is world-writable | `CORRECT_IN_SCOPE` | `.github/workflows/ci.yml`, `tests/test_subaccount_baseline_v2_governance.py` |
| `CI-XREPO-001` | Task 4.4 dereferences an operator-specific Strategies worktree | `STOP_FOR_AMENDMENT` | `tests/accounting/test_release_lane.py`, `.github/workflows/ci.yml` |
| `CI-XREPO-002` | Task 4.7 dereferences private unpushed Strategies revisions | `STOP_FOR_AMENDMENT` | `tests/accounting/test_release_lane.py`, `.github/workflows/ci.yml` |

The manifest top level contains exactly `schema_version`, `frozen`, `baseline`,
`evidence_run_id`, `safe_nodeids_sha256`, `ast_inventory_path`,
`ast_inventory_sha256`, and `entries`. `ast_inventory_path` is exactly the basename
`accounting_static_ast_inventory.json`.
Each entry contains exactly `id`, exact `command`, `failed_predicate`,
`affected_paths`, `allowed_paths`, nonzero `red_exit_status`, basename-only
`red_evidence_path`, exact `red_sha256`, `disposition`, initial resolution/GREEN
fields, and `contract_sha256`. The contract digest is SHA-256 over canonical sorted
compact JSON containing only `id`, `command`, `failed_predicate`, `affected_paths`,
and `allowed_paths`. It prevents later scope narrowing. IDs and path arrays are sorted
and unique; IDs are exactly the seven above; all digests match
`sha256:[0-9a-f]{64}`. Bind the safe-node file and call-graph inventory digests at the
top level. The manifest, safe-node allowlist, and their evidence are frozen before any
corrective source, test, or workflow edit.

Create `BASELINE_V2_MAIN_PUSH_MARKER.json` at the same boundary with exactly:

~~~json
{
  "deployed_parent": "4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6",
  "design_commit": "146c6c048b7421b447c8a4334f07460983d8c467",
  "lineage": "codex/subaccount-baseline-v2",
  "runtime_authority": false,
  "schema_version": 1,
  "static_route_on_first_main_push_adding_this_file": true
}
~~~

This immutable marker is not deployment or PLAN-T00 authority. The workflow may use it
only when the current `main` push range adds this exact path for the first time. File
existence, modification, rename, copy, a later push, or any other range must not select
the static route.

- [ ] **Step 6: Independently verify evidence objects and commit the frozen boundary**

Run a local standard-library verifier that loads the manifest, resolves each basename beneath `<git-common-dir>/baseline-v2-evidence/<run-id>`, rejects traversal, verifies the root is mode `0700`, verifies every evidence object is a regular mode-`0600` file, recomputes each SHA-256, and compares it to `red_sha256`. The verifier prints only entry IDs and PASS/BLOCKED, never evidence content. Hash and retain the verifier's own output.

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_subaccount_baseline_v2_governance.py::test_recovered_history_tuple_is_exact \
  tests/test_subaccount_baseline_v2_governance.py::test_failure_manifest_is_frozen_and_complete
git add tests/test_subaccount_baseline_v2_governance.py \
  docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json \
  docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt \
  docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json
git commit -m "test(governance): freeze baseline v2 failure scope"
~~~

Expected: selected tests pass. `test_failure_manifest_is_exit_ready` remains RED while either cross-repository entry is `STOP_FOR_AMENDMENT`.

- [ ] **Step 7: Anchor immutable manifest fields to the introducing Git object**

Record the full SHA of the commit just created. Before any correction, add `MANIFEST_INTRODUCING_COMMIT = "<full-sha>"` to the governance test. Load the original manifest and marker with `git show <full-sha>:<path>`. Define the only mutable entry fields as `disposition`, `resolution`, `green_exit_status`, `green_evidence_path`, and `green_sha256`. Assert canonical equality between the introducing commit and current manifest for every other byte of logical data: `schema_version`, `frozen`, the complete baseline tuple, `evidence_run_id`, safe-node digest, AST/call-graph inventory path and digest, entry order, IDs, commands, predicates, affected/allowed paths, RED statuses/paths/digests, and contract digests. Also recompute the current safe-node file digest and require it to equal the anchored manifest value, require the exact basename-only AST evidence object to match its anchored digest, and require the marker bytes to match the introducing commit exactly. This Git object—not a digest stored beside mutable data—is the external frozen anchor.

Run the new test RED before inserting the full SHA, then GREEN afterward, and commit only the test:

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_subaccount_baseline_v2_governance.py::test_manifest_contract_matches_introducing_commit
git add tests/test_subaccount_baseline_v2_governance.py
git commit -m "test(governance): anchor frozen baseline scope"
~~~

All later manifest transitions may change only the five named mutable fields. The anchored immutable projection and evidence/file digest checks must pass before and after every transition.

### Task 3: Route the baseline PR and a future separately authorized merge push through static-only CI

**Files:**

- Modify: `.github/workflows/ci.yml`
- Modify: `tests/test_subaccount_baseline_v2_governance.py`
- Modify: `docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json`
- Preserve byte-for-byte: `docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json`

- [ ] **Step 1: Keep the existing required-check names and classify exactly two static-only events**

Retain all three existing check names. Add one independent `baseline-route` job named `Classify baseline v2 CI route`. Before checkout, it runs a standard-library/free-space preflight against `$HOME`, `$RUNNER_TEMP`, and the workspace parent with a conservative 2 GiB full-history-checkout peak and a 10 GiB projected-free floor. Only then does checkout run with `fetch-depth: 0`. Its fail-closed classifier step has `id: classify`, and the job exposes `static_route: ${{ steps.classify.outputs.static_route }}`. The classifier has three outcomes: `true` for a fully proven baseline event, `false` for a fully proven ordinary event, and a nonzero job failure for an intended/candidate baseline event whose proof is incomplete or contradictory. A failed classifier causes its dependent jobs to be skipped and the required check to fail; it must never fall through to the heavy route.

It outputs `true` only for either:

1. a pull request to `main` whose exact head ref is `codex/subaccount-baseline-v2`, whose head repository is the current repository rather than a fork, whose checked-out Git history contains `146c6c048b7421b447c8a4334f07460983d8c467` as an ancestor, and whose marker file is exact; or
2. a push to `refs/heads/main` with present, non-zero `before` and `after` SHAs where `before` is an ancestor of `after`, both `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6` and `146c6c048b7421b447c8a4334f07460983d8c467` are ancestors of `after`, and `git diff --diff-filter=A "$before" "$after" -- docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json` proves that exact path was added by this push and the added file is exact.

The classifier must use Python standard-library JSON parsing, reject unknown/missing fields, and require the exact values already committed by Task 2:

~~~json
{
  "deployed_parent": "4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6",
  "design_commit": "146c6c048b7421b447c8a4334f07460983d8c467",
  "lineage": "codex/subaccount-baseline-v2",
  "runtime_authority": false,
  "schema_version": 1,
  "static_route_on_first_main_push_adding_this_file": true
}
~~~

It outputs `false` only for a conclusively non-candidate event: another PR head, a non-`main` push, or a later ancestry-preserving `main` push that does not change the marker. It exits nonzero for an exact-name baseline PR from a fork or with replaced/unrelated history, absent deployed/design ancestry, a missing/malformed/altered marker, or missing Git history. On `main`, it exits nonzero for non-ancestor or missing/all-zero endpoints, any marker change other than its one exact first addition, an added marker with wrong bytes or ancestry, or any classifier error. Marker existence without a change on a later valid `main` push is ordinary and selects the heavy route. No ambiguous state may output either route.

Make `lint` depend on `baseline-route`. Make both `test` and `accounting-contract` depend on `baseline-route` in addition to `lint`. Set this job environment in all three consumers from the immutable output:

~~~yaml
env:
  NTV3_BASELINE_STATIC_ROUTE: ${{ needs.baseline-route.outputs.static_route }}
~~~

Do not use `GITHUB_ENV` to transfer the route decision across jobs; it is job-local. In each consumer, put a static-route headroom preflight **before checkout**, covering that job's own `$HOME`, `$RUNNER_TEMP`, and workspace filesystem with a conservative 2 GiB checkout-plus-step peak and the 10 GiB projected-free floor. In `lint`, put the heavy inverse condition on only `shellcheck (advisory)` so its `apt-get` storage/network mutation is unreachable on the baseline route; `bash -n every shell script` and `docker compose config validation` remain the required static lint contract.

In `test`, put this condition on the existing `Install pytest` and `Run static-only migration tests` steps. In `accounting-contract`, put it on the existing general dependency, Playwright, source/schema reuse, phase1, and phase2 steps:

~~~yaml
if: ${{ env.NTV3_BASELINE_STATIC_ROUTE != 'true' }}
~~~

Preserve every existing non-baseline command byte-for-byte. Each of `test` and `accounting-contract` installs the exact binary-only dependencies below because Actions jobs do not share Python environments:

~~~yaml
      - name: Install baseline v2 binary-only test dependencies
        if: ${{ env.NTV3_BASELINE_STATIC_ROUTE == 'true' }}
        run: |
          python3 -m pip install --only-binary=:all: \
            pytest==9.0.2 PyYAML==6.0.3
          python3 -m pip check
~~~

Do not upgrade pip, install `pytest-timeout`, install `nui/manager/requirements.txt`, or name any direct dependency outside that exact pair on this route. Transitive dependencies must also resolve as binaries or installation fails. Record the resolved package set after `pip check`.

In `test`, add a run-specific mode-`0700` pytest root and a `Baseline v2 static migration contract` step with the exact existing migration file list, but invoke it as:

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider \
  --basetemp "$PYTEST_BASETEMP" -q \
  tests/test_a1_no_v2_paths.py \
  tests/test_s1_strategy_plugin_layout.py \
  tests/test_b2_health_monitor.py \
  tests/test_b3_s2_build_anywhere.py \
  tests/test_b4_docker_socket_proxy.py \
  tests/test_portability_fresh_clone.py \
  tests/test_a6_a7_endpoints_ports.py \
  tests/test_c_migrate_v2_data.py \
  tests/test_l_release_pipeline.py \
  tests/test_e_ops_scripts.py \
  tests/test_h_schema_rollbacks.py \
  tests/test_i_installer_and_docs.py \
  tests/test_nt004_no_v1_imports.py
~~~

In `accounting-contract`, add:

~~~yaml
      - name: Prepare baseline v2 secure pytest root
        if: ${{ env.NTV3_BASELINE_STATIC_ROUTE == 'true' }}
        shell: bash
        run: |
          set -euo pipefail
          secure_root="${HOME}/.cache/ntv3-baseline-pytest/${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
          install -d -m 0700 "$secure_root"
          printf 'PYTEST_BASETEMP=%s\n' "$secure_root" >> "$GITHUB_ENV"

      - name: Baseline v2 static accounting contract
        if: ${{ env.NTV3_BASELINE_STATIC_ROUTE == 'true' }}
        shell: bash
        run: |
          set -euo pipefail
          mapfile -t safe_nodeids < \
            docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt
          PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider \
            --basetemp "$PYTEST_BASETEMP" -q \
            "${safe_nodeids[@]}" \
            tests/accounting/test_binance_income_identity_evidence.py \
            tests/test_subaccount_baseline_v2_governance.py
~~~

Never pass the whole `tests/accounting/test_release_lane.py` path to pytest. Do not install Playwright on the static route. Preserve `always()` for heavy-route artifact retention with this exact condition:

~~~yaml
if: ${{ always() && env.NTV3_BASELINE_STATIC_ROUTE != 'true' }}
~~~

The source/schema reuse step is excluded on exactly the two proven baseline events because its current command lacks cache and secure-temp controls. Its three selected node IDs are required in the safe-node allowlist and run inside the guarded static step. Both original migration steps and accounting heavy steps remain unchanged for every other PR and push, including every later `main` push.

Extend the governance tests to parse the singleton classifier and all three consuming jobs by exact name. Assert pre-checkout storage ordering in every job, output/dependency/environment wiring, the baseline-route exclusion of advisory `apt-get`, all inverse/static conditions, artifact `always()` conjunction, per-job exact binary-only pins/no pip upgrade/no manager requirements, per-filesystem storage predicates, run-specific secure temp/cache flags, and absence of prohibited commands. Require both static pytest commands to use `python3`, `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`, and `--basetemp`; no baseline-routed step may use bare `pip`, bare `pytest`, or `python`. Exercise the classifier as a pure three-outcome function: return static only for the exact internal PR and first marker-adding, ancestry-preserving `main` push; return ordinary only for clearly unrelated events and later unchanged-marker `main` pushes; raise/block for a fork using the reserved head name, missing deployed/design ancestry, rewritten/non-ancestor endpoints, marker modification/deletion/bad addition, missing/all-zero required endpoints, shallow/missing history on a candidate event, malformed/unknown marker fields, altered marker bytes, and classifier errors. Assert a blocked classifier cannot start any consumer. Assert the safe-node file is sorted and unique; every node exists; `test_ntcore_wheel_builder_isolates_parallel_exports` and every phase execution node are absent; the three source/schema nodes are present; and the AST/process classifier rejects every build/wheel/container/runtime entry point plus every unprovable dynamic process invocation.

- [ ] **Step 2: Run the no-build route contract**

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_subaccount_baseline_v2_governance.py::test_baseline_pr_and_first_main_push_routes_are_static_only
~~~

Expected: PASS.

- [ ] **Step 3: Verify workflow syntax without executing it**

~~~bash
python3 - <<'PY'
from pathlib import Path
import yaml
data = yaml.safe_load(Path('.github/workflows/ci.yml').read_text())
assert isinstance(data, dict)
assert 'jobs' in data
assert 'accounting-contract' in data['jobs']
print('workflow_yaml=PASS')
PY
~~~

Expected: `workflow_yaml=PASS`. Do not run Docker, Actions locally, Playwright, npm, or either accounting release mode.

- [ ] **Step 4: Transition `CI-SAFE-001` and commit**

Set only its mutable fields to `CORRECTED`, bind the focused GREEN and static-classifier evidence, leave its immutable projection unchanged, and rerun the introducing-commit anchor test.

~~~bash
git add .github/workflows/ci.yml tests/test_subaccount_baseline_v2_governance.py \
  docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json
git commit -m "ci(governance): add static baseline qualification route"
~~~

### Task 4: Correct the three repository-local migration-suite contracts

**Files:**

- Modify: `tests/test_s1_strategy_plugin_layout.py`
- Modify: `tests/test_b3_s2_build_anywhere.py`
- Modify: `README.md`
- Modify: `docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json`

- [ ] **Step 1: Correct the exact platform-service set**

Add only beside `accounting-coordinator`:

~~~python
        "spot-accounting-coordinator",  # Spot pool observer; platform service
~~~

This is an exact enumeration update, not a wildcard or relaxed classifier.

- [ ] **Step 2: Run focused GREEN**

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_s1_strategy_plugin_layout.py::test_compose_has_no_strategy_services
~~~

Expected: PASS.

- [ ] **Step 3: Replace the stale Dockerfile spelling assertion**

Replace only the obsolete assertion in `test_s2_runner_defaults_to_local_nt_core_build`:

~~~python
    local_stage = df.split("FROM nt-core-base AS nt-core-local", 1)[1].split(
        "FROM nt-core-base AS nt-core-release-wheel", 1
    )[0]
    assert "requirements-ntcore-build.lock" in local_stage
    assert "python -m pip install --no-cache-dir --require-hashes" in local_stage
    assert "python -m pip install --no-cache-dir --no-deps --no-build-isolation" in local_stage
    assert "/build/nautilus_core" in local_stage
    assert "python -m pip install --no-cache-dir --only-binary=:all: --require-hashes" in local_stage
    assert "requirements-runtime.lock" in local_stage
~~~

Do not edit `runner/Dockerfile` and do not execute a build.

- [ ] **Step 4: Run focused GREEN**

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_b3_s2_build_anywhere.py::test_s2_runner_defaults_to_local_nt_core_build
~~~

Expected: PASS.

- [ ] **Step 5: Add explicit README links**

Extend the documentation table with direct links for every filename reported by the focused RED, including the accounting design/phase plans, four accounting runbooks, existing startup handoff, and this canonical baseline-v2 document. Do not exempt active documents or weaken `test_every_committed_doc_referenced_in_readme`.

- [ ] **Step 6: Run focused and full static migration GREEN**

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_i_installer_and_docs.py::test_every_committed_doc_referenced_in_readme
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_a1_no_v2_paths.py \
  tests/test_s1_strategy_plugin_layout.py \
  tests/test_b2_health_monitor.py \
  tests/test_b3_s2_build_anywhere.py \
  tests/test_b4_docker_socket_proxy.py \
  tests/test_portability_fresh_clone.py \
  tests/test_a6_a7_endpoints_ports.py \
  tests/test_c_migrate_v2_data.py \
  tests/test_l_release_pipeline.py \
  tests/test_e_ops_scripts.py \
  tests/test_h_schema_rollbacks.py \
  tests/test_i_installer_and_docs.py \
  tests/test_nt004_no_v1_imports.py
~~~

Expected: PASS except existing environment-dependent skips. `docker compose config` may run; no build, pull, start, stop, or removal may occur.

- [ ] **Step 7: Transition and commit the three matching manifest entries**

Set `CI-MIG-001`, `CI-MIG-002`, and `CI-MIG-003` to `CORRECTED` with GREEN evidence digests.

~~~bash
git add tests/test_s1_strategy_plugin_layout.py \
  tests/test_b3_s2_build_anywhere.py README.md \
  docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json
git commit -m "test(portability): align deployed baseline contracts"
~~~

### Task 5: Prove secure hosted-test-root provisioning

**Files:**

- Modify if needed: `.github/workflows/ci.yml`
- Modify: `tests/test_subaccount_baseline_v2_governance.py`
- Modify: `docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json`

- [ ] **Step 1: Revalidate the retained Task-1 secure pytest root**

Resolve `NTV3_BASELINE_SECURE_PYTEST_ROOT`, rerun the Task-1 multi-filesystem
storage gate with a conservative pytest peak, and verify the root is the absolute,
non-symlink, current-user-owned mode-`0700` directory created in Task 1. Never replace
it with `/tmp`, a world-writable ancestor, or a newly chosen unrecorded path.

- [ ] **Step 2: Run the full evidence-path suite**

~~~bash
set -euo pipefail
SECURE_PYTEST_ROOT="${NTV3_BASELINE_SECURE_PYTEST_ROOT:?export the Task-1 secure pytest root}"
[[ "$SECURE_PYTEST_ROOT" = /* && -d "$SECURE_PYTEST_ROOT" && ! -L "$SECURE_PYTEST_ROOT" ]]
[[ "$(stat -c '%u:%a' "$SECURE_PYTEST_ROOT")" = "$(id -u):700" ]]
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider \
  --basetemp "$SECURE_PYTEST_ROOT" -q \
  tests/accounting/test_binance_income_identity_evidence.py
~~~

Expected: PASS. The production validator remains unchanged. If a failure remains, preserve it and change only the hosted-path provisioning cause.

- [ ] **Step 3: Verify permissions and transition the manifest**

Use `stat` to prove current-user ownership and mode `0700`. Set `CI-ACC-001` to `CORRECTED`, binding local GREEN and workflow-diff evidence hashes.

- [ ] **Step 4: Commit**

~~~bash
git add .github/workflows/ci.yml tests/test_subaccount_baseline_v2_governance.py \
  docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json
git commit -m "ci(security): provision private accounting test paths"
~~~

### Task 6: Stop at the private companion-repository authority gate

**Files:**

- Potentially modify after authorization: `.github/workflows/ci.yml`
- Potentially modify after authorization: `tests/accounting/test_release_lane.py`
- Modify after resolution: the failure manifest

- [ ] **Step 1: Recheck remote availability without mutation**

~~~bash
gh repo view neelmusic11/Nautilus_Strategies \
  --json nameWithOwner,visibility,defaultBranchRef,url
git ls-remote https://github.com/neelmusic11/Nautilus_Strategies.git \
  refs/heads/codex/binance-accounting-phase4-integration \
  refs/heads/codex/task47-entry-intent-settlement
gh pr list --repo neelmusic11/Nautilus_Strategies --state all \
  --json number,state,isDraft,headRefName,headRefOid,baseRefName,url
~~~

Expected from plan-writing evidence: private repository and both required branch lookups absent.

- [ ] **Step 2: Stop and request the minimum decision**

Do not copy strategy sources into NT-V3, skip tests, use local paths, make the private repo public, create a PAT, push companion branches, or edit companion history without explicit authorization.

Request one decision:

1. authorize a clean companion baseline branch containing the exact required strategy sources, push it without force, and provide a repository-scoped read mechanism for NT-V3 Actions; or
2. approve a design amendment replacing live companion checkout assertions with a reviewed, content-addressed fixture/evidence contract.

Option 1 is recommended because it preserves executable cross-repository verification.

- [ ] **Step 3: After authorization, write RED portability tests**

Require `STRATEGIES_REPO` and `STRATEGIES_COMMIT`, reject missing/mismatched/dirty revisions, and contain no `/home/neelesh` or `.config/superpowers/worktrees` token. The test fails until CI checks out the exact authorized commit.

- [ ] **Step 4: Provision the exact read-only checkout in CI**

Remeasure the companion checkout parent filesystem and include a conservative clone peak first. Use `actions/checkout@v4` with `repository: neelmusic11/Nautilus_Strategies`, exact full commit in `ref`, relative `path`, `persist-credentials: false`, and only the approved read credential. Export `STRATEGIES_REPO` and `STRATEGIES_COMMIT`. Never select a moving branch or local path.

- [ ] **Step 5: Replace hard-coded paths with the declared fixture**

In `tests/accounting/test_release_lane.py`, resolve from `STRATEGIES_REPO`, assert exact `HEAD == STRATEGIES_COMMIT`, assert clean state, then perform existing hash/identity assertions. Missing inputs fail loudly; they never skip.

- [ ] **Step 6: Run focused GREEN and commit**

~~~bash
set -euo pipefail
STRATEGIES_REPO="${NTV3_AUTHORIZED_STRATEGIES_REPO:?set the authorized clean checkout}"
STRATEGIES_COMMIT="${NTV3_AUTHORIZED_STRATEGIES_COMMIT:?set the authorized full SHA}"
[[ "$STRATEGIES_REPO" = /* && -e "$STRATEGIES_REPO/.git" ]]
[[ "$STRATEGIES_COMMIT" =~ ^[0-9a-f]{40}$ ]]
[[ "$(git -C "$STRATEGIES_REPO" rev-parse --is-inside-work-tree)" = true ]]
[[ "$(git -C "$STRATEGIES_REPO" rev-parse HEAD)" = "$STRATEGIES_COMMIT" ]]
[[ -z "$(git -C "$STRATEGIES_REPO" status --porcelain=v1)" ]]
PYTHONDONTWRITEBYTECODE=1 STRATEGIES_REPO="$STRATEGIES_REPO" \
  STRATEGIES_COMMIT="$STRATEGIES_COMMIT" \
  python3 -m pytest -p no:cacheprovider -q \
  tests/accounting/test_release_lane.py::test_phase4_task44_manifest_records_every_changed_source \
  tests/accounting/test_release_lane.py::test_phase4_task44_checkpoint_accepts_final_source_manifests \
  tests/accounting/test_release_lane.py::test_task47_demo_reset_packet_binds_six_strategy_identities_and_overlays \
  tests/accounting/test_release_lane.py::test_task47_futures_ceiling_matches_reviewed_regime_sources
~~~

Expected: PASS. Transition both cross-repository entries to `CORRECTED`.

~~~bash
git add .github/workflows/ci.yml tests/accounting/test_release_lane.py \
  docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json
git commit -m "test(portability): pin companion strategy contracts"
~~~

## Chunk 2: Final Static Validation, Review, and Draft PR

### Task 7: Run accepted static GREEN and adversarial gates

**Files:**

- Modify: startup records and failure manifest only

- [ ] **Step 1: Confirm the manifest is exit-ready**

~~~bash
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  tests/test_subaccount_baseline_v2_governance.py::test_failure_manifest_is_exit_ready
~~~

Expected: PASS. If either cross-repository entry remains `STOP_FOR_AMENDMENT`, stop.

- [ ] **Step 2: Run all accepted static categories**

Run the Task-4 migration command, then:

~~~bash
set -euo pipefail
SECURE_PYTEST_ROOT="${NTV3_BASELINE_SECURE_PYTEST_ROOT:?export the Task-1 secure pytest root}"
[[ "$SECURE_PYTEST_ROOT" = /* && -d "$SECURE_PYTEST_ROOT" && ! -L "$SECURE_PYTEST_ROOT" ]]
[[ "$(stat -c '%u:%a' "$SECURE_PYTEST_ROOT")" = "$(id -u):700" ]]
mapfile -t safe_nodeids < \
  docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider \
  --basetemp "$SECURE_PYTEST_ROOT" -q \
  "${safe_nodeids[@]}" \
  tests/accounting/test_binance_income_identity_evidence.py \
  tests/test_subaccount_baseline_v2_governance.py
~~~

Expected: PASS with no Docker build/run, Playwright, npm, wheel, release-lane, runtime, or venue command.

- [ ] **Step 3: Run Bash, lint, syntax, scope, secret, and immutable-source checks**

~~~bash
set -o pipefail
for file in scripts/*.sh installer/*.sh; do bash -n "$file"; done
ruff check --no-cache tests/test_subaccount_baseline_v2_governance.py \
  tests/test_s1_strategy_plugin_layout.py tests/test_b3_s2_build_anywhere.py \
  tests/accounting/test_release_lane.py
python3 - <<'PY'
import ast
from pathlib import Path
for name in (
    'tests/test_subaccount_baseline_v2_governance.py',
    'tests/test_s1_strategy_plugin_layout.py',
    'tests/test_b3_s2_build_anywhere.py',
    'tests/accounting/test_release_lane.py',
):
    ast.parse(Path(name).read_text(encoding='utf-8'), filename=name)
print('syntax=PASS')
PY
git diff --check 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6...HEAD
git diff --exit-code 4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6...HEAD -- \
  docker-compose.yml runner/Dockerfile ops nui nautilus_core alembic postgres
~~~

Compare the final changed-path set to the exact locked map; a subset or superset fails:

~~~bash
python3 - <<'PY'
import subprocess

anchor = "4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6"
expected = {
    ".github/workflows/ci.yml",
    "README.md",
    "docs/superpowers/plans/2026-11-22-subaccount-baseline-v2-qualification.md",
    "docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt",
    "docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json",
    "docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json",
    "docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md",
    "docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md",
    "docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md",
    "tests/accounting/test_release_lane.py",
    "tests/test_b3_s2_build_anywhere.py",
    "tests/test_s1_strategy_plugin_layout.py",
    "tests/test_subaccount_baseline_v2_governance.py",
}
actual = set(subprocess.run(
    ["git", "diff", "--name-only", f"{anchor}...HEAD"],
    check=True, capture_output=True, text=True,
).stdout.splitlines())
assert actual == expected, {"missing": sorted(expected - actual), "extra": sorted(actual - expected)}
print("locked_path_set=PASS")
PY
~~~

Run this no-echo scanner over every changed tracked file and every candidate evidence object before acceptance. It prints only the path and safe pattern ID on failure, never the matching line or value:

~~~bash
python3 - <<'PY'
import json
import re
import subprocess
from pathlib import Path

patterns = {
    "private_key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "aws_access_key": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "github_token": re.compile(rb"\b(?:ghp|github_pat)_[A-Za-z0-9_]{30,}\b"),
    "slack_token": re.compile(rb"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
}
anchor = "4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6"
names = subprocess.run(
    ["git", "diff", "--name-only", "-z", f"{anchor}...HEAD"],
    check=True, capture_output=True,
).stdout.split(b"\0")
git_common = Path(subprocess.run(
    ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
    check=True, capture_output=True, text=True,
).stdout.strip()).resolve()
manifest = json.loads(Path(
    "docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json"
).read_text(encoding="utf-8"))
evidence_root = (
    git_common / "baseline-v2-evidence" / manifest["evidence_run_id"]
).resolve()
assert evidence_root.parent.parent == git_common
candidates = [Path(name.decode()) for name in names if name]
candidates.extend(path for path in sorted(evidence_root.iterdir()) if path.is_file())
blocked = False
for path in candidates:
    payload = path.read_bytes()
    for pattern_id, pattern in patterns.items():
        if pattern.search(payload):
            print(f"secret_scan=BLOCKED path={path} pattern={pattern_id}")
            blocked = True
if blocked:
    raise SystemExit(1)
print("secret_scan=PASS")
PY
~~~

Run this exact operator-path guard over implementation/workflow/startup candidates, not this canonical document, which describes the rejected legacy path:

~~~bash
if rg -n '/home/neelesh|\.config/superpowers/worktrees' \
  .github/workflows/ci.yml \
  tests/accounting/test_release_lane.py \
  tests/test_subaccount_baseline_v2_governance.py \
  docs/superpowers/startup/subaccount-baseline-v2; then
  echo 'operator_path_scan=BLOCKED'
  exit 1
else
  echo 'operator_path_scan=PASS'
fi
~~~

Recompute the immutable-migration inventory and require its digest to equal the startup-bound value. Independently hash and retain the no-echo secret-scan output.

Finally, rerun the local evidence verifier over **both** RED and GREEN fields for every manifest entry. For each `red_evidence_path`/`red_sha256` and `green_evidence_path`/`green_sha256` pair, it must resolve a basename beneath the same `0700` run root, reject traversal, require a regular `0600` file, recompute SHA-256 from the file, and compare the digest. Rerun `test_manifest_contract_matches_introducing_commit` in the same gate. The verifier prints only entry ID, evidence color, and PASS/BLOCKED. Expected: all checks exit 0; no check treats `rg` status 1 as a failure when no match is the expected result.

- [ ] **Step 4: Prove prohibited modes were not invoked**

Bind this assertion to the exact accepted command inventory:

~~~text
build=false
container=false
wheel=false
release_mode=false
accounting_compatibility_mode=false
core_wheel_mode=false
runtime=false
venue=false
trading=false
deployment=false
~~~

A missing command record is not proof.

- [ ] **Step 5: Obtain sequential read-only reviews**

First review: architecture/spec compliance, history boundaries, companion authority, and no PLAN-T00 leakage. Second review: code/test/safety, CI expression, no weakened validator, scope-manifest completeness, and no runtime/build reachability. Reviewers return proposed deltas and never edit files.

- [ ] **Step 6: Record and commit the final local checkpoint**

Update startup records with commands/statuses, evidence hashes, storage, residuals, review verdicts, rollback boundary, and `PR: PENDING`.

~~~bash
git add docs/superpowers/startup/subaccount-baseline-v2
git commit -m "docs(governance): qualify baseline v2 static gates"
~~~

### Task 8: Push safely and open one draft PR

**Files:**

- Modify after PR creation: `PROJECT_STARTUP_RECORD.md` only

- [ ] **Step 1: Remeasure storage and verify clean history**

Require at least 10 GiB projected free space, empty porcelain status, and the expected commit chain. Resolve remote state idempotently: if the v2 branch is absent, it may be created; if present, require its tip to be equal to or an ancestor of the reviewed local tip and reject divergence or unrelated history. Resolve PR state similarly: reuse one matching open draft PR with base `main` and head `codex/subaccount-baseline-v2`; reject a duplicate, a non-draft PR, any base/head mismatch, or a closed/merged v2 PR unless the user explicitly authorizes a new PR after reviewing that history.

- [ ] **Step 2: Push without force**

~~~bash
git push -u origin codex/subaccount-baseline-v2
~~~

Expected on first execution: branch created. On a safe resumed execution: a normal non-force fast-forward or `Everything up-to-date`. There is no `main` push and no workflow run because the workflow push filter does not select this branch.

- [ ] **Step 3: Open one draft PR after all local exit gates and companion gates resolve**

Base `main`; head `codex/subaccount-baseline-v2`. Separate recovered history `82c903c..4c4a7fd` from qualification corrections `4c4a7fd..HEAD`. Include exact evidence/manifest hashes, static-only proof, no runtime/build/container/venue/trading action, and confirmation PLAN-T00 has not started.

Do not open the PR while `test_failure_manifest_is_exit_ready` or any local gate fails. Hosted PR checks cannot exist before the PR; they are required in the next step. Do not mark the PR ready or merge it.

- [ ] **Step 4: Observe the initial pushed-head checks without retrying unchanged failures**

Require `Classify baseline v2 CI route`, `Lint scripts + compose`, `Migration test suite`, and the static-routed `Accounting release contract` to pass. Preserve exact failed logs; amend only the frozen cause. Never enable heavy release modes to make the baseline route pass.

- [ ] **Step 5: Write exactly one bounded metadata checkpoint**

Fill prior `PENDING` PR number/URL, initial remote head SHA, and the initial head's check URLs/statuses. Commit this metadata-only change once. Do not recursively record that checkpoint's own resulting SHA. Push once without force.

- [ ] **Step 6: Observe the final metadata-head checks**

Wait for the same four required checks to pass on the final metadata commit. Do not write a second metadata checkpoint; report the final head SHA and final check URLs/statuses in the completion report. Any failure follows the preserve-diagnose-material-change rule and cannot be retried unchanged.

## Completion boundary

This plan ends with a green draft baseline PR. It does not authorize merge. When merge is separately authorized, the selected merge method must preserve `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6` and `146c6c048b7421b447c8a4334f07460983d8c467` as ancestors of the resulting `main` commit; squash, rebase, history rewriting, and force-push are prohibited. The first `main` push adding the immutable marker must select the same static-only migration and accounting routes, and all four required checks must pass on the exact merged `main` SHA. Any lost ancestry, heavy-step reachability, missing/changed marker, ambiguous push range, or classifier failure blocks Phase A completion rather than authorizing a retry or build. Phase B architecture-authority reconstruction may start only after that merged-main verification is recorded.

Architecture-authority reconstruction and PLAN-T00 remain separate later branches. PLAN-T01 and all runtime/deployment work remain disabled.

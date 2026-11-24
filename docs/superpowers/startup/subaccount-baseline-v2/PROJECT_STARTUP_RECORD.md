# Subaccount Baseline V2 Project Startup Record

## Startup classification

- gate_mode: hard-gate
- project_type: existing critical trading-system baseline recovery
- risk_level: critical
- current_task: baseline-v2 qualification only; PLAN-T00 disabled
- implementation_allowed: repository-local static corrections only
- runtime_allowed: no
- build_container_wheel_release_allowed: no
- current_supported_cadence: unchanged; not requalified by this work
- consumer_required_cadence: none; this phase is static qualification
- canonical_source: exact Git lineage and deployed-source anchor

## Authority and history

- exact_main_commit/tree: `82c903c940788573a5a4fbfd79d31b1a532bffe2` / `ef639624f19466d796faf17327d0e8162ef1d032`
- exact_deployed_anchor_commit/tree: `4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6` / `8e30117f9974fb59b35c587cd131dcca64252c17`
- exact_canonical_recovery_origin/pre_record_checkpoint: `146c6c048b7421b447c8a4334f07460983d8c467` / `d2cf627b2f41fe4e00b97ced296740d1be0aa6c9`
- pre_record_checkpoint_tree: `efd4520e9b4c09986f8326d7ffba3ab048fceba7`
- exact_authority_source_commit/tree: `ca2a23eac96e66adbf5e2dd217cc67fbf1baa810` / `d82479db28737ed32113595b6d8ba54d4c266e2b`
- authority_lock_schema: `9`
- authority_lock_transition_commit: `4449b11dbb291c8758816267461891d0367f53f8`
- authority_lock_sha256: `sha256:6dccd9504349c1f46438b6d4b61118c7a0dd428d87fd2c1e7d5c159cd134fd18`
- authority_lock_blob: `8b5ced012737fe06a159f480edf17b41f341f6d9`
- schema_v7_predecessor_commit/blob/sha256: `f4843727d276e24e53a2688a3932a527f9ae1d13` / `bb0e8b46fb1d62832ac645b0c2718fc74c550d8b` / `sha256:475d2e64c48ec60441369df0ffeca4a92644fd9d2768bac743bf2e3cca72465c`
- amendment_design_path/sha256/blob: `docs/superpowers/specs/2026-11-23-subaccount-baseline-v2-governance-amendment-design.md` / `sha256:d130f8c2d568a66e1a0767778625637e1cdbdb88537416c088d469fc294553c7` / `2d1ac9f975d955d48e11ea45ecc09d69932ca237`
- canonical_plan_path/sha256/blob: `docs/superpowers/plans/2026-11-22-subaccount-baseline-v2-qualification.md` / `sha256:af501c02186ac94fba52e54510749c169d4512e599d08a05f4943ae129d06281` / `592def0b5b7e7d26fb39cd4918d84a20f8794194`
- final_changed_paths_sha256: `sha256:989952a882c6a5463dc27bdbf5b66e458ee243f88c27243639a36a0f681ac3fe`
- companion_authority_ref: `refs/heads/codex/baseline-v2-s99-remediation`
- companion_authority_commit/tree: `6459d02e87c91940a77d3e11556e36595e1b28d8` / `2ce59d12ecb54960e3cfef664e4eaab9933386b0`
- rejected_schema_v7_companion_commit/tree: `f1134fd041cf020e49cd81ea6ce22e0c68fe718c` / `192e980de03b4aa038c7fc2499653e4cbde845fc`; retained in history, not operational
- exact_old_branch_tip/tree: `964fa955bed25995c0f820ac4dfae73fdf0ad632` / `b9a3bafc1aa16366ebd92eb94c277a83984343b2`
- exact_main_to_deployed_merge_base: `82c903c940788573a5a4fbfd79d31b1a532bffe2`
- old_pr_149: CLOSED; branch preserved; non-authoritative

The recovered range is exactly 220 commits from GitHub `main` to the deployed anchor.
The superseded architecture branch contains 56 additional commits that are excluded
from this lineage. The baseline-v2 remote branch and pull request were absent at
startup. The companion remediation ref now resolves remotely to the exact schema-v8
companion commit.

## GitHub capability and pending metadata

- github_enforcement: ENFORCEMENT_UNAVAILABLE
- branch_protection_api_status: HTTP 403
- repository_rulesets_api_status: HTTP 403
- governance_required_checks_server_enforced: false
- allowed_merge_methods: merge=true, rebase=true, squash=true
- merge_authorized: no
- main_push_authorized: no
- draft_pr_number/url: `150` / `https://github.com/neelmusic11/Nautilus_Trader_V3/pull/150`
- initial_remote_head: `ac3ee9c4de6a47d4540d5711beed65551a70d8fc`
- initial_governance_check_urls/statuses:
  - `Classify baseline v2 CI route`: FAILURE, `https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/45237614464/job/137913415021`
  - `Lint scripts + compose`: FAILURE, `https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/45237614464/job/137913533580`
  - `Migration test suite`: FAILURE, `https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/45237614464/job/137913592062`
  - `Accounting release contract`: FAILURE, `https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/45237614464/job/137913592045`

The draft qualification pull request may be created only after all local and companion
gates pass. No merge, ready-for-review transition, repository-setting change, or
`main` push is authorized by this record.

## Hosted qualification chronology

- hosted_classifier_failure_head/tree: `ac3ee9c4de6a47d4540d5711beed65551a70d8fc` / `795299581770b597e7c6ebc76fe5fe78263a8463`
- hosted_classifier_failure_run/job/evidence_file/sha256: `45237614464` / `137913415021` / `initial-pr-checks-failure-sanitized.txt` / `sha256:08ef8e15453b631020591686f7304412d718db30aa148bcbb1fa069658cc5ca2`
- hosted_accounting_failure_head/tree: `60234010c58412d6820bdb97a082f17d79a60aec` / `adb663f00fe9e7d9b8c09dfc1cc8c0ee3933cdf7`
- hosted_accounting_failure_run/job/evidence_file/sha256: `45238992163` / `137918502650` / `initial-pr-accounting-dependency-failure-sanitized.txt` / `sha256:397f1461c83a4e88f3d8e5142bd44403fa906c67b32706cde67ae124e7109e56`
- pre_metadata_amended_head/tree: `3357ca0b6bbde7a59a340df9499d0198cdc2922b` / `5538647e08e0c649812da06e19541295947434db`
- amended_workflow_run/url: `45315909954` / `https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/45315909954`
- amended_workflow_jobs:
  - `138182576461`, `Classify baseline v2 CI route`, SUCCESS, `https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/45315909954/job/138182576461`
  - `138182654303`, `Lint scripts + compose`, SUCCESS, `https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/45315909954/job/138182654303`
  - `138182721105`, `Migration test suite`, SUCCESS, `https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/45315909954/job/138182721105`
  - `138182721034`, `Accounting release contract`, SUCCESS, `https://github.com/neelmusic11/Nautilus_Trader_V3/actions/runs/45315909954/job/138182721034`

The first hosted head failed closed in the classifier and prevented every downstream
static route. The corrected second head passed classifier, lint, and migration checks,
then failed only because the static accounting job lacked its host-side PostgreSQL
adapter. The schema-v9 amendment corrected that hosted dependency without reopening or
rerunning the frozen Tasks 1–7. The pre-metadata amended head then passed all four
required hosted checks; the original failures remain retained above as immutable cause
records.

## Evidence

- evidence_run_id: `20261123T053022Z-fbc45ab2e81c`
- evidence_root_mode: `0700`
- evidence_file_mode: `0600`
- secure_pytest_root_mode: `0700`
- pytest_allocator_sha256: `sha256:c256696ded5f8af5128905b19346f05f8bea8bcd51a602d5255fb16d254031d8`
- recovered_range_changed_paths_sha256: `sha256:94efd0be5ef83de269c053c863dc385ef9341ba2e9cd3ae8474c2b821c545950`
- immutable_migration_inventory_sha256: `sha256:21a0ee545cbeabf13d55edb952a202c7cf6d2a46f02b2ff8d15cb99d4adce919`
- docker_image_provenance_sha256: `sha256:62f0dd811567edb8697b07b308ad7c5f9327f349b07addbb66dbba59e7043536`
- capture_index_sha256: `sha256:76ddcd3a7987f8a9cff34bebd117282fea31ac360b354612fc2cd7d7eac7daa1`
- failure_scope_manifest_sha256: `sha256:9d83fa3e70618088a8967006c8ec4df58e6f88df4695441ed0f467cfbbbcebf5`
- main_push_marker_sha256: `sha256:cb2fd250f03529c7949d656c6c213baa9f21fbb250e8cf3e61a5763d85977351`
- accounting_static_nodeids_sha256: `sha256:26f46b75768c1b82af089635481b6a7fb89c42d06b9d57bb096f55eadbbe6dfb`
- s99_review_contract_red_sha256: `sha256:fa559492b5c4899a9d95fcf1e62b0dcd8b25245c6e71db85f9cf7eefaa8f0967`
- s99_review_affected_green_sha256: `sha256:08efff54f3be5754a4d91701d1d3c8c94eef6825e0a33aa05cb088a48a80143e`
- s99_cross_repository_green_sha256: `sha256:805bfda7963db0912948be3ed0a0271e9643b96f33215d2fa725eb559b301ffb`
- schema8_pin_red/green_sha256: `sha256:47f97d2ea100c24e45c9547cf7ebf6e52238a48940b46dc1b2e49b068f0414a2` / `sha256:44e8a60966090fdcc5fa4d2284cf2ed6f04fcad9988866d16bcd97e77ece7688`
- classifier_predecessor_red/green_sha256: `sha256:87874354146b7615915db7f4ede98f11fa638c8654dddec6a41e8199180d8e17` / `sha256:b62de03f16067eddcf8b08d5b8159953ec2ed34c1efdcb745e7ae47b58b85131`
- inline_classifier_verified_green_sha256: `sha256:d305ea5b8647fcdb790c7d7cc561365f5f5cf8c03e946d3f1a9885bf521a0b3e`
- classifier-python312-red.txt_sha256: `sha256:2053ae08f9f2b522c5d5411dbe369a6fd6b792f4347ea69c1617d1d8ff75e0c1`
- classifier-python312-green.txt_sha256: `sha256:089b72988f9477a0ad50d29bb33d26eaef0def365a81b4c3d96f5197393024a9`
- classifier-python312-governance-green.txt_sha256: `sha256:d1ef95177841e8a4713ee411e6457300560aa6eddb22babcdabb7fd2ad27fda8`
- classifier-python312-static-green.txt_sha256: `sha256:d45872a19f6ccf747f0ad1da554fd6924f3951d2c5e80b3d205091a988bb6704`
- classifier-python312-inline-postcommit-green.txt_sha256: `sha256:d77780f6c8488a4280f365c0b29e2b9a7ffe04254dd4b91de63814fc97b332b5`
- final_static_green_sha256: `sha256:00e79ed0612c1d43d0a5819660512d8a6801557064c6871381e7a2bcb97eecd0`
- final_prohibited_mode_proof_sha256: `sha256:1e722fe42584ae7371a50b07bbf5e7fbbdad470b104beed4c2ef95b3df9a4f7c`
- final_records_validation_sha256: `sha256:17cfd5ac3e421aed43c631c53e78758d8adc754a88bc78f084e2e96fd4fec7be`
- image_label_boundary_or_unresolved_drift: local image labels include the deployed anchor, other revisions, and missing revisions; labels are supporting provenance only and do not prove a running filesystem or authorize deployment
- secret_scan: PASS for every accepted evidence object and changed tracked file at this checkpoint

The retained evidence root and secure pytest root are deliberate residuals. They are
never deleted automatically.

## Qualification results and reviews

- manifest_exit_gate: PASS
- accepted_migration_suite: PASS, `114 passed, 3 skipped`, exit `0`
- accepted_accounting/governance_static_suite: PASS, `107 passed`, exit `0`
- schema_v8_governance_suite: PASS, `16 passed`, exit `0`
- exact_companion_nodes: PASS, `5 passed`, exit `0`
- S99_contract_and_forwarders: PASS, `40 passed`, exit `0`
- Bash/Ruff/in-memory_syntax/diff/scope/operator/secret/immutable/evidence: PASS, exit `0`
- classifier_fixed_point_sha256: `sha256:4d602313458cfed9d45afd0f35873f809d8cfdd5c885fa90a7a993db75c37cdb`
- embedded_reserved_PR_classifier: PASS, `static_route=true`, exit `0`
- architecture/specification_review: PASS at `3357ca0b6bbde7a59a340df9499d0198cdc2922b` / tree `5538647e08e0c649812da06e19541295947434db`
- code/test/safety_review: PASS at `3357ca0b6bbde7a59a340df9499d0198cdc2922b` / tree `5538647e08e0c649812da06e19541295947434db`

The reviews first rejected lost S99 terminal-event logging, activation of a previously
unwired daily-kill config value, and a stale schema-v6 predecessor reference in the
embedded classifier. Each failure was retained as RED and corrected without weakening
a gate. Both required sequential reviews pass on the final pre-record checkpoint.

## Storage, rollback, and next action

- storage_headroom_bytes: `56286138368`
- conservative_next_operation_peak_bytes: `536870912`
- projected_free_bytes: `55749267456`
- storage_threshold_bytes: `10737418240`
- retained_evidence_kib: `848`
- retained_secure_pytest_kib: `29432`
- retained_companion_worktree_kib: `14888`
- automatic_cleanup_allowed: no
- rollback_boundary: before merge, abandon the qualification branch; after any future separately authorized merge, use an additive revert
- next_action: commit this final local checkpoint, reverify clean state/live `main`, then non-force push and open one draft baseline-v2 PR

Final false-mode proof: `accounting_compatibility_mode=false`, `build=false`,
`container=false`, `core_wheel_mode=false`, `deployment=false`, `image=false`,
`release=false`, `runtime=false`, `strategy_execution=false`, `trading=false`,
`venue_access=false`, and `wheel=false`. No migration edit occurred. PLAN-T00 and
PLAN-T01 remain unstarted.

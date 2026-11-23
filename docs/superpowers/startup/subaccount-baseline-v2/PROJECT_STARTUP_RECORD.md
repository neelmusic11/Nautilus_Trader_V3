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
- exact_canonical_recovery_origin/current_commits: `146c6c048b7421b447c8a4334f07460983d8c467` / `35c59cc46d4f3d1fec801e1a74c4fa7e5b091fa6`
- exact_authority_source_commit/tree: `ea5118b0d38b4d88254f01f9fc71691d36202779` / `a4830f7d4772d172a6e5a75868bd99d9b01c18b9`
- authority_lock_introducing_commit: `35c59cc46d4f3d1fec801e1a74c4fa7e5b091fa6`
- authority_lock_sha256: `sha256:e3bb954fca9326bf3510dd8dfebd546d6bf6f3e843437723730a6bbcbd6a505d`
- authority_lock_blob: `eda3aa77ac6b1ee41076ae8627f7db8d73d56b62`
- amendment_design_path/sha256/blob: `docs/superpowers/specs/2026-11-23-subaccount-baseline-v2-governance-amendment-design.md` / `sha256:78dda3b9f4c366900c1033829a67a098a974b513d22b3d34b62421650f100350` / `ff8b5d7d157454c088714aed867cb3f34cc959ed`
- canonical_plan_path/sha256/blob: `docs/superpowers/plans/2026-11-22-subaccount-baseline-v2-qualification.md` / `sha256:cd7a3d8124790f345e86d881fc119ade436cb4053112cba8e906471140c92f04` / `44b7fe52a1ebb4b5bbfd6e9864ab25a1328d1785`
- final_changed_paths_sha256: `sha256:0473061b25fc9f37b5be329eecf4b484de19badfe0e7102d118fb8cb7c431a92`
- exact_old_branch_tip/tree: `964fa955bed25995c0f820ac4dfae73fdf0ad632` / `b9a3bafc1aa16366ebd92eb94c277a83984343b2`
- exact_main_to_deployed_merge_base: `82c903c940788573a5a4fbfd79d31b1a532bffe2`
- old_pr_149: CLOSED; branch preserved; non-authoritative

The recovered range is exactly 220 commits from GitHub `main` to the deployed anchor.
The superseded architecture branch contains 56 additional commits that are excluded
from this lineage. The live baseline-v2 branch and pull request were absent at startup.

## GitHub capability

- github_enforcement: ENFORCEMENT_UNAVAILABLE
- branch_protection_api_status: HTTP 403
- repository_rulesets_api_status: HTTP 403
- governance_required_checks_server_enforced: false
- allowed_merge_methods: merge=true, rebase=true, squash=true
- merge_authorized: no
- main_push_authorized: no

The draft qualification pull request may be created only after all local and companion
gates pass. No merge, ready-for-review transition, repository-setting change, or
`main` push is authorized by this record.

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
- image_label_boundary_or_unresolved_drift: local image labels include the deployed anchor, other revisions, and missing revisions; labels are supporting provenance only and do not prove a running filesystem or authorize deployment
- secret_scan: PASS for every accepted evidence object at this checkpoint

The retained evidence root and secure pytest root are deliberate residuals. They are
never deleted automatically.

## Storage and next action

- storage_headroom_bytes: `59286802432`
- conservative_next_operation_peak_bytes: `536870912`
- projected_free_bytes: `58749931520`
- storage_threshold_bytes: `10737418240`
- automatic_cleanup_allowed: no
- next_action: reproduce and freeze `FAILURE_SCOPE_MANIFEST.json` before corrective edits

No build, container execution, image pull, wheel, release mode, accounting compatibility
mode, core-wheel mode, runtime, venue, trading, deployment, migration edit, or strategy
execution occurred during this startup gate.

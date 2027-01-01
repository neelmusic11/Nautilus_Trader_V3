import ast
import copy
import hashlib
import inspect
import json
import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
STARTUP = ROOT / "docs/superpowers/startup/subaccount-baseline-v2"
LOCK = STARTUP / "BASELINE_V2_AUTHORITY_LOCK.json"
MANIFEST = STARTUP / "FAILURE_SCOPE_MANIFEST.json"
SAFE_NODEIDS = STARTUP / "ACCOUNTING_STATIC_NODEIDS.txt"
MARKER = STARTUP / "BASELINE_V2_MAIN_PUSH_MARKER.json"
LOCK_PATH = LOCK.relative_to(ROOT).as_posix()
HISTORICAL_ACCOUNTING_SOURCE = "6a2e6210f2a2867bab5c28e4e0e51fa05472a7af"


class _HistoricalBlobPath:
    def __init__(self, relative_path: str) -> None:
        self.relative_path = relative_path

    def read_bytes(self) -> bytes:
        return _git_bytes(
            "show", f"{HISTORICAL_ACCOUNTING_SOURCE}:{self.relative_path}"
        )

    def __fspath__(self) -> str:
        return self.relative_path

    def __str__(self) -> str:
        return self.relative_path


CURRENT_RELEASE_LANE = ROOT / "tests/accounting/test_release_lane.py"
CURRENT_ACCOUNTING_CONFTEST = ROOT / "tests/accounting/conftest.py"
RELEASE_LANE = _HistoricalBlobPath("tests/accounting/test_release_lane.py")
ACCOUNTING_CONFTEST = _HistoricalBlobPath("tests/accounting/conftest.py")
RELEASE_LANE_SHA256 = (
    "sha256:789580fb9d892349d8e17e40b38770c6343f4718ce5c55bd8bb562add9d51fbf"
)
CURRENT_RELEASE_LANE_SHA256 = (
    "sha256:52e71d8a9d846b849a6332faab9c185fd1ed8fcdaa37c19143709f25f03b8e86"
)
FROZEN_RELEASE_LANE_SHA256 = (
    "sha256:9f3450cbfacc3b2957c3a74fe4498650bf1c6685f3b7c3470027d666487b6535"
)
FROZEN_AST_INVENTORY_SHA256 = (
    "sha256:bc2d9619d5e15ed69ae1b364caef7d79ad9d70b3fb369527c0d9639726d86554"
)
ACCOUNTING_CONFTEST_SHA256 = (
    "sha256:0c34261ca71f664f51597feb972c9d51708f7deb304992b0f3c318b988793e42"
)
CURRENT_ACCOUNTING_CONFTEST_SHA256 = (
    "sha256:3b2294be1d87dadc955b3669766c9b8ec76755409d6ad0462df0054d13df335f"
)
ACCOUNTING_CLASSIFIER_SHA256 = (
    "sha256:d298e1fad5281a5ef48015ca193f1337fc7e0835907dbe0fbb4c42db4e10322e"
)
HISTORICAL_AST_INVENTORY_SHA256 = (
    "sha256:7e5859b490eeb35100d29f039e120f83d25bdb1836726a475ef4caa185c20c30"
)
CURRENT_AST_INVENTORY_SHA256 = (
    "sha256:ec3eb1b6402d4e8ccfdd7fae62a244c077cc373f1f06522834afe0f1818b2266"
)
MANDATORY_STATIC_NODEIDS = (
    "tests/accounting/test_release_lane.py::test_designated_reuse_seams_remain_canonical",
    "tests/accounting/test_release_lane.py::test_hard_do_not_create_registry",
    "tests/accounting/test_release_lane.py::test_phase3_hard_do_not_create_registry",
)
EXPECTED_BRIDGE_SYMBOLS = {
    "tests/accounting/test_release_lane.py::test_designated_reuse_seams_remain_canonical": (
        "audit_accounting_reuse",
    ),
    "tests/accounting/test_release_lane.py::test_hard_do_not_create_registry": (
        "audit_hard_do_not_create_registry",
    ),
    "tests/accounting/test_release_lane.py::test_phase3_hard_do_not_create_registry": (),
}
DEPLOYED = "4c4a7fdca9b7c8a292ff51b526cda2f44ee49af6"
DEPLOYED_TREE = "8e30117f9974fb59b35c587cd131dcca64252c17"
MAIN = "82c903c940788573a5a4fbfd79d31b1a532bffe2"
MAIN_TREE = "ef639624f19466d796faf17327d0e8162ef1d032"
GITHUB_REPOSITORY = "neelmusic11/Nautilus_Trader_V3"
CHECKOUT_ACTION = (
    "actions/checkout@11d5960a326750d5838078e36cf38b85af677262"
)
SETUP_PYTHON_ACTION = (
    "actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065"
)
UPLOAD_ARTIFACT_ACTION = (
    "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02"
)
COMPANION_AUTHORITY = {
    "commit": "6459d02e87c91940a77d3e11556e36595e1b28d8",
    "read_secret_name": "NAUTILUS_STRATEGIES_READ_TOKEN",
    "ref": "refs/heads/codex/baseline-v2-s99-remediation",
    "repository": "neelmusic11/Nautilus_Strategies",
    "tree": "2ce59d12ecb54960e3cfef664e4eaab9933386b0",
}
V7_COMPANION_AUTHORITY = {
    **COMPANION_AUTHORITY,
    "commit": "f1134fd041cf020e49cd81ea6ce22e0c68fe718c",
    "tree": "192e980de03b4aa038c7fc2499653e4cbde845fc",
}
COMPANION_REMEDIATION_AUTHORITY = {
    "allowed_changed_paths": [
        "strategies/S99/doomed/Doomed_NT.py",
        "tests/test_s99_composition_contract.py",
    ],
    "allowed_changed_paths_sha256": (
        "sha256:3b0a649eb958f68c0828208f99e3e814fb44002cacb8053d33e23678df2d2dc4"
    ),
    "base_commit": "0aa85dae7a3764c57eda2b80b9249b105c8dabec",
    "base_tree": "2a350f7351397bdc22f96a7e935d3c5fdb703f2a",
    "failure_evidence_sha256": (
        "sha256:bdf91a4aea115a12a8e4f591611ae1e93f677c458e74a5e7b86df4c99d575e74"
    ),
    "prohibited_actions": [
        "accounting_compatibility",
        "build",
        "container",
        "deployment",
        "image",
        "release",
        "strategy_execution",
        "venue_access",
        "wheel",
    ],
    "repository": "neelmusic11/Nautilus_Strategies",
    "runtime_authority": False,
    "target_ref": "refs/heads/codex/baseline-v2-s99-remediation",
}
COMPANION_VALIDATION_EVIDENCE = {
    "s99-composition-red-pytest.txt": (
        "sha256:f8d5d0edc0aed1a86a7f86868130ad9c3cd42431a2e27bcd5b52d585b0905cb9"
    ),
    "s99-forwarders-green.txt": (
        "sha256:827f56da9b1fdeb91b717b53f5c16d853002568a82118a477e5267b98005612e"
    ),
    "s99-precommit-green.txt": (
        "sha256:7186f904c9b3c153f242b1f6f84e8bc3e39fccae1eefd53fd915a064217cd759"
    ),
    "s99-review-remediation-affected-green.txt": (
        "sha256:08efff54f3be5754a4d91701d1d3c8c94eef6825e0a33aa05cb088a48a80143e"
    ),
    "s99-review-remediation-contract-red.txt": (
        "sha256:fa559492b5c4899a9d95fcf1e62b0dcd8b25245c6e71db85f9cf7eefaa8f0967"
    ),
    "s99-review-remediation-green.txt": (
        "sha256:7207e708b290d0b5ed2c8d820d40882e62bf521c3c3ea13282a4da21016fc3e1"
    ),
    "s99-review-remediation-secret-scan.txt": (
        "sha256:8fe618bca7588d980ec560877ac1b3875050c88a9807b6f0ca946c6a53ad2ad5"
    ),
    "s99-static-validation-after-f541.txt": (
        "sha256:0a59836ecd733d70df001ab5a1483784a6728b46e9f6988ae94cec9060cd5119"
    ),
    "task6-companion-remediation-green.txt": (
        "sha256:bd85106c30e6316e6e0ce42000316059045e3600d64667fb0763a5b1c24a4372"
    ),
    "task6-companion-parity-remediation-green.txt": (
        "sha256:805bfda7963db0912948be3ed0a0271e9643b96f33215d2fa725eb559b301ffb"
    ),
}
V7_COMPANION_VALIDATION_EVIDENCE = {
    key: value
    for key, value in COMPANION_VALIDATION_EVIDENCE.items()
    if "review-remediation" not in key and "parity-remediation" not in key
}
V8_AUTHORITY_SOURCE = "268123b7e0169c9c417cc740e663f1743a53a831"
V8_AUTHORITY_SOURCE_TREE = "86fb03669ef33817b5deca0fbe58bf4d0e38bcb3"
V8_LOCK_TRANSITION_COMMIT = "1962fde07299a826d2cd69a8fab8d06ae7f72617"
V8_LOCK_BLOB = "ac38976027c264d0fb2fcd72511786fa7c2d9e90"
V8_LOCK_SHA256 = (
    "sha256:88d77123e0d2deb0442b593cf10648fb534e0ed34a70805238db26eb2afbefa3"
)
V9_AUTHORITY_SOURCE = "ca2a23eac96e66adbf5e2dd217cc67fbf1baa810"
V9_AUTHORITY_SOURCE_TREE = "d82479db28737ed32113595b6d8ba54d4c266e2b"
V9_LOCK_TRANSITION_COMMIT = "4449b11dbb291c8758816267461891d0367f53f8"
V9_LOCK_BLOB = "8b5ced012737fe06a159f480edf17b41f341f6d9"
V9_LOCK_SHA256 = (
    "sha256:6dccd9504349c1f46438b6d4b61118c7a0dd428d87fd2c1e7d5c159cd134fd18"
)
AUTHORITY_SOURCE = V9_AUTHORITY_SOURCE
AUTHORITY_SOURCE_TREE = V9_AUTHORITY_SOURCE_TREE
V7_AUTHORITY_SOURCE = "025dbd7925b2a45eda151c955e44ae53d37d7d46"
V7_AUTHORITY_SOURCE_TREE = "283f707c57396e1982b7fab8bb34038578f12fbd"
V7_LOCK_TRANSITION_COMMIT = "f4843727d276e24e53a2688a3932a527f9ae1d13"
V7_LOCK_BLOB = "bb0e8b46fb1d62832ac645b0c2718fc74c550d8b"
V7_LOCK_SHA256 = (
    "sha256:475d2e64c48ec60441369df0ffeca4a92644fd9d2768bac743bf2e3cca72465c"
)
V6_AUTHORITY_SOURCE = "6b111dd7f4c3ee9a54ecf9ca0a796135ff26d5f6"
V6_AUTHORITY_SOURCE_TREE = "3c5e350942ea16fb6a71f3609576b2c9860b53b8"
V6_LOCK_TRANSITION_COMMIT = "a9e614b29e03dd13bf5cd4fc60da238ab367a977"
V6_LOCK_BLOB = "30bda3fa6063b6e97b982e1a395c43c8f67a1dbd"
V6_LOCK_SHA256 = (
    "sha256:669c42c55035d6fd76e37564fe83351880e5ff8a32e8d8c3622df54e7f1d7bf3"
)
V5_AUTHORITY_SOURCE = "1345108f9b5d0a3936e2243f1194d502b962f930"
V5_AUTHORITY_SOURCE_TREE = "e5aa8554f4204c447df3ce798d4339bc8657bf1e"
V5_LOCK_TRANSITION_COMMIT = "22d74fdbeb08e34149dd35b3940f8273602d8395"
V5_LOCK_BLOB = "f6f662ac0be9ca03b9902484e8249668ab53226d"
V5_LOCK_SHA256 = (
    "sha256:aeaaa957b4c0b0d9f6a574db629ee0235e3f9848f525688ad9ee8a0235573694"
)
V4_AUTHORITY_SOURCE = "38949b5333b2d250f41e877ac4d834e14cfe8fc2"
V4_AUTHORITY_SOURCE_TREE = "6b948b3cbb93ef30bbca8b2d9812f5269c261ac5"
V4_LOCK_TRANSITION_COMMIT = "149f2e94fba4800372bff74ab68bc1466aaa60ee"
V4_LOCK_BLOB = "830ebb614fd7f8b3baaaf5ed413489d8f0242bcd"
V4_LOCK_SHA256 = (
    "sha256:939a42fff5876f996fc9d544c7a3a3912b13d47828a62beb1b0c58d3801db0ca"
)
V3_AUTHORITY_SOURCE = "49604bcd3268804422c4be0bc523b740eae97381"
V3_AUTHORITY_SOURCE_TREE = "10acb6d7f3a8e3a058ccbd2584600fedc8a4128b"
V3_LOCK_TRANSITION_COMMIT = "0a641867288dae391b407303348ecda0f887bf69"
V3_LOCK_BLOB = "9e37e0d31854181881847a278cd8858b0dbef972"
V3_LOCK_SHA256 = (
    "sha256:60dd798469f156ecda95a056eacad9b3baaa33da77fa2ff77425dc061e9ec471"
)
V2_AUTHORITY_SOURCE = "46a279490318178c4cf43f28e1a178bf6ec2260e"
V2_AUTHORITY_SOURCE_TREE = "be0d5c2bd4ccf60d40f720b1bb6ccde710da4585"
V2_LOCK_TRANSITION_COMMIT = "e604fe9c34972f86f36c3407c55e8b68d319a78b"
V2_LOCK_BLOB = "16f0e3298c1753ff2508c9ce2cfad0940ee64c43"
V2_LOCK_SHA256 = (
    "sha256:a08a301c320cc48583561f55a54b6f5b9043d7d4c4d0a7dc75a34b94ff2aa384"
)
V1_AUTHORITY_SOURCE = "ea5118b0d38b4d88254f01f9fc71691d36202779"
V1_AUTHORITY_SOURCE_TREE = "a4830f7d4772d172a6e5a75868bd99d9b01c18b9"
V1_LOCK_INTRODUCING_COMMIT = "35c59cc46d4f3d1fec801e1a74c4fa7e5b091fa6"
V1_LOCK_BLOB = "eda3aa77ac6b1ee41076ae8627f7db8d73d56b62"
V1_LOCK_SHA256 = (
    "sha256:e3bb954fca9326bf3510dd8dfebd546d6bf6f3e843437723730a6bbcbd6a505d"
)
MANIFEST_INTRODUCING_COMMIT = "04d345052f2959262a17c9b599e9a3f40bb5ae74"
V3_MARKER_BASE_COMMIT = "805bcdcc68dbb8bb03edc1af7210a893f433f3eb"
V3_MARKER_BASE_BLOB = "495b655ba725c612421b1c0937e19091fbeb8cc1"
V3_MARKER_BASE_SHA256 = (
    "sha256:5f085da2665ad7ac4a165d03332a80bfed7997844e4a2ac16f1b754403f3934d"
)
V2_MARKER_BLOB = "13590ac754b82fde973890474a3f8730bd32aa67"
V2_MARKER_SHA256 = (
    "sha256:73834ef2919b3bf872f9f013d5cac9696db9c528e7502de092a313cbf249c1b9"
)
AUTHORITY_DOCUMENTS = (
    "docs/superpowers/plans/2026-11-22-subaccount-baseline-v2-qualification.md",
    "docs/superpowers/specs/2026-11-23-subaccount-baseline-v2-governance-amendment-design.md",
)
FINAL_CHANGED_PATHS = (
    ".github/workflows/ci.yml",
    "README.md",
    "docs/superpowers/plans/2026-11-22-subaccount-baseline-v2-qualification.md",
    "docs/superpowers/specs/2026-11-23-subaccount-baseline-v2-governance-amendment-design.md",
    "docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt",
    "docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_AUTHORITY_LOCK.json",
    "docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json",
    "docs/superpowers/startup/subaccount-baseline-v2/FAILURE_SCOPE_MANIFEST.json",
    "docs/superpowers/startup/subaccount-baseline-v2/INITIAL_EXECUTION_CHECKLIST.md",
    "docs/superpowers/startup/subaccount-baseline-v2/PROJECT_STARTUP_RECORD.md",
    "docs/superpowers/startup/subaccount-baseline-v2/RISK_SNAPSHOT.md",
    "tests/accounting/test_release_lane.py",
    "tests/test_b3_s2_build_anywhere.py",
    "tests/test_nt004_no_v1_imports.py",
    "tests/test_s1_strategy_plugin_layout.py",
    "tests/test_subaccount_baseline_v2_governance.py",
)
EXPECTED_CONTRACTS = {
    "CI-ACC-001": {
        "id": "CI-ACC-001",
        "command": "python:secure-directory-world-writable-ancestor-reproducer",
        "failed_predicate": "Hosted pytest ancestry is world-writable",
        "affected_paths": ["scripts/capture_binance_income_identity_evidence.py"],
        "allowed_paths": [
            ".github/workflows/ci.yml",
            "tests/test_subaccount_baseline_v2_governance.py",
        ],
        "initial_disposition": "CORRECT_IN_SCOPE",
    },
    "CI-MIG-001": {
        "id": "CI-MIG-001",
        "command": "pytest:tests/test_s1_strategy_plugin_layout.py::test_compose_has_no_strategy_services",
        "failed_predicate": "Spot coordinator absent from exact platform set",
        "affected_paths": ["tests/test_s1_strategy_plugin_layout.py"],
        "allowed_paths": ["tests/test_s1_strategy_plugin_layout.py"],
        "initial_disposition": "CORRECT_IN_SCOPE",
    },
    "CI-MIG-002": {
        "id": "CI-MIG-002",
        "command": "pytest:tests/test_b3_s2_build_anywhere.py::test_s2_runner_defaults_to_local_nt_core_build",
        "failed_predicate": "Stale one-command pip assertion rejects hash-locked local build",
        "affected_paths": ["tests/test_b3_s2_build_anywhere.py"],
        "allowed_paths": ["tests/test_b3_s2_build_anywhere.py"],
        "initial_disposition": "CORRECT_IN_SCOPE",
    },
    "CI-MIG-003": {
        "id": "CI-MIG-003",
        "command": "pytest:tests/test_i_installer_and_docs.py::test_every_committed_doc_referenced_in_readme",
        "failed_predicate": "Non-exempt Markdown is not linked in README",
        "affected_paths": ["README.md"],
        "allowed_paths": ["README.md"],
        "initial_disposition": "CORRECT_IN_SCOPE",
    },
    "CI-SAFE-001": {
        "id": "CI-SAFE-001",
        "command": "pytest:tests/test_subaccount_baseline_v2_governance.py::test_baseline_pr_route_is_static_and_candidate_main_push_is_blocked",
        "failed_predicate": "Baseline PR can reach build, container, wheel, or release commands or a candidate first-main push is not blocked",
        "affected_paths": [".github/workflows/ci.yml"],
        "allowed_paths": [
            ".github/workflows/ci.yml",
            "docs/superpowers/startup/subaccount-baseline-v2/ACCOUNTING_STATIC_NODEIDS.txt",
            "docs/superpowers/startup/subaccount-baseline-v2/BASELINE_V2_MAIN_PUSH_MARKER.json",
            "tests/test_subaccount_baseline_v2_governance.py",
        ],
        "initial_disposition": "CORRECT_IN_SCOPE",
    },
    "CI-XREPO-001": {
        "id": "CI-XREPO-001",
        "command": "static:release-lane-operator-specific-strategies-path",
        "failed_predicate": "Task 4.4 dereferences an operator-specific Strategies worktree",
        "affected_paths": ["tests/accounting/test_release_lane.py"],
        "allowed_paths": [
            ".github/workflows/ci.yml",
            "tests/accounting/test_release_lane.py",
        ],
        "initial_disposition": "STOP_FOR_AMENDMENT",
    },
    "CI-XREPO-002": {
        "id": "CI-XREPO-002",
        "command": "github+static:private-strategies-ref-and-ci-provisioning",
        "failed_predicate": "Task 4.7 dereferences private unpushed Strategies revisions",
        "affected_paths": [
            ".github/workflows/ci.yml",
            "tests/accounting/test_release_lane.py",
        ],
        "allowed_paths": [
            ".github/workflows/ci.yml",
            "tests/accounting/test_release_lane.py",
        ],
        "initial_disposition": "STOP_FOR_AMENDMENT",
    },
    "CI-XREPO-003": {
        "id": "CI-XREPO-003",
        "command": "static:nt004-unpinned-companion-fallback",
        "failed_predicate": "Companion NT004 scan uses an unpinned fallback without exact clean commit authority",
        "affected_paths": ["tests/test_nt004_no_v1_imports.py"],
        "allowed_paths": [
            ".github/workflows/ci.yml",
            "tests/test_nt004_no_v1_imports.py",
        ],
        "initial_disposition": "STOP_FOR_AMENDMENT",
    },
}
EXPECTED_IDS = set(EXPECTED_CONTRACTS)
FINAL_DISPOSITIONS = {"CORRECTED", "DEMONSTRABLY_IRRELEVANT"}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")


def _classify_baseline_event(event: dict[str, object]) -> str:
    """Classify a fully verified event without performing I/O.

    The workflow owns collection and validation of the predicates supplied here.  This
    pure decision function deliberately has no permissive default: an unrecognised or
    incomplete candidate event is blocked.
    """

    reserved_head = "codex/subaccount-baseline-v2"
    repository = GITHUB_REPOSITORY
    full_sha = re.compile(r"[0-9a-f]{40}\Z")

    def valid_endpoint(name: str) -> bool:
        value = event.get(name)
        return (
            isinstance(value, str)
            and full_sha.fullmatch(value) is not None
            and value != "0" * 40
        )

    required_proofs = (
        "authority_valid",
        "base_is_ancestor",
        "head_path_set_matches",
        "history_complete",
        "marker_valid",
        "merge_base_matches",
    )
    event_name = event.get("event_name")

    if event_name not in {"pull_request", "push"}:
        return "blocked"
    if event.get("repository") != repository:
        return "blocked"
    if not valid_endpoint("before") or not valid_endpoint("after"):
        return "blocked"

    if event_name == "pull_request":
        head_ref = event.get("head_ref")
        if not isinstance(head_ref, str) or not head_ref:
            return "blocked"
        if event.get("head_ref") != reserved_head:
            return "ordinary"
        if event.get("head_repo") != repository:
            return "blocked"
        exact_candidate = (
            event.get("repository") == repository
            and event.get("base_repo") == repository
            and event.get("base_ref") == "main"
            and event.get("base_sha") == MAIN
            and all(event.get(proof) is True for proof in required_proofs)
            and event.get("marker_before_exists") is False
            and event.get("marker_after_exists") is True
            and event.get("marker_touched") is True
            and event.get("marker_unchanged") is False
        )
        return "static" if exact_candidate else "blocked"

    if event_name == "push":
        ref = event.get("ref")
        if not isinstance(ref, str) or not ref.startswith("refs/heads/"):
            return "blocked"
        if ref != "refs/heads/main":
            return "ordinary"
        if event.get("marker_touched") is True:
            return "blocked"
        later_main = (
            all(event.get(proof) is True for proof in required_proofs)
            and event.get("marker_before_exists") is True
            and event.get("marker_after_exists") is True
            and event.get("marker_unchanged") is True
        )
        return "ordinary" if later_main else "blocked"
    return "blocked"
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
MUTABLE_FIELDS = {
    "disposition",
    "resolution",
    "green_exit_status",
    "green_evidence_path",
    "green_sha256",
}


def _run_git(*args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=check, capture_output=True
    )


def _git(*args: str) -> str:
    return _run_git(*args).stdout.decode().strip()


def _git_bytes(*args: str) -> bytes:
    return _run_git(*args).stdout


def _manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _compact_sha(value: object) -> str:
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _hosted_qualification_from_canonical_plan() -> dict[str, object]:
    plan_path = AUTHORITY_DOCUMENTS[0]
    source = _git_bytes("show", f"{V9_AUTHORITY_SOURCE}:{plan_path}").decode()
    heading = "## Authorized hosted accounting dependency amendment"
    assert source.count(heading) == 1
    section = source.index(heading)
    start = source.index("~~~json\n", section) + len("~~~json\n")
    end = source.index("\n~~~", start)
    value = json.loads(source[start:end])
    assert isinstance(value, dict)
    return value


def _contract_sha(entry: dict) -> str:
    return _compact_sha({name: entry[name] for name in IMMUTABLE_FIELDS})


def _module_function_map(tree: ast.Module) -> dict[str, ast.FunctionDef]:
    functions: dict[str, ast.FunctionDef] = {}
    for node in tree.body:
        if isinstance(node, ast.AsyncFunctionDef):
            raise AssertionError(f"async function is outside classifier model: {node.name}")
        if isinstance(node, ast.ClassDef):
            raise AssertionError(f"class is outside classifier model: {node.name}")
        if isinstance(node, ast.FunctionDef):
            assert node.name not in functions, f"duplicate function: {node.name}"
            functions[node.name] = node
    return functions


def _dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _reachable_functions(
    root: str, functions: dict[str, ast.FunctionDef]
) -> tuple[list[str], list[str]]:
    pending = [root]
    seen: set[str] = set()
    edges: set[str] = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        for call in (item for item in ast.walk(functions[name]) if isinstance(item, ast.Call)):
            called = _dotted_name(call.func)
            if called in functions:
                edges.add(f"{name}->{called}")
                pending.append(called)
    return sorted(seen), sorted(edges)


def _literal_token(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if (
        isinstance(node, ast.Call)
        and _dotted_name(node.func) == "str"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "root"
    ):
        return "<repo-root>"
    return None


def _process_record(
    call: ast.Call, source_path: str, function_name: str
) -> dict[str, object]:
    api = _dotted_name(call.func)
    argv = "<unresolved>"
    if call.args and isinstance(call.args[0], (ast.List, ast.Tuple)):
        tokens = [_literal_token(item) for item in call.args[0].elts]
        if all(token is not None for token in tokens):
            argv = " ".join(token for token in tokens if token is not None)
    keywords = {item.arg: item.value for item in call.keywords if item.arg}
    cwd = "<unset>" if "cwd" not in keywords else ast.dump(keywords["cwd"])
    env = "<unset>" if "env" not in keywords else ast.dump(keywords["env"])
    shell_node = keywords.get("shell")
    if shell_node is None:
        shell: object = False
    else:
        try:
            shell = ast.literal_eval(shell_node)
        except (ValueError, TypeError):
            shell = "<unresolved>"
    approved_argv = {
        "git -C <repo-root> ls-files -z",
        "git -C <repo-root> rev-parse --show-toplevel",
    }
    approved = (
        source_path == "tests/accounting/conftest.py"
        and function_name == "_runtime_source_files"
        and api == "subprocess.run"
        and argv in approved_argv
        and cwd == "<unset>"
        and env == "<unset>"
        and shell is False
    )
    return {
        "api": api,
        "approved": approved,
        "argv": argv,
        "cwd": cwd,
        "env": env,
        "function": function_name,
        "line": call.lineno,
        "shell": shell,
        "source": source_path,
    }


def _is_process_api(name: str) -> bool:
    exact = {
        "subprocess.run",
        "subprocess.Popen",
        "subprocess.call",
        "subprocess.check_call",
        "subprocess.check_output",
        "os.system",
        "os.popen",
        "asyncio.create_subprocess_exec",
        "asyncio.create_subprocess_shell",
        "multiprocessing.Process",
        "runpy.run_module",
        "runpy.run_path",
    }
    return name in exact or name.startswith("os.spawn") or name.startswith("os.exec")


def _collect_process_records(
    functions: dict[str, ast.FunctionDef],
    reachable: list[str],
    source_path: str,
) -> list[dict[str, object]]:
    records = []
    for function_name in reachable:
        for call in (
            item
            for item in ast.walk(functions[function_name])
            if isinstance(item, ast.Call)
        ):
            if _is_process_api(_dotted_name(call.func)):
                records.append(_process_record(call, source_path, function_name))
    return sorted(records, key=lambda value: json.dumps(value, sort_keys=True))


def _bridge_symbols(
    functions: dict[str, ast.FunctionDef], reachable: list[str]
) -> tuple[list[str], list[str]]:
    symbols: set[str] = set()
    issues: set[str] = set()
    for function_name in reachable:
        for call in (
            item
            for item in ast.walk(functions[function_name])
            if isinstance(item, ast.Call) and _dotted_name(item.func) == "_boundary_auditor"
        ):
            if len(call.args) != 2 or not isinstance(call.args[1], ast.Constant):
                issues.add("unresolved_bridge_symbol")
                continue
            symbol = call.args[1].value
            if symbol not in {
                "audit_hard_do_not_create_registry",
                "audit_accounting_reuse",
            }:
                issues.add("unknown_bridge_symbol")
                continue
            symbols.add(symbol)
    return sorted(symbols), sorted(issues)


def _bridge_shape_is_exact(
    release_source: str, release_functions: dict[str, ast.FunctionDef]
) -> bool:
    node = release_functions.get("_boundary_auditor")
    assert node is not None
    segment = ast.get_source_segment(release_source, node) or ""
    required = (
        'repo_root / "tests/accounting/conftest.py"',
        "importlib.util.spec_from_file_location(",
        "importlib.util.module_from_spec(spec)",
        "spec.loader.exec_module(module)",
        "getattr(module, name, None)",
    )
    return all(item in segment for item in required)


def _dynamic_call_issues(
    functions: dict[str, ast.FunctionDef], reachable: list[str], allow_bridge: bool
) -> list[str]:
    issues: set[str] = set()
    for function_name in reachable:
        for call in (
            item
            for item in ast.walk(functions[function_name])
            if isinstance(item, ast.Call)
        ):
            name = _dotted_name(call.func)
            if name in {"eval", "exec", "compile", "__import__"}:
                issues.add("dynamic_execution")
            if name.startswith("importlib."):
                approved = allow_bridge and function_name == "_boundary_auditor" and name in {
                    "importlib.util.spec_from_file_location",
                    "importlib.util.module_from_spec",
                }
                if not approved:
                    issues.add("unresolved_dynamic_import")
            if name == "spec.loader.exec_module" and not (
                allow_bridge and function_name == "_boundary_auditor"
            ):
                issues.add("unresolved_dynamic_import")
    return sorted(issues)


def _write_capable_issues(
    functions: dict[str, ast.FunctionDef], reachable: list[str]
) -> list[str]:
    mutating_names = {
        "Path.write_text",
        "Path.write_bytes",
        "os.mkdir",
        "os.makedirs",
        "os.remove",
        "os.rename",
        "os.replace",
        "os.rmdir",
        "os.unlink",
        "shutil.copy",
        "shutil.copy2",
        "shutil.copytree",
        "shutil.move",
        "shutil.rmtree",
    }
    mutating_methods = {
        "chmod",
        "mkdir",
        "rename",
        "rmdir",
        "touch",
        "unlink",
        "write_bytes",
        "write_text",
    }
    issues: set[str] = set()
    for function_name in reachable:
        for call in (
            item
            for item in ast.walk(functions[function_name])
            if isinstance(item, ast.Call)
        ):
            name = _dotted_name(call.func)
            if name in mutating_names or name.rsplit(".", 1)[-1] in mutating_methods:
                issues.add("write_capable_filesystem")
            if name.rsplit(".", 1)[-1] == "replace":
                string_replace = (
                    len(call.args) >= 2
                    and all(
                        isinstance(argument, ast.Constant)
                        and isinstance(argument.value, str)
                        for argument in call.args[:2]
                    )
                )
                if not string_replace:
                    issues.add("write_capable_filesystem")
            if name in {"open", "Path.open"}:
                mode_node = call.args[1] if len(call.args) > 1 else None
                mode = "r" if mode_node is None else _literal_token(mode_node)
                if mode is None or any(flag in mode for flag in "wax+"):
                    issues.add("write_capable_filesystem")
    return sorted(issues)


def _classifier_sha256() -> str:
    functions = (
        _module_function_map,
        _dotted_name,
        _reachable_functions,
        _literal_token,
        _process_record,
        _is_process_api,
        _collect_process_records,
        _bridge_symbols,
        _bridge_shape_is_exact,
        _dynamic_call_issues,
        _write_capable_issues,
        _accounting_ast_inventory,
        _canonical_inventory_bytes,
    )
    source = "\n".join(inspect.getsource(function) for function in functions).encode()
    return "sha256:" + hashlib.sha256(source).hexdigest()


def _accounting_ast_inventory() -> dict[str, object]:
    release_bytes = RELEASE_LANE.read_bytes()
    conftest_bytes = ACCOUNTING_CONFTEST.read_bytes()
    assert "sha256:" + hashlib.sha256(release_bytes).hexdigest() == RELEASE_LANE_SHA256
    assert (
        "sha256:" + hashlib.sha256(conftest_bytes).hexdigest()
        == ACCOUNTING_CONFTEST_SHA256
    )
    release_source = release_bytes.decode()
    conftest_source = conftest_bytes.decode()
    release_tree = ast.parse(release_source, filename=str(RELEASE_LANE))
    conftest_tree = ast.parse(conftest_source, filename=str(ACCOUNTING_CONFTEST))
    release_functions = _module_function_map(release_tree)
    conftest_functions = _module_function_map(conftest_tree)
    tests = sorted(name for name in release_functions if name.startswith("test_"))
    records = []
    release_prefix = "tests/accounting/test_release_lane.py"
    conftest_prefix = "tests/accounting/conftest.py"
    for test_name in tests:
        node_id = f"{release_prefix}::{test_name}"
        release_reachable, release_edges = _reachable_functions(
            test_name, release_functions
        )
        bridge_symbols, issues = _bridge_symbols(
            release_functions, release_reachable
        )
        bridge_edges: list[str] = []
        conftest_reachable: set[str] = set()
        conftest_edges: set[str] = set()
        for symbol in bridge_symbols:
            if symbol not in conftest_functions:
                issues.append("missing_bridge_symbol")
                continue
            reachable, edges = _reachable_functions(symbol, conftest_functions)
            conftest_reachable.update(reachable)
            conftest_edges.update(edges)
            bridge_edges.append(
                f"{release_prefix}::_boundary_auditor->{conftest_prefix}::{symbol}"
            )
        process_records = _collect_process_records(
            release_functions, release_reachable, release_prefix
        ) + _collect_process_records(
            conftest_functions, sorted(conftest_reachable), conftest_prefix
        )
        issues.extend(
            _dynamic_call_issues(
                release_functions, release_reachable, allow_bridge=bool(bridge_symbols)
            )
        )
        issues.extend(
            _dynamic_call_issues(
                conftest_functions,
                sorted(conftest_reachable),
                allow_bridge=False,
            )
        )
        issues.extend(_write_capable_issues(release_functions, release_reachable))
        issues.extend(
            _write_capable_issues(conftest_functions, sorted(conftest_reachable))
        )
        if bridge_symbols and not _bridge_shape_is_exact(
            release_source, release_functions
        ):
            issues.append("bridge_shape_drift")
        if any(not record["approved"] for record in process_records):
            issues.append("unapproved_process")
        fallback_records = []
        if "_runtime_source_files" in conftest_reachable:
            runtime_node = conftest_functions["_runtime_source_files"]
            fallbacks = [
                call
                for call in ast.walk(runtime_node)
                if isinstance(call, ast.Call)
                and _dotted_name(call.func) == "root.rglob"
                and len(call.args) == 1
                and isinstance(call.args[0], ast.Constant)
                and call.args[0].value == "*"
            ]
            if len(fallbacks) == 1:
                fallback_records.append(
                    "tests/accounting/conftest.py::_runtime_source_files:root.rglob('*')"
                )
            else:
                issues.append("fallback_shape_drift")
        required = node_id in MANDATORY_STATIC_NODEIDS
        if not required:
            issues.append("not_in_required_static_selection")
        if required and tuple(bridge_symbols) != EXPECTED_BRIDGE_SYMBOLS[node_id]:
            issues.append("bridge_contract_drift")
        disposition = "safe" if required and not issues else "unsafe"
        if disposition == "safe":
            reason_codes = [
                "approved_fixed_bridge" if bridge_symbols else "approved_pure_static"
            ]
        else:
            reason_codes = sorted(set(issues))
        test_node = release_functions[test_name]
        records.append(
            {
                "bridge_edges": sorted(set(bridge_edges)),
                "call_edges": sorted(
                    {f"{release_prefix}::{edge}" for edge in release_edges}
                    | {f"{conftest_prefix}::{edge}" for edge in conftest_edges}
                ),
                "disposition": disposition,
                "end_line": test_node.end_lineno,
                "fallback_records": sorted(fallback_records),
                "line": test_node.lineno,
                "node_id": node_id,
                "process_records": sorted(
                    process_records,
                    key=lambda value: json.dumps(value, sort_keys=True),
                ),
                "reachable_functions": sorted(
                    {f"{release_prefix}::{name}" for name in release_reachable}
                    | {f"{conftest_prefix}::{name}" for name in conftest_reachable}
                ),
                "reason_codes": reason_codes,
                "source": release_prefix,
                "source_sha256": RELEASE_LANE_SHA256,
            }
        )
    return {
        "classifier_sha256": _classifier_sha256(),
        "classifier_version": "baseline-v2-static-ast-v2",
        "records": records,
        "schema_version": 1,
        "sources": {
            "tests/accounting/conftest.py": ACCOUNTING_CONFTEST_SHA256,
            "tests/accounting/test_release_lane.py": RELEASE_LANE_SHA256,
        },
    }


def _canonical_inventory_bytes(inventory: dict[str, object]) -> bytes:
    normalized = copy.deepcopy(inventory)
    records = normalized["records"]
    assert isinstance(records, list)
    for record in records:
        assert isinstance(record, dict)
        for field in (
            "bridge_edges",
            "call_edges",
            "fallback_records",
            "reachable_functions",
            "reason_codes",
        ):
            record[field] = sorted(set(record[field]))
        record["process_records"] = sorted(
            record["process_records"],
            key=lambda value: json.dumps(value, sort_keys=True),
        )
    normalized["records"] = sorted(records, key=lambda record: record["node_id"])
    return (
        json.dumps(
            normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        )
        + "\n"
    ).encode()


def _current_accounting_ast_inventory() -> dict[str, object]:
    global ACCOUNTING_CONFTEST
    global ACCOUNTING_CONFTEST_SHA256
    global RELEASE_LANE
    global RELEASE_LANE_SHA256

    historical_bindings = (
        RELEASE_LANE,
        ACCOUNTING_CONFTEST,
        RELEASE_LANE_SHA256,
        ACCOUNTING_CONFTEST_SHA256,
    )
    try:
        RELEASE_LANE = CURRENT_RELEASE_LANE
        ACCOUNTING_CONFTEST = CURRENT_ACCOUNTING_CONFTEST
        RELEASE_LANE_SHA256 = CURRENT_RELEASE_LANE_SHA256
        ACCOUNTING_CONFTEST_SHA256 = CURRENT_ACCOUNTING_CONFTEST_SHA256
        return _accounting_ast_inventory()
    finally:
        (
            RELEASE_LANE,
            ACCOUNTING_CONFTEST,
            RELEASE_LANE_SHA256,
            ACCOUNTING_CONFTEST_SHA256,
        ) = historical_bindings


def _validate_authority_lock(lock: dict) -> None:
    assert set(lock) == {
        "schema_version",
        "lineage",
        "runtime_authority",
        "predecessor",
        "github_repository",
        "github_main",
        "deployed_anchor",
        "authority_source",
        "documents",
        "companion_authority",
        "companion_remediation_authority",
        "companion_validation_evidence",
        "final_changed_paths",
        "final_changed_paths_sha256",
        "hosted_qualification_amendment",
    }
    assert lock["schema_version"] == 9
    assert lock["lineage"] == "codex/subaccount-baseline-v2"
    assert lock["runtime_authority"] is False
    assert lock["predecessor"] == {
        "authority_lock_blob": V8_LOCK_BLOB,
        "authority_lock_sha256": V8_LOCK_SHA256,
        "authority_lock_transition_commit": V8_LOCK_TRANSITION_COMMIT,
        "authority_source": {
            "commit": V8_AUTHORITY_SOURCE,
            "tree": V8_AUTHORITY_SOURCE_TREE,
        },
        "schema_version": 8,
    }
    assert lock["github_repository"] == GITHUB_REPOSITORY
    assert lock["github_main"] == {"commit": MAIN, "tree": MAIN_TREE}
    assert lock["deployed_anchor"] == {
        "commit": DEPLOYED,
        "tree": DEPLOYED_TREE,
    }
    assert lock["authority_source"] == {
        "commit": AUTHORITY_SOURCE,
        "tree": AUTHORITY_SOURCE_TREE,
    }
    assert lock["companion_authority"] == COMPANION_AUTHORITY
    assert lock["companion_remediation_authority"] == (
        COMPANION_REMEDIATION_AUTHORITY
    )
    assert lock["companion_validation_evidence"] == COMPANION_VALIDATION_EVIDENCE
    hosted = lock["hosted_qualification_amendment"]
    assert hosted == _hosted_qualification_from_canonical_plan()
    provenance = hosted["psycopg2_lock_provenance"]
    runtime_lock = _git_bytes(
        "show", f"{AUTHORITY_SOURCE}:{provenance['path']}"
    )
    assert _git("rev-parse", f"{AUTHORITY_SOURCE}:{provenance['path']}") == (
        provenance["blob"]
    )
    assert "sha256:" + hashlib.sha256(runtime_lock).hexdigest() == (
        provenance["sha256"]
    )
    expected_requirement = (
        "psycopg2-binary==2.9.13 "
        "--hash=sha256:e3861eba31f8ea8663fd876166b032fd89179e42aa63764d6feb281f13f9eb60 "
        "--hash=sha256:3dc3372b3731b3ef23407fe06b94f640ef87a2bda242fa386033d5589c87514a"
    )
    assert runtime_lock.decode().splitlines().count(expected_requirement) == 1
    assert provenance["wheel_sha256"] == [
        "sha256:3dc3372b3731b3ef23407fe06b94f640ef87a2bda242fa386033d5589c87514a",
        "sha256:e3861eba31f8ea8663fd876166b032fd89179e42aa63764d6feb281f13f9eb60",
    ]
    assert _git("rev-parse", f"{AUTHORITY_SOURCE}^{{tree}}") == AUTHORITY_SOURCE_TREE
    documents = lock["documents"]
    assert [item["path"] for item in documents] == list(AUTHORITY_DOCUMENTS)
    for item in documents:
        content = _git_bytes("show", f"{AUTHORITY_SOURCE}:{item['path']}")
        assert item == {
            "blob": _git("rev-parse", f"{AUTHORITY_SOURCE}:{item['path']}"),
            "path": item["path"],
            "sha256": "sha256:" + hashlib.sha256(content).hexdigest(),
        }
    assert lock["final_changed_paths"] == list(FINAL_CHANGED_PATHS)
    assert lock["final_changed_paths_sha256"] == _compact_sha(
        list(FINAL_CHANGED_PATHS)
    )


def test_schema_v9_authority_lock_binds_hosted_dependency_amendment() -> None:
    lock_bytes = LOCK.read_bytes()
    lock = json.loads(lock_bytes)
    v8_bytes = _git_bytes("show", f"{V8_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}")
    v8 = json.loads(v8_bytes)
    assert set(lock) == set(v8) | {"hosted_qualification_amendment"}
    assert lock["schema_version"] == 9
    assert lock["authority_source"] == {
        "commit": V9_AUTHORITY_SOURCE,
        "tree": V9_AUTHORITY_SOURCE_TREE,
    }
    assert lock["predecessor"] == {
        "authority_lock_blob": V8_LOCK_BLOB,
        "authority_lock_sha256": V8_LOCK_SHA256,
        "authority_lock_transition_commit": V8_LOCK_TRANSITION_COMMIT,
        "authority_source": {
            "commit": V8_AUTHORITY_SOURCE,
            "tree": V8_AUTHORITY_SOURCE_TREE,
        },
        "schema_version": 8,
    }
    for field in set(v8) - {
        "authority_source",
        "documents",
        "predecessor",
        "schema_version",
    }:
        assert lock[field] == v8[field]
    assert lock["hosted_qualification_amendment"] == (
        _hosted_qualification_from_canonical_plan()
    )
    assert lock_bytes == (
        json.dumps(lock, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode()
    assert _git("rev-parse", f"{V9_AUTHORITY_SOURCE}^{{tree}}") == (
        V9_AUTHORITY_SOURCE_TREE
    )
    assert _git("rev-parse", f"{V9_AUTHORITY_SOURCE}^") == (
        "60234010c58412d6820bdb97a082f17d79a60aec"
    )
    assert sorted(
        _git(
            "diff-tree",
            "--no-commit-id",
            "--name-only",
            "-r",
            V9_AUTHORITY_SOURCE,
        ).splitlines()
    ) == sorted(AUTHORITY_DOCUMENTS)
    assert _git("rev-parse", f"{V9_LOCK_TRANSITION_COMMIT}^") == V9_AUTHORITY_SOURCE
    assert _git(
        "diff-tree",
        "--no-commit-id",
        "--name-only",
        "-r",
        V9_LOCK_TRANSITION_COMMIT,
    ) == LOCK_PATH
    assert _git("rev-parse", f"{V9_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}") == (
        V9_LOCK_BLOB
    )
    assert "sha256:" + hashlib.sha256(lock_bytes).hexdigest() == V9_LOCK_SHA256
    assert _lock_transition_commits(
        V9_AUTHORITY_SOURCE,
        V8_LOCK_BLOB,
        lock_bytes,
        "HEAD",
    ) == [V9_LOCK_TRANSITION_COMMIT]
    documents = {item["path"]: item for item in lock["documents"]}
    assert set(documents) == set(AUTHORITY_DOCUMENTS)
    for path, item in documents.items():
        content = _git_bytes("show", f"{V9_AUTHORITY_SOURCE}:{path}")
        assert item == {
            "blob": _git("rev-parse", f"{V9_AUTHORITY_SOURCE}:{path}"),
            "path": path,
            "sha256": "sha256:" + hashlib.sha256(content).hexdigest(),
        }


def test_hosted_accounting_dependencies_are_exact_and_job_scoped() -> None:
    import yaml

    workflow_path = ROOT / ".github/workflows/ci.yml"
    workflow_text = workflow_path.read_text(encoding="utf-8")
    workflow = yaml.safe_load(workflow_text)
    authority_workflow = yaml.safe_load(
        _git_bytes("show", f"{V9_AUTHORITY_SOURCE}:.github/workflows/ci.yml")
    )
    static_condition = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'true' }}"
    )

    def static_install(job_key: str) -> tuple[set[str], str]:
        steps = workflow["jobs"][job_key]["steps"]
        named = [
            step
            for step in steps
            if step.get("name") == "Install baseline v2 binary-only test dependencies"
        ]
        assert len(named) == 1
        step = named[0]
        assert step["if"] == static_condition
        static_pip_installs = [
            candidate
            for candidate in steps
            if candidate.get("if") == static_condition
            and "pip install" in candidate.get("run", "")
        ]
        assert static_pip_installs == [step]
        run = step["run"]
        assert run.count("python3 -m pip install") == 1
        assert run.count("--only-binary=:all:") == 1
        assert run.count("python3 -m pip check") == 1
        logical = run.replace("\\\n", " ")
        install_lines = [
            line.strip()
            for line in logical.splitlines()
            if "python3 -m pip install" in line
        ]
        assert len(install_lines) == 1
        tokens = shlex.split(install_lines[0])
        assert tokens[:4] == ["python3", "-m", "pip", "install"]
        arguments = tokens[4:]
        assert "--upgrade" not in arguments
        assert "-r" not in arguments
        assert "--requirement" not in arguments
        assert not any(token.startswith("--requirement=") for token in arguments)
        return {token for token in arguments if not token.startswith("-")}, run

    migration_dependencies, migration_install = static_install("test")
    accounting_dependencies, accounting_install = static_install(
        "accounting-contract"
    )
    assert migration_dependencies == {"pytest==9.0.2", "PyYAML==6.0.3"}
    pin = "psycopg2-binary==2.9.13"
    assert workflow_text.count(pin) == 1, (
        "the accounting static install must own exactly one psycopg2 direct pin"
    )
    assert accounting_dependencies == {
        "pytest==9.0.2",
        "PyYAML==6.0.3",
        pin,
    }
    for job_key, step_name in (
        ("test", "Baseline v2 static migration contract"),
        ("accounting-contract", "Baseline v2 static accounting contract"),
    ):
        current_steps = workflow["jobs"][job_key]["steps"]
        authority_steps = authority_workflow["jobs"][job_key]["steps"]
        current = [step for step in current_steps if step.get("name") == step_name]
        authority = [step for step in authority_steps if step.get("name") == step_name]
        assert len(current) == len(authority) == 1
        assert current[0]["run"] == authority[0]["run"]
    authority_installs = {
        job_key: next(
            step["run"]
            for step in authority_workflow["jobs"][job_key]["steps"]
            if step.get("name")
            == "Install baseline v2 binary-only test dependencies"
        )
        for job_key in ("test", "accounting-contract")
    }
    assert migration_install == authority_installs["test"]
    old_dependency_line = "  pytest==9.0.2 PyYAML==6.0.3\n"
    new_dependency_line = (
        "  pytest==9.0.2 PyYAML==6.0.3 psycopg2-binary==2.9.13\n"
    )
    assert authority_installs["accounting-contract"].count(old_dependency_line) == 1
    assert accounting_install == authority_installs["accounting-contract"].replace(
        old_dependency_line, new_dependency_line, 1
    )


def test_schema_v9_marker_refresh_is_exact() -> None:
    marker_path = MARKER.relative_to(ROOT).as_posix()
    base_bytes = _git_bytes("show", f"{V3_MARKER_BASE_COMMIT}:{marker_path}")
    assert _git("rev-parse", f"{V3_MARKER_BASE_COMMIT}:{marker_path}") == (
        V3_MARKER_BASE_BLOB
    )
    assert "sha256:" + hashlib.sha256(base_bytes).hexdigest() == (
        V3_MARKER_BASE_SHA256
    )
    base = json.loads(base_bytes)
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    documents = {item["path"]: item for item in lock["documents"]}
    plan_path, design_path = AUTHORITY_DOCUMENTS
    expected = copy.deepcopy(base)
    expected.update(
        {
            "amendment_design": documents[design_path],
            "authority_lock_sha256": V9_LOCK_SHA256,
            "authority_lock_transition_commit": V9_LOCK_TRANSITION_COMMIT,
            "authority_source": lock["authority_source"],
            "canonical_plan": documents[plan_path],
        }
    )
    assert {
        field for field in expected if expected[field] != base[field]
    } == {
        "amendment_design",
        "authority_lock_sha256",
        "authority_lock_transition_commit",
        "authority_source",
        "canonical_plan",
    }
    marker = json.loads(MARKER.read_text(encoding="utf-8"))
    assert marker == expected, "schema-3 marker must refresh exactly five authority fields"


def test_schema_v9_classifier_uses_exact_v8_predecessor() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert workflow.count("governance.V8_LOCK_BLOB") == 1, (
        "embedded classifier must select the exact schema-v8 predecessor blob"
    )
    assert "governance.V7_LOCK_BLOB" not in workflow


def _v1_lock_introducing_commits(head: str) -> list[str]:
    candidates = []
    commits = _git(
        "rev-list",
        "--reverse",
        "--ancestry-path",
        f"{V1_AUTHORITY_SOURCE}..{head}",
    ).splitlines()
    for commit in commits:
        parts = _git("rev-list", "--parents", "-n", "1", commit).split()
        parents = parts[1:]
        if len(parents) != 1:
            continue
        before = _run_git("cat-file", "-e", f"{parents[0]}:{LOCK_PATH}", check=False)
        after = _run_git("cat-file", "-e", f"{commit}:{LOCK_PATH}", check=False)
        if before.returncode != 0 and after.returncode == 0:
            candidates.append(commit)
    return candidates


def _lock_transition_commits(
    authority_source: str,
    predecessor_blob: str,
    target_bytes: bytes,
    head: str,
) -> list[str]:
    candidates = []
    commits = _git(
        "rev-list", "--reverse", "--ancestry-path", f"{authority_source}..{head}"
    ).splitlines()
    for commit in commits:
        parts = _git("rev-list", "--parents", "-n", "1", commit).split()
        parents = parts[1:]
        if len(parents) != 1:
            continue
        before = _run_git("show", f"{parents[0]}:{LOCK_PATH}", check=False)
        after = _run_git("show", f"{commit}:{LOCK_PATH}", check=False)
        before_blob = _run_git(
            "rev-parse", f"{parents[0]}:{LOCK_PATH}", check=False
        )
        if (
            before.returncode == 0
            and after.returncode == 0
            and before_blob.returncode == 0
            and before_blob.stdout.decode().strip() == predecessor_blob
            and after.stdout == target_bytes
        ):
            candidates.append(commit)
    return candidates


def test_recovered_history_tuple_is_exact() -> None:
    assert _git("rev-parse", f"{DEPLOYED}^{{tree}}") == DEPLOYED_TREE
    assert _git("rev-parse", f"{MAIN}^{{tree}}") == MAIN_TREE
    assert _git("rev-list", "--left-right", "--count", f"{MAIN}...{DEPLOYED}") == "0\t220"


def test_authority_lock_binds_reviewed_documents_and_paths() -> None:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    _validate_authority_lock(lock)


def test_authority_lock_has_one_direct_child_anchor() -> None:
    v1_candidates = _v1_lock_introducing_commits("HEAD")
    assert v1_candidates == [V1_LOCK_INTRODUCING_COMMIT]
    assert _git("rev-parse", f"{V1_LOCK_INTRODUCING_COMMIT}^") == V1_AUTHORITY_SOURCE
    assert _git("rev-parse", f"{V1_AUTHORITY_SOURCE}^{{tree}}") == (
        V1_AUTHORITY_SOURCE_TREE
    )
    assert _git("rev-parse", f"{V1_LOCK_INTRODUCING_COMMIT}:{LOCK_PATH}") == (
        V1_LOCK_BLOB
    )
    v1_bytes = _git_bytes("show", f"{V1_LOCK_INTRODUCING_COMMIT}:{LOCK_PATH}")
    assert "sha256:" + hashlib.sha256(v1_bytes).hexdigest() == V1_LOCK_SHA256

    v2_bytes = _git_bytes("show", f"{V2_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}")
    assert _git("rev-parse", f"{V2_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}") == (
        V2_LOCK_BLOB
    )
    assert "sha256:" + hashlib.sha256(v2_bytes).hexdigest() == V2_LOCK_SHA256
    v2 = json.loads(v2_bytes)
    assert v2["schema_version"] == 2
    assert v2["authority_source"] == {
        "commit": V2_AUTHORITY_SOURCE,
        "tree": V2_AUTHORITY_SOURCE_TREE,
    }
    assert v2["predecessor"] == {
        "authority_lock_blob": V1_LOCK_BLOB,
        "authority_lock_introducing_commit": V1_LOCK_INTRODUCING_COMMIT,
        "authority_lock_sha256": V1_LOCK_SHA256,
        "authority_source": {
            "commit": V1_AUTHORITY_SOURCE,
            "tree": V1_AUTHORITY_SOURCE_TREE,
        },
        "schema_version": 1,
    }
    v2_transitions = _lock_transition_commits(
        V2_AUTHORITY_SOURCE, V1_LOCK_BLOB, v2_bytes, "HEAD"
    )
    assert v2_transitions == [V2_LOCK_TRANSITION_COMMIT]
    assert _git("rev-parse", f"{V2_LOCK_TRANSITION_COMMIT}^") == V2_AUTHORITY_SOURCE
    assert _git(
        "diff-tree",
        "--no-commit-id",
        "--name-only",
        "-r",
        V2_LOCK_TRANSITION_COMMIT,
    ) == LOCK_PATH

    v3_bytes = _git_bytes("show", f"{V3_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}")
    assert _git("rev-parse", f"{V3_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}") == (
        V3_LOCK_BLOB
    )
    assert "sha256:" + hashlib.sha256(v3_bytes).hexdigest() == V3_LOCK_SHA256
    v3 = json.loads(v3_bytes)
    assert v3["schema_version"] == 3
    assert v3["authority_source"] == {
        "commit": V3_AUTHORITY_SOURCE,
        "tree": V3_AUTHORITY_SOURCE_TREE,
    }
    assert v3["predecessor"] == {
        "authority_lock_blob": V2_LOCK_BLOB,
        "authority_lock_sha256": V2_LOCK_SHA256,
        "authority_lock_transition_commit": V2_LOCK_TRANSITION_COMMIT,
        "authority_source": {
            "commit": V2_AUTHORITY_SOURCE,
            "tree": V2_AUTHORITY_SOURCE_TREE,
        },
        "schema_version": 2,
    }
    v3_transitions = _lock_transition_commits(
        V3_AUTHORITY_SOURCE, V2_LOCK_BLOB, v3_bytes, "HEAD"
    )
    assert v3_transitions == [V3_LOCK_TRANSITION_COMMIT]
    assert _git("rev-parse", f"{V3_LOCK_TRANSITION_COMMIT}^") == V3_AUTHORITY_SOURCE
    assert _git(
        "diff-tree",
        "--no-commit-id",
        "--name-only",
        "-r",
        V3_LOCK_TRANSITION_COMMIT,
    ) == LOCK_PATH

    v4_bytes = _git_bytes("show", f"{V4_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}")
    assert _git("rev-parse", f"{V4_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}") == (
        V4_LOCK_BLOB
    )
    assert "sha256:" + hashlib.sha256(v4_bytes).hexdigest() == V4_LOCK_SHA256
    v4 = json.loads(v4_bytes)
    assert v4["schema_version"] == 4
    assert v4["authority_source"] == {
        "commit": V4_AUTHORITY_SOURCE,
        "tree": V4_AUTHORITY_SOURCE_TREE,
    }
    assert v4["predecessor"] == {
        "authority_lock_blob": V3_LOCK_BLOB,
        "authority_lock_sha256": V3_LOCK_SHA256,
        "authority_lock_transition_commit": V3_LOCK_TRANSITION_COMMIT,
        "authority_source": {
            "commit": V3_AUTHORITY_SOURCE,
            "tree": V3_AUTHORITY_SOURCE_TREE,
        },
        "schema_version": 3,
    }
    v4_transitions = _lock_transition_commits(
        V4_AUTHORITY_SOURCE, V3_LOCK_BLOB, v4_bytes, "HEAD"
    )
    assert v4_transitions == [V4_LOCK_TRANSITION_COMMIT]
    assert _git("rev-parse", f"{V4_LOCK_TRANSITION_COMMIT}^") == V4_AUTHORITY_SOURCE
    assert _git(
        "diff-tree",
        "--no-commit-id",
        "--name-only",
        "-r",
        V4_LOCK_TRANSITION_COMMIT,
    ) == LOCK_PATH

    v5_bytes = _git_bytes("show", f"{V5_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}")
    assert _git("rev-parse", f"{V5_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}") == (
        V5_LOCK_BLOB
    )
    assert "sha256:" + hashlib.sha256(v5_bytes).hexdigest() == V5_LOCK_SHA256
    v5 = json.loads(v5_bytes)
    assert v5["schema_version"] == 5
    assert v5["authority_source"] == {
        "commit": V5_AUTHORITY_SOURCE,
        "tree": V5_AUTHORITY_SOURCE_TREE,
    }
    assert v5["predecessor"] == {
        "authority_lock_blob": V4_LOCK_BLOB,
        "authority_lock_sha256": V4_LOCK_SHA256,
        "authority_lock_transition_commit": V4_LOCK_TRANSITION_COMMIT,
        "authority_source": {
            "commit": V4_AUTHORITY_SOURCE,
            "tree": V4_AUTHORITY_SOURCE_TREE,
        },
        "schema_version": 4,
    }
    v5_transitions = _lock_transition_commits(
        V5_AUTHORITY_SOURCE, V4_LOCK_BLOB, v5_bytes, "HEAD"
    )
    assert v5_transitions == [V5_LOCK_TRANSITION_COMMIT]
    assert _git("rev-parse", f"{V5_LOCK_TRANSITION_COMMIT}^") == V5_AUTHORITY_SOURCE
    assert _git(
        "diff-tree",
        "--no-commit-id",
        "--name-only",
        "-r",
        V5_LOCK_TRANSITION_COMMIT,
    ) == LOCK_PATH

    v6_bytes = _git_bytes("show", f"{V6_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}")
    assert _git("rev-parse", f"{V6_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}") == (
        V6_LOCK_BLOB
    )
    assert "sha256:" + hashlib.sha256(v6_bytes).hexdigest() == V6_LOCK_SHA256
    v6 = json.loads(v6_bytes)
    assert v6["schema_version"] == 6
    assert v6["authority_source"] == {
        "commit": V6_AUTHORITY_SOURCE,
        "tree": V6_AUTHORITY_SOURCE_TREE,
    }
    assert v6["predecessor"] == {
        "authority_lock_blob": V5_LOCK_BLOB,
        "authority_lock_sha256": V5_LOCK_SHA256,
        "authority_lock_transition_commit": V5_LOCK_TRANSITION_COMMIT,
        "authority_source": {
            "commit": V5_AUTHORITY_SOURCE,
            "tree": V5_AUTHORITY_SOURCE_TREE,
        },
        "schema_version": 5,
    }
    assert v6["companion_remediation_authority"] == (
        COMPANION_REMEDIATION_AUTHORITY
    )
    v6_transitions = _lock_transition_commits(
        V6_AUTHORITY_SOURCE, V5_LOCK_BLOB, v6_bytes, "HEAD"
    )
    assert v6_transitions == [V6_LOCK_TRANSITION_COMMIT]
    assert _git("rev-parse", f"{V6_LOCK_TRANSITION_COMMIT}^") == V6_AUTHORITY_SOURCE
    assert _git(
        "diff-tree",
        "--no-commit-id",
        "--name-only",
        "-r",
        V6_LOCK_TRANSITION_COMMIT,
    ) == LOCK_PATH

    v7_bytes = _git_bytes("show", f"{V7_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}")
    assert _git("rev-parse", f"{V7_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}") == (
        V7_LOCK_BLOB
    )
    assert "sha256:" + hashlib.sha256(v7_bytes).hexdigest() == V7_LOCK_SHA256
    v7 = json.loads(v7_bytes)
    assert v7["schema_version"] == 7
    assert v7["authority_source"] == {
        "commit": V7_AUTHORITY_SOURCE,
        "tree": V7_AUTHORITY_SOURCE_TREE,
    }
    assert v7["predecessor"] == {
        "authority_lock_blob": V6_LOCK_BLOB,
        "authority_lock_sha256": V6_LOCK_SHA256,
        "authority_lock_transition_commit": V6_LOCK_TRANSITION_COMMIT,
        "authority_source": {
            "commit": V6_AUTHORITY_SOURCE,
            "tree": V6_AUTHORITY_SOURCE_TREE,
        },
        "schema_version": 6,
    }
    assert v7["companion_authority"] == V7_COMPANION_AUTHORITY
    assert v7["companion_validation_evidence"] == (
        V7_COMPANION_VALIDATION_EVIDENCE
    )
    v7_transitions = _lock_transition_commits(
        V7_AUTHORITY_SOURCE, V6_LOCK_BLOB, v7_bytes, "HEAD"
    )
    assert v7_transitions == [V7_LOCK_TRANSITION_COMMIT]
    assert _git("rev-parse", f"{V7_LOCK_TRANSITION_COMMIT}^") == (
        V7_AUTHORITY_SOURCE
    )
    assert _git(
        "diff-tree",
        "--no-commit-id",
        "--name-only",
        "-r",
        V7_LOCK_TRANSITION_COMMIT,
    ) == LOCK_PATH

    v8_bytes = _git_bytes("show", f"{V8_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}")
    assert _git("rev-parse", f"{V8_LOCK_TRANSITION_COMMIT}:{LOCK_PATH}") == (
        V8_LOCK_BLOB
    )
    assert "sha256:" + hashlib.sha256(v8_bytes).hexdigest() == V8_LOCK_SHA256
    v8 = json.loads(v8_bytes)
    assert v8["schema_version"] == 8
    assert v8["authority_source"] == {
        "commit": V8_AUTHORITY_SOURCE,
        "tree": V8_AUTHORITY_SOURCE_TREE,
    }
    assert v8["predecessor"] == {
        "authority_lock_blob": V7_LOCK_BLOB,
        "authority_lock_sha256": V7_LOCK_SHA256,
        "authority_lock_transition_commit": V7_LOCK_TRANSITION_COMMIT,
        "authority_source": {
            "commit": V7_AUTHORITY_SOURCE,
            "tree": V7_AUTHORITY_SOURCE_TREE,
        },
        "schema_version": 7,
    }
    assert v8["companion_authority"] == COMPANION_AUTHORITY
    assert v8["companion_validation_evidence"] == COMPANION_VALIDATION_EVIDENCE
    v8_transitions = _lock_transition_commits(
        V8_AUTHORITY_SOURCE, V7_LOCK_BLOB, v8_bytes, "HEAD"
    )
    assert v8_transitions == [V8_LOCK_TRANSITION_COMMIT]
    assert _git("rev-parse", f"{V8_LOCK_TRANSITION_COMMIT}^") == (
        V8_AUTHORITY_SOURCE
    )
    assert _git(
        "diff-tree",
        "--no-commit-id",
        "--name-only",
        "-r",
        V8_LOCK_TRANSITION_COMMIT,
    ) == LOCK_PATH

    transitions = _lock_transition_commits(
        AUTHORITY_SOURCE, V8_LOCK_BLOB, LOCK.read_bytes(), "HEAD"
    )
    assert transitions == [V9_LOCK_TRANSITION_COMMIT]
    current_transition = transitions[0]
    assert _git("rev-parse", f"{current_transition}^") == AUTHORITY_SOURCE
    assert (
        len(_git("rev-list", "--parents", "-n", "1", current_transition).split())
        == 2
    )
    assert _git(
        "diff-tree", "--no-commit-id", "--name-only", "-r", current_transition
    ) == (
        LOCK_PATH
    )
    assert LOCK.read_bytes() == _git_bytes(
        "show", f"{current_transition}:{LOCK_PATH}"
    )


def test_authority_lock_rejects_document_and_path_digest_drift() -> None:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    document_drift = copy.deepcopy(lock)
    document_drift["documents"][0]["sha256"] = "sha256:" + "0" * 64
    with pytest.raises(AssertionError):
        _validate_authority_lock(document_drift)
    predecessor_drift = copy.deepcopy(lock)
    predecessor_drift["predecessor"]["authority_lock_blob"] = "0" * 40
    with pytest.raises(AssertionError):
        _validate_authority_lock(predecessor_drift)
    path_drift = copy.deepcopy(lock)
    path_drift["final_changed_paths"].append("unexpected")
    with pytest.raises(AssertionError):
        _validate_authority_lock(path_drift)
    digest_drift = copy.deepcopy(lock)
    digest_drift["final_changed_paths_sha256"] = "sha256:" + "0" * 64
    with pytest.raises(AssertionError):
        _validate_authority_lock(digest_drift)
    hosted_drift = copy.deepcopy(lock)
    hosted_drift["hosted_qualification_amendment"][
        "accounting_direct_dependencies"
    ].append("unexpected==0")
    with pytest.raises(AssertionError):
        _validate_authority_lock(hosted_drift)
    provenance_drift = copy.deepcopy(lock)
    provenance_drift["hosted_qualification_amendment"][
        "psycopg2_lock_provenance"
    ]["sha256"] = "sha256:" + "0" * 64
    with pytest.raises(AssertionError):
        _validate_authority_lock(provenance_drift)


def test_main_push_marker_is_canonical_and_bound_to_current_authority() -> None:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    transitions = _lock_transition_commits(
        AUTHORITY_SOURCE, V8_LOCK_BLOB, LOCK.read_bytes(), "HEAD"
    )
    assert transitions == [V9_LOCK_TRANSITION_COMMIT]
    documents = {item["path"]: item for item in lock["documents"]}
    plan_path, design_path = AUTHORITY_DOCUMENTS
    inventory = _accounting_ast_inventory()
    inventory_bytes = _canonical_inventory_bytes(inventory)
    assert inventory["classifier_sha256"] == ACCOUNTING_CLASSIFIER_SHA256
    assert "sha256:" + hashlib.sha256(inventory_bytes).hexdigest() == (
        HISTORICAL_AST_INVENTORY_SHA256
    )
    safe_sha256 = "sha256:" + hashlib.sha256(SAFE_NODEIDS.read_bytes()).hexdigest()
    expected = {
        "amendment_design": documents[design_path],
        "authority_lock_sha256": "sha256:"
        + hashlib.sha256(LOCK.read_bytes()).hexdigest(),
        "authority_lock_transition_commit": transitions[0],
        "authority_source": lock["authority_source"],
        "canonical_plan": documents[plan_path],
        "companion_authority": lock["companion_authority"],
        "current_accounting_static": {
            "classifier_version": inventory["classifier_version"],
            "inventory_sha256": "sha256:"
            + hashlib.sha256(inventory_bytes).hexdigest(),
            "safe_nodeids_sha256": safe_sha256,
            "sources": inventory["sources"],
        },
        "deployed_anchor": lock["deployed_anchor"],
        "final_changed_paths_sha256": lock["final_changed_paths_sha256"],
        "github_repository": lock["github_repository"],
        "lineage": lock["lineage"],
        "predecessor": {
            "marker_blob": V2_MARKER_BLOB,
            "marker_introducing_commit": MANIFEST_INTRODUCING_COMMIT,
            "marker_sha256": V2_MARKER_SHA256,
            "schema_version": 2,
        },
        "runtime_authority": False,
        "schema_version": 3,
    }
    marker = json.loads(MARKER.read_text(encoding="utf-8"))
    assert marker == expected
    assert MARKER.read_bytes() == (
        json.dumps(marker, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode()


def test_accounting_ast_inventory_is_deterministic_and_safe() -> None:
    first = _current_accounting_ast_inventory()
    second = _current_accounting_ast_inventory()
    first_bytes = _canonical_inventory_bytes(first)
    assert first_bytes == _canonical_inventory_bytes(second)
    assert first["schema_version"] == 1
    assert first["classifier_version"] == "baseline-v2-static-ast-v2"
    assert first["classifier_sha256"] == ACCOUNTING_CLASSIFIER_SHA256
    assert first["sources"] == {
        "tests/accounting/conftest.py": CURRENT_ACCOUNTING_CONFTEST_SHA256,
        "tests/accounting/test_release_lane.py": CURRENT_RELEASE_LANE_SHA256,
    }
    assert "sha256:" + hashlib.sha256(first_bytes).hexdigest() == (
        CURRENT_AST_INVENTORY_SHA256
    )
    records = first["records"]
    assert len(records) == 104
    assert [record["node_id"] for record in records] == sorted(
        record["node_id"] for record in records
    )
    safe = tuple(
        record["node_id"]
        for record in records
        if record["disposition"] == "safe"
    )
    assert safe == MANDATORY_STATIC_NODEIDS
    by_id = {record["node_id"]: record for record in records}
    for node_id in MANDATORY_STATIC_NODEIDS:
        record = by_id[node_id]
        if EXPECTED_BRIDGE_SYMBOLS[node_id]:
            assert record["reason_codes"] == ["approved_fixed_bridge"]
            assert record["fallback_records"] == [
                "tests/accounting/conftest.py::_runtime_source_files:root.rglob('*')"
            ]
            assert {
                process["argv"] for process in record["process_records"]
            } == {
                "git -C <repo-root> ls-files -z",
                "git -C <repo-root> rev-parse --show-toplevel",
            }
            assert all(
                process["approved"] for process in record["process_records"]
            )
            assert record["bridge_edges"]
        else:
            assert record["reason_codes"] == ["approved_pure_static"]
            assert record["fallback_records"] == []
            assert record["process_records"] == []
            assert record["bridge_edges"] == []
    for rejected in (
        "tests/accounting/test_release_lane.py::test_ntcore_wheel_builder_isolates_parallel_exports",
        "tests/accounting/test_release_lane.py::test_unknown_phase_is_rejected",
    ):
        assert by_id[rejected]["disposition"] == "unsafe"
    assert first_bytes.endswith(b"\n")


def test_accounting_ast_inventory_canonicalization_detects_semantic_change() -> None:
    inventory = _current_accounting_ast_inventory()
    reordered = copy.deepcopy(inventory)
    reordered["records"] = list(reversed(reordered["records"]))
    assert _canonical_inventory_bytes(inventory) == _canonical_inventory_bytes(
        reordered
    )
    changed = copy.deepcopy(inventory)
    changed["records"][0]["reason_codes"].append("semantic-drift")
    assert _canonical_inventory_bytes(inventory) != _canonical_inventory_bytes(changed)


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
    assert re.fullmatch(
        r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", manifest["evidence_run_id"]
    )
    assert DIGEST.fullmatch(manifest["safe_nodeids_sha256"])
    assert manifest["ast_inventory_path"] == "accounting_static_ast_inventory.json"
    assert DIGEST.fullmatch(manifest["ast_inventory_sha256"])
    safe_bytes = SAFE_NODEIDS.read_bytes()
    assert manifest["safe_nodeids_sha256"] == (
        "sha256:" + hashlib.sha256(safe_bytes).hexdigest()
    )
    assert tuple(SAFE_NODEIDS.read_text(encoding="utf-8").splitlines()) == (
        MANDATORY_STATIC_NODEIDS
    )
    assert manifest["ast_inventory_sha256"] == FROZEN_AST_INVENTORY_SHA256
    historical_release = _git_bytes(
        "show",
        f"{MANIFEST_INTRODUCING_COMMIT}:tests/accounting/test_release_lane.py",
    )
    assert "sha256:" + hashlib.sha256(historical_release).hexdigest() == (
        FROZEN_RELEASE_LANE_SHA256
    )
    for entry in entries:
        assert set(entry) == ENTRY_FIELDS
        expected = EXPECTED_CONTRACTS[entry["id"]]
        for name in IMMUTABLE_FIELDS:
            assert entry[name] == expected[name]
        assert entry["affected_paths"] == sorted(set(entry["affected_paths"]))
        assert entry["allowed_paths"] == sorted(set(entry["allowed_paths"]))
        assert isinstance(entry["red_exit_status"], int)
        assert entry["red_exit_status"] != 0
        assert Path(entry["red_evidence_path"]).name == entry["red_evidence_path"]
        assert DIGEST.fullmatch(entry["red_sha256"])
        assert entry["contract_sha256"] == _contract_sha(entry)
        if entry["disposition"] == expected["initial_disposition"]:
            assert entry["resolution"] == ""
            assert entry["green_exit_status"] is None
            assert entry["green_evidence_path"] == ""
            assert entry["green_sha256"] == ""
        else:
            assert entry["disposition"] in FINAL_DISPOSITIONS
            assert entry["resolution"]
            assert entry["green_exit_status"] == 0
            assert Path(entry["green_evidence_path"]).name == entry[
                "green_evidence_path"
            ]
            assert DIGEST.fullmatch(entry["green_sha256"])


def test_manifest_contract_matches_introducing_commit() -> None:
    manifest_path = MANIFEST.relative_to(ROOT).as_posix()
    marker_path = MARKER.relative_to(ROOT).as_posix()
    original_bytes = _git_bytes(
        "show", f"{MANIFEST_INTRODUCING_COMMIT}:{manifest_path}"
    )
    original = json.loads(original_bytes)
    assert original_bytes == (
        json.dumps(original, sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    ).encode()
    assert [entry["id"] for entry in original["entries"]] == sorted(EXPECTED_IDS)
    for entry in original["entries"]:
        expected = EXPECTED_CONTRACTS[entry["id"]]
        for field in IMMUTABLE_FIELDS:
            assert entry[field] == expected[field]
        assert entry["contract_sha256"] == _contract_sha(entry)
        assert entry["disposition"] == expected["initial_disposition"]
        assert entry["resolution"] == ""
        assert entry["green_exit_status"] is None
        assert entry["green_evidence_path"] == ""
        assert entry["green_sha256"] == ""
    predecessor_bytes = _git_bytes(
        "show", f"{MANIFEST_INTRODUCING_COMMIT}:{marker_path}"
    )
    assert _git("rev-parse", f"{MANIFEST_INTRODUCING_COMMIT}:{marker_path}") == (
        V2_MARKER_BLOB
    )
    assert "sha256:" + hashlib.sha256(predecessor_bytes).hexdigest() == (
        V2_MARKER_SHA256
    )
    marker = json.loads(MARKER.read_text(encoding="utf-8"))
    assert marker["predecessor"] == {
        "marker_blob": V2_MARKER_BLOB,
        "marker_introducing_commit": MANIFEST_INTRODUCING_COMMIT,
        "marker_sha256": V2_MARKER_SHA256,
        "schema_version": 2,
    }


def test_manifest_current_state_preserves_immutable_projection() -> None:
    manifest_path = MANIFEST.relative_to(ROOT).as_posix()
    original = json.loads(
        _git_bytes("show", f"{MANIFEST_INTRODUCING_COMMIT}:{manifest_path}")
    )
    current = _manifest()
    assert set(original) == set(current)
    for field in set(original) - {"entries"}:
        assert current[field] == original[field]
    assert len(current["entries"]) == len(original["entries"])
    for current_entry, original_entry in zip(
        current["entries"], original["entries"], strict=True
    ):
        assert current_entry["id"] == original_entry["id"]
        for field in set(ENTRY_FIELDS) - MUTABLE_FIELDS:
            assert current_entry[field] == original_entry[field]
    safe_bytes = SAFE_NODEIDS.read_bytes()
    assert current["safe_nodeids_sha256"] == (
        "sha256:" + hashlib.sha256(safe_bytes).hexdigest()
    )
    assert current["ast_inventory_sha256"] == FROZEN_AST_INVENTORY_SHA256


def test_failure_manifest_is_exit_ready() -> None:
    entries = _manifest()["entries"]
    for entry in entries:
        assert entry["disposition"] in FINAL_DISPOSITIONS
        assert entry["resolution"]
        assert entry["green_exit_status"] == 0
        assert Path(entry["green_evidence_path"]).name == entry["green_evidence_path"]
        assert DIGEST.fullmatch(entry["green_sha256"])


def test_schema_v9_repository_authority_requires_marker_v3_successor() -> None:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    assert lock["schema_version"] == 9
    assert lock["github_repository"] == "neelmusic11/Nautilus_Trader_V3"
    assert lock["companion_authority"] == COMPANION_AUTHORITY
    assert lock["companion_remediation_authority"] == (
        COMPANION_REMEDIATION_AUTHORITY
    )
    assert lock["companion_validation_evidence"] == COMPANION_VALIDATION_EVIDENCE
    assert lock["hosted_qualification_amendment"] == (
        _hosted_qualification_from_canonical_plan()
    )
    marker = json.loads(MARKER.read_text(encoding="utf-8"))
    assert marker["schema_version"] == 3
    assert marker["github_repository"] == lock["github_repository"]
    assert marker["companion_authority"] == lock["companion_authority"]
    assert marker["current_accounting_static"]["inventory_sha256"].startswith(
        "sha256:"
    )


def test_companion_portability_sources_require_exact_clean_authority() -> None:
    release_source = CURRENT_RELEASE_LANE.read_text(encoding="utf-8")
    nt004_source = (ROOT / "tests/test_nt004_no_v1_imports.py").read_text(
        encoding="utf-8"
    )
    home_specific = "/home" + "/neelesh"
    worktree_specific = ".config/" + "superpowers/worktrees"
    for source in (release_source, nt004_source):
        assert home_specific not in source
        assert worktree_specific not in source
        assert 'os.environ["STRATEGIES_REPO"]' in source
        assert 'os.environ["STRATEGIES_COMMIT"]' in source
        assert "rev-parse" in source
        assert "status" in source
        assert "--porcelain=v1" in source
    assert "NT_V3_NS_STRATEGIES_DIR" not in nt004_source
    assert "pytest.skip" not in nt004_source
    assert "REPO_ROOT.parent" not in nt004_source


def test_static_accounting_route_uses_exact_companion_checkout_and_nodes() -> None:
    import yaml

    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    steps = workflow["jobs"]["accounting-contract"]["steps"]
    checkout = next(
        step
        for step in steps
        if step.get("name")
        == "Checkout pinned legacy baseline authority companion source (static route)"
    )
    static_condition = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'true' }}"
    )
    assert checkout["if"] == static_condition
    assert checkout["uses"] == CHECKOUT_ACTION
    assert checkout["with"] == {
        "repository": "neelmusic11/Nautilus_Strategies",
        "ref": "6459d02e87c91940a77d3e11556e36595e1b28d8",
        "path": "_companion/Nautilus_Strategies",
        "fetch-depth": 1,
        "persist-credentials": False,
    }
    run_step = next(
        step
        for step in steps
        if step.get("name") == "Pinned legacy baseline authority static contracts"
    )
    assert run_step["if"] == static_condition
    assert run_step["env"] == {
        "STRATEGIES_COMMIT": "6459d02e87c91940a77d3e11556e36595e1b28d8",
        "STRATEGIES_REPO": "${{ github.workspace }}/_companion/Nautilus_Strategies",
    }
    run = run_step["run"]
    nodeids = (
        "tests/accounting/test_release_lane.py::test_phase4_task44_manifest_records_every_changed_source",
        "tests/accounting/test_release_lane.py::test_phase4_task44_checkpoint_accepts_final_source_manifests",
        "tests/accounting/test_release_lane.py::test_task47_demo_reset_packet_binds_six_strategy_identities_and_overlays",
        "tests/accounting/test_release_lane.py::test_task47_futures_ceiling_matches_reviewed_regime_sources",
        "tests/test_nt004_no_v1_imports.py::test_nt004_no_new_v1_imports_in_ns_strategies",
    )
    assert all(run.count(node_id) == 1 for node_id in nodeids)
    assert run.count("::test_") == len(nodeids)
    assert "mktemp -d -p" in run
    assert "--basetemp" in run
    assert "PYTHONDONTWRITEBYTECODE=1" in run
    assert "-p no:cacheprovider" in run


def test_baseline_route_classifier_event_matrix() -> None:
    exact_pr = {
        "after": "2" * 40,
        "authority_valid": True,
        "base_is_ancestor": True,
        "base_ref": "main",
        "base_repo": GITHUB_REPOSITORY,
        "base_sha": MAIN,
        "before": "1" * 40,
        "event_name": "pull_request",
        "head_path_set_matches": True,
        "head_ref": "codex/subaccount-baseline-v2",
        "head_repo": GITHUB_REPOSITORY,
        "history_complete": True,
        "marker_after_exists": True,
        "marker_before_exists": False,
        "marker_touched": True,
        "marker_unchanged": False,
        "marker_valid": True,
        "merge_base_matches": True,
        "ref": "refs/pull/1/merge",
        "repository": GITHUB_REPOSITORY,
    }
    assert _classify_baseline_event(exact_pr) == "static"
    for field in (
        "authority_valid",
        "base_is_ancestor",
        "head_path_set_matches",
        "history_complete",
        "marker_valid",
        "merge_base_matches",
    ):
        changed = {**exact_pr, field: False}
        assert _classify_baseline_event(changed) == "blocked"
    assert (
        _classify_baseline_event(
            {**exact_pr, "head_repo": "fork/NT-V3"}
        )
        == "blocked"
    )
    assert (
        _classify_baseline_event({**exact_pr, "head_ref": "feature/unrelated"})
        == "ordinary"
    )
    for changed in (
        {**exact_pr, "base_ref": "release"},
        {**exact_pr, "base_repo": "fork/NT-V3"},
        {**exact_pr, "base_sha": "3" * 40},
        {**exact_pr, "head_repo": ""},
        {**exact_pr, "marker_after_exists": False},
        {**exact_pr, "marker_before_exists": True},
        {**exact_pr, "marker_touched": False},
        {**exact_pr, "marker_unchanged": True},
        {**exact_pr, "repository": "fork/NT-V3"},
    ):
        assert _classify_baseline_event(changed) == "blocked"
    candidate_push = {
        **exact_pr,
        "event_name": "push",
        "ref": "refs/heads/main",
        "base_ref": "",
        "head_ref": "",
        "marker_before_exists": False,
        "marker_after_exists": True,
        "marker_touched": True,
    }
    assert _classify_baseline_event(candidate_push) == "blocked"
    later_main = {
        **candidate_push,
        "marker_before_exists": True,
        "marker_touched": False,
        "marker_unchanged": True,
    }
    assert _classify_baseline_event(later_main) == "ordinary"
    assert (
        _classify_baseline_event({**later_main, "before": "0" * 40}) == "blocked"
    )
    assert (
        _classify_baseline_event(
            {**later_main, "event_name": "push", "ref": "refs/heads/feature"}
        )
        == "ordinary"
    )
    for malformed in (
        {**exact_pr, "head_ref": ""},
        {**exact_pr, "head_ref": "feature/unrelated", "after": ""},
        {**later_main, "event_name": "push", "ref": ""},
        {
            **later_main,
            "event_name": "push",
            "ref": "refs/heads/feature",
            "before": "0" * 40,
        },
    ):
        assert _classify_baseline_event(malformed) == "blocked"
    assert _classify_baseline_event({**exact_pr, "event_name": "workflow_run"}) == (
        "blocked"
    )


def _require_case_retention(jobs, ordinary):
    retained = []
    for job, producer, groups in (
        ("test", "foundation", ("foundation", "commands")),
        ("accounting-contract", "isolated", ("isolated",)),
        ("accounting-contract", "migration", ("strategy", "migration")),
    ):
        steps = jobs[job]["steps"]
        producer_id = f"cases_{producer}"
        matches = [i for i, step in enumerate(steps) if step.get("id") == producer_id]
        assert len(matches) == 1
        index = matches[0]
        assert steps[index]["name"] == f"Require {producer} case inventory"
        assert steps[index]["if"] == ordinary
        assert "continue-on-error" not in steps[index]
        assert index + 1 < len(steps)
        upload = steps[index + 1]
        block = "-".join(groups)
        artifact = (
            "nt-v4-${{ github.run_id }}-${{ github.run_attempt }}-"
            "${{ github.job }}-" + block
        )
        assert upload == {
            "name": f"Retain V4 {block} case reports",
            "if": ordinary.removesuffix(" }}") + f" && steps.{producer_id}.outcome == 'success' " + "}}",
            "uses": UPLOAD_ARTIFACT_ACTION,
            "with": {
                "name": artifact,
                "path": "".join(
                    "${{ runner.temp }}/" + artifact + f"/{group}\n" for group in groups
                ),
                "if-no-files-found": "error",
                "retention-days": 1,
            },
        }
        retained.append(upload)

    uploads = [
        step for job in jobs.values() for step in job["steps"]
        if step.get("uses", "").startswith("actions/upload-artifact@")
    ]
    assert len(uploads) == len(retained) + 2  # Existing accounting and PF9 evidence.
    return retained


def test_case_retention_rejects_drift():
    # The route classifier imports this file with an empty pytest stub.
    for drift in (
        "always", "failure", "other_producer", "parent", "workspace", "missing_ok",
        "mutable_action", "duplicate", "late", "no_attempt", "continue",
    ):
        _check_retention_drift(drift)


def _check_retention_drift(drift):
    import yaml

    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_bytes())["jobs"]
    steps = jobs["accounting-contract"]["steps"]
    producer = next(s for s in steps if s.get("name") == "Require migration case inventory")
    ordinary = producer["if"]
    upload = _require_case_retention(jobs, ordinary)[-1]
    options = upload["with"]
    if drift == "always":
        upload["if"] = "${{ always() }}"
    elif drift == "failure":
        upload["if"] = upload["if"].replace("outcome == 'success'", "outcome == 'failure'")
    elif drift == "other_producer":
        upload["if"] = upload["if"].replace("cases_migration", "cases_isolated")
    elif drift == "parent":
        options["path"] = options["path"].splitlines()[0].rsplit("/", 1)[0]
    elif drift == "workspace":
        options["path"] += "${{ github.workspace }}/**\n"
    elif drift == "missing_ok":
        options["if-no-files-found"] = "warn"
    elif drift == "mutable_action":
        upload["uses"] = "actions/upload-artifact@v4"
    elif drift == "duplicate":
        steps.append(copy.deepcopy(upload))
    elif drift == "late":
        steps.insert(steps.index(upload), {"run": "true", "if": ordinary})
    elif drift == "no_attempt":
        options["name"] = options["name"].replace("-${{ github.run_attempt }}", "")
    else:
        upload["continue-on-error"] = True
    with pytest.raises(AssertionError):
        _require_case_retention(jobs, ordinary)


def test_baseline_pr_route_is_static_and_candidate_main_push_is_blocked() -> None:
    import yaml

    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    )
    jobs = workflow["jobs"]
    route = jobs["baseline-route"]
    assert route["name"] == "Classify baseline v2 CI route"
    assert route["outputs"] == {
        "static_route": "${{ steps.classify.outputs.static_route }}",
        "m2a_route": "${{ steps.m2a-route.outputs.m2a_route }}",
    }
    route_steps = route["steps"]
    assert route_steps[0]["name"] == "Baseline v2 storage preflight"
    route_preflight = route_steps[0]["run"]
    for required in (
        'os.environ["HOME"]',
        'os.environ["RUNNER_TEMP"]',
        'os.environ["GITHUB_WORKSPACE"]',
        "2 * 1024**3",
        "10 * 1024**3",
    ):
        assert required in route_preflight
    assert route_steps[1]["name"] == "Set up Python 3.12 for baseline classifier"
    assert route_steps[1]["uses"] == SETUP_PYTHON_ACTION
    assert route_steps[1]["with"] == {"python-version": "3.12"}
    assert route_steps[2]["uses"] == CHECKOUT_ACTION
    assert route_steps[2]["with"] == {
        "fetch-depth": 0,
        "persist-credentials": False,
    }
    assert route_steps[3]["name"] == "Classify M2A validation route"
    assert route_steps[3]["id"] == "m2a-route"
    m2a_classifier = route_steps[3]["run"]
    for required in (
        "codex/nt-v4-foundation",
        "m2a_route=false",
        "m2a_route=true",
    ):
        assert required in m2a_classifier
    assert route_steps[4]["name"] == "Classify baseline v2 CI route"
    assert route_steps[4]["id"] == "classify"
    classifier = route_steps[4]["run"]
    for required in (
        "BASELINE_V2_AUTHORITY_LOCK.json",
        "BASELINE_V2_MAIN_PUSH_MARKER.json",
        "FAILURE_SCOPE_MANIFEST.json",
        "04d345052f2959262a17c9b599e9a3f40bb5ae74",
        "_accounting_ast_inventory",
        "bound_paths",
        "deployed_anchor",
        "test_failure_manifest_is_frozen_and_complete",
        "static_route=true",
        "static_route=false",
    ):
        assert required in classifier
    assert "fetch-depth: 0" not in classifier
    assert classifier.count("static_route=true") == 1
    assert classifier.count("static_route=false") == 1
    for prohibited in (
        "apt-get",
        "docker build",
        "npm install",
        "pip install",
        "playwright install",
        "test-accounting-release.sh phase",
    ):
        assert prohibited not in classifier.lower()
    embedded_prefix = "outcome=\"$(python3 - <<'PY'\n"
    embedded_suffix = "\nPY\n)\""
    embedded = classifier.split(embedded_prefix, 1)[1].split(embedded_suffix, 1)[0]
    ast.parse(embedded, filename="baseline-route-inline-classifier.py")
    new_branch_guard = (
        'if event_name == "push" and event_ref != "refs/heads/main":'
    )
    endpoint_guard = "if not nonzero_sha(before) or not nonzero_sha(after):"
    assert new_branch_guard in embedded
    assert embedded.index(new_branch_guard) < embedded.index(endpoint_guard)
    assert 'before != "0" * 40' in embedded
    new_branch_run = subprocess.run(
        ["python3", "-c", embedded],
        cwd=ROOT,
        env={
            **os.environ,
            "EVENT_NAME": "push",
            "EVENT_REF": "refs/heads/codex/nt-v4-github-governance",
            "EVENT_REPOSITORY": GITHUB_REPOSITORY,
            "EVENT_BEFORE": "0" * 40,
            "EVENT_AFTER": _git("rev-parse", "HEAD"),
            "PR_BASE_REF": "",
            "PR_BASE_SHA": "",
            "PR_BASE_REPOSITORY": "",
            "PR_HEAD_REF": "",
            "PR_HEAD_SHA": "",
            "PR_HEAD_REPOSITORY": "",
            "M2A_ROUTE": "false",
        },
        check=False,
        capture_output=True,
        text=True,
    )
    assert new_branch_run.returncode == 0, new_branch_run.stderr
    assert new_branch_run.stdout.strip() == "ordinary"
    assert "governance.V8_LOCK_BLOB" in embedded
    assert "governance.V7_LOCK_BLOB" not in embedded

    lint_static = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'true' }}"
    )
    lint_nonstatic = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' }}"
    )
    lint_ordinary = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' && "
        "needs.baseline-route.outputs.m2a_route != 'true' }}"
    )
    lint_m2a = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' && "
        "needs.baseline-route.outputs.m2a_route == 'true' }}"
    )
    dependent_static = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'true' }}"
    )
    dependent_nonstatic = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' }}"
    )
    dependent_ordinary = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' && "
        "needs.baseline-route.outputs.m2a_route != 'true' }}"
    )
    dependent_m2a = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' && "
        "needs.baseline-route.outputs.m2a_route == 'true' }}"
    )
    dependent_m2a_confirmation = (
        "${{ needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.m2a_route == 'true' }}"
    )

    # Reviewed strategy pins are independent of both the workflow and fleet lock.
    historical_revision = "43769b2203286a7dd00a0370a486e575aaaf96f7"
    historical_commit = "dabda68f268b997dcb3030ca798c12eb4735370b"
    candidate_commit = "bb498649f9ecee152c397d2d7f8a731496609905"
    historical_workflow = yaml.safe_load(
        _git_bytes("show", f"{historical_revision}:.github/workflows/ci.yml")
    )
    historical_job = historical_workflow["jobs"]["test"]
    fleet_path = "config/v4/fleet.lock.yaml"
    historical_lock = yaml.safe_load(
        _git_bytes("show", f"{historical_revision}:{fleet_path}")
    )
    candidate_lock = yaml.safe_load((ROOT / fleet_path).read_bytes())

    for job_name, expected_needs in {
        "lint": {"baseline-route"},
        "test": {"baseline-route", "lint"},
        "accounting-contract": {"baseline-route", "lint"},
    }.items():
        job = jobs[job_name]
        needs = job["needs"]
        assert set(needs if isinstance(needs, list) else [needs]) == expected_needs
        assert job["if"] == "${{ always() }}"
        expected_env = {
            "NTV3_BASELINE_STATIC_ROUTE": (
                "${{ needs.baseline-route.outputs.static_route }}"
            ),
            "NTV4_M2A_ROUTE": "${{ needs.baseline-route.outputs.m2a_route }}",
        }
        if job_name != "lint":
            expected_env.update(
                {
                    "LEGACY_BASELINE_STRATEGIES_COMMIT": (
                        COMPANION_AUTHORITY["commit"]
                    ),
                    "LEGACY_BASELINE_STRATEGIES_REPO": (
                        "${{ github.workspace }}/_legacy_baseline/"
                        "Nautilus_Strategies"
                    ),
                }
            )
        if job_name == "test":
            expected_env.update(
                {
                    "NTV4_FLEET_STRATEGY_COMMIT": candidate_commit,
                    "NTV4_FLEET_STRATEGY_REPO": (
                        "${{ github.workspace }}/_v4_provenance/"
                        "Nautilus_Strategies"
                    ),
                }
            )
            assert historical_job["env"] == {
                **expected_env,
                "NTV4_FLEET_STRATEGY_COMMIT": historical_commit,
            }
        assert job["env"] == expected_env
        assert job["steps"][0]["name"] == "Validate baseline route dependency"
        gate = job["steps"][0]["run"]
        assert "baseline-route" in gate
        assert "static route output" in gate
        assert "M2A route output" in gate
        if job_name != "lint":
            assert "lint" in gate

    for test_job, fleet_lock, commit, tree in (
        (
            historical_job,
            historical_lock,
            historical_commit,
            "9ca210fad5f876f314a84600bb3aed5dab64a85e",
        ),
        (
            jobs["test"],
            candidate_lock,
            candidate_commit,
            "d852a6f088b948f7a81fe723c66f95c962cf7f85",
        ),
    ):
        checkouts = [
            step
            for step in test_job["steps"]
            if step.get("name") == "Checkout fleet-locked strategy-main V4 provenance"
        ]
        assert len(checkouts) == 1
        assert checkouts[0]["if"] == dependent_ordinary
        assert checkouts[0]["uses"] == CHECKOUT_ACTION
        assert checkouts[0]["with"] == {
            "repository": "neelmusic11/Nautilus_Strategies",
            "ref": commit,
            "path": "_v4_provenance/Nautilus_Strategies",
            "persist-credentials": False,
        }
        strategy = fleet_lock["sources"]["strategy"]
        assert strategy["commit"] == commit
        assert strategy["tree"] == tree
        assert strategy["remote"] == "https://github.com/neelmusic11/Nautilus_Strategies"

    ci_dependency_checkout = next(
        step
        for step in jobs["accounting-contract"]["steps"]
        if step.get("name") == "Checkout hash-locked strategy CI dependencies"
    )
    assert ci_dependency_checkout["uses"] == CHECKOUT_ACTION
    assert ci_dependency_checkout["with"] == {
        "repository": "neelmusic11/Nautilus_Strategies",
        "ref": "69db9b679cea0276ddbf13fb6698cf4cd9ca93fa",
        "path": "_ci_dependencies/Nautilus_Strategies",
        "sparse-checkout": ".github/requirements-ci.txt",
        "sparse-checkout-cone-mode": False,
        "persist-credentials": False,
    }
    assert ci_dependency_checkout["with"]["ref"] != (
        jobs["test"]["env"]["NTV4_FLEET_STRATEGY_COMMIT"]
    )

    original_workflow = yaml.safe_load(
        _git_bytes("show", f"{MANIFEST_INTRODUCING_COMMIT}:.github/workflows/ci.yml")
    )
    pinned_actions = {
        "actions/checkout": CHECKOUT_ACTION,
        "actions/setup-python": SETUP_PYTHON_ACTION,
        "actions/upload-artifact": UPLOAD_ARTIFACT_ACTION,
    }
    # Exact candidate commands after PF10 (5fbf267) and PF9 (3395da4).
    candidate_installs = {
        ("test", "Install pytest"): (
            "python -m pip install --upgrade pip\n"
            "pip install pytest pytest-timeout pyyaml "
            "jsonschema==4.10.3 cryptography==50.0.2\n"
        ),
        ("accounting-contract", "Install Playwright test dependencies"): (
            "npm install --no-save --ignore-scripts @playwright/test@1.65.0\n"
            "npx playwright install --with-deps chrome\n"
        ),
    }
    for job_name in ("lint", "test", "accounting-contract"):
        original_steps = original_workflow["jobs"][job_name]["steps"]
        current_steps = jobs[job_name]["steps"]
        for original_step in original_steps:
            if "name" not in original_step:
                action = original_step["uses"].split("@", 1)[0]
                matches = [
                    step
                    for step in current_steps
                    if "name" not in step
                    and step.get("uses", "").split("@", 1)[0] == action
                ]
                assert len(matches) == 1
                current_step = matches[0]
                assert current_step["uses"] == pinned_actions[action]
                expected_checkout = {"persist-credentials": False}
                if job_name == "test":
                    expected_checkout["fetch-depth"] = 0
                assert current_step["with"] == expected_checkout
                assert current_step["if"].endswith("static_route == 'false' }}")
                continue
            renamed_static_steps = {
                (
                    "accounting-contract",
                    "Checkout pinned companion source",
                ): (
                    "Checkout pinned legacy baseline authority companion source "
                    "(static route)"
                ),
                (
                    "accounting-contract",
                    "Pinned companion static contracts",
                ): "Pinned legacy baseline authority static contracts",
            }
            expected_name = renamed_static_steps.get(
                (job_name, original_step["name"]), original_step["name"]
            )
            matching = [
                step
                for step in current_steps
                if step.get("name") == expected_name
            ]
            assert len(matching) == 1
            current_step = matching[0]
            for field in ("run", "continue-on-error"):
                if field in original_step:
                    step_key = (job_name, original_step["name"])
                    if field == "run" and step_key in candidate_installs:
                        historical_runs = [
                            step["run"]
                            for step in historical_workflow["jobs"][job_name]["steps"]
                            if step.get("name") == original_step["name"]
                        ]
                        assert historical_runs == [original_step[field]]
                        assert current_step[field] == candidate_installs[step_key]
                        continue
                    if (
                        job_name == "accounting-contract"
                        and original_step["name"] == "Run the accounting release lane"
                        and field == "run"
                    ):
                        assert original_step[field] in current_step[field]
                        assert current_step[field].count(
                            "--deselect=tests/accounting/test_release_lane.py::"
                        ) == 7
                        continue
                    if (
                        job_name == "accounting-contract"
                        and original_step["name"]
                        == "Install Python test dependencies"
                        and field == "run"
                    ):
                        assert current_step[field] == (
                            "python -m pip install --upgrade pip\n"
                            "python -m pip install --require-hashes -r "
                            "_ci_dependencies/Nautilus_Strategies/"
                            ".github/requirements-ci.txt\n"
                            "python -m pip install pytest-timeout -r "
                            "nui/manager/requirements.txt\n"
                            "python -m pip check\n"
                        )
                        continue
                    if (
                        job_name == "accounting-contract"
                        and original_step["name"]
                        == "Run the Phase 2 accounting release lane"
                        and field == "run"
                    ):
                        assert "./scripts/test-accounting-release.sh phase2" in (
                            current_step[field]
                        )
                        assert current_step[field].count("NTV3_CI_MANAGER_IMAGE_ID") == 2
                        continue
                    assert current_step[field] == original_step[field]
            if "uses" in original_step:
                action = original_step["uses"].split("@", 1)[0]
                assert current_step["uses"] == pinned_actions.get(
                    action, original_step["uses"]
                )
                expected_with = copy.deepcopy(original_step.get("with", {}))
                if action == "actions/checkout":
                    expected_with["persist-credentials"] = False
                    if (
                        job_name == "accounting-contract"
                        and original_step["name"] == "Checkout pinned companion source"
                    ):
                        expected_with["fetch-depth"] = 1
                        expected_with.pop("token", None)
                if expected_with:
                    assert current_step["with"] == expected_with
                else:
                    assert "with" not in current_step

    accounting_steps = jobs["accounting-contract"]["steps"]
    pf9 = [step for step in accounting_steps if step.get("id") == "pf9"]
    assert len(pf9) == 1
    assert pf9[0]["name"] == "Verify V4 read-only dashboard on isolated loopback"
    assert pf9[0]["if"] == dependent_ordinary
    pf9_uploads = [
        step
        for step in accounting_steps
        if step.get("name") == "Retain V4 dashboard synthetic evidence"
    ]
    assert len(pf9_uploads) == 1
    assert accounting_steps.index(pf9[0]) < accounting_steps.index(pf9_uploads[0])
    assert pf9_uploads[0] == {
        "name": "Retain V4 dashboard synthetic evidence",
        "if": (
            "${{ always() && (steps.pf9.outcome == 'success' || "
            "steps.pf9.outcome == 'failure') }}"
        ),
        "uses": UPLOAD_ARTIFACT_ACTION,
        "with": {
            "name": "pf9-dashboard-${{ github.sha }}",
            "path": "tmp/screenshots/NTV4Dashboard/**/*.png\ntmp/pf9-results/**/trace.zip\n",
            "if-no-files-found": "error",
        },
    }

    case_uploads = _require_case_retention(jobs, dependent_ordinary)
    for job_name, static_condition, nonstatic_condition, ordinary_condition, m2a_condition, extra_conditions in (
        ("lint", lint_static, lint_nonstatic, lint_ordinary, lint_m2a, set()),
        (
            "test",
            dependent_static,
            dependent_nonstatic,
            dependent_ordinary,
            dependent_m2a,
            set(),
        ),
        (
            "accounting-contract",
            dependent_static,
            dependent_nonstatic,
            dependent_ordinary,
            dependent_m2a,
            {dependent_m2a_confirmation},
        ),
    ):
        steps = jobs[job_name]["steps"]
        names = [step.get("name", "") for step in steps]
        assert names.index("Validate baseline route dependency") < names.index(
            "Validate baseline v2 static storage headroom"
        )
        static_steps = [step for step in steps if step.get("if") == static_condition]
        ordinary_steps = [
            step for step in steps if step.get("if") == ordinary_condition
        ]
        assert static_steps
        assert ordinary_steps
        static_text = "\n".join(str(step) for step in static_steps)
        for prohibited in (
            "docker build",
            "test-accounting-release.sh phase1",
            "test-accounting-release.sh phase2",
            "playwright install",
            "npm install",
            "pytest-timeout",
            "nui/manager/requirements.txt",
        ):
            assert prohibited not in static_text
        allowed_conditions = {
            static_condition,
            nonstatic_condition,
            ordinary_condition,
            m2a_condition,
            *extra_conditions,
        }
        for step in steps[1:]:
            if step.get("name") == "Retain revision-labelled accounting evidence":
                continue
            if job_name == "accounting-contract" and step is pf9_uploads[0]:
                continue  # Exact step and ordinary-route producer checked above.
            if any(step is upload for upload in case_uploads):
                continue  # Only the three exact, adjacent successful-producer uploads.
            assert step.get("if") in allowed_conditions

        preflight = next(
            step
            for step in steps
            if step.get("name") == "Validate baseline v2 static storage headroom"
        )
        for required in (
            'os.environ["HOME"]',
            'os.environ["RUNNER_TEMP"]',
            'os.environ["GITHUB_WORKSPACE"]',
            "2 * 1024**3",
            "10 * 1024**3",
        ):
            assert required in preflight["run"]
        for step in static_steps:
            run = step.get("run", "")
            assert (
                re.search(r"(?m)^[ \t]*(pip|pytest|python)(?:[ \t]|$)", run)
                is None
            )
            assert "NTV3_BASELINE_STATIC_ROUTE=" not in run

    full = [
        step
        for step in accounting_steps
        if step.get("name") == "Checkout baseline v2 full history"
    ]
    assert len(full) == 1
    assert full[0]["if"] == dependent_static
    assert full[0]["uses"] == CHECKOUT_ACTION
    assert full[0]["with"] == {
        "fetch-depth": 0,
        "persist-credentials": False,
    }
    ordinary_accounting_checkout = [
        step
        for step in accounting_steps
        if step.get("uses") == CHECKOUT_ACTION
        and step.get("if") == dependent_nonstatic
    ]
    assert len(ordinary_accounting_checkout) == 1
    assert ordinary_accounting_checkout[0]["with"] == {
        "persist-credentials": False
    }
    install_steps = [
        step
        for job_name in ("test", "accounting-contract")
        for step in jobs[job_name]["steps"]
        if step.get("name") == "Install baseline v2 binary-only test dependencies"
    ]
    assert len(install_steps) == 2
    for step in install_steps:
        run = step["run"]
        assert "--only-binary=:all:" in run
        assert "pytest==9.0.2 PyYAML==6.0.3" in run
        assert "pip check" in run
        assert "--upgrade pip" not in run
    secure_steps = [
        step
        for job_name in ("test", "accounting-contract")
        for step in jobs[job_name]["steps"]
        if step.get("name") == "Prepare baseline v2 secure pytest root"
    ]
    assert len(secure_steps) == 2
    for step in secure_steps:
        assert "mktemp -d -p" in step["run"]
        assert "pytest_child" in step["run"]
        assert "PYTEST_BASETEMP" in step["run"]
        assert "install -d -m 0700" in step["run"]
        assert 'PYTEST_BASETEMP=%s\\n' in step["run"]
    static_pytest_steps = [
        step
        for job_name in ("test", "accounting-contract")
        for step in jobs[job_name]["steps"]
        if step.get("name")
        in {
            "Baseline v2 static migration contract",
            "Baseline v2 static accounting contract",
        }
    ]
    assert len(static_pytest_steps) == 2
    for step in static_pytest_steps:
        run = step["run"]
        for required in (
            "PYTHONDONTWRITEBYTECODE=1",
            "python3 -m pytest",
            "-p no:cacheprovider",
            '--basetemp "$PYTEST_BASETEMP"',
        ):
            assert required in run
    migration_run = next(
        step["run"]
        for step in static_pytest_steps
        if step["name"] == "Baseline v2 static migration contract"
    )
    assert "test_nt004_no_new_v1_imports_in_ntv3" in migration_run
    assert "test_nt004_has_teeth" in migration_run
    assert "test_nt004_no_new_v1_imports_in_ns_strategies" not in migration_run
    accounting_run = next(
        step["run"]
        for step in static_pytest_steps
        if step["name"] == "Baseline v2 static accounting contract"
    )
    assert '"${safe_nodeids[@]}"' in accounting_run
    assert "tests/accounting/test_binance_income_identity_evidence.py" in accounting_run
    assert "tests/test_subaccount_baseline_v2_governance.py" in accounting_run
    assert "tests/accounting/test_release_lane.py " not in accounting_run
    artifact = next(
        step
        for step in accounting_steps
        if step.get("name") == "Retain revision-labelled accounting evidence"
    )
    assert artifact["if"] == (
        "${{ always() && needs.baseline-route.result == 'success' && "
        "needs.lint.result == 'success' && "
        "needs.baseline-route.outputs.static_route == 'false' && "
        "needs.baseline-route.outputs.m2a_route != 'true' }}"
    )
    assert artifact["uses"] == UPLOAD_ARTIFACT_ACTION

"""Repeat the reviewed offline M2B families and attest their exact pytest IDs."""

import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys


CASES = {
    "tests/v4/m2b/test_acquisition.py": (
        "test_staging_rejects_partial_artifacts_and_allows_retry[interrupted]",
        "test_staging_rejects_partial_artifacts_and_allows_retry[vanished]",
        "test_staging_rejects_partial_artifacts_and_allows_retry[invalid-chunk]",
        "test_staging_rejects_partial_artifacts_and_allows_retry[digest]",
        "test_staging_digest_resume_rechecks_existing_content",
        "test_staging_revokes_all_live_candidate_leases",
        "test_acquisition_checks_each_returned_bar[requirements-tuple]",
        "test_acquisition_checks_each_returned_bar[requirements-stream]",
        "test_acquisition_checks_each_returned_bar[adapter-tuple]",
        "test_acquisition_checks_each_returned_bar[adapter-stream]",
        "test_acquisition_checks_each_returned_bar[venue-tuple]",
        "test_acquisition_checks_each_returned_bar[venue-stream]",
        "test_acquisition_checks_each_returned_bar[market-tuple]",
        "test_acquisition_checks_each_returned_bar[market-stream]",
        "test_acquisition_checks_each_returned_bar[early-tuple]",
        "test_acquisition_checks_each_returned_bar[early-stream]",
        "test_acquisition_checks_each_returned_bar[late-tuple]",
        "test_acquisition_checks_each_returned_bar[late-stream]",
        "test_acquisition_checks_each_returned_bar[exact-end-tuple]",
        "test_acquisition_checks_each_returned_bar[exact-end-stream]",
        "test_acquisition_requires_a_typed_result_and_mandatory_outcomes[untyped-TypeError-exact ProviderFetchResult]",
        "test_acquisition_requires_a_typed_result_and_mandatory_outcomes[unnamed-ValueError-one named child outcome]",
        "test_acquisition_requires_a_typed_result_and_mandatory_outcomes[optional-ValueError-terminal and required]",
        "test_acquisition_rejects_valid_stream_from_foreign_store",
    ),
    "tests/v4/m2b/test_binance_archive.py": (
        "test_offline_plan_rejects_invalid_inputs[type-TypeError-exact ProviderPlanningRequest]",
        "test_offline_plan_rejects_invalid_inputs[adapter-ValueError-adapter identity mismatch]",
        "test_offline_plan_rejects_invalid_inputs[policy-ValueError-unsupported Binance acquisition policy]",
        "test_offline_plan_rejects_invalid_inputs[schema-ValueError-unsupported provider selector schema]",
        "test_offline_plan_rejects_invalid_inputs[shape-ValueError-invalid shape]",
        "test_offline_plan_rejects_invalid_inputs[base-ValueError-asset is invalid]",
        "test_offline_plan_rejects_invalid_inputs[quote-ValueError-asset is invalid]",
        "test_offline_plan_never_schedules_unresolved_streams[True-False-selector-not-found,instrument-not-listed]",
        "test_offline_plan_never_schedules_unresolved_streams[False-True-interval-not-supported]",
        "test_offline_plan_never_schedules_unresolved_streams[True-True-selector-not-found,instrument-not-listed,interval-not-supported]",
    ),
    "tests/v4/m2b/test_catalog.py": (
        "test_offline_catalog_checks_selector_and_native_identity[untyped-TypeError-tuple or list]",
        "test_offline_catalog_checks_selector_and_native_identity[wrong-key-ValueError-selector order]",
        "test_offline_catalog_checks_selector_and_native_identity[wrong-venue-ValueError-venue differs]",
        "test_offline_catalog_checks_selector_and_native_identity[duplicate-ValueError-duplicate native identities]",
        "test_offline_catalog_duration_and_price_contract[True-last-positive exact integer]",
        "test_offline_catalog_duration_and_price_contract[0-last-positive exact integer]",
        "test_offline_catalog_duration_and_price_contract[-900000000000-last-positive exact integer]",
        "test_offline_catalog_duration_and_price_contract[900000000000--nonempty exact string]",
        "test_offline_catalog_duration_and_price_contract[900000000000-unknown-unsupported catalog price type]",
    ),
    "tests/v4/m2b/test_publication_durability.py": (
        "test_parent_sync_requires_directory_and_calls_fsync",
        "test_atomic_rename_error_preserves_staging_and_cause",
        "test_quarantine_requires_rename_and_both_parent_syncs[None]",
        "test_quarantine_requires_rename_and_both_parent_syncs[rename]",
        "test_quarantine_requires_rename_and_both_parent_syncs[generations]",
        "test_quarantine_requires_rename_and_both_parent_syncs[staging]",
    ),
}
EXPECTED = "bc27c562ad34e1c7ed481fe2a48cde16cd5b965b3332fac38bfed47ed3a019f3"


def main():
    try:
        if sys.argv[1:] not in (["run"], ["verify"]):
            raise ValueError
        binding = runpy.run_path("scripts/v4/pf2_native_receipts.py")["binding"]
        context = binding(os.environ.pop("NTV4_PF2_JOB"))
        checker = runpy.run_path("scripts/v4/check-ci-selection.py")
        nodes = [f"{path}::{case}" for path, names in CASES.items() for case in names]
        digest = hashlib.sha256(checker["evidence"](nodes)).hexdigest()
        if digest != EXPECTED or len(set(nodes)) != len(nodes):
            raise ValueError
        payload = json.dumps({
            **context, "passed": len(nodes), "ids_sha256": digest,
        }, sort_keys=True, separators=(",", ":"))
        line = f"NTV4_M2B {payload}\n".encode("ascii")
        if sys.argv[1] == "verify":
            return int(sys.stdin.buffer.read(len(line) + 1) != line)

        if (
            os.environ.get("PYTEST_DISABLE_PLUGIN_AUTOLOAD") != "1"
            or os.environ.get("PYTEST_ADDOPTS") or os.environ.get("PYTEST_PLUGINS")
        ):
            raise ValueError
        for path in CASES:
            checker["require_file"](Path(path))
        # Select entire families so any parameter additions fail the exact
        # comparison, without selecting unrelated storage or provider tests.
        if not checker["run_child"](
            CASES, None, None, isolated=True, families_only=True
        ):
            raise ValueError
        sys.stdout.buffer.write(line)
        return 0
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return "M2B: missing or invalid fixture evidence"


if __name__ == "__main__":
    sys.exit(main())

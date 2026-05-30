"""A2.T3 / AUD-021 + AUD-023 — canonical init-file count gate.

Catches silent deletions or unintended additions of `postgres/init/*.sql`
files that the `test_schema_migrations_drift.py` per-file parametrization
would miss (drift parametrizes over what's CURRENTLY on disk; deletion
of a file therefore reduces the parametrization set rather than failing
a test). This gate locks the expected count.

If a new init file is intentionally added, bump EXPECTED_COUNT in the
SAME commit. If a file is intentionally removed, ditto. The audit trail
in git history makes "why did the count change?" provable.

Always-on (no PG dependency).
"""
from __future__ import annotations

import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
INIT_DIR = REPO_ROOT / "postgres" / "init"

# Set at A2.T3 closure: 34 pre-existing init files + 00a_schema_migrations.sql
# + 02b_schema_migrations_grants.sql + 02c_alembic_baseline_stamp.sql = 37.
# Post-baseline, schema changes ship as Alembic migrations only; this count
# is FROZEN. Bump only if a new init file is consciously added (rare; per
# A2.T3 design init files are FROZEN after baseline).
EXPECTED_COUNT = 37


def test_init_file_count_matches_expected() -> None:
    """`postgres/init/*.sql` count must match EXPECTED_COUNT (37 at A2.T3).

    If this fails:
      - Count INCREASED: someone added a new init file. Audit the change;
        post-baseline schema changes belong in alembic/versions/, NOT in
        new init/*.sql files. If the addition is justified (e.g. cluster-
        level config that genuinely can't be expressed via Alembic), bump
        EXPECTED_COUNT in this test in the SAME commit.
      - Count DECREASED: someone deleted an init file. Almost always wrong;
        deletion of an init file orphans the corresponding schema_migrations
        ledger row. Restore from git.
    """
    init_files = sorted(INIT_DIR.glob("*.sql"))
    assert len(init_files) == EXPECTED_COUNT, (
        f"postgres/init/ has {len(init_files)} files, expected "
        f"{EXPECTED_COUNT}. If the change is intentional, bump "
        f"EXPECTED_COUNT in tests/test_init_file_count.py.\n"
        f"Files present: {[f.name for f in init_files]}"
    )

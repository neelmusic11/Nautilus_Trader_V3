"""baseline — captures schema state at A2.T3 closure (2026-05-26).

AUD-023 closure (A2.T3 Commit 1/5).

Pre-baseline schema is authoritative-by-init/*.sql, not by Alembic. The
postgres docker entrypoint applies `postgres/init/*.sql` on first volume
boot; `scripts/init-db.sh` re-applies them against existing volumes.

Post-baseline migrations (002_*.py onwards) are Python-native Alembic
revisions authored by hand. Init files are FROZEN as of this baseline —
no new init files; no edits to existing init files except the auto-
generated tail INSERT INTO schema_migrations (CI gate enforces).

Cannot downgrade past this revision — pre-baseline schema lives in
init/*.sql, not in Alembic's revision graph. A "rollback past baseline"
scenario means restoring a pre-A2.T3 parquet archive, which is out of
scope (see canonical plan §4.5 Phase A.4 rollback-script revival,
deferred).
"""
from __future__ import annotations

# Revision identifiers, used by Alembic.
revision = "001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """No-op. Pre-baseline schema is already applied via postgres/init/*.sql.

    The alembic_version row for '001_baseline' is seeded by
    postgres/init/02c_alembic_baseline_stamp.sql so the boot-time check
    in nui/manager/db.py:assert_alembic_at_head() passes on first deploy
    without needing an out-of-band `alembic stamp` invocation.
    """
    pass


def downgrade() -> None:
    """Cannot downgrade past 001_baseline.

    Pre-baseline schema is owned by postgres/init/*.sql. There is no
    Alembic revision graph for the pre-baseline state — the only path
    to a pre-A2.T3 schema is restoring a backup from before this commit.
    """
    raise RuntimeError(
        "Cannot downgrade past 001_baseline. Pre-baseline schema is "
        "applied via postgres/init/*.sql, not by Alembic. Restore a "
        "pre-A2.T3 pgBackRest backup if you need that DB state."
    )

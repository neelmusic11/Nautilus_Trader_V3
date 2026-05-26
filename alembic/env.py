"""Alembic environment — AUD-023 closure (A2.T3 Commit 1/5).

Connects via the canonical DSN resolver (sdk.dsn.resolve_dsn from A2.T2)
so Alembic uses the same connection chain as the manager + ops fleet.

sys.path bootstrap supports two invocation contexts:
  1. Inside the manager container (PYTHONPATH=/app, sdk mounted at /app/sdk).
  2. From the repo root on host (sdk lives at <repo>/nui/sdk).

Both `alembic upgrade head` (CLI from host or container) and the manager's
boot-time assert_alembic_at_head() resolve sdk.dsn correctly via this path
discovery.
"""
from __future__ import annotations

import os
import sys
from logging.config import fileConfig

from alembic import context

# ── sys.path bootstrap so `from sdk.dsn import resolve_dsn` resolves ────────
_HERE = os.path.dirname(os.path.abspath(__file__))
for candidate in (
    "/app",                                        # in-container
    os.path.join(os.path.dirname(_HERE), "nui"),   # repo-root host invocation
):
    if os.path.exists(os.path.join(candidate, "sdk", "dsn.py")):
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
        break
else:
    raise RuntimeError(
        "[alembic.env] Could not locate sdk.dsn — checked /app/sdk + "
        "<repo>/nui/sdk. Run from the manager container or the repo root."
    )

from sdk.dsn import resolve_dsn  # type: ignore[import-not-found]

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Override the deliberately-invalid placeholder in alembic.ini with the
# real DSN resolved at runtime.
config.set_main_option("sqlalchemy.url", resolve_dsn("trading_ops"))


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode — emits SQL but doesn't execute."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=None,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode — connects + executes."""
    from sqlalchemy import engine_from_config, pool

    connectable = engine_from_config(
        config.get_section(config.config_ini_section),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

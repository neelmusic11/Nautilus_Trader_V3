"""011 — Phase-1 Binance account observation schema and least privilege."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "011_accounting_observation"
down_revision = "010_drop_order_attempts_cluster"
branch_labels = None
depends_on = None


_ROLES = """
DO $preflight$
DECLARE
    conflicts TEXT;
BEGIN
    SELECT pg_catalog.string_agg(rolname, ', ' ORDER BY rolname)
      INTO conflicts
      FROM pg_catalog.pg_roles
     WHERE rolname IN (
         'accounting_owner', 'accounting_ingest', 'accounting_reader',
         'accounting_coordinator', 'accounting_manager'
     );
    IF conflicts IS NOT NULL THEN
        RAISE EXCEPTION
            'refusing migration 011: accounting role names pre-exist: %', conflicts
            USING ERRCODE = '55000';
    END IF;
END
$preflight$;
CREATE ROLE accounting_owner NOLOGIN NOINHERIT NOSUPERUSER
    NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE accounting_ingest NOLOGIN NOINHERIT NOSUPERUSER
    NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE accounting_reader NOLOGIN NOINHERIT NOSUPERUSER
    NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE accounting_coordinator NOLOGIN INHERIT NOSUPERUSER
    NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE accounting_manager NOLOGIN INHERIT NOSUPERUSER
    NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
"""


def _money(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.Numeric(38, 18), nullable=nullable)


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(_ROLES)

    op.create_table(
        "accounting_pools",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("pool_key", sa.Text(), nullable=False),
        sa.Column("venue", sa.Text(), nullable=False),
        sa.Column("account_fingerprint", sa.Text(), nullable=False),
        sa.Column("pool_kind", sa.Text(), nullable=False),
        sa.Column("asset", sa.Text(), nullable=False),
        sa.Column("account_mode", sa.Text(), nullable=False),
        sa.Column("position_mode", sa.Text()),
        sa.Column("eligibility_state", sa.Text(), nullable=False,
                  server_default=sa.text("'RECONSTRUCTING'")),
        sa.Column("ineligibility_reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.UniqueConstraint("pool_key", name="uq_accounting_pool_key"),
        sa.UniqueConstraint(
            "venue", "account_fingerprint", "pool_kind", "asset",
            name="uq_accounting_pool_identity",
        ),
        sa.CheckConstraint("pool_kind IN ('FUTURES', 'SPOT')", name="ck_accounting_pool_kind"),
        sa.CheckConstraint(
            "eligibility_state IN ('ELIGIBLE', 'INELIGIBLE', 'STALE', 'RECONSTRUCTING')",
            name="ck_accounting_pool_eligibility",
        ),
        schema="public",
    )

    op.create_table(
        "accounting_epochs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("is_reconstructed", sa.Boolean(), nullable=False),
        sa.Column("reconstruction_method", sa.Text(), nullable=False),
        sa.Column("cutoff_at", sa.DateTime(timezone=True), nullable=False),
        _money("baseline_wallet"),
        sa.Column("baseline_snapshot_id", sa.BigInteger()),
        sa.Column("baseline_source_hash", sa.Text()),
        sa.Column("risk_timezone", sa.Text()),
        sa.Column("allocation_config_hash", sa.Text()),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("tie_out_evidence", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.Column("activated_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["pool_id"], ["public.accounting_pools.id"],
            name="fk_accounting_epochs_pool", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("id", "pool_id", name="uq_accounting_epoch_id_pool"),
        sa.CheckConstraint(
            "state IN ('PREPARING', 'RECONSTRUCTING', 'ACTIVE', 'BLOCKED', 'CLOSED')",
            name="ck_accounting_epoch_state",
        ),
        sa.CheckConstraint(
            "((baseline_wallet IS NULL AND baseline_snapshot_id IS NULL AND baseline_source_hash IS NULL) "
            "OR (baseline_wallet IS NOT NULL AND baseline_snapshot_id IS NOT NULL "
            "AND baseline_source_hash IS NOT NULL AND length(trim(baseline_source_hash)) > 0))",
            name="ck_accounting_epoch_baseline_evidence",
        ),
        schema="public",
    )
    op.create_index(
        "uq_accounting_epochs_one_open_per_pool",
        "accounting_epochs", ["pool_id"], unique=True,
        postgresql_where=sa.text("state <> 'CLOSED'"), schema="public",
    )

    op.create_table(
        "venue_account_snapshots",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True)),
        sa.Column("source_endpoint", sa.Text(), nullable=False),
        sa.Column("source_event_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("coordinator_revision", sa.Text(), nullable=False),
        sa.Column("raw_payload_hash", sa.Text(), nullable=False),
        sa.Column("account_mode", sa.Text(), nullable=False),
        sa.Column("position_mode", sa.Text()),
        sa.Column("freshness_state", sa.Text(), nullable=False),
        sa.Column("asset", sa.Text(), nullable=False),
        _money("wallet_balance"),
        _money("total_margin_balance"),
        _money("total_unrealized_profit"),
        _money("available_balance"),
        _money("spot_free"),
        _money("spot_locked"),
        sa.Column("raw_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.ForeignKeyConstraint(["pool_id"], ["public.accounting_pools.id"],
                                name="fk_venue_account_snapshots_pool", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["epoch_id", "pool_id"],
            ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"],
            name="fk_venue_account_snapshots_epoch_pool", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("id", "pool_id", name="uq_venue_account_snapshot_id_pool"),
        sa.CheckConstraint(
            "freshness_state IN ('FRESH', 'STALE', 'MISSING', 'INVALID_MODE', 'RECONSTRUCTING')",
            name="ck_venue_account_snapshot_freshness",
        ),
        schema="public",
    )
    op.create_foreign_key(
        "fk_accounting_epochs_baseline_snapshot", "accounting_epochs",
        "venue_account_snapshots", ["baseline_snapshot_id", "pool_id"], ["id", "pool_id"],
        source_schema="public", referent_schema="public", ondelete="RESTRICT",
    )

    op.create_table(
        "venue_account_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("epoch_id", postgresql.UUID(as_uuid=True)),
        sa.Column("source_endpoint", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("asset", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text()),
        sa.Column("venue_transaction_id", sa.Text()),
        sa.Column("venue_identity", sa.Text(), nullable=False),
        sa.Column("event_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_time", sa.DateTime(timezone=True)),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        _money("amount", nullable=False),
        sa.Column("raw_payload_hash", sa.Text(), nullable=False),
        sa.Column("raw_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.ForeignKeyConstraint(["pool_id"], ["public.accounting_pools.id"],
                                name="fk_venue_account_events_pool", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["epoch_id", "pool_id"],
            ["public.accounting_epochs.id", "public.accounting_epochs.pool_id"],
            name="fk_venue_account_events_epoch_pool", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "pool_id", "source_endpoint", "venue_identity",
            name="uq_venue_account_event_identity",
        ),
        schema="public",
    )

    op.create_table(
        "accounting_ingestion_watermarks",
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_endpoint", sa.Text(), nullable=False),
        sa.Column("cursor_event_time", sa.DateTime(timezone=True)),
        sa.Column("cursor_venue_identity", sa.Text()),
        sa.Column("overlap_boundary", sa.DateTime(timezone=True)),
        sa.Column("last_successful_fetch", sa.DateTime(timezone=True)),
        sa.Column("coordinator_revision", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.PrimaryKeyConstraint("pool_id", "source_endpoint",
                                name="pk_accounting_ingestion_watermarks"),
        sa.ForeignKeyConstraint(["pool_id"], ["public.accounting_pools.id"],
                                name="fk_accounting_ingestion_watermarks_pool", ondelete="RESTRICT"),
        schema="public",
    )

    op.execute("""
CREATE OR REPLACE FUNCTION public.protect_accounting_epoch_provenance()
RETURNS trigger LANGUAGE plpgsql AS $function$
DECLARE
    snapshot_hash TEXT;
    authoritative_wallet NUMERIC(38, 18);
BEGIN
    IF TG_OP = 'UPDATE' AND (
       NEW.pool_id IS DISTINCT FROM OLD.pool_id
       OR NEW.cutoff_at IS DISTINCT FROM OLD.cutoff_at
       OR NEW.is_reconstructed IS DISTINCT FROM OLD.is_reconstructed
       OR NEW.reconstruction_method IS DISTINCT FROM OLD.reconstruction_method
       OR NEW.actor IS DISTINCT FROM OLD.actor
       OR NEW.reason IS DISTINCT FROM OLD.reason) THEN
        RAISE EXCEPTION 'accounting epoch provenance is immutable' USING ERRCODE = '55000';
    END IF;
    IF TG_OP = 'UPDATE' AND (
       OLD.baseline_wallet IS NOT NULL
       OR OLD.baseline_snapshot_id IS NOT NULL
       OR OLD.baseline_source_hash IS NOT NULL) THEN
        IF NEW.baseline_wallet IS DISTINCT FROM OLD.baseline_wallet
           OR NEW.baseline_snapshot_id IS DISTINCT FROM OLD.baseline_snapshot_id
           OR NEW.baseline_source_hash IS DISTINCT FROM OLD.baseline_source_hash THEN
            RAISE EXCEPTION 'accounting epoch baseline evidence is immutable' USING ERRCODE = '55000';
        END IF;
    END IF;
    IF NEW.baseline_wallet IS NOT NULL
       OR NEW.baseline_snapshot_id IS NOT NULL
       OR NEW.baseline_source_hash IS NOT NULL THEN
        IF NEW.baseline_wallet IS NULL
           OR NEW.baseline_snapshot_id IS NULL
           OR NEW.baseline_source_hash IS NULL THEN
            RAISE EXCEPTION 'accounting epoch baseline evidence must be complete' USING ERRCODE = '23514';
        END IF;
        SELECT snapshot.raw_payload_hash,
               CASE pool.pool_kind
                   WHEN 'FUTURES' THEN snapshot.wallet_balance
                   WHEN 'SPOT' THEN
                       CASE
                           WHEN snapshot.spot_free IS NULL OR snapshot.spot_locked IS NULL
                           THEN NULL
                           ELSE snapshot.spot_free + snapshot.spot_locked
                       END
               END
          INTO snapshot_hash, authoritative_wallet
          FROM public.venue_account_snapshots AS snapshot
          JOIN public.accounting_pools AS pool ON pool.id = snapshot.pool_id
         WHERE snapshot.id = NEW.baseline_snapshot_id
           AND snapshot.pool_id = NEW.pool_id;
        IF NOT FOUND OR authoritative_wallet IS NULL THEN
            RAISE EXCEPTION 'accounting epoch baseline snapshot is absent, cross-pool, or unprovable'
                USING ERRCODE = '23503';
        END IF;
        IF NEW.baseline_source_hash IS DISTINCT FROM snapshot_hash
           OR NEW.baseline_wallet IS DISTINCT FROM authoritative_wallet THEN
            RAISE EXCEPTION 'accounting epoch baseline does not match signed snapshot evidence'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_accounting_epoch_provenance() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_accounting_epoch_provenance() FROM PUBLIC;
CREATE TRIGGER trg_protect_accounting_epoch_provenance
BEFORE INSERT OR UPDATE ON public.accounting_epochs
FOR EACH ROW EXECUTE FUNCTION public.protect_accounting_epoch_provenance();

CREATE OR REPLACE FUNCTION public.protect_accounting_pool_identity()
RETURNS trigger LANGUAGE plpgsql AS $function$
BEGIN
    IF NEW.pool_key IS DISTINCT FROM OLD.pool_key
       OR NEW.venue IS DISTINCT FROM OLD.venue
       OR NEW.account_fingerprint IS DISTINCT FROM OLD.account_fingerprint
       OR NEW.pool_kind IS DISTINCT FROM OLD.pool_kind
       OR NEW.asset IS DISTINCT FROM OLD.asset THEN
        RAISE EXCEPTION 'accounting pool identity is immutable' USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_accounting_pool_identity() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_accounting_pool_identity() FROM PUBLIC;
CREATE TRIGGER trg_protect_accounting_pool_identity
BEFORE UPDATE ON public.accounting_pools
FOR EACH ROW EXECUTE FUNCTION public.protect_accounting_pool_identity();

CREATE OR REPLACE FUNCTION public.protect_accounting_append_only_evidence()
RETURNS trigger LANGUAGE plpgsql AS $function$
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        RAISE EXCEPTION 'accounting venue evidence is append-only' USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END
$function$;
ALTER FUNCTION public.protect_accounting_append_only_evidence() OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.protect_accounting_append_only_evidence() FROM PUBLIC;
CREATE TRIGGER trg_protect_venue_account_snapshots
BEFORE UPDATE OR DELETE ON public.venue_account_snapshots
FOR EACH ROW EXECUTE FUNCTION public.protect_accounting_append_only_evidence();
CREATE TRIGGER trg_protect_venue_account_events
BEFORE UPDATE OR DELETE ON public.venue_account_events
FOR EACH ROW EXECUTE FUNCTION public.protect_accounting_append_only_evidence();
""")

    for table in (
        "accounting_pools", "accounting_epochs", "venue_account_snapshots",
        "venue_account_events", "accounting_ingestion_watermarks",
    ):
        op.execute(f"ALTER TABLE public.{table} OWNER TO accounting_owner")
        op.execute(
            f"REVOKE ALL ON TABLE public.{table} "
            "FROM PUBLIC, strategy_user, marketdata_reader"
        )
    for sequence in ("venue_account_snapshots_id_seq", "venue_account_events_id_seq"):
        op.execute(f"ALTER SEQUENCE public.{sequence} OWNER TO accounting_owner")
        op.execute(
            f"REVOKE ALL ON SEQUENCE public.{sequence} "
            "FROM PUBLIC, strategy_user, marketdata_reader"
        )

    op.execute("""
CREATE OR REPLACE FUNCTION public.ensure_approved_accounting_epoch(p_pool_id uuid)
RETURNS TABLE(id uuid, cutoff_at timestamptz, state text)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    approved_epoch public.accounting_epochs%ROWTYPE;
    configured_risk_timezone text;
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM public.accounting_pools AS pool
         WHERE pool.id = p_pool_id
           AND pool.venue = 'BINANCE'
           AND pool.pool_kind = 'FUTURES'
           AND pool.asset = 'USDT'
           AND pg_catalog.upper(pool.account_mode) = 'SINGLE_ASSET'
    ) THEN
        RAISE EXCEPTION 'approved Binance Futures USDT pool is required'
            USING ERRCODE = '55000';
    END IF;

    SELECT metadata.value INTO configured_risk_timezone
      FROM public.metadata AS metadata
      JOIN pg_catalog.pg_timezone_names AS zone ON zone.name = metadata.value
     WHERE metadata.strategy_id='__system__'
       AND metadata.key='accounting.risk_timezone';
    IF configured_risk_timezone IS NULL THEN
        RAISE EXCEPTION
            'protected risk timezone metadata is required before accounting epoch bootstrap'
            USING ERRCODE = '55000';
    END IF;

    INSERT INTO public.accounting_epochs AS epoch
        (pool_id, state, is_reconstructed, reconstruction_method, cutoff_at,
         risk_timezone, actor, reason)
    VALUES
        (p_pool_id, 'RECONSTRUCTING', TRUE, 'VENUE_INCOME_REPLAY',
         '2026-10-22 19:11:53+00'::timestamptz,
         configured_risk_timezone,
         'accounting-coordinator', 'approved current-era reconstruction')
    ON CONFLICT (pool_id) WHERE epoch.state <> 'CLOSED' DO NOTHING
    RETURNING epoch.* INTO approved_epoch;

    IF NOT FOUND THEN
        SELECT epoch.*
          INTO approved_epoch
          FROM public.accounting_epochs AS epoch
         WHERE epoch.pool_id = p_pool_id
           AND epoch.state <> 'CLOSED';
    END IF;

    IF approved_epoch.id IS NULL
       OR approved_epoch.state <> 'RECONSTRUCTING'
       OR approved_epoch.is_reconstructed IS DISTINCT FROM TRUE
       OR approved_epoch.reconstruction_method <> 'VENUE_INCOME_REPLAY'
       OR approved_epoch.cutoff_at <> '2026-10-22 19:11:53+00'::timestamptz
       OR approved_epoch.actor <> 'accounting-coordinator'
       OR approved_epoch.reason <> 'approved current-era reconstruction'
       OR approved_epoch.risk_timezone IS NULL
       OR approved_epoch.baseline_wallet IS NOT NULL
       OR approved_epoch.baseline_snapshot_id IS NOT NULL
       OR approved_epoch.baseline_source_hash IS NOT NULL
       OR approved_epoch.tie_out_evidence IS NOT NULL
       OR approved_epoch.activated_at IS NOT NULL THEN
        RAISE EXCEPTION 'active accounting epoch does not match approved reconstruction'
            USING ERRCODE = '55000';
    END IF;

    RETURN QUERY
    SELECT approved_epoch.id, approved_epoch.cutoff_at, approved_epoch.state;
END
$function$;
ALTER FUNCTION public.ensure_approved_accounting_epoch(uuid) OWNER TO accounting_owner;
REVOKE ALL ON FUNCTION public.ensure_approved_accounting_epoch(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.ensure_approved_accounting_epoch(uuid)
    TO accounting_coordinator;
""")

    op.execute("GRANT SELECT, INSERT ON TABLE public.accounting_pools TO accounting_ingest")
    op.execute("GRANT UPDATE (account_mode, position_mode, eligibility_state, ineligibility_reason, updated_at) ON TABLE public.accounting_pools TO accounting_ingest")
    op.execute("GRANT SELECT ON TABLE public.accounting_epochs TO accounting_ingest")
    op.execute("GRANT SELECT, INSERT, UPDATE ON TABLE public.accounting_ingestion_watermarks TO accounting_ingest")
    op.execute("GRANT SELECT, INSERT ON TABLE public.venue_account_snapshots, public.venue_account_events TO accounting_ingest")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE public.venue_account_snapshots_id_seq, public.venue_account_events_id_seq TO accounting_ingest")
    op.execute("GRANT SELECT ON TABLE public.accounting_pools, public.accounting_epochs, public.venue_account_snapshots, public.venue_account_events, public.accounting_ingestion_watermarks TO accounting_reader")
    op.execute("GRANT accounting_ingest TO accounting_coordinator")
    op.execute("GRANT accounting_reader TO accounting_coordinator")
    op.execute("REVOKE accounting_reader FROM accounting_manager")
    op.execute("GRANT USAGE ON SCHEMA public TO accounting_coordinator, accounting_manager")
    op.execute("""
DO $database_grants$
BEGIN
    EXECUTE pg_catalog.format(
        'GRANT CONNECT ON DATABASE %I TO accounting_coordinator, accounting_manager',
        pg_catalog.current_database()
    );
END
$database_grants$;
""")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute("""
DO $evidence_guard$
BEGIN
    IF EXISTS (SELECT 1 FROM public.accounting_pools LIMIT 1)
       OR EXISTS (SELECT 1 FROM public.accounting_epochs LIMIT 1)
       OR EXISTS (SELECT 1 FROM public.venue_account_snapshots LIMIT 1)
       OR EXISTS (SELECT 1 FROM public.venue_account_events LIMIT 1)
       OR EXISTS (SELECT 1 FROM public.accounting_ingestion_watermarks LIMIT 1) THEN
        RAISE EXCEPTION
            'refusing downgrade 011: accounting evidence exists; preserve the schema and use forward operational rollback'
            USING ERRCODE = '55000';
    END IF;
END
$evidence_guard$;
""")
    op.execute("DROP FUNCTION public.ensure_approved_accounting_epoch(uuid)")
    op.drop_constraint("fk_accounting_epochs_baseline_snapshot", "accounting_epochs",
                       type_="foreignkey", schema="public")
    op.drop_table("accounting_ingestion_watermarks", schema="public")
    op.drop_table("venue_account_events", schema="public")
    op.drop_table("venue_account_snapshots", schema="public")
    op.drop_table("accounting_epochs", schema="public")
    op.drop_table("accounting_pools", schema="public")
    op.execute("DROP FUNCTION public.protect_accounting_append_only_evidence()")
    op.execute("DROP FUNCTION public.protect_accounting_epoch_provenance()")
    op.execute("DROP FUNCTION public.protect_accounting_pool_identity()")
    op.execute(
        "REVOKE SELECT ON TABLE public.order_events FROM accounting_coordinator"
    )
    op.execute("REVOKE accounting_ingest, accounting_reader FROM accounting_coordinator")
    op.execute("REVOKE accounting_reader FROM accounting_manager")
    op.execute("REVOKE USAGE ON SCHEMA public FROM accounting_coordinator, accounting_manager")
    op.execute("""
DO $database_revokes$
BEGIN
    EXECUTE pg_catalog.format(
        'REVOKE CONNECT ON DATABASE %I FROM accounting_coordinator, accounting_manager',
        pg_catalog.current_database()
    );
END
$database_revokes$;
""")
    op.execute("DROP ROLE accounting_manager")
    op.execute("DROP ROLE accounting_coordinator")
    op.execute("DROP ROLE accounting_reader")
    op.execute("DROP ROLE accounting_ingest")
    op.execute("REVOKE SELECT ON TABLE public.metadata FROM accounting_owner")
    op.execute("DROP ROLE accounting_owner")

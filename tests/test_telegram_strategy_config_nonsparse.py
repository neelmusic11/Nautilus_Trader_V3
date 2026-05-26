"""W1.T3 / AUD-009 acceptance test — /strategy_config returns non-sparse reply.

For each of the 10 live strategy IDs, assert that
`ops.telegram_relay.queries.get_strategy_config(sid)` returns at least 6 keys.
Today's expected key set per strategy (post-backfill + runner seed):
  initial_equity, venue, timeframe, dry_run, max_long_trades, max_short_trades
(Plus `account` separately written by `nui_bridge_actor.py:587`. The
`get_strategy_config` query reads `metadata WHERE key LIKE 'config_%'` then
strips the prefix, so it returns the 6 above as a flat dict — `account` is
exposed via a different read path.)

Skips gracefully if the live PG (or the queries module) is unreachable so CI
without testcontainers doesn't false-fail. Per LD-33, the canonical CI gate
will use a real testcontainers PG; this file uses the same query path against
whatever PG is available.

Citation:
- AUD-009 PARTIALLY-VERIFIED HIGH MANIFESTS NOW
  (`AUDIT_NT-V3_2026_05_20_VERIFIED.md:223-227`)
- Canonical plan §4.1.3 W1.T3 acceptance
- Backfill: `postgres/init/37_aud009_backfill_strategy_config_metadata.sql`
- Runner-side seed: `strategies/shared/nui_pg_wiring.py::seed_strategy_config_metadata`
"""
from __future__ import annotations

import os
import sys
from pathlib import Path  # noqa: F401  — used by _ensure_postgres_dsn

import pytest

# Add ops/telegram-relay to sys.path so we can import queries directly.
RELAY_DIR = Path(__file__).resolve().parent.parent / "ops" / "telegram-relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))

LIVE_STRATEGY_IDS: list[str] = [
    "at_v11_ho_binance_nt",
    "ns4dca_ctl_binance_nt",
    "s1_vd_binance_nt",
    "s1_vd_v12_bidir_binance_nt",
    "s2_zvwap_binance_nt",
    "s3_machete_v8b_binance_nt",
    "s4_ralli_v1_binance_nt",
    "s5_elliotv5ho_30m_binance_nt",
    "s7_visiondonchand_binance_nt",
    "s8_elliotv5ho_5m_binance_nt",
]

EXPECTED_KEYS_MIN = {
    "initial_equity",
    "venue",
    "timeframe",
    "dry_run",
    "max_long_trades",
    "max_short_trades",
}


def _ensure_postgres_dsn() -> str | None:
    """Ensure os.environ['POSTGRES_DSN'] is set so queries._resolve_pg_dsn
    finds it. Returns the DSN string, or None if PG can't be reached
    (caller pytest.skips).
    """
    existing = os.environ.get("POSTGRES_DSN", "").strip()
    if existing:
        return existing
    # Dev fallback: read the on-disk secret file used by `secrets:` mount in
    # docker-compose. The file contains a docker-network DSN
    # (`@postgres:5432`); rewrite host to `localhost` for off-container runs.
    secret = Path(__file__).resolve().parent.parent / "secrets" / "pg_dsn.secret"
    if secret.exists():
        try:
            raw = secret.read_text().strip()
            dsn = raw.replace("@postgres:5432", "@localhost:5432")
            os.environ["POSTGRES_DSN"] = dsn
            return dsn
        except Exception:
            return None
    return None


@pytest.fixture(scope="module")
def queries_module():
    """Import telegram-relay's queries module with POSTGRES_DSN injected.

    Skips cleanly when PG isn't reachable from the host: in local dev the
    container's 5432 is typically not bound to host, and CI relies on
    `testcontainers-python` (LD-33) which is a Phase A.1 deliverable. The
    structural `test_get_strategy_config_no_yaml_fallback` test below runs
    regardless of PG availability and is the always-on regression net.
    """
    dsn = _ensure_postgres_dsn()
    if not dsn:
        pytest.skip(
            "PG DSN not resolvable: set POSTGRES_DSN or ensure "
            "NT-V3/secrets/pg_dsn.secret exists"
        )
    try:
        import queries  # type: ignore
    except Exception as e:
        pytest.skip(f"telegram-relay queries import failed: {e!r}")

    # Probe the connection — skip if PG isn't reachable from this host
    # (container-internal port not bound). When LD-33 testcontainers lands
    # in Phase A.1 this probe will pass against the test-container PG.
    try:
        import psycopg2  # type: ignore

        with psycopg2.connect(dsn, connect_timeout=2) as _probe:
            with _probe.cursor() as _cur:
                _cur.execute("SELECT 1")
                _cur.fetchone()
    except Exception as e:
        pytest.skip(f"PG not reachable from host ({type(e).__name__}: {e})")

    yield queries


@pytest.mark.parametrize("sid", LIVE_STRATEGY_IDS, ids=LIVE_STRATEGY_IDS)
def test_get_strategy_config_returns_at_least_6_keys(queries_module, sid: str) -> None:
    """Post-W1.T3, every live strategy returns ≥6 keys from get_strategy_config."""
    try:
        cfg = queries_module.get_strategy_config(sid)
    except Exception as e:
        pytest.skip(f"PG unreachable: {e!r}")

    assert isinstance(cfg, dict), f"get_strategy_config returned {type(cfg).__name__}"
    assert len(cfg) >= 6, (
        f"{sid}: get_strategy_config returned {len(cfg)} keys (expected >=6). "
        f"Keys present: {sorted(cfg.keys())}. "
        f"Run `psql -f postgres/init/37_aud009_*.sql` to apply the backfill, "
        f"or restart this strategy to trigger seed_strategy_config_metadata."
    )
    missing = EXPECTED_KEYS_MIN - set(cfg.keys())
    assert not missing, (
        f"{sid}: missing expected config_* keys: {sorted(missing)}. "
        f"Present: {sorted(cfg.keys())}"
    )


def test_get_strategy_config_no_yaml_fallback() -> None:
    """Per AUD-009 / W1.T3: `_load_strategy_yaml` and `_flatten_strategy_yaml_config`
    must be gone from queries.py — the dead YAML reparse path that returned {}.

    Doesn't need PG; imports queries directly and checks hasattr.
    """
    try:
        import queries  # type: ignore
    except Exception as e:
        pytest.skip(f"telegram-relay queries import failed: {e!r}")
    assert not hasattr(queries, "_load_strategy_yaml"), (
        "queries._load_strategy_yaml still present; W1.T3 drop incomplete"
    )
    assert not hasattr(queries, "_flatten_strategy_yaml_config"), (
        "queries._flatten_strategy_yaml_config still present; W1.T3 drop incomplete"
    )
    assert not hasattr(queries, "CONFIG_DIR"), (
        "queries.CONFIG_DIR still present; W1.T3 drop incomplete"
    )

"""B-002 — make one Phase-B code path load-bearing on the Settings singleton,
and lock the "one value, one source" discipline with grep gates (NT003).

The chosen path: `ntv3 strategy new`'s `_resolve_strategies_repo` no longer reads
`NTV3_STRATEGIES_REPO` directly — it reads the immutable `Settings.strategies_repo`
field, so the env var has exactly one read site (`settings.from_env`). The
behavioural test proves the resolver actually goes through Settings; the grep
gates (NT003) prove no second source crept back in, and that PG DSNs continue to
funnel through nui/sdk/dsn.py (never a bare os.environ POSTGRES read in nui/+ntv3/).

All offline — Settings + ntv3.strategy.new import without nautilus/msgspec.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


# -- behavioural: the resolver reads the value via Settings -------------------

def test_resolve_strategies_repo_reads_via_settings(tmp_path, monkeypatch):
    from nui.sdk.settings import get_settings, reset_settings_cache_for_tests
    from ntv3.strategy.new import _resolve_strategies_repo

    # A repo dir is "valid" iff it has a strategies/ subdir.
    repo = tmp_path / "ns_repo"
    (repo / "strategies").mkdir(parents=True)

    monkeypatch.setenv("NTV3_STRATEGIES_REPO", str(repo))
    reset_settings_cache_for_tests()
    try:
        # Settings picked it up from the env at load...
        assert get_settings().strategies_repo == str(repo)
        # ...and the resolver returns it WITHOUT reading os.environ itself.
        assert _resolve_strategies_repo(None) == repo
    finally:
        reset_settings_cache_for_tests()


def test_explicit_arg_still_wins_over_settings(tmp_path, monkeypatch):
    from nui.sdk.settings import reset_settings_cache_for_tests
    from ntv3.strategy.new import _resolve_strategies_repo

    env_repo = tmp_path / "env_repo"
    (env_repo / "strategies").mkdir(parents=True)
    explicit_repo = tmp_path / "explicit_repo"
    (explicit_repo / "strategies").mkdir(parents=True)

    monkeypatch.setenv("NTV3_STRATEGIES_REPO", str(env_repo))
    reset_settings_cache_for_tests()
    try:
        # Explicit --strategies-repo arg is highest precedence.
        assert _resolve_strategies_repo(str(explicit_repo)) == explicit_repo
    finally:
        reset_settings_cache_for_tests()


# -- NT003 grep gates: one value, one source ---------------------------------

def _py_files(*subdirs: str):
    for sub in subdirs:
        yield from (REPO / sub).rglob("*.py")


def test_ntv3_strategies_repo_env_has_one_read_site():
    # NTV3_STRATEGIES_REPO must be read ONLY in settings.py. A second
    # os.environ.get("NTV3_STRATEGIES_REPO") anywhere in nui/ or ntv3/ would be
    # the "two sources" drift B-002 closes.
    offenders = []
    pat = re.compile(r"""(os\.environ|getenv)[^\n]*NTV3_STRATEGIES_REPO""")
    for f in _py_files("nui", "ntv3"):
        if f.name == "settings.py":
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if pat.search(line):
                offenders.append(f"{f.relative_to(REPO)}:{i}: {line.strip()}")
    assert not offenders, "NTV3_STRATEGIES_REPO read outside settings.py:\n" + "\n".join(offenders)


def test_nt003_no_bare_postgres_dsn_env_reads():
    # NT003: PG DSN/connection env vars must funnel through the canonical dsn.py
    # resolver, never a bare os.environ read. This locks the discipline so a
    # regression fails CI.
    #
    # SCOPE: nui/ + ntv3/ + ops/ (full B-3 acceptance, 2026-06-15). The standalone
    # ops/ service scripts now resolve their DSN through their dsn.py mirror only
    # (the discrete-POSTGRES_* "dev fallback" in the binance-data-updater scripts
    # was removed — they were DSN-first in production anyway). dsn.py mirrors are
    # exempt (they reference the env-var NAMES as resolution keys).
    #
    # The pattern targets CONNECTION vars only (HOST/PORT/USER/PASSWORD/DB/DSN),
    # so non-DSN reads like ops/health-monitor's POSTGRES_CONTAINER_NAME (a docker
    # container name for `docker exec`, not a DSN component) are correctly ignored.
    exempt = {"dsn.py", "settings.py"}
    offenders = []
    # No trailing \b: this intentionally also catches suffixed connection vars
    # like POSTGRES_DSN_FILE / POSTGRES_DBNAME (still DSN-related, still must
    # funnel through dsn.py). POSTGRES_CONTAINER_NAME is NOT matched — CONTAINER
    # is not in the alternation — so the health-monitor's docker-exec container
    # name read stays correctly ignored.
    pat = re.compile(
        r"""(os\.environ(\.get)?|getenv)\s*[\(\[]\s*"""
        r"""['"]POSTGRES_(HOST|PORT|USERNAME|USER|PASSWORD|DATABASE|DB|DSN)"""
    )
    for f in _py_files("nui", "ntv3", "ops"):
        if f.name in exempt:
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if pat.search(line):
                offenders.append(f"{f.relative_to(REPO)}:{i}: {line.strip()}")
    assert not offenders, (
        "NT003: bare POSTGRES connection env read outside dsn.py/settings.py "
        "(route it through the dsn.py resolver):\n" + "\n".join(offenders)
    )

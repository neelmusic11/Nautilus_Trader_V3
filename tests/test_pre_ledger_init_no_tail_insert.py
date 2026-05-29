"""A3.T5-β.1 finding #6 — fresh-DB bootstrap order regression gate.

Locks in the invariant that postgres/init/*.sql files that execute BEFORE
``00a_schema_migrations.sql`` MUST NOT carry a tail
``INSERT INTO schema_migrations(...)`` line. Otherwise a fresh-volume
deploy aborts the entrypoint under ON_ERROR_STOP=1 with
``ERROR: 42P01 relation "schema_migrations" does not exist``.

Under LC_ALL=C lexicographic sort (the order the postgres docker
entrypoint applies files via ``/docker-entrypoint-initdb.d/*`` glob),
"_" (0x5F) sorts BEFORE "a" (0x61) — so ``00_cluster_config.sql``
runs before ``00a_schema_migrations.sql``.

Companion: ``scripts/sync_schema_migrations_checksums.sh`` carries a
PRE_LEDGER_FILES list that skips writing the tail INSERT for these
files (and defensively strips it if present).
"""
from __future__ import annotations

import locale
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
INIT_DIR = REPO_ROOT / "postgres" / "init"
SYNC_SCRIPT = REPO_ROOT / "scripts" / "sync_schema_migrations_checksums.sh"
LEDGER_CREATOR = "00a_schema_migrations.sql"

_TAIL_INSERT_RE = re.compile(
    r"^INSERT INTO schema_migrations\(filename, checksum\) "
    r"VALUES \('([^']+)', '[^']+'\) ON CONFLICT DO NOTHING;\s*$",
    re.MULTILINE,
)


def _c_sorted_init_files() -> list[str]:
    """Return init filenames in LC_ALL=C byte order — the order the
    postgres docker entrypoint actually applies them."""
    # Python's str sort is byte-order by default (unaffected by locale).
    return sorted(p.name for p in INIT_DIR.glob("*.sql"))


def _pre_ledger_files() -> list[str]:
    """Every init file that sorts strictly before ``00a_schema_migrations.sql``
    under byte order — i.e. runs before the ledger table exists."""
    return [n for n in _c_sorted_init_files() if n < LEDGER_CREATOR]


def _sync_script_pre_ledger_list() -> set[str]:
    """Parse PRE_LEDGER_FILES from the sync script. Source-of-truth lives
    inside the script; this assertion catches drift between the script's
    skip list and the actual filesystem state."""
    text = SYNC_SCRIPT.read_text()
    match = re.search(
        r"PRE_LEDGER_FILES=\(\s*(.*?)\s*\)",
        text,
        re.DOTALL,
    )
    assert match, "PRE_LEDGER_FILES array not found in sync script"
    entries = re.findall(r'"([^"]+)"', match.group(1))
    return set(entries)


def test_ledger_creator_exists():
    """Defensive: the assertion machinery below depends on
    ``00a_schema_migrations.sql`` existing. If anyone renames it, the
    sort comparisons here would silently degenerate."""
    assert (INIT_DIR / LEDGER_CREATOR).exists(), (
        f"ledger creator file {LEDGER_CREATOR!r} missing — bootstrap "
        f"order invariant cannot be evaluated"
    )


def test_pre_ledger_files_have_no_tail_insert():
    """Finding #6: every file that runs before the ledger creator must
    NOT contain a tail INSERT into schema_migrations. The fresh-deploy
    failure mode this catches is loud (ON_ERROR_STOP=1 → 42P01 → abort)
    but only fires under LC_ALL=C, so it slips through dev-machine
    testing where locale ordering puts 00a before 00."""
    bad = []
    for name in _pre_ledger_files():
        text = (INIT_DIR / name).read_text()
        if _TAIL_INSERT_RE.search(text):
            bad.append(name)
    assert not bad, (
        f"Pre-ledger init file(s) with tail INSERT — fresh-deploy will "
        f"abort under ON_ERROR_STOP=1: {bad}. Strip via "
        f"`scripts/sync_schema_migrations_checksums.sh` (PRE_LEDGER_FILES "
        f"list)."
    )


def test_sync_script_pre_ledger_matches_filesystem():
    """The sync script's PRE_LEDGER_FILES list must exactly equal the
    set of init files that sort before the ledger creator under byte
    order. If the filesystem grows a new pre-ledger file but the
    script's list isn't updated, the script will write a tail INSERT
    into it — breaking the bootstrap order invariant."""
    fs_set = set(_pre_ledger_files())
    script_set = _sync_script_pre_ledger_list()
    extra_in_fs = fs_set - script_set
    extra_in_script = script_set - fs_set
    assert not extra_in_fs, (
        f"pre-ledger init file(s) on filesystem but missing from "
        f"PRE_LEDGER_FILES in sync_schema_migrations_checksums.sh: "
        f"{sorted(extra_in_fs)}"
    )
    assert not extra_in_script, (
        f"PRE_LEDGER_FILES contains entries that no longer exist on "
        f"filesystem (or no longer sort before the ledger creator): "
        f"{sorted(extra_in_script)}"
    )


def test_ledger_creator_self_inserts():
    """The ledger-creating file itself (``00a_schema_migrations.sql``)
    MUST contain a tail INSERT — that INSERT seeds the table with its
    own row, becoming the first ledger entry."""
    text = (INIT_DIR / LEDGER_CREATOR).read_text()
    matches = _TAIL_INSERT_RE.findall(text)
    assert LEDGER_CREATOR in matches, (
        f"{LEDGER_CREATOR} no longer contains a self-referential tail "
        f"INSERT — every other init file's INSERT assumes the table "
        f"exists, which only happens if this file CREATES + INSERTs in "
        f"one go"
    )


def test_first_byte_order_file_is_either_pre_ledger_or_ledger_creator():
    """Belt-and-braces: the LC_ALL=C sort's first file must be either
    in PRE_LEDGER_FILES or be the ledger creator. If any other file
    sorts first, it would run before the ledger exists AND attempt to
    INSERT — guaranteed bootstrap failure."""
    first = _c_sorted_init_files()[0]
    pre_ledger = _sync_script_pre_ledger_list()
    assert first in pre_ledger or first == LEDGER_CREATOR, (
        f"first file in byte-order sort is {first!r}, which is neither "
        f"the ledger creator nor a known pre-ledger file. Either add "
        f"to PRE_LEDGER_FILES + strip its tail INSERT, or rename so it "
        f"sorts after {LEDGER_CREATOR}"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

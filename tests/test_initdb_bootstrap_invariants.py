"""Plan 13 — static bootstrap invariants for the schema_migrations ledger.

Always-on (no PG, no docker). Guards the two structural properties that make the
collation-robust ledger bootstrap correct, so the 2026-06-11 fresh-initdb
regression (00_cluster_config.sql tail-INSERT before 00a created the table)
cannot silently come back:

  1. FIRST-FILE INVARIANT (adversarial #12): the lexicographically-first
     postgres/init/*.sql under byte (C-locale / musl) collation MUST itself
     create the schema_migrations table (CREATE TABLE IF NOT EXISTS), because the
     entrypoint runs files in byte order and every file appends a tail INSERT
     into that table under ON_ERROR_STOP=1.

  2. COLUMN-IDENTITY INVARIANT (adversarial #6): the two CREATE TABLE blocks
     (00_cluster_config.sql bootstrap + 00a_schema_migrations.sql canonical) must
     define byte-identical columns. Whichever sorts first under the host's
     collation wins; the other's IF NOT EXISTS is a no-op — a column skew would
     produce collation-dependent schema.
"""
from __future__ import annotations

import pathlib
import re

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
INIT_DIR = REPO_ROOT / "postgres" / "init"

_CREATE_RE = re.compile(
    r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+schema_migrations\s*\((?P<cols>.*?)\)\s*;",
    re.IGNORECASE | re.DOTALL,
)


def _normalized_columns(sql_text: str) -> str | None:
    """Return the column definitions of the schema_migrations CREATE block,
    whitespace-normalised (so formatting differences don't count as a skew),
    or None if the file has no such block."""
    m = _CREATE_RE.search(sql_text)
    if m is None:
        return None
    cols = m.group("cols")
    # Split on commas at the top level (no nested parens in this simple DDL),
    # collapse internal whitespace, drop blanks/comment-only fragments.
    parts = []
    for raw in cols.split(","):
        # strip line comments inside the block
        line = re.sub(r"--.*", "", raw)
        norm = " ".join(line.split())
        if norm:
            parts.append(norm)
    return "\n".join(parts)


def _byte_sorted_init_files() -> list[pathlib.Path]:
    # Python str sort == codepoint order == byte order for ASCII filenames,
    # which is exactly what the alpine/musl entrypoint glob uses.
    return sorted(INIT_DIR.glob("*.sql"), key=lambda p: p.name)


def test_first_init_file_bootstraps_the_ledger() -> None:
    files = _byte_sorted_init_files()
    assert files, f"no init files under {INIT_DIR}"
    first = files[0]
    cols = _normalized_columns(first.read_text())
    assert cols is not None, (
        f"The byte-first init file {first.name!r} does NOT create "
        f"schema_migrations. Every init file appends a tail INSERT INTO "
        f"schema_migrations under ON_ERROR_STOP=1, and the entrypoint runs files "
        f"in byte order on the musl base image — so the FIRST file must create "
        f"the ledger or fresh initdb aborts with 42P01 (Plan 13)."
    )


def test_bootstrap_and_canonical_create_blocks_have_identical_columns() -> None:
    boot = _normalized_columns((INIT_DIR / "00_cluster_config.sql").read_text())
    canon = _normalized_columns((INIT_DIR / "00a_schema_migrations.sql").read_text())
    assert boot is not None, "00_cluster_config.sql lost its ledger-bootstrap CREATE block"
    assert canon is not None, "00a_schema_migrations.sql lost its CREATE block"
    assert boot == canon, (
        "schema_migrations column definitions differ between the bootstrap "
        "(00_cluster_config.sql) and the canonical owner (00a_schema_migrations.sql). "
        "Under glibc 00a wins, under musl 00_cluster wins, and IF NOT EXISTS makes "
        "the loser a no-op — a column skew yields collation-dependent schema.\n"
        f"00_cluster_config:\n{boot}\n---\n00a_schema_migrations:\n{canon}"
    )

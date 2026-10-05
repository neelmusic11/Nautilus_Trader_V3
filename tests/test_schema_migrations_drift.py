"""A2.T3 / AUD-021 + AUD-023 — schema_migrations ledger drift gate.

For every postgres/init/*.sql, asserts that the trailing
`INSERT INTO schema_migrations(filename, checksum) VALUES ('NN_*.sql',
'HEX32') ON CONFLICT DO NOTHING;` line carries an md5 matching the file's
body (everything except that tail line itself, with any trailing blank
lines stripped).

If this test fails, the developer either edited an init file without
running the pre-commit hook (`scripts/sync_schema_migrations_checksums.sh`)
or hand-edited the tail INSERT (which is verboten — the line is auto-
generated). Run the sync script and commit the result.

Always-on (no PG dependency).
"""
from __future__ import annotations

import hashlib
import pathlib
import re

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
INIT_DIR = REPO_ROOT / "postgres" / "init"

# Pattern of the tail INSERT — captures the literal filename + checksum
# from the file's last non-blank line.
_TAIL_RE = re.compile(
    r"^INSERT INTO (?:(public)\.)?schema_migrations\(filename, checksum\) VALUES "
    r"\('([^']+)', '([a-f0-9]{32})'\) ON CONFLICT DO NOTHING;\s*$",
)


def _init_sql_files() -> list[pathlib.Path]:
    return sorted(INIT_DIR.glob("*.sql"))


def _body_and_tail(path: pathlib.Path) -> tuple[str, tuple[str, str] | None]:
    """Returns (body_text, (filename_literal, checksum_literal) | None).

    The body is the file content with the final tail-INSERT line (and any
    trailing blank lines) stripped. Matches the algorithm in
    scripts/sync_schema_migrations_checksums.sh.
    """
    lines = path.read_text().splitlines()
    end = len(lines)
    while end > 0 and lines[end - 1].strip() == "":
        end -= 1
    tail = None
    if end > 0:
        match = _TAIL_RE.match(lines[end - 1])
        if match is not None:
            tail = (match.group(2), match.group(3))
            end -= 1
            while end > 0 and lines[end - 1].strip() == "":
                end -= 1
    body = "\n".join(lines[:end]) + ("\n" if end > 0 else "")
    return body, tail


@pytest.mark.parametrize(
    "init_file",
    _init_sql_files(),
    ids=lambda p: p.name,
)
def test_schema_migrations_drift(init_file: pathlib.Path) -> None:
    """Every postgres/init/*.sql must end with the canonical INSERT INTO
    schema_migrations(filename=<basename>, checksum=md5(body)) tail."""
    body, tail = _body_and_tail(init_file)

    assert tail is not None, (
        f"{init_file.name} is missing the trailing "
        f"`INSERT INTO schema_migrations(...) ON CONFLICT DO NOTHING;` line. "
        f"Run scripts/sync_schema_migrations_checksums.sh to add it."
    )
    filename_literal, checksum_literal = tail

    assert filename_literal == init_file.name, (
        f"{init_file.name}: tail INSERT's filename literal is "
        f"{filename_literal!r}, expected {init_file.name!r}. Probably a "
        f"copy-pasted tail line from another file."
    )

    expected = hashlib.md5(body.encode("utf-8")).hexdigest()
    assert checksum_literal == expected, (
        f"{init_file.name}: tail INSERT's checksum is {checksum_literal!r}, "
        f"but md5(body) is {expected!r}. Run "
        f"scripts/sync_schema_migrations_checksums.sh to refresh."
    )


def test_tail_parser_accepts_schema_qualified_public_ledger() -> None:
    match = _TAIL_RE.match(
        "INSERT INTO public.schema_migrations(filename, checksum) VALUES "
        "('57_restart_drawdown_baselines.sql', '0123456789abcdef0123456789abcdef') "
        "ON CONFLICT DO NOTHING;"
    )
    assert match is not None
    assert match.group(1) == "public"
    assert match.group(2) == "57_restart_drawdown_baselines.sql"

"""
nui/sdk/db.py — PostgreSQL access shim for strategy-side SDK clients.

The SDK runs inside strategy_actor containers (bind-mounted at /app/sdk).
It needs a sqlite3-compatible psycopg2 wrapper so it can use ``?`` placeholders
and ``cursor.lastrowid`` semantics — same as the manager-side ``nui/manager/db.py``.

This file provides a strategy-side copy of the relevant primitives:
  - ``_translate_sql``: rewrite ``?`` → ``%s`` for psycopg2.
  - ``PGCursor``:       sqlite3.Cursor-compatible cursor with auto-RETURNING id
                        on plain INSERTs to populate ``lastrowid``.
  - ``PGConnection``:   sqlite3.Connection-compatible wrapper around a
                        psycopg2 connection (yielded by ``NautilusUIClient._conn()``).

The manager's ``nui/manager/db.py`` keeps additional manager-only helpers
(``get_db()``, ``init_db()``, FastAPI ``HTTPException`` integration, row
decorators). Those don't belong here — strategy code only needs the
sqlite-compat wrapper around an externally-supplied psycopg2 connection.

History: prior to this file's existence, ``nui/sdk/client.py:104`` tried
``from .db import PGConnection`` and fell back to ``from db import PGConnection``;
both raised ``ModuleNotFoundError: No module named 'db'`` inside the strategy
container, which silently disabled ``client.register()`` →
``start_command_poller()`` →  cache rehydration → ``on_mark_price`` PG writes.
Net effect: V3 strategies stopped updating ``live_trades`` after each restart
and could not receive any operator command. See MIGRATION_LEDGER.md / the
2026-04-25 V3 reconciliation incident.
"""
from __future__ import annotations

import re
from typing import Optional

import psycopg2
import psycopg2.extras


# ── SQL translation ────────────────────────────────────────────────────────────

_PLACEHOLDER_RE = re.compile(r"\?")
_INSERT_RE      = re.compile(r"^\s*INSERT\s+INTO\b", re.IGNORECASE)
_RETURNING_RE   = re.compile(r"\bRETURNING\b",       re.IGNORECASE)
_ON_CONFLICT_RE = re.compile(r"\bON\s+CONFLICT\b",   re.IGNORECASE)
_EXECUTESCRIPT_RE = re.compile(r";\s*")


def _translate_sql(sql: str) -> str:
    """Translate sqlite3-style ``?`` placeholders to psycopg2-style ``%s``.

    Escapes literal ``%`` (e.g. in LIKE patterns) to ``%%`` so psycopg2
    doesn't interpret them as parameter markers.
    """
    sql = sql.replace("%", "%%")
    return _PLACEHOLDER_RE.sub("%s", sql)


# ── PGCursor ──────────────────────────────────────────────────────────────────

class PGCursor:
    """sqlite3.Cursor-compatible wrapper around a psycopg2 DictCursor.

    - ``?`` → ``%s`` placeholder translation.
    - ``cursor.lastrowid`` populated via auto-appended ``RETURNING id`` on
      plain INSERTs (skipped for upserts with ``ON CONFLICT`` since composite
      PK tables like ``metadata`` have no ``id`` column).
    - ``row['key']`` and ``row[0]`` both work via DictCursor's DictRow.
    - ``cursor.rowcount`` exposed directly.
    """

    def __init__(self, pg_cursor):
        self._cur = pg_cursor
        self.lastrowid: Optional[int] = None
        self.rowcount: int = 0
        self.description = None

    def _execute(self, sql: str, params=()):
        pg_sql = _translate_sql(sql)
        is_insert     = bool(_INSERT_RE.match(pg_sql))
        has_returning = bool(_RETURNING_RE.search(pg_sql))
        has_conflict  = bool(_ON_CONFLICT_RE.search(pg_sql))

        add_returning = is_insert and not has_returning and not has_conflict
        if add_returning:
            pg_sql = pg_sql.rstrip().rstrip(";") + " RETURNING id"

        self._cur.execute(pg_sql, params if params else None)
        self.description = self._cur.description

        if add_returning:
            row = self._cur.fetchone()
            if row is not None:
                try:
                    self.lastrowid = int(row[0])
                except Exception:
                    self.lastrowid = None
            else:
                self.lastrowid = None
            self.rowcount = 1
        else:
            self.rowcount = self._cur.rowcount if self._cur.rowcount >= 0 else 0

    def execute(self, sql: str, params=()):
        self._execute(sql, params)
        return self

    def executemany(self, sql: str, seq_of_params):
        pg_sql = _translate_sql(sql)
        self._cur.executemany(pg_sql, seq_of_params)
        self.rowcount = self._cur.rowcount

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    def __iter__(self):
        return iter(self._cur)


# ── PGConnection ──────────────────────────────────────────────────────────────

class PGConnection:
    """sqlite3.Connection-compatible wrapper around a psycopg2 connection.

    - ``.execute()`` / ``.executemany()`` return a ``PGCursor``.
    - ``.executescript()`` splits on ``;`` and runs each statement.
    - ``.commit()`` / ``.rollback()`` / ``.close()`` delegate to psycopg2.
    - ``.fetchall()`` / ``.fetchone()`` proxy to the last cursor (sqlite3
      connection-level fetch semantics).
    """

    def __init__(self, pg_conn):
        self._conn = pg_conn
        self._last_cursor: Optional[PGCursor] = None

    def execute(self, sql: str, params=()) -> "PGCursor":
        cur = PGCursor(self._conn.cursor(cursor_factory=psycopg2.extras.DictCursor))
        cur.execute(sql, params)
        self._last_cursor = cur
        return cur

    def executemany(self, sql: str, seq_of_params) -> "PGCursor":
        cur = PGCursor(self._conn.cursor(cursor_factory=psycopg2.extras.DictCursor))
        cur.executemany(sql, seq_of_params)
        self._last_cursor = cur
        return cur

    def executescript(self, script: str) -> None:
        statements = [s.strip() for s in _EXECUTESCRIPT_RE.split(script) if s.strip()]
        cur = self._conn.cursor()
        for stmt in statements:
            cur.execute(stmt)
        cur.close()

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()

    def fetchone(self):
        if self._last_cursor:
            return self._last_cursor.fetchone()
        return None

    def fetchall(self):
        if self._last_cursor:
            return self._last_cursor.fetchall()
        return []

"""
Postgres connection + helpers for the CDC translator.

Single connection, autocommit=False so each XREAD batch becomes one
transaction. On batch failure we rollback and don't ack the messages —
they get redelivered on the next XREADGROUP call.
"""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager

import psycopg2
import psycopg2.extras

log = logging.getLogger("cdc.pg")


def connect():
    """Open a single PG connection from env vars.

    Reads POSTGRES_{HOST,PORT,USERNAME,PASSWORD,DATABASE}. Password is
    sourced into the env by the docker-compose command shim from
    /run/secrets/pg_password before this process starts.
    """
    conn = psycopg2.connect(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ["POSTGRES_PORT"]),
        user=os.environ["POSTGRES_USERNAME"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ["POSTGRES_DATABASE"],
        application_name="nt-v3-cdc-translator",
        connect_timeout=10,
    )
    conn.autocommit = False
    log.info(
        "[cdc.pg] connected host=%s db=%s user=%s",
        os.environ["POSTGRES_HOST"],
        os.environ["POSTGRES_DATABASE"],
        os.environ["POSTGRES_USERNAME"],
    )
    return conn


@contextmanager
def cursor(conn):
    """RealDictCursor context manager — handlers see column names."""
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        yield cur
    finally:
        cur.close()

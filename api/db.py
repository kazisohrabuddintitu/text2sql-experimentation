"""DB connection helpers for the API.

Two logical DBs live in the same Postgres container:
- manufact: tissue-paper data; candidate SQL is executed here.
- evaluations: run metadata and per-example results.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from urllib.parse import urlparse, urlunparse

import psycopg
from psycopg_pool import ConnectionPool

DEFAULT_MANUFACT_URL = "postgresql://text2sql:text2sql@localhost:5433/manufact"
DEFAULT_EVAL_URL = "postgresql://text2sql:text2sql@localhost:5433/evaluations"

MANUFACT_DB_URL = os.environ.get("MANUFACT_DB_URL", DEFAULT_MANUFACT_URL)
EVAL_DB_URL = os.environ.get("EVAL_DB_URL", DEFAULT_EVAL_URL)


def _swap_db(url: str, dbname: str) -> str:
    parsed = urlparse(url)
    return urlunparse(parsed._replace(path=f"/{dbname}"))


def ensure_schema() -> None:
    """Idempotently create the evaluations DB + tables.

    Safe to call on every API boot. Needed because Postgres only runs
    /docker-entrypoint-initdb.d scripts on a FRESH volume, and the dev
    volume already exists.
    """
    admin_url = _swap_db(EVAL_DB_URL, "postgres")
    target_db = urlparse(EVAL_DB_URL).path.lstrip("/") or "evaluations"

    # autocommit is required for CREATE DATABASE
    with psycopg.connect(admin_url, autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (target_db,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{target_db}"')

    with psycopg.connect(EVAL_DB_URL) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS datasets (
              id                SERIAL PRIMARY KEY,
              name              TEXT NOT NULL UNIQUE,
              description       TEXT,
              created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
              n_examples        INTEGER,
              checksum          TEXT,
              parent_dataset_id INTEGER REFERENCES datasets(id) ON DELETE SET NULL
            )
        """)
        conn.execute("ALTER TABLE datasets ADD COLUMN IF NOT EXISTS parent_dataset_id INTEGER REFERENCES datasets(id) ON DELETE SET NULL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS dataset_examples (
              id           SERIAL PRIMARY KEY,
              dataset_id   INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
              idx          INTEGER NOT NULL,
              question     TEXT NOT NULL,
              expected_sql TEXT,
              difficulty   TEXT,
              persona      TEXT,
              need         TEXT,
              is_negative  BOOLEAN,
              raw          JSONB
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS ix_dataset_examples_ds ON dataset_examples(dataset_id)")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS eval_runs (
              id              SERIAL PRIMARY KEY,
              name            TEXT NOT NULL UNIQUE,
              model           TEXT,
              few_shot        INTEGER,
              precision       TEXT,
              dataset_name    TEXT,
              dataset_id      INTEGER REFERENCES datasets(id) ON DELETE SET NULL,
              training_params JSONB,
              status          TEXT NOT NULL DEFAULT 'pending',
              created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
              completed_at    TIMESTAMPTZ,
              total           INTEGER,
              n_pass          INTEGER,
              n_empty         INTEGER,
              n_fail          INTEGER,
              n_no_sql        INTEGER,
              n_correct_fmt   INTEGER,
              error           TEXT,
              source          TEXT NOT NULL
            )
        """)
        # Back-compat: add columns if table pre-existed
        conn.execute("ALTER TABLE eval_runs ADD COLUMN IF NOT EXISTS dataset_id INTEGER REFERENCES datasets(id) ON DELETE SET NULL")
        conn.execute("ALTER TABLE eval_runs ADD COLUMN IF NOT EXISTS training_params JSONB")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS eval_examples (
              id             SERIAL PRIMARY KEY,
              run_id         INTEGER NOT NULL REFERENCES eval_runs(id) ON DELETE CASCADE,
              idx            INTEGER NOT NULL,
              question       TEXT NOT NULL,
              raw_output     TEXT,
              generated_sql  TEXT,
              correct_format BOOLEAN,
              status         TEXT,
              error          TEXT,
              row_count      INTEGER,
              exec_time_ms   INTEGER,
              difficulty     TEXT,
              persona        TEXT,
              expected_sql   TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS ix_examples_run ON eval_examples(run_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_examples_status ON eval_examples(run_id, status)")
        conn.commit()


_pool: ConnectionPool | None = None


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(EVAL_DB_URL, min_size=1, max_size=5, open=True)
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def eval_conn():
    pool = get_pool()
    with pool.connection() as conn:
        yield conn

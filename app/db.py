"""Database helpers.

PyMySQL is used directly so every statement stays explicit and parameterised.
One connection is lazily opened per request and closed at teardown.
"""
from contextlib import contextmanager

import pymysql
from flask import current_app, g
from pymysql.cursors import DictCursor


def get_db() -> pymysql.connections.Connection:
    if "db" not in g:
        cfg = current_app.config
        g.db = pymysql.connect(
            host=cfg["DB_HOST"],
            port=cfg["DB_PORT"],
            user=cfg["DB_USER"],
            password=cfg["DB_PASSWORD"],
            database=cfg["DB_NAME"],
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=True,
            connect_timeout=8,
            read_timeout=15,
            write_timeout=15,
        )
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        try:
            db.close()
        except Exception:  # pragma: no cover - best-effort teardown
            pass


def init_app(app):
    app.teardown_appcontext(close_db)


def query(sql: str, params=(), one: bool = False):
    """Run a SELECT and return rows (dicts) or a single row."""
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql: str, params=()) -> int:
    """Run a write statement and return lastrowid (or rowcount for updates)."""
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        return cur.lastrowid if cur.lastrowid else cur.rowcount


@contextmanager
def transaction():
    """Group writes atomically.

    Usage:  with transaction() as cur: cur.execute(...)
    """
    conn = get_db()
    cur = conn.cursor()
    try:
        conn.begin()
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()

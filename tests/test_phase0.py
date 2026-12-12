"""Phase 0 foundation tests (T0.6): schema, seed, pragma, idempotency, FK enforcement."""

from __future__ import annotations

import sqlite3

import pytest

from local_mcp_server_basic import repo, util

EXPECTED_TABLES = {"categories", "accounts", "transactions", "budgets"}
EXPECTED_INDEXES = {"idx_tx_date", "idx_tx_category", "idx_tx_type"}


def _names(conn: sqlite3.Connection, kind: str) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = ?", (kind,)
    ).fetchall()
    return {r["name"] for r in rows}


def test_all_tables_created(db):
    assert EXPECTED_TABLES <= _names(db, "table")


def test_indexes_created(db):
    assert EXPECTED_INDEXES <= _names(db, "index")


def test_foreign_keys_enforced_on_connection(db):
    (on,) = db.execute("PRAGMA foreign_keys").fetchone()
    assert on == 1


def test_default_categories_seeded(db):
    (count,) = db.execute("SELECT COUNT(*) FROM categories").fetchone()
    assert count == len(repo.DEFAULT_CATEGORIES)
    names = {r["name"] for r in db.execute("SELECT name FROM categories")}
    assert "Groceries" in names


def test_init_and_seed_are_idempotent(db):
    # Running them again must not error or duplicate rows.
    repo.init_db(db)
    repo.seed_categories(db)
    (count,) = db.execute("SELECT COUNT(*) FROM categories").fetchone()
    assert count == len(repo.DEFAULT_CATEGORIES)


def test_fk_rejects_unknown_category(db):
    # An expense referencing a category that doesn't exist must be rejected — this proves
    # the REFERENCES constraint AND the foreign_keys pragma are both in effect.
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT INTO transactions (type, amount, date, category, created_at) "
            "VALUES ('expense', 100, ?, 'NotARealCategory', ?)",
            (util.today_iso(), util.now_iso()),
        )


def test_check_rejects_nonpositive_amount(db):
    # CHECK (amount > 0) guards against bad data regardless of FKs.
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT INTO transactions (type, amount, date, category, created_at) "
            "VALUES ('expense', 0, ?, 'Groceries', ?)",
            (util.today_iso(), util.now_iso()),
        )

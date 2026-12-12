"""SQLite storage layer — owns the database, no business rules.

Responsibilities (DATA_MODEL.md "App resources the server must manage"):
  - open connections with foreign keys enforced (AR2)
  - create the schema on a fresh DB and seed default categories (AR5)
  - provide an atomic transaction context manager for multi-account writes (AR4)

Business rules (validation, which account fields a transaction type uses, etc.) live one
layer up in service.py. A future FastAPI adapter reuses this same module (AR1).
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

# Writes go through this lock. FastMCP runs sync tools in worker threads, so several tool
# calls can touch the single shared connection concurrently; serialize mutations (AR4).
write_lock = threading.Lock()

# finance.db lives in the project root (three parents up from this file:
# src/local_mcp_server_basic/repo.py -> project root). Override with FINANCE_DB_PATH.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = _PROJECT_ROOT / "finance.db"
_SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

# Default expense categories seeded on a fresh DB: (name, parent).
DEFAULT_CATEGORIES: list[tuple[str, str]] = [
    ("Groceries", "Food"),
    ("Dining", "Food"),
    ("Rent", "Housing"),
    ("Utilities", "Housing"),
    ("Transport", "Transport"),
    ("Fuel", "Transport"),
    ("Entertainment", "Lifestyle"),
    ("Shopping", "Lifestyle"),
    ("Health", "Lifestyle"),
    ("Travel", "Lifestyle"),
    ("Education", "Other"),
    ("Miscellaneous", "Other"),
]

_connection: sqlite3.Connection | None = None


def _db_path() -> str:
    """Resolve the DB path: FINANCE_DB_PATH env var, else the project-root default."""
    return os.environ.get("FINANCE_DB_PATH") or str(DEFAULT_DB_PATH)


def connect(path: str | os.PathLike[str] | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with row access by name and foreign keys enforced.

    `PRAGMA foreign_keys = ON` is set on every connection — SQLite does not enforce
    foreign keys by default, and the pragma is connection-scoped (AR2).
    """
    conn = sqlite3.connect(
        str(path) if path is not None else _db_path(),
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_connection() -> sqlite3.Connection:
    """Lazy, process-wide connection to the configured DB (used by the running server)."""
    global _connection
    if _connection is None:
        _connection = connect()
    return _connection


def init_db(conn: sqlite3.Connection) -> None:
    """Create the schema if it is absent. Idempotent (schema.sql uses IF NOT EXISTS)."""
    conn.executescript(_SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()


def seed_categories(conn: sqlite3.Connection) -> None:
    """Insert default categories only when the table is empty. Idempotent."""
    (count,) = conn.execute("SELECT COUNT(*) FROM categories").fetchone()
    if count:
        return
    conn.executemany(
        "INSERT INTO categories (name, parent) VALUES (?, ?)",
        DEFAULT_CATEGORIES,
    )
    conn.commit()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Atomic unit of work: commit on success, roll back on any exception (AR4).

    Used for multi-account writes (transfers, investment buys) so a partial write can
    never corrupt balances.
    """
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    else:
        conn.commit()


# --------------------------------------------------------------------------------------
# Transactions (Phase 1 uses only the 'expense' type; income/transfer/investment later)
# --------------------------------------------------------------------------------------

def insert_transaction(
    conn: sqlite3.Connection,
    *,
    type: str,
    amount_cents: int,
    date: str,
    created_at: str,
    from_account: int | None = None,
    to_account: int | None = None,
    category: str | None = None,
    description: str | None = None,
    tags: str | None = None,
) -> int:
    """Insert one transaction row and return its new id."""
    cur = conn.execute(
        "INSERT INTO transactions "
        "(type, amount, date, from_account, to_account, category, description, tags, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (type, amount_cents, date, from_account, to_account, category, description, tags,
         created_at),
    )
    return int(cur.lastrowid)


def get_transaction(conn: sqlite3.Connection, tx_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM transactions WHERE id = ?", (tx_id,)
    ).fetchone()


def list_transactions(
    conn: sqlite3.Connection,
    *,
    type: str,
    start_date: str | None = None,
    end_date: str | None = None,
    category: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[sqlite3.Row]:
    """Non-deleted transactions of a type, newest first, with optional filters."""
    where = ["type = ?", "deleted = 0"]
    params: list[Any] = [type]
    if start_date:
        where.append("date >= ?")
        params.append(start_date)
    if end_date:
        where.append("date <= ?")
        params.append(end_date)
    if category:
        where.append("category = ?")
        params.append(category)
    params.extend([limit, offset])
    return conn.execute(
        f"SELECT * FROM transactions WHERE {' AND '.join(where)} "
        "ORDER BY date DESC, id DESC LIMIT ? OFFSET ?",
        params,
    ).fetchall()


def update_transaction(conn: sqlite3.Connection, tx_id: int, fields: dict[str, Any]) -> None:
    """Apply a dynamic SET of columns to one transaction. Caller validates column names."""
    assignments = ", ".join(f"{col} = ?" for col in fields)
    conn.execute(
        f"UPDATE transactions SET {assignments} WHERE id = ?",
        [*fields.values(), tx_id],
    )


def soft_delete_transaction(conn: sqlite3.Connection, tx_id: int) -> int:
    """Mark a transaction deleted. Returns rows affected (0 if already deleted/missing)."""
    cur = conn.execute(
        "UPDATE transactions SET deleted = 1 WHERE id = ? AND deleted = 0", (tx_id,)
    )
    return cur.rowcount


def summarize(
    conn: sqlite3.Connection,
    *,
    start_date: str | None,
    end_date: str | None,
    group_by: str,
) -> list[sqlite3.Row]:
    """Sum non-deleted expenses grouped by category or month. Caller validates group_by."""
    group_expr = "strftime('%Y-%m', date)" if group_by == "month" else "category"
    where = ["type = 'expense'", "deleted = 0"]
    params: list[Any] = []
    if start_date:
        where.append("date >= ?")
        params.append(start_date)
    if end_date:
        where.append("date <= ?")
        params.append(end_date)
    return conn.execute(
        f"SELECT {group_expr} AS grp, SUM(amount) AS total, COUNT(*) AS cnt "
        f"FROM transactions WHERE {' AND '.join(where)} "
        "GROUP BY grp ORDER BY total DESC",
        params,
    ).fetchall()


# --------------------------------------------------------------------------------------
# Categories
# --------------------------------------------------------------------------------------

def list_categories(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT name, parent FROM categories ORDER BY parent, name"
    ).fetchall()


def category_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM categories WHERE name = ?", (name,)
    ).fetchone() is not None


def insert_category(conn: sqlite3.Connection, name: str, parent: str | None) -> None:
    conn.execute("INSERT INTO categories (name, parent) VALUES (?, ?)", (name, parent))


def rename_category(conn: sqlite3.Connection, old: str, new: str) -> None:
    """Atomically rename a category and repoint every row that references it.

    The schema has no ON UPDATE CASCADE and FKs are enforced, so we insert the new name,
    repoint transactions + budgets, then delete the old row — all inside one transaction.
    """
    parent = conn.execute(
        "SELECT parent FROM categories WHERE name = ?", (old,)
    ).fetchone()["parent"]
    with transaction(conn):
        conn.execute("INSERT INTO categories (name, parent) VALUES (?, ?)", (new, parent))
        conn.execute("UPDATE transactions SET category = ? WHERE category = ?", (new, old))
        conn.execute("UPDATE budgets SET category = ? WHERE category = ?", (new, old))
        conn.execute("DELETE FROM categories WHERE name = ?", (old,))


def count_category_references(conn: sqlite3.Connection, name: str) -> int:
    """How many transactions + budgets reference this category (used to block deletes)."""
    (tx,) = conn.execute(
        "SELECT COUNT(*) FROM transactions WHERE category = ?", (name,)
    ).fetchone()
    (bg,) = conn.execute(
        "SELECT COUNT(*) FROM budgets WHERE category = ?", (name,)
    ).fetchone()
    return int(tx) + int(bg)


def delete_category(conn: sqlite3.Connection, name: str) -> None:
    conn.execute("DELETE FROM categories WHERE name = ?", (name,))


# --------------------------------------------------------------------------------------
# Budgets
# --------------------------------------------------------------------------------------

def upsert_budget(
    conn: sqlite3.Connection, category: str, amount_cents: int, period: str
) -> None:
    """Insert or replace the budget for a (category, period) pair."""
    conn.execute(
        "INSERT INTO budgets (category, amount, period) VALUES (?, ?, ?) "
        "ON CONFLICT(category, period) DO UPDATE SET amount = excluded.amount",
        (category, amount_cents, period),
    )


def list_budgets(conn: sqlite3.Connection, period: str = "monthly") -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT category, amount, period FROM budgets WHERE period = ? ORDER BY category",
        (period,),
    ).fetchall()


def sum_expenses_for_month(conn: sqlite3.Connection, category: str, month: str) -> int:
    """Total non-deleted expense cents for a category within a YYYY-MM month."""
    (total,) = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM transactions "
        "WHERE type = 'expense' AND deleted = 0 AND category = ? "
        "AND strftime('%Y-%m', date) = ?",
        (category, month),
    ).fetchone()
    return int(total)


def sum_expenses_between(
    conn: sqlite3.Connection, start_date: str, end_date: str
) -> int:
    """Total non-deleted expense cents in an inclusive date range (for the runway window)."""
    (total,) = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM transactions "
        "WHERE type = 'expense' AND deleted = 0 AND date >= ? AND date <= ?",
        (start_date, end_date),
    ).fetchone()
    return int(total)


# --------------------------------------------------------------------------------------
# Accounts
# --------------------------------------------------------------------------------------

def insert_account(
    conn: sqlite3.Connection,
    *,
    name: str,
    type: str,
    subtype: str | None,
    starting_balance: int,
    created_at: str,
    goal_target: int | None = None,
    goal_deadline: str | None = None,
    current_value: int | None = None,
    cost_basis: int | None = None,
) -> int:
    """Insert one account row and return its new id."""
    cur = conn.execute(
        "INSERT INTO accounts "
        "(name, type, subtype, starting_balance, goal_target, goal_deadline, "
        " current_value, cost_basis, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (name, type, subtype, starting_balance, goal_target, goal_deadline,
         current_value, cost_basis, created_at),
    )
    return int(cur.lastrowid)


def get_account(conn: sqlite3.Connection, account_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM accounts WHERE id = ?", (account_id,)
    ).fetchone()


def list_accounts(
    conn: sqlite3.Connection, include_archived: bool = False
) -> list[sqlite3.Row]:
    where = "" if include_archived else "WHERE archived = 0"
    return conn.execute(
        f"SELECT * FROM accounts {where} ORDER BY type, name"
    ).fetchall()


def accounts_by_subtype(conn: sqlite3.Connection, subtype: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM accounts WHERE subtype = ? AND archived = 0", (subtype,)
    ).fetchall()


def derived_balance(conn: sqlite3.Connection, account_id: int) -> int:
    """starting_balance + credits (to_account) - debits (from_account), non-deleted rows."""
    (balance,) = conn.execute(
        "SELECT a.starting_balance "
        " + COALESCE((SELECT SUM(amount) FROM transactions t "
        "             WHERE t.to_account = a.id AND t.deleted = 0), 0) "
        " - COALESCE((SELECT SUM(amount) FROM transactions t "
        "             WHERE t.from_account = a.id AND t.deleted = 0), 0) "
        "FROM accounts a WHERE a.id = ?",
        (account_id,),
    ).fetchone()
    return int(balance)


def update_account_goal(
    conn: sqlite3.Connection,
    account_id: int,
    goal_target: int,
    goal_deadline: str | None,
) -> None:
    conn.execute(
        "UPDATE accounts SET goal_target = ?, goal_deadline = ? WHERE id = ?",
        (goal_target, goal_deadline, account_id),
    )


def invested_in(conn: sqlite3.Connection, account_id: int) -> int:
    """Derived cost basis: total non-deleted investment_buy cents into this account."""
    (total,) = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM transactions "
        "WHERE type = 'investment_buy' AND deleted = 0 AND to_account = ?",
        (account_id,),
    ).fetchone()
    return int(total)


def update_account_value(
    conn: sqlite3.Connection, account_id: int, current_value: int
) -> None:
    """Store the manually-entered market value (cents) of an investment account."""
    conn.execute(
        "UPDATE accounts SET current_value = ? WHERE id = ?",
        (current_value, account_id),
    )

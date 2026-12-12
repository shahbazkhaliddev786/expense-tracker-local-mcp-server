"""Domain layer — the interface-agnostic core (AR1).

MCP tools (and a future FastAPI adapter) call into here; this module calls repo.py.
Business logic, validation, and atomicity live at this layer. Functions return plain
Python dicts/lists with money formatted as dollar strings (the display boundary, AR3).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

from . import repo, util

_VALID_GROUP_BY = {"category", "month"}
_VALID_PERIODS = {"monthly", "weekly", "yearly"}
_VALID_ACCOUNT_TYPES = {"cash", "savings", "investment"}
_VALID_SUBTYPES = {"general", "emergency"}


def init() -> None:
    """Single startup entry point: ensure the DB, schema, and seed data exist (AR5)."""
    conn = repo.get_connection()
    repo.init_db(conn)
    repo.seed_categories(conn)


def get_connection() -> sqlite3.Connection:
    """Expose the shared connection so other service functions build on it."""
    return repo.get_connection()


# --------------------------------------------------------------------------------------
# Shaping helpers
# --------------------------------------------------------------------------------------

def _expense_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "amount": util.from_cents(row["amount"]),
        "category": row["category"],
        "date": row["date"],
        "description": row["description"],
        "tags": json.loads(row["tags"]) if row["tags"] else [],
        "created_at": row["created_at"],
    }


def _require_category(conn: sqlite3.Connection, category: str) -> None:
    if not repo.category_exists(conn, category):
        raise ValueError(
            f"Unknown category '{category}'. Call add_category first, or pick one from "
            "list_categories."
        )


def _require_positive(amount: float) -> int:
    cents = util.to_cents(amount)
    if cents <= 0:
        raise ValueError("amount must be greater than 0")
    return cents


# --------------------------------------------------------------------------------------
# R1-R3: expenses
# --------------------------------------------------------------------------------------

def add_expense(
    amount: float,
    category: str,
    date: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
) -> dict:
    """Record an expense. Validates the amount and category (R1)."""
    conn = get_connection()
    cents = _require_positive(amount)
    _require_category(conn, category)
    with repo.write_lock, repo.transaction(conn):
        tx_id = repo.insert_transaction(
            conn,
            type="expense",
            amount_cents=cents,
            date=util.parse_date(date),
            created_at=util.now_iso(),
            category=category,
            description=description,
            tags=json.dumps(tags) if tags else None,
        )
    return _expense_to_dict(repo.get_transaction(conn, tx_id))


def list_expenses(
    start_date: str | None = None,
    end_date: str | None = None,
    category: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    """List non-deleted expenses, newest first, with optional filters (R2)."""
    conn = get_connection()
    rows = repo.list_transactions(
        conn,
        type="expense",
        start_date=util.parse_date(start_date) if start_date else None,
        end_date=util.parse_date(end_date) if end_date else None,
        category=category,
        limit=limit,
        offset=offset,
    )
    return [_expense_to_dict(r) for r in rows]


def update_expense(
    id: int,
    amount: float | None = None,
    category: str | None = None,
    date: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
) -> dict:
    """Update fields of an existing expense (R2)."""
    conn = get_connection()
    row = repo.get_transaction(conn, id)
    if row is None or row["type"] != "expense" or row["deleted"]:
        raise ValueError(f"No active expense with id {id}")

    fields: dict = {}
    if amount is not None:
        fields["amount"] = _require_positive(amount)
    if category is not None:
        _require_category(conn, category)
        fields["category"] = category
    if date is not None:
        fields["date"] = util.parse_date(date)
    if description is not None:
        fields["description"] = description
    if tags is not None:
        fields["tags"] = json.dumps(tags) if tags else None
    if not fields:
        raise ValueError("No fields to update")

    with repo.write_lock, repo.transaction(conn):
        repo.update_transaction(conn, id, fields)
    return _expense_to_dict(repo.get_transaction(conn, id))


def delete_expense(id: int) -> dict:
    """Soft-delete an expense (R2)."""
    conn = get_connection()
    with repo.write_lock, repo.transaction(conn):
        affected = repo.soft_delete_transaction(conn, id)
    if not affected:
        raise ValueError(f"No active expense with id {id}")
    return {"id": id, "deleted": True}


def summarize_expenses(
    start_date: str | None = None,
    end_date: str | None = None,
    group_by: str = "category",
) -> list[dict]:
    """Totals of expenses grouped by category or month, excluding income/transfers (R3)."""
    if group_by not in _VALID_GROUP_BY:
        raise ValueError(f"group_by must be one of {sorted(_VALID_GROUP_BY)}")
    conn = get_connection()
    rows = repo.summarize(
        conn,
        start_date=util.parse_date(start_date) if start_date else None,
        end_date=util.parse_date(end_date) if end_date else None,
        group_by=group_by,
    )
    return [
        {"group": r["grp"], "total": util.from_cents(r["total"]), "count": r["cnt"]}
        for r in rows
    ]


# --------------------------------------------------------------------------------------
# R4: categories
# --------------------------------------------------------------------------------------

def list_categories() -> list[dict]:
    conn = get_connection()
    return [{"name": r["name"], "parent": r["parent"]} for r in repo.list_categories(conn)]


def add_category(name: str, parent: str | None = None) -> dict:
    conn = get_connection()
    name = name.strip()
    if not name:
        raise ValueError("category name cannot be blank")
    if repo.category_exists(conn, name):
        raise ValueError(f"category '{name}' already exists")
    with repo.write_lock, repo.transaction(conn):
        repo.insert_category(conn, name, parent)
    return {"name": name, "parent": parent}


def rename_category(old: str, new: str) -> dict:
    conn = get_connection()
    new = new.strip()
    if not new:
        raise ValueError("new category name cannot be blank")
    if not repo.category_exists(conn, old):
        raise ValueError(f"category '{old}' does not exist")
    if repo.category_exists(conn, new):
        raise ValueError(f"category '{new}' already exists")
    with repo.write_lock:
        repo.rename_category(conn, old, new)  # opens its own transaction
    return {"old": old, "new": new}


def delete_category(name: str) -> dict:
    conn = get_connection()
    if not repo.category_exists(conn, name):
        raise ValueError(f"category '{name}' does not exist")
    refs = repo.count_category_references(conn, name)
    if refs:
        raise ValueError(
            f"cannot delete '{name}': it is in use by {refs} record(s). "
            "Rename or reassign them first."
        )
    with repo.write_lock, repo.transaction(conn):
        repo.delete_category(conn, name)
    return {"deleted": name}


# --------------------------------------------------------------------------------------
# R5: budgets
# --------------------------------------------------------------------------------------

def set_budget(category: str, amount: float, period: str = "monthly") -> dict:
    conn = get_connection()
    _require_category(conn, category)
    if period not in _VALID_PERIODS:
        raise ValueError(f"period must be one of {sorted(_VALID_PERIODS)}")
    cents = _require_positive(amount)
    with repo.write_lock, repo.transaction(conn):
        repo.upsert_budget(conn, category, cents, period)
    return {"category": category, "amount": util.from_cents(cents), "period": period}


def get_budget_status(month: str | None = None) -> list[dict]:
    """Spent vs. monthly budget per category for a YYYY-MM month (default: current)."""
    conn = get_connection()
    month = month or date.today().strftime("%Y-%m")
    status = []
    for b in repo.list_budgets(conn, period="monthly"):
        spent = repo.sum_expenses_for_month(conn, b["category"], month)
        budget = b["amount"]
        status.append(
            {
                "category": b["category"],
                "month": month,
                "budget": util.from_cents(budget),
                "spent": util.from_cents(spent),
                "remaining": util.from_cents(budget - spent),
                "pct_used": round(spent / budget * 100, 1) if budget else None,
                "over": spent > budget,
            }
        )
    return status


# --------------------------------------------------------------------------------------
# Account helpers
# --------------------------------------------------------------------------------------

def _require_account(conn: sqlite3.Connection, account_id: int) -> sqlite3.Row:
    row = repo.get_account(conn, account_id)
    if row is None:
        raise ValueError(f"No account with id {account_id}")
    return row


def _investment_value(conn: sqlite3.Connection, row: sqlite3.Row) -> int:
    """Effective value of an investment: stored market value, else derived cost basis."""
    if row["current_value"] is not None:
        return row["current_value"]
    return repo.invested_in(conn, row["id"])


def _account_to_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    is_savings = row["type"] == "savings"
    if row["type"] == "investment":
        balance = _investment_value(conn, row)
    else:
        balance = repo.derived_balance(conn, row["id"])
    return {
        "id": row["id"],
        "name": row["name"],
        "type": row["type"],
        "subtype": row["subtype"],
        "balance": util.from_cents(balance),
        "starting_balance": util.from_cents(row["starting_balance"]),
        "goal_target": (
            util.from_cents(row["goal_target"])
            if is_savings and row["goal_target"] is not None
            else None
        ),
        "goal_deadline": row["goal_deadline"] if is_savings else None,
        "archived": bool(row["archived"]),
    }


def _trailing_window() -> tuple[str, str, str]:
    """ISO start, ISO end, and 'YYYY-MM..YYYY-MM' label for the trailing 3 calendar months."""
    today = date.today()
    y0, m0 = today.year, today.month - 2
    while m0 <= 0:
        m0 += 12
        y0 -= 1
    start = date(y0, m0, 1)
    next_month = (
        date(today.year + 1, 1, 1)
        if today.month == 12
        else date(today.year, today.month + 1, 1)
    )
    end = next_month - timedelta(days=1)
    return start.isoformat(), end.isoformat(), f"{start:%Y-%m}..{end:%Y-%m}"


def _on_track(created_at: str, deadline: str | None, target: int | None, balance: int):
    """Time-prorated check: is `balance` at least the expected progress toward `target`?"""
    if not target or not deadline:
        return None
    created = date.fromisoformat(created_at[:10])
    dl = date.fromisoformat(deadline)
    total_days = (dl - created).days
    frac = 1.0 if total_days <= 0 else max(0.0, min(1.0, (date.today() - created).days / total_days))
    return balance >= frac * target


# --------------------------------------------------------------------------------------
# R6: accounts
# --------------------------------------------------------------------------------------

def create_account(
    name: str,
    type: str,
    subtype: str | None = None,
    starting_balance: float = 0,
) -> dict:
    conn = get_connection()
    name = name.strip()
    if not name:
        raise ValueError("account name cannot be blank")
    if type not in _VALID_ACCOUNT_TYPES:
        raise ValueError(f"type must be one of {sorted(_VALID_ACCOUNT_TYPES)}")
    if type == "savings":
        subtype = subtype or "general"
        if subtype not in _VALID_SUBTYPES:
            raise ValueError(f"subtype must be one of {sorted(_VALID_SUBTYPES)}")
    elif subtype is not None:
        raise ValueError("subtype is only valid for savings accounts")
    cents = util.to_cents(starting_balance)
    if cents < 0:
        raise ValueError("starting_balance cannot be negative")
    if type == "investment" and cents != 0:
        raise ValueError(
            "investment accounts cannot have a starting_balance; fund them with "
            "add_investment_buy"
        )
    with repo.write_lock, repo.transaction(conn):
        acct_id = repo.insert_account(
            conn,
            name=name,
            type=type,
            subtype=subtype,
            starting_balance=cents,
            created_at=util.now_iso(),
        )
    return _account_to_dict(conn, repo.get_account(conn, acct_id))


def list_accounts() -> list[dict]:
    conn = get_connection()
    return [_account_to_dict(conn, r) for r in repo.list_accounts(conn)]


# --------------------------------------------------------------------------------------
# R7: income
# --------------------------------------------------------------------------------------

def add_income(
    amount: float,
    to_account: int,
    date: str | None = None,
    description: str | None = None,
) -> dict:
    conn = get_connection()
    cents = _require_positive(amount)
    _require_account(conn, to_account)
    when = util.parse_date(date)
    with repo.write_lock, repo.transaction(conn):
        tx_id = repo.insert_transaction(
            conn,
            type="income",
            amount_cents=cents,
            date=when,
            created_at=util.now_iso(),
            to_account=to_account,
            description=description,
        )
    return {
        "id": tx_id,
        "amount": util.from_cents(cents),
        "to_account": to_account,
        "date": when,
        "balance": util.from_cents(repo.derived_balance(conn, to_account)),
    }


# --------------------------------------------------------------------------------------
# R8: transfers & savings goals
# --------------------------------------------------------------------------------------

def transfer(
    amount: float,
    from_account: int,
    to_account: int,
    date: str | None = None,
    description: str | None = None,
) -> dict:
    conn = get_connection()
    cents = _require_positive(amount)
    if from_account == to_account:
        raise ValueError("cannot transfer to the same account")
    _require_account(conn, from_account)
    _require_account(conn, to_account)
    when = util.parse_date(date)
    with repo.write_lock, repo.transaction(conn):
        tx_id = repo.insert_transaction(
            conn,
            type="transfer",
            amount_cents=cents,
            date=when,
            created_at=util.now_iso(),
            from_account=from_account,
            to_account=to_account,
            description=description,
        )
    return {
        "id": tx_id,
        "amount": util.from_cents(cents),
        "date": when,
        "from_account": {
            "id": from_account,
            "balance": util.from_cents(repo.derived_balance(conn, from_account)),
        },
        "to_account": {
            "id": to_account,
            "balance": util.from_cents(repo.derived_balance(conn, to_account)),
        },
    }


def set_savings_goal(account: int, target: float, deadline: str | None = None) -> dict:
    conn = get_connection()
    acct = _require_account(conn, account)
    if acct["type"] != "savings":
        raise ValueError("goals can only be set on savings accounts")
    target_cents = _require_positive(target)
    parsed_deadline = util.parse_date(deadline) if deadline else None
    with repo.write_lock, repo.transaction(conn):
        repo.update_account_goal(conn, account, target_cents, parsed_deadline)
    return _account_to_dict(conn, repo.get_account(conn, account))


def get_savings_status(account: int | None = None) -> list[dict]:
    conn = get_connection()
    if account is not None:
        acct = _require_account(conn, account)
        if acct["type"] != "savings":
            raise ValueError("account is not a savings account")
        rows = [acct]
    else:
        rows = [r for r in repo.list_accounts(conn) if r["type"] == "savings"]

    result = []
    for r in rows:
        balance = repo.derived_balance(conn, r["id"])
        target = r["goal_target"]
        result.append(
            {
                "account": r["id"],
                "name": r["name"],
                "subtype": r["subtype"],
                "balance": util.from_cents(balance),
                "goal_target": util.from_cents(target) if target else None,
                "goal_deadline": r["goal_deadline"],
                "pct_to_goal": round(balance / target * 100, 1) if target else None,
                "on_track": _on_track(r["created_at"], r["goal_deadline"], target, balance),
            }
        )
    return result


# --------------------------------------------------------------------------------------
# R9: emergency fund health
# --------------------------------------------------------------------------------------

def emergency_fund_health() -> dict:
    """Emergency balance divided by average monthly expenses (trailing 3 months)."""
    conn = get_connection()
    accts = repo.accounts_by_subtype(conn, "emergency")
    if not accts:
        raise ValueError(
            "no emergency fund account; create one with "
            "create_account(type='savings', subtype='emergency')"
        )
    balance = sum(repo.derived_balance(conn, a["id"]) for a in accts)
    start, end, label = _trailing_window()
    avg = repo.sum_expenses_between(conn, start, end) / 3  # cents (may be fractional)
    return {
        "emergency_balance": util.from_cents(balance),
        "accounts": len(accts),
        "window": label,
        "avg_monthly_expenses": util.from_cents(round(avg)),
        "months_runway": round(balance / avg, 1) if avg > 0 else None,
    }


# --------------------------------------------------------------------------------------
# R10: investments
# --------------------------------------------------------------------------------------

def _require_investment(conn: sqlite3.Connection, account_id: int) -> sqlite3.Row:
    acct = _require_account(conn, account_id)
    if acct["type"] != "investment":
        raise ValueError(f"account {account_id} is not an investment account")
    return acct


def add_investment_buy(
    amount: float,
    account: int,
    from_account: int,
    date: str | None = None,
) -> dict:
    """Buy into an investment account, funded from another account (R10)."""
    conn = get_connection()
    cents = _require_positive(amount)
    _require_investment(conn, account)
    if from_account == account:
        raise ValueError("from_account must differ from the investment account")
    _require_account(conn, from_account)
    when = util.parse_date(date)
    with repo.write_lock, repo.transaction(conn):
        tx_id = repo.insert_transaction(
            conn,
            type="investment_buy",
            amount_cents=cents,
            date=when,
            created_at=util.now_iso(),
            from_account=from_account,
            to_account=account,
        )
    return {
        "id": tx_id,
        "amount": util.from_cents(cents),
        "date": when,
        "account": account,
        "invested": util.from_cents(repo.invested_in(conn, account)),
        "from_account": {
            "id": from_account,
            "balance": util.from_cents(repo.derived_balance(conn, from_account)),
        },
    }


def update_investment_value(account: int, current_value: float) -> dict:
    """Set the manually-entered market value of an investment account (R10)."""
    conn = get_connection()
    _require_investment(conn, account)
    cents = util.to_cents(current_value)
    if cents < 0:
        raise ValueError("current_value cannot be negative")
    with repo.write_lock, repo.transaction(conn):
        repo.update_account_value(conn, account, cents)
    return _account_to_dict(conn, repo.get_account(conn, account))


def _holding(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    invested = repo.invested_in(conn, row["id"])
    value = _investment_value(conn, row)
    gain = value - invested
    return {
        "account": row["id"],
        "name": row["name"],
        "invested": util.from_cents(invested),
        "current_value": util.from_cents(value),
        "gain": util.from_cents(gain),
        "return_pct": round(gain / invested * 100, 1) if invested else None,
    }


def get_portfolio() -> dict:
    """Invested vs. current value across all investment accounts (R10)."""
    conn = get_connection()
    rows = [r for r in repo.list_accounts(conn) if r["type"] == "investment"]
    holdings = [_holding(conn, r) for r in rows]
    invested = sum(repo.invested_in(conn, r["id"]) for r in rows)
    value = sum(_investment_value(conn, r) for r in rows)
    gain = value - invested
    return {
        "holdings": holdings,
        "total_invested": util.from_cents(invested),
        "total_value": util.from_cents(value),
        "total_gain": util.from_cents(gain),
        "total_return_pct": round(gain / invested * 100, 1) if invested else None,
    }


# --------------------------------------------------------------------------------------
# R11: net worth
# --------------------------------------------------------------------------------------

def net_worth() -> dict:
    """Total across all accounts: cash + savings balances + investment values (R11)."""
    conn = get_connection()
    cash = savings = investments = 0
    for r in repo.list_accounts(conn):
        if r["type"] == "cash":
            cash += repo.derived_balance(conn, r["id"])
        elif r["type"] == "savings":
            savings += repo.derived_balance(conn, r["id"])
        else:  # investment
            investments += _investment_value(conn, r)
    total = cash + savings + investments
    return {
        "cash": util.from_cents(cash),
        "savings": util.from_cents(savings),
        "investments": util.from_cents(investments),
        "net_worth": util.from_cents(total),
    }

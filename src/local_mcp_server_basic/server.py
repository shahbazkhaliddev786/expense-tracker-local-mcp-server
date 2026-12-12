from fastmcp import FastMCP

from . import service

mcp = FastMCP(name="personal_finance_tracker")

# Ensure the DB, schema, and seed data exist whenever the server process starts (AR5).
service.init()

# Tools are thin adapters: parse args -> call the service core -> return the result.
# All logic/validation lives in service.py + repo.py (AR1). See DATA_MODEL.md and specs/.

# ----- Expenses (R1-R3) ---------------------------------------------------------------

@mcp.tool
def add_expense(
    amount: float,
    category: str,
    date: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
) -> dict:
    """Record an expense. `amount` is in dollars; `category` must be a known category."""
    return service.add_expense(amount, category, date, description, tags)

@mcp.tool(annotations={"readOnlyHint": True})
def list_expenses(
    start_date: str | None = None,
    end_date: str | None = None,
    category: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    """List expenses (newest first) with optional date range and category filters."""
    return service.list_expenses(start_date, end_date, category, limit, offset)


@mcp.tool
def update_expense(
    id: int,
    amount: float | None = None,
    category: str | None = None,
    date: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
) -> dict:
    """Update one or more fields of an existing expense by id."""
    return service.update_expense(id, amount, category, date, description, tags)


@mcp.tool(annotations={"destructiveHint": True})
def delete_expense(id: int) -> dict:
    """Soft-delete an expense by id (the row is kept but excluded from results)."""
    return service.delete_expense(id)


@mcp.tool(annotations={"readOnlyHint": True})
def summarize_expenses(
    start_date: str | None = None,
    end_date: str | None = None,
    group_by: str = "category",
) -> list[dict]:
    """Totals of expenses grouped by 'category' or 'month' (income/transfers excluded)."""
    return service.summarize_expenses(start_date, end_date, group_by)


# ----- Categories (R4) ----------------------------------------------------------------

@mcp.tool(annotations={"readOnlyHint": True})
def list_categories() -> list[dict]:
    """List the valid expense categories."""
    return service.list_categories()


@mcp.tool
def add_category(name: str, parent: str | None = None) -> dict:
    """Add a new expense category (optionally grouped under a parent)."""
    return service.add_category(name, parent)


@mcp.tool
def rename_category(old: str, new: str) -> dict:
    """Rename a category, repointing all expenses and budgets that reference it."""
    return service.rename_category(old, new)


@mcp.tool(annotations={"destructiveHint": True})
def delete_category(name: str) -> dict:
    """Delete a category. Rejected if any expense or budget still references it."""
    return service.delete_category(name)


# ----- Budgets (R5) -------------------------------------------------------------------

@mcp.tool
def set_budget(category: str, amount: float, period: str = "monthly") -> dict:
    """Set (or replace) the budget for a category. `amount` is in dollars."""
    return service.set_budget(category, amount, period)


@mcp.tool(annotations={"readOnlyHint": True})
def get_budget_status(month: str | None = None) -> list[dict]:
    """Spent vs. monthly budget per category for a YYYY-MM month (default: current)."""
    return service.get_budget_status(month)


# ----- Resources ----------------------------------------------------------------------

@mcp.resource("finance://categories", mime_type="application/json")
def categories_resource() -> list[dict]:
    """The canonical list of valid expense categories."""
    return service.list_categories()


# ----- Accounts, income, transfers (R6-R8) --------------------------------------------

@mcp.tool
def create_account(
    name: str,
    type: str,
    subtype: str | None = None,
    starting_balance: float = 0,
) -> dict:
    """Create an account. type is 'cash'|'savings'|'investment'; subtype ('general'|
    'emergency') applies to savings only. An emergency fund is a savings account with
    subtype='emergency'."""
    return service.create_account(name, type, subtype, starting_balance)


@mcp.tool(annotations={"readOnlyHint": True})
def list_accounts() -> list[dict]:
    """List all accounts with their current (derived) balances."""
    return service.list_accounts()


@mcp.tool
def add_income(
    amount: float,
    to_account: int,
    date: str | None = None,
    description: str | None = None,
) -> dict:
    """Record income into an account (e.g. salary). `amount` is in dollars."""
    return service.add_income(amount, to_account, date, description)


@mcp.tool
def transfer(
    amount: float,
    from_account: int,
    to_account: int,
    date: str | None = None,
    description: str | None = None,
) -> dict:
    """Move money between two accounts (e.g. checking -> emergency fund)."""
    return service.transfer(amount, from_account, to_account, date, description)


@mcp.tool
def set_savings_goal(account: int, target: float, deadline: str | None = None) -> dict:
    """Set or update a savings goal (target in dollars, optional YYYY-MM-DD deadline)."""
    return service.set_savings_goal(account, target, deadline)


@mcp.tool(annotations={"readOnlyHint": True})
def get_savings_status(account: int | None = None) -> list[dict]:
    """Progress toward savings goals for one account, or all savings accounts."""
    return service.get_savings_status(account)


# ----- Emergency fund health (R9) -----------------------------------------------------

@mcp.tool(annotations={"readOnlyHint": True})
def emergency_fund_health() -> dict:
    """Months of runway: emergency fund balance / average monthly expenses (last 3 months)."""
    return service.emergency_fund_health()


@mcp.resource("finance://accounts", mime_type="application/json")
def accounts_resource() -> list[dict]:
    """All accounts with their current balances."""
    return service.list_accounts()


# ----- Investments & net worth (R10-R11) ----------------------------------------------

@mcp.tool
def add_investment_buy(
    amount: float,
    account: int,
    from_account: int,
    date: str | None = None,
) -> dict:
    """Buy into an investment account, funded from another account. `amount` in dollars."""
    return service.add_investment_buy(amount, account, from_account, date)


@mcp.tool
def update_investment_value(account: int, current_value: float) -> dict:
    """Set the current market value (in dollars) of an investment account."""
    return service.update_investment_value(account, current_value)


@mcp.tool(annotations={"readOnlyHint": True})
def get_portfolio() -> dict:
    """Invested vs. current value and return across all investment accounts."""
    return service.get_portfolio()


@mcp.tool(annotations={"readOnlyHint": True})
def net_worth() -> dict:
    """Total net worth: cash + savings balances + investment values, with a breakdown."""
    return service.net_worth()

# Run with the MCP Inspector:
# uv run fastmcp dev inspector src/local_mcp_server_basic/server.py:mcp
# Run as an MCP server over stdio:
# uv run fastmcp run src/local_mcp_server_basic/server.py:mcp
# Run as an MCP server over HTTP:
# uv run fastmcp run --transport http --host 127.0.0.1 --port 8000 src/local_mcp_server_basic/server.py:mcp
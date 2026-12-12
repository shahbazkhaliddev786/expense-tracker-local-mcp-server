# Personal Finance Tracker — MCP Server

A local [MCP](https://modelcontextprotocol.io) server (built with
[FastMCP](https://github.com/jlowin/fastmcp)) that lets an LLM client manage personal
finances over stdio: expenses, categories, budgets, accounts, income, transfers, savings
goals (including an emergency fund), investments, and net worth. Data persists in a local
SQLite file.

Built as a learning project, **spec-driven**: see [`specs/`](./specs) for requirements and
tasks, and [`DATA_MODEL.md`](./DATA_MODEL.md) for the design.

## Architecture

Strict layering keeps all logic reusable (a FastAPI adapter could sit next to the MCP one
without touching the core):

```
server.py   thin @mcp.tool / @mcp.resource adapters (parse args -> call service)
   │
service.py  domain layer: validation, orchestration, money/dict shaping
   │
repo.py     SQLite data access + connection/schema/seed + atomic transactions
   │
SQLite      finance.db
```

Supporting modules: `util.py` (money as integer cents via `Decimal`, ISO dates),
`schema.sql` (the DDL).

Key decisions (details in `DATA_MODEL.md`):
- **Money is integer cents** internally; formatted to dollar strings only at the boundary.
- **Balances are derived**, never stored — cash/savings from `starting_balance` +
  income/transfer rows; investment cost basis from `investment_buy` rows. Investment market
  value is the one manually-stored figure.
- **One `transactions` table** with a `type` discriminator
  (`expense | income | transfer | investment_buy`), so transfers are never miscounted as
  spending.
- **Soft deletes**, foreign keys enforced (`PRAGMA foreign_keys = ON`), multi-account writes
  wrapped in a single transaction.

## Setup

Requires Python >= 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

The database is created and seeded with default categories automatically on first run.
Override its location with the `FINANCE_DB_PATH` environment variable (default: `finance.db`
in the project root).

## Run

```bash
# stdio (how MCP clients launch it)
uv run fastmcp run src/local_mcp_server_basic/server.py:mcp

# HTTP transport
uv run fastmcp run --transport http --host 127.0.0.1 --port 8000 \
    src/local_mcp_server_basic/server.py:mcp

# Interactive inspector
uv run fastmcp dev inspector src/local_mcp_server_basic/server.py:mcp
```

## Connect to Claude Code

```bash
claude mcp add local-demo -- \
    uv run --directory "<absolute-path-to-this-project>" \
    fastmcp run src/local_mcp_server_basic/server.py:mcp
```

Then start a new session and the tools appear as `mcp__local-demo__<tool>`. Check status
with `claude mcp list` or `/mcp`.

## Tools

22 tools across the three phases.

### Expenses, categories, budgets
| Tool | Description |
|------|-------------|
| `add_expense` | Record an expense (amount in dollars, known category). |
| `list_expenses` | List expenses, newest first, with date/category filters + pagination. |
| `update_expense` | Update fields of an expense. |
| `delete_expense` | Soft-delete an expense. |
| `summarize_expenses` | Totals grouped by `category` or `month` (excludes income/transfers). |
| `list_categories` | List valid categories. |
| `add_category` / `rename_category` / `delete_category` | Manage the controlled category list. |
| `set_budget` | Set/replace a category budget. |
| `get_budget_status` | Spent vs. budget per category for a month. |

### Accounts, income, transfers, savings
| Tool | Description |
|------|-------------|
| `create_account` | Create a `cash` / `savings` / `investment` account (emergency fund = savings + `subtype='emergency'`). |
| `list_accounts` | All accounts with derived balances. |
| `add_income` | Credit income to an account. |
| `transfer` | Move money between two accounts (atomic). |
| `set_savings_goal` | Set a savings target + optional deadline. |
| `get_savings_status` | Progress toward goals (with time-prorated on-track). |
| `emergency_fund_health` | Months of runway = emergency balance / avg monthly expenses (trailing 3 months). |

### Investments & net worth
| Tool | Description |
|------|-------------|
| `add_investment_buy` | Buy into an investment account, funded from another account. |
| `update_investment_value` | Set an investment's current market value. |
| `get_portfolio` | Invested vs. value and return across investments. |
| `net_worth` | Cash + savings + investment value, with a breakdown. |

## Resources

| URI | Description |
|-----|-------------|
| `finance://categories` | The canonical category list. |
| `finance://accounts` | All accounts with balances. |

## Tests

```bash
uv run pytest -q
```

43 tests (`tests/`) cover the service layer against isolated temp databases.

## Project structure

```
src/local_mcp_server_basic/
  server.py    MCP tools + resources (thin adapters)
  service.py   domain logic / validation
  repo.py      SQLite data access
  util.py      money + date helpers
  schema.sql   database DDL
tests/         pytest suite (temp-DB fixtures)
specs/         requirements.md, tasks.md (spec-driven)
DATA_MODEL.md  design: schema, model, decisions
```

## License

[MIT](./LICENSE)

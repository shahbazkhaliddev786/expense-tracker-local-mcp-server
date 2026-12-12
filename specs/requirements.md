# Requirements — Personal Finance Tracker MCP Server

Spec-driven development. This is the **what & why**. The **how** lives in
[`../DATA_MODEL.md`](../DATA_MODEL.md) (design) and [`tasks.md`](./tasks.md) (implementation).
Acceptance criteria use EARS-style phrasing (WHEN ... THE SYSTEM SHALL ...).

## Vision

A local MCP server that lets an LLM client manage personal finances: expenses, income,
budgets, savings goals (including an emergency fund), and investments. Built for learning
MCP + data modeling + clean architecture.

## Architectural requirements (cross-cutting)

- **AR1 — Shared core.** All business logic SHALL live in an interface-agnostic core
  (`repo.py` + `service.py`). MCP tools SHALL be thin adapters (parse args -> call core ->
  format result). This lets a FastAPI adapter reuse the same core later without a rewrite.
- **AR2 — SQLite storage.** Data SHALL persist in a single SQLite file whose path comes from
  `FINANCE_DB_PATH` (default sensible local path). `PRAGMA foreign_keys = ON` on every
  connection.
- **AR3 — Money as integer cents.** All stored amounts SHALL be integer cents; formatting to
  a currency string happens only at the display boundary.
- **AR4 — Atomic multi-account writes.** Transfers and investment buys touch two accounts and
  SHALL be wrapped in a single DB transaction (rollback on error).
- **AR5 — Schema init.** On startup the server SHALL create the schema if the DB does not
  exist, and seed default categories.

---

## Phase 1 — Expenses, categories, budgets

### R1 — Record an expense
As a user, I want to log an expense so I can track spending.
- WHEN `add_expense(amount, category, date?, description?, tags?)` is called with a valid
  category, THE SYSTEM SHALL store an `expense` transaction and return the created record.
- WHEN the category is not in the categories table, THE SYSTEM SHALL reject the call with an
  error naming the unknown category and how to add it.
- WHEN `amount <= 0`, THE SYSTEM SHALL reject the call.

### R2 — Browse & edit expenses
- WHEN `list_expenses(start_date?, end_date?, category?, limit?, offset?)` is called, THE
  SYSTEM SHALL return matching non-deleted expenses, newest first, paginated.
- WHEN `update_expense(id, fields...)` is called, THE SYSTEM SHALL apply the changes and
  return the updated record.
- WHEN `delete_expense(id)` is called, THE SYSTEM SHALL soft-delete (set `deleted=1`), not
  remove the row.

### R3 — Summarize spending
- WHEN `summarize_expenses(start_date, end_date, group_by)` is called, THE SYSTEM SHALL
  return totals grouped by `category | month`, excluding transfers and income.

### R4 — Manage categories
- THE SYSTEM SHALL expose the valid category list as both a `list_categories` tool and a
  `finance://categories` resource.
- THE SYSTEM SHALL provide `add_category` / `rename_category` / `delete_category`.
- The server owns the canonical list; the client picks from it or proposes additions.

### R5 — Budgets
- WHEN `set_budget(category, amount, period)` is called, THE SYSTEM SHALL store/replace the
  budget for that category+period.
- WHEN `get_budget_status(month?)` is called, THE SYSTEM SHALL return spent vs. budget per
  category with percent used and over/under flags.

---

## Phase 2 — Accounts, income, transfers, savings & emergency fund

### R6 — Accounts
- THE SYSTEM SHALL support `create_account(name, type, subtype?, starting_balance?)` for
  `cash | savings | investment`, and `list_accounts` returning accounts with derived balances.
- THE SYSTEM SHALL expose `finance://accounts` as a resource.

### R7 — Income
- WHEN `add_income(amount, to_account, date?, description?)` is called, THE SYSTEM SHALL
  store an `income` transaction crediting the account.

### R8 — Transfers & savings goals
- WHEN `transfer(amount, from_account, to_account, date?)` is called, THE SYSTEM SHALL record
  a single `transfer` transaction atomically (AR4) and SHALL NOT count it as an expense.
- THE SYSTEM SHALL support savings goals via account `goal_target` / `goal_deadline`, and
  `get_savings_status(account?)` returning balance vs. target and on-track/behind.
- An **emergency fund** is a savings account with `subtype='emergency'`.

### R9 — Emergency fund health
- WHEN `emergency_fund_health()` is called, THE SYSTEM SHALL return the emergency balance
  divided by average monthly expenses = months of runway.

---

## Phase 3 — Investments & net worth

### R10 — Investments
- WHEN `add_investment_buy(account, amount, from_account, date?)` is called, THE SYSTEM SHALL
  record an `investment_buy` atomically and increase that account's cost basis.
- WHEN `update_investment_value(account, current_value)` is called, THE SYSTEM SHALL store the
  manual market value.
- WHEN `get_portfolio()` is called, THE SYSTEM SHALL return total invested vs. current value
  and overall return.

### R11 — Net worth
- WHEN `net_worth()` is called, THE SYSTEM SHALL return
  `sum(cash) + sum(savings) + sum(investment.current_value)`.

---

## Out of scope (for now)

- Live market-data / price APIs for investments (values are manual).
- Multi-currency and FX conversion (single currency).
- Authentication / multi-user (single local user).
- The FastAPI adapter itself (architecture supports it; not built in these phases).

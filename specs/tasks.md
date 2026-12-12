
# Tasks — Personal Finance Tracker MCP Server

Implementation plan (the **how**). Each task traces to a requirement in
[`requirements.md`](./requirements.md) and the design in [`../DATA_MODEL.md`](../DATA_MODEL.md).
Do them top to bottom; each should be independently testable before moving on.

## Phase 0 — Foundation (shared core)

- [x] **T0.1** Create `schema.sql` from DATA_MODEL.md (tables, CHECK constraints, FKs, indexes). (AR2)
- [x] **T0.2** `repo.py`: connection management — open DB at `FINANCE_DB_PATH`, `PRAGMA
      foreign_keys = ON`, run `schema.sql` if DB is new. (AR2, AR5)
- [x] **T0.3** `repo.py`: seed default categories on init. (AR5, R4)
- [x] **T0.4** Money + date helpers (parse dollars<->cents, ISO date validation). Centralized. (AR3)
- [x] **T0.5** `service.py`: thin domain layer over repo (where validation + atomicity live). (AR1, AR4)
- [x] **T0.6** Tests (pytest, temp DB): schema + seed + pragma + idempotency + FK enforcement. 

## Phase 1 — Expenses, categories, budgets

- [x] **T1.1** `add_expense` tool -> service -> repo, with category + amount validation. (R1)
- [x] **T1.2** `list_expenses` (filters, pagination, newest-first, non-deleted). (R2)
- [x] **T1.3** `update_expense` / `delete_expense` (soft delete). (R2)
- [x] **T1.4** `summarize_expenses` (group_by category/month). (R3)
- [x] **T1.5** `list_categories` tool + `finance://categories` resource. (R4)
- [x] **T1.6** `add_category` / `rename_category` / `delete_category`. (R4)
- [x] **T1.7** `set_budget` / `get_budget_status`. (R5)
- [~] **T1.8** Tools registered (11 tools + resource verified); live-verify in a fresh Claude Code session.

## Phase 2 — Accounts, income, transfers, savings & emergency fund

- [x] **T2.1** `create_account` / `list_accounts` with derived balances; `finance://accounts`. (R6)
- [x] **T2.2** `add_income`. (R7)
- [x] **T2.3** `transfer` (atomic two-account write). (R8, AR4)
- [x] **T2.4** `set_savings_goal` / `get_savings_status`; emergency fund = `subtype='emergency'`. (R8)
- [x] **T2.5** `emergency_fund_health` (balance / avg monthly expenses, trailing 3 months). (R9)

## Phase 3 — Investments & net worth

- [x] **T3.1** `add_investment_buy` (atomic) + cost-basis tracking (derived). (R10)
- [x] **T3.2** `update_investment_value`. (R10)
- [x] **T3.3** `get_portfolio`. (R10)
- [x] **T3.4** `net_worth`. (R11)

## Done when

- All Phase 1-3 tasks checked, tools visible in a fresh Claude Code session, and the logic
  sits in `service.py`/`repo.py` (tools are thin) so a FastAPI adapter is a drop-in.

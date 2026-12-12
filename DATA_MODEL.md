# Expense & Personal Finance Tracker — Data Model

Storage: **SQLite** (a single local file, e.g. `finance.db`).

Chosen for learning: zero setup, ships with Python (`sqlite3`), no server/network/secrets,
and architecturally coherent with a local stdio MCP server. All DB access goes behind a
small **repository layer** (`repo`), so a later migration to Postgres/Neon only touches
`repo`, not the tools. Enable `PRAGMA foreign_keys = ON;` on every connection — SQLite does
not enforce foreign keys by default.

Key decision: **one `accounts` table + one `transactions` table**, where every money
movement is a row with a `type` discriminator. This keeps transfers from being miscounted
as expenses, and makes `net_worth` and `emergency_fund_health` fall out almost for free.

---

## Schema (`schema.sql`)

```sql
PRAGMA foreign_keys = ON;

-- 1. categories: controlled vocabulary so summaries stay clean
CREATE TABLE categories (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL UNIQUE,
    parent TEXT                       -- optional grouping, e.g. "Food"
);

-- 2. accounts: the unifying concept — where money lives.
--    savings + emergency fund + investments are all accounts with a different type/subtype.
CREATE TABLE accounts (
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL,
    type             TEXT NOT NULL CHECK (type IN ('cash','savings','investment')),
    subtype          TEXT CHECK (subtype IN ('general','emergency')),  -- savings only
    starting_balance INTEGER NOT NULL DEFAULT 0,   -- cents
    goal_target      INTEGER,                       -- savings only, cents
    goal_deadline    TEXT,                          -- savings only, ISO date
    current_value    INTEGER,                       -- investment only, cents (manual)
    cost_basis       INTEGER,                        -- investment only, cents (derivable)
    created_at       TEXT NOT NULL,                  -- ISO datetime
    archived         INTEGER NOT NULL DEFAULT 0      -- boolean 0/1
);

-- 3. transactions: every money movement, one shape. The heart of the model.
CREATE TABLE transactions (
    id           INTEGER PRIMARY KEY,
    type         TEXT NOT NULL
                   CHECK (type IN ('expense','income','transfer','investment_buy')),
    amount       INTEGER NOT NULL CHECK (amount > 0),  -- cents, always positive
    date         TEXT NOT NULL,                        -- ISO date (YYYY-MM-DD)
    from_account INTEGER REFERENCES accounts(id),      -- money leaves (null for income)
    to_account   INTEGER REFERENCES accounts(id),      -- money enters (null for expense)
    category     TEXT REFERENCES categories(name),     -- expenses only
    description  TEXT,
    tags         TEXT,                                 -- JSON array as text, e.g. '["essentials"]'
    created_at   TEXT NOT NULL,                        -- ISO datetime
    deleted      INTEGER NOT NULL DEFAULT 0            -- soft delete, 0/1
);

-- 4. budgets: spending limit per category
CREATE TABLE budgets (
    id       INTEGER PRIMARY KEY,
    category TEXT NOT NULL REFERENCES categories(name),
    amount   INTEGER NOT NULL,                         -- cents
    period   TEXT NOT NULL DEFAULT 'monthly'
               CHECK (period IN ('monthly','weekly','yearly')),
    UNIQUE (category, period)
);

-- Indexes: keep summaries fast as the transaction log grows
CREATE INDEX idx_tx_date     ON transactions(date);
CREATE INDEX idx_tx_category ON transactions(category);
CREATE INDEX idx_tx_type     ON transactions(type);
```

Note: `next_id` from the JSON model is gone — SQLite's `INTEGER PRIMARY KEY` auto-increments.

---

## accounts — how balances work

- `cash` / `savings`: **derived** = `starting_balance` + (sum of `to_account` rows)
  − (sum of `from_account` rows). Never stored stale.
- `investment`: `cost_basis` is derived from `investment_buy` contributions, but
  `current_value` is **stored** (manually updated), because market value != what you put in.
  Return = `current_value - cost_basis`.

## transactions — the four types

Which account/category columns each type uses:

| `type`           | `from_account` | `to_account` | `category` | Meaning |
|------------------|----------------|--------------|------------|---------|
| `expense`        | yes (cash)     | —            | yes        | money leaves, gone |
| `income`         | —              | yes (cash)   | —          | money arrives (salary) |
| `transfer`       | yes            | yes          | —          | checking -> savings / emergency fund contribution |
| `investment_buy` | yes (cash)     | yes (invest) | —          | buying into a portfolio |

**This is the whole point:** a contribution to your emergency fund is a `transfer`
(checking -> emergency savings), *not* an expense — so it never pollutes "how much did I
spend." Same for investment buys.

---

## How the headline tools compute from this

- **`summarize_expenses`** -> `SELECT category, SUM(amount) FROM transactions
  WHERE type='expense' AND deleted=0 AND date BETWEEN ? AND ? GROUP BY category`.
  (Transfers/income excluded automatically.)
- **`get_savings_status(account)`** -> derived balance vs `goal_target`.
- **`emergency_fund_health`** -> `(emergency account balance) / (avg monthly expense total)`
  = months of runway. Reuses both halves of the model.
- **`get_portfolio`** -> sum investment accounts' `current_value` vs `cost_basis`.
- **`net_worth`** -> `sum(cash balances) + sum(savings balances) + sum(investment.current_value)`.

---

## Design decisions baked in

1. **Money as integer cents, not floats.** `45.00` stored as `4500`. Floats give
   `0.1 + 0.2 = 0.30000000004` and corrupt totals. Format to dollars only at display time.
   (In Postgres later this would become `NUMERIC`; in SQLite, integer cents is the safe choice.)
2. **Balances derived, not stored** (except investment market value). No "update two
   places and they drift apart" bugs. Indexes keep the recompute cheap.
3. **Soft deletes** (`deleted=1`) rather than removing rows, so history/undo stays possible.
4. **Repository layer** between tools and SQLite. Tools call `repo.add_expense(...)`; only
   `repo` knows the storage engine. Makes the later Neon/Postgres migration a one-file change.
5. **`PRAGMA foreign_keys = ON`** on every connection — required for the `REFERENCES` above
   to actually be enforced in SQLite.

---

## MCP surface — Tools vs Resources vs Prompts

The word "resource" means two things here: the **MCP protocol primitive** (read-only data
at a URI) and the **internal app resources** the server manages (next section).

Mental model for the protocol primitives:

| Primitive | Controlled by | Use for | Examples |
|-----------|---------------|---------|----------|
| **Tool** | the model (LLM decides to call) | actions + parameterized queries | `add_expense`, `summarize_expenses`, `set_budget` |
| **Resource** | the client app (decides when to read) | stable reference data loaded into context | `finance://categories`, `finance://accounts` |
| **Prompt** | the user (picks from a menu) | reusable prompt templates | a "monthly review" prompt |

Rule of thumb: **nouns you read -> Resource; verbs you do -> Tool.**

Honest nuance for the Anthropic/Claude ecosystem: the model drives almost everything
through **Tools** — it does not autonomously decide to read a Resource mid-reasoning the
way it decides to call a tool. So Resources are best for slowly-changing reference data the
client loads up front, not for live query results.

**Resources to expose** (each also a great way to learn the primitive):

- `finance://categories` — the valid category list
- `finance://accounts` — accounts + current balances
- `finance://budgets` — active budgets
- `finance://summary/{month}` — a parameterized **resource template** (optional)

Everything that mutates or takes rich filters stays a **Tool**.

## Categories — who decides

The **server owns the canonical list**; the client/model picks from it or proposes
additions. Not a free-for-all — uncontrolled categories cause drift ("Food" vs "food" vs
"Groceries") and break `GROUP BY category` summaries. The `categories` table exists
precisely to enforce a controlled vocabulary.

Flow:

1. **Seed** a default set on first run (Groceries, Rent, Transport, Dining, Utilities,
   Entertainment, Health, ...).
2. Expose the list via the `finance://categories` Resource **and** a `list_categories` Tool,
   so the model knows the valid set before calling `add_expense`.
3. Provide `add_category` / `rename_category` / `delete_category` Tools so the vocabulary
   grows deliberately, as an explicit action.
4. `add_expense` **validates** category against the table (the FK enforces this) and rejects
   unknowns with a helpful error ("unknown category 'X'; call add_category first or pick
   from ...").

Net effect: the user ultimately controls categories (through the client), the server keeps
them clean, and the model cannot silently fragment the data.

## App resources the server must manage

Internal responsibilities, all folded into the **repository layer** so tools stay clean:

1. **DB connection + file path** — path from env var (e.g. `FINANCE_DB_PATH`) with a sane
   default. For SQLite + a single local client, one long-lived connection is simplest.
2. **Schema init / migrations** — on startup, run `schema.sql` if the DB does not exist.
   A `meta(version)` row later enables schema upgrades.
3. **Atomic transactions** — `transfer` and `investment_buy` touch **two accounts**; a
   partial write corrupts balances. Wrap them in a single SQL transaction
   (`BEGIN ... COMMIT`, rollback on error). Lives in the repo layer.
4. **`PRAGMA foreign_keys = ON`** on every connection — or FK enforcement silently does
   not happen.
5. **Seed data** — default categories (and maybe a default "cash" account) so it is usable
   out of the box.
6. **Money & dates as cross-cutting concerns** — integer cents in/out, ISO dates, one
   currency for now. Centralize format/parse helpers so every tool behaves identically.
7. **Concurrency / locking** — minor here (single local client), but SQLite locks on write.
   A real lesson for the later Neon/Postgres phase.

---

## Open question

Track **income** (salary in) or only expenses + savings/investments? Including it is cheap
(the `income` type is already in the schema) and is what makes `net_worth` and cash balances
actually reconcile. Recommended: include it.

-- Personal Finance Tracker — SQLite schema (DDL only).
-- The connection-scoped `PRAGMA foreign_keys = ON` is applied in repo.connect(),
-- not here, because pragmas do not persist across connections. See DATA_MODEL.md.

-- 1. categories: controlled vocabulary so summaries stay clean
CREATE TABLE IF NOT EXISTS categories (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL UNIQUE,
    parent TEXT                       -- optional grouping, e.g. "Food"
);

-- 2. accounts: where money lives. savings + emergency fund + investments are all
--    accounts with a different type/subtype.
CREATE TABLE IF NOT EXISTS accounts (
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
CREATE TABLE IF NOT EXISTS transactions (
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
CREATE TABLE IF NOT EXISTS budgets (
    id       INTEGER PRIMARY KEY,
    category TEXT NOT NULL REFERENCES categories(name),
    amount   INTEGER NOT NULL,                         -- cents
    period   TEXT NOT NULL DEFAULT 'monthly'
               CHECK (period IN ('monthly','weekly','yearly')),
    UNIQUE (category, period)
);

-- Indexes: keep summaries fast as the transaction log grows
CREATE INDEX IF NOT EXISTS idx_tx_date     ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_tx_category ON transactions(category);
CREATE INDEX IF NOT EXISTS idx_tx_type     ON transactions(type);

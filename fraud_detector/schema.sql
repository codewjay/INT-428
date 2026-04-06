-- AI Financial Fraud Detector — SQLite Schema

CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    email       TEXT    NOT NULL UNIQUE,
    account_no  TEXT    NOT NULL UNIQUE,
    balance     REAL    NOT NULL DEFAULT 0.0,
    frozen      INTEGER NOT NULL DEFAULT 0,   -- 0 = active, 1 = frozen
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS transactions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    amount          REAL    NOT NULL,
    merchant        TEXT    NOT NULL,
    category        TEXT    NOT NULL,          -- e.g. "Groceries", "Travel", "Electronics"
    location        TEXT    NOT NULL,          -- City, Country
    transaction_type TEXT   NOT NULL,          -- "debit" | "credit"
    is_flagged      INTEGER NOT NULL DEFAULT 0, -- 0 = normal, 1 = flagged by AI
    flag_reason     TEXT,                       -- human-readable reason from AI
    timestamp       TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- Index for fast per-user queries
CREATE INDEX IF NOT EXISTS idx_transactions_user ON transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_transactions_flagged ON transactions(is_flagged);

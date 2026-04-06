"""
seed_data.py
------------
Creates the SQLite database, applies the schema, and populates it with:
  • 3 simulated users
  • ~60 realistic everyday transactions per user
  • ~5 blatant anomalies per user (huge international transfers, odd-hours luxury buys, etc.)

Run once:  python seed_data.py
"""

import sqlite3
import random
import os
from datetime import datetime, timedelta

# ─── Config ───────────────────────────────────────────────────────────────────
DB_PATH     = os.path.join(os.path.dirname(__file__), "fraud_detector.db")
SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")

# ─── Helpers ──────────────────────────────────────────────────────────────────
def rand_date(days_back: int = 90) -> str:
    """Return a random datetime string within the last `days_back` days."""
    delta = timedelta(
        days=random.randint(0, days_back),
        hours=random.randint(0, 23),
        minutes=random.randint(0, 59),
        seconds=random.randint(0, 59),
    )
    return (datetime.now() - delta).strftime("%Y-%m-%d %H:%M:%S")


# ─── Seed Data Definitions ────────────────────────────────────────────────────
USERS = [
    {"name": "Alice Johnson",  "email": "alice@example.com",  "account_no": "ACC-0001", "balance": 12500.00},
    {"name": "Bob Martinez",   "email": "bob@example.com",    "account_no": "ACC-0002", "balance": 5400.00},
    {"name": "Carol Williams", "email": "carol@example.com",  "account_no": "ACC-0003", "balance": 87200.00},
]

# Normal everyday transactions (merchant, category, typical amount range, location)
NORMAL_TEMPLATES = [
    ("Walmart",           "Groceries",     20,    180,  "New York, USA"),
    ("Starbucks",         "Food & Drink",  4,     12,   "New York, USA"),
    ("Netflix",           "Subscription",  15,    20,   "Online"),
    ("Spotify",           "Subscription",  9,     10,   "Online"),
    ("Shell Gas Station", "Fuel",          30,    80,   "New Jersey, USA"),
    ("CVS Pharmacy",      "Health",        10,    60,   "New York, USA"),
    ("Amazon",            "Shopping",      15,    200,  "Online"),
    ("Uber",              "Transport",     8,     35,   "New York, USA"),
    ("McDonald's",        "Food & Drink",  5,     20,   "New York, USA"),
    ("AT&T",              "Utilities",     60,    100,  "Online"),
    ("Planet Fitness",    "Health",        10,    25,   "Brooklyn, USA"),
    ("Target",            "Shopping",      25,    150,  "Queens, USA"),
    ("Whole Foods",       "Groceries",     40,    200,  "Manhattan, USA"),
    ("Duane Reade",       "Health",        8,     45,   "New York, USA"),
    ("Zoom",              "Subscription",  14,    15,   "Online"),
]

# Anomalous transactions (merchant, category, amount range, location, reason)
ANOMALY_TEMPLATES = [
    ("International Wire Transfer", "Transfer",    8000,  25000, "Lagos, Nigeria",         "Extremely large international wire transfer to high-risk region"),
    ("Luxury Casino",               "Gambling",    3000,  10000, "Macau, China",           "Massive gambling transaction in foreign country"),
    ("Crypto Exchange XYZ",         "Crypto",      5000,  20000, "Online",                 "Unusually large cryptocurrency purchase"),
    ("Private Jet Charter",         "Travel",      15000, 50000, "Dubai, UAE",             "Extremely high-value travel booking inconsistent with user profile"),
    ("Swiss Bank Transfer",         "Transfer",    12000, 40000, "Zurich, Switzerland",    "Large cross-border bank transfer to private account"),
    ("ATM Withdrawal",              "Cash",        2000,  5000,  "Moscow, Russia",         "Large cash withdrawal in unusual foreign location"),
    ("Diamond Jewelers Ltd",        "Luxury",      8000,  30000, "London, UK",             "High-value luxury goods purchase — outside normal behavior"),
]


# ─── Main ─────────────────────────────────────────────────────────────────────
def build_database():
    # Remove old DB so we always start fresh
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print(f"[INFO] Removed old database: {DB_PATH}")

    conn = sqlite3.connect(DB_PATH)
    cur  = conn.cursor()

    # Apply schema
    with open(SCHEMA_PATH, "r") as f:
        cur.executescript(f.read())
    print("[INFO] Schema applied.")

    # Insert users
    for u in USERS:
        cur.execute(
            "INSERT INTO users (name, email, account_no, balance) VALUES (?, ?, ?, ?)",
            (u["name"], u["email"], u["account_no"], u["balance"]),
        )

    conn.commit()
    print(f"[INFO] Inserted {len(USERS)} users.")

    # Fetch user IDs
    cur.execute("SELECT id FROM users")
    user_ids = [row[0] for row in cur.fetchall()]

    total_txn = 0
    total_fraud = 0

    for uid in user_ids:
        # ── Normal transactions (55–65 per user) ──────────────────────────
        n_normal = random.randint(55, 65)
        for _ in range(n_normal):
            tmpl = random.choice(NORMAL_TEMPLATES)
            merchant, category, lo, hi, location = tmpl
            amount = round(random.uniform(lo, hi), 2)
            cur.execute(
                """INSERT INTO transactions
                   (user_id, amount, merchant, category, location,
                    transaction_type, is_flagged, flag_reason, timestamp)
                   VALUES (?, ?, ?, ?, ?, 'debit', 0, NULL, ?)""",
                (uid, amount, merchant, category, location, rand_date()),
            )
        total_txn += n_normal

        # ── Anomalous transactions (4–6 per user) ─────────────────────────
        n_fraud = random.randint(4, 6)
        chosen_anomalies = random.sample(ANOMALY_TEMPLATES, k=min(n_fraud, len(ANOMALY_TEMPLATES)))
        for tmpl in chosen_anomalies:
            merchant, category, lo, hi, location, reason = tmpl
            amount = round(random.uniform(lo, hi), 2)
            # Anomalies often happen at odd hours — pick a recent date
            anomaly_date = rand_date(days_back=10)
            cur.execute(
                """INSERT INTO transactions
                   (user_id, amount, merchant, category, location,
                    transaction_type, is_flagged, flag_reason, timestamp)
                   VALUES (?, ?, ?, ?, ?, 'debit', 0, NULL, ?)""",
                (uid, amount, merchant, category, location, anomaly_date),
            )
        total_txn  += n_fraud
        total_fraud += n_fraud

    conn.commit()
    conn.close()

    print(f"[INFO] Inserted {total_txn} transactions ({total_fraud} anomalies, not yet AI-flagged).")
    print(f"[SUCCESS] Database ready -> {DB_PATH}")
    print("\nNext step: Run 'python app.py' to start the backend (Phase 2).")


if __name__ == "__main__":
    build_database()

"""
ml_detector.py  —  Option A: Isolation Forest Fraud Detection
--------------------------------------------------------------
Trains an Isolation Forest on all existing transactions, scores each one,
and marks statistical outliers as fraudulent in the database.

Usage (standalone):  python ml_detector.py
Also imported by:    app.py  (called via  run_ml_detection())
"""

import sqlite3
import os
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import LabelEncoder

DB_PATH = os.path.join(os.path.dirname(__file__), "fraud_detector.db")


# ── Feature engineering ────────────────────────────────────────────────────────
def _encode_features(df: pd.DataFrame):
    """
    Convert raw transaction rows into a numeric feature matrix.
    Features used:
      - amount          (raw float)
      - category_code   (label-encoded)
      - is_foreign      (1 if location doesn't contain "USA" or "Online")
      - hour            (0-23, extracted from timestamp)

    Returns:
        (X: np.ndarray, enriched_df: pd.DataFrame)
    """
    le = LabelEncoder()
    df = df.copy()

    df["category_code"] = le.fit_transform(df["category"].astype(str))
    df["is_foreign"]    = (~df["location"].str.contains("USA|Online", na=False)).astype(int)
    df["hour"]          = pd.to_datetime(df["timestamp"], errors="coerce").dt.hour.fillna(12)

    feature_cols = ["amount", "category_code", "is_foreign", "hour"]
    return df[feature_cols].values.astype(float), df


# ── Core detection function ────────────────────────────────────────────────────
def run_ml_detection(contamination: float = 0.08) -> dict:
    """
    1. Load all transactions from SQLite.
    2. Train Isolation Forest (contamination ≈ % of expected anomalies).
    3. Predict anomalies (-1 = fraud, 1 = normal).
    4. Update `is_flagged` and `flag_reason` in the DB.
    5. Return summary stats.

    Args:
        contamination: Fraction of data expected to be outliers (0.0 – 0.5).
    Returns:
        dict with keys: total, flagged, updated
    """
    conn = sqlite3.connect(DB_PATH)
    df   = pd.read_sql_query(
        "SELECT id, user_id, amount, category, location, timestamp FROM transactions",
        conn,
    )

    if df.empty:
        conn.close()
        return {"total": 0, "flagged": 0, "updated": 0}

    X, enriched_df = _encode_features(df)

    # Train model
    model = IsolationForest(
        n_estimators=200,
        contamination=contamination,
        random_state=42,
        n_jobs=-1,
    )
    preds  = model.fit_predict(X)          # -1 = anomaly, 1 = normal
    scores = model.decision_function(X)    # lower = more anomalous

    enriched_df["pred"]  = preds
    enriched_df["score"] = scores

    # Write results back to DB
    cur     = conn.cursor()
    updated = 0

    # Reset all flags first (fresh run)
    cur.execute("UPDATE transactions SET is_flagged = 0, flag_reason = NULL")

    for i, row in enriched_df.iterrows():
        if row["pred"] == -1:
            reason = (
                f"Isolation Forest flagged this transaction as a statistical anomaly "
                f"(anomaly score: {row['score']:.4f}). "
                f"Amount: ${row['amount']:,.2f}, "
                f"{'Foreign location' if row['is_foreign'] else 'Domestic'}."
            )
            cur.execute(
                "UPDATE transactions SET is_flagged = 1, flag_reason = ? WHERE id = ?",
                (reason, int(row["id"])),
            )
            updated += 1

    conn.commit()
    conn.close()

    flagged = int((preds == -1).sum())
    print(f"[ML] Isolation Forest complete — {flagged}/{len(df)} transactions flagged.")
    return {"total": len(df), "flagged": flagged, "updated": updated}


# ── Standalone run ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    result = run_ml_detection()
    print(f"[ML] Result: {result}")

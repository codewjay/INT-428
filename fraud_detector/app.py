"""
app.py  —  Flask REST API for the AI Financial Fraud Detector
-------------------------------------------------------------
Endpoints:
  GET  /api/users                         → list all users
  GET  /api/transactions?user_id=<n>      → transactions for a user (or all)
  GET  /api/transactions/flagged          → only fraud-flagged transactions
  POST /api/detect?method=ml|llm         → run fraud detection (ml or llm)
  POST /api/transactions/<id>/respond    → user response: "confirm" or "freeze"
  GET  /api/stats                         → dashboard summary stats

Run:  python app.py
"""

import sqlite3
import os
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from ml_detector  import run_ml_detection, _encode_features
from llm_detector import run_llm_detection, _simulate_llm_response, _call_gemini, _get_user_history, _build_prompt, USE_REAL_API

# ── App setup ──────────────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(__file__)
DB_PATH  = os.path.join(BASE_DIR, "fraud_detector.db")

app = Flask(__name__, static_folder=BASE_DIR, static_url_path="")
CORS(app)   # allow browser JS to call the API from any origin


# ── DB helper ──────────────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row   # returns dict-like rows
    return conn


def rows_to_list(rows) -> list:
    return [dict(r) for r in rows]


# ── Serve frontend ─────────────────────────────────────────────────────────────
@app.route("/")
def serve_index():
    return send_from_directory(BASE_DIR, "index.html")


# ══════════════════════════════════════════════════════════════════════════════
#  USERS
# ══════════════════════════════════════════════════════════════════════════════
@app.route("/api/users", methods=["GET"])
def get_users():
    """Return all users."""
    conn = get_db()
    rows = conn.execute("SELECT * FROM users ORDER BY id").fetchall()
    conn.close()
    return jsonify(rows_to_list(rows))


# ══════════════════════════════════════════════════════════════════════════════
#  TRANSACTIONS
# ══════════════════════════════════════════════════════════════════════════════
@app.route("/api/transactions", methods=["GET"])
def get_transactions():
    """
    Return transactions, optionally filtered by user_id.
    Query params:
      user_id (int, optional)  — filter by user
      limit   (int, default 100)
      offset  (int, default 0)
    """
    user_id = request.args.get("user_id", type=int)
    limit   = request.args.get("limit",   default=100, type=int)
    offset  = request.args.get("offset",  default=0,   type=int)

    conn = get_db()
    if user_id:
        rows = conn.execute(
            """SELECT t.*, u.name AS user_name, u.account_no
               FROM transactions t
               JOIN users u ON u.id = t.user_id
               WHERE t.user_id = ?
               ORDER BY t.timestamp DESC
               LIMIT ? OFFSET ?""",
            (user_id, limit, offset),
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT t.*, u.name AS user_name, u.account_no
               FROM transactions t
               JOIN users u ON u.id = t.user_id
               ORDER BY t.timestamp DESC
               LIMIT ? OFFSET ?""",
            (limit, offset),
        ).fetchall()
    conn.close()
    return jsonify(rows_to_list(rows))


@app.route("/api/transactions/flagged", methods=["GET"])
def get_flagged():
    """Return only fraud-flagged transactions, joined with user info."""
    conn = get_db()
    rows = conn.execute(
        """SELECT t.*, u.name AS user_name, u.account_no, u.frozen
           FROM transactions t
           JOIN users u ON u.id = t.user_id
           WHERE t.is_flagged = 1
           ORDER BY t.timestamp DESC"""
    ).fetchall()
    conn.close()
    return jsonify(rows_to_list(rows))


@app.route("/api/transactions/<int:txn_id>/respond", methods=["POST"])
def respond_to_alert(txn_id: int):
    """
    User responds to a fraud alert.
    Body (JSON): { "action": "confirm" | "freeze" }
      confirm → clear the flag (user says "Yes, I made this")
      freeze  → freeze the account (user says "No, freeze it!")
    """
    body   = request.get_json(force=True, silent=True) or {}
    action = body.get("action", "").lower()

    if action not in ("confirm", "freeze"):
        return jsonify({"error": "action must be 'confirm' or 'freeze'"}), 400

    conn = get_db()
    cur  = conn.cursor()

    # Get the transaction's user
    row = cur.execute(
        "SELECT user_id FROM transactions WHERE id = ?", (txn_id,)
    ).fetchone()

    if not row:
        conn.close()
        return jsonify({"error": "Transaction not found"}), 404

    user_id = row["user_id"]

    if action == "confirm":
        # User confirmed they made this transaction — clear the flag
        cur.execute(
            "UPDATE transactions SET is_flagged = 0, flag_reason = 'Confirmed by user' WHERE id = ?",
            (txn_id,),
        )
        msg = "Alert cleared. Transaction marked as confirmed."

    else:  # freeze
        # Mark account as frozen
        cur.execute("UPDATE users SET frozen = 1 WHERE id = ?", (user_id,))
        cur.execute(
            "UPDATE transactions SET flag_reason = "
            "'User reported fraud — account frozen' WHERE id = ?",
            (txn_id,),
        )
        msg = "Account frozen. Transaction reported as unauthorised."

    conn.commit()
    conn.close()
    return jsonify({"success": True, "message": msg, "action": action})


# ══════════════════════════════════════════════════════════════════════════════
#  AI DETECTION TRIGGER
# ══════════════════════════════════════════════════════════════════════════════
@app.route("/api/detect", methods=["POST"])
def run_detection():
    """
    Trigger fraud detection.
    Query param:  method = ml (default) | llm
    Returns detection summary statistics.
    """
    method = request.args.get("method", "ml").lower()

    if method == "llm":
        result = run_llm_detection()
        result["method"] = "LLM (Gemini simulation)"
    else:
        result = run_ml_detection()
        result["method"] = "Isolation Forest (ML)"

    return jsonify(result)


# ══════════════════════════════════════════════════════════════════════════════
#  STATS
# ══════════════════════════════════════════════════════════════════════════════
@app.route("/api/stats", methods=["GET"])
def get_stats():
    """Return summary statistics for the dashboard header."""
    conn = get_db()
    cur  = conn.cursor()

    total_txn  = cur.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    flagged    = cur.execute("SELECT COUNT(*) FROM transactions WHERE is_flagged=1").fetchone()[0]
    total_vol  = cur.execute("SELECT COALESCE(SUM(amount),0) FROM transactions").fetchone()[0]
    frozen_acc = cur.execute("SELECT COUNT(*) FROM users WHERE frozen=1").fetchone()[0]
    total_users= cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    # Get per-user flagged counts
    user_rows = cur.execute(
        """SELECT u.name, COUNT(t.id) AS flagged_count
           FROM users u
           LEFT JOIN transactions t ON t.user_id=u.id AND t.is_flagged=1
           GROUP BY u.id"""
    ).fetchall()

    conn.close()

    return jsonify({
        "total_transactions": total_txn,
        "flagged_transactions": flagged,
        "total_volume_usd": round(total_vol, 2),
        "frozen_accounts": frozen_acc,
        "total_users": total_users,
        "fraud_rate_pct": round((flagged / total_txn * 100) if total_txn else 0, 2),
        "per_user": rows_to_list(user_rows),
    })


# ══════════════════════════════════════════════════════════════════════════════
#  SINGLE TRANSACTION CHECKER
# ══════════════════════════════════════════════════════════════════════════════
@app.route("/api/check-transaction", methods=["POST"])
def check_transaction():
    """
    Instantly analyse ONE manually-entered transaction.
    Body (JSON):
      merchant  (str)   e.g. "Amazon"
      amount    (float) e.g. 15000
      category  (str)   e.g. "Shopping"
      location  (str)   e.g. "Lagos, Nigeria"
      user_id   (int, optional) defaults to 1
    Returns: { is_fraud, confidence, reason, method, verdict_color }
    """
    import pandas as pd
    import numpy as np
    from sklearn.ensemble import IsolationForest
    from sklearn.preprocessing import LabelEncoder
    from datetime import datetime

    body = request.get_json(force=True, silent=True) or {}
    merchant = body.get("merchant", "").strip()
    amount   = float(body.get("amount", 0))
    category = body.get("category", "Shopping").strip()
    location = body.get("location", "").strip()
    user_id  = int(body.get("user_id", 1))
    method   = body.get("method", "llm").lower()   # 'ml' | 'llm'

    if not merchant or amount <= 0 or not location:
        return jsonify({"error": "merchant, amount, and location are required"}), 400

    txn = {
        "merchant":  merchant,
        "amount":    amount,
        "category":  category,
        "location":  location,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "user_id":   user_id,
        "id":        -1,
    }

    # ── LLM analysis (default) ────────────────────────────────────────────────
    if method == "llm" or method == "both":
        history = _get_user_history(user_id, exclude_id=-1)
        prompt  = _build_prompt(txn, history)
        if USE_REAL_API:
            llm_result = _call_gemini(prompt, txn=txn, history=history)
        else:
            llm_result = _simulate_llm_response(txn, history)
    else:
        llm_result = None

    # ── ML analysis ───────────────────────────────────────────────────────────
    if method == "ml" or method == "both":
        conn = get_db()
        existing = pd.read_sql_query(
            "SELECT amount, category, location, timestamp FROM transactions", conn
        )
        conn.close()

        new_row = pd.DataFrame([{
            "amount":    amount,
            "category":  category,
            "location":  location,
            "timestamp": txn["timestamp"],
        }])
        combined = pd.concat([existing, new_row], ignore_index=True)
        X_all, enriched = _encode_features(combined)
        X_train = X_all[:-1]
        X_new   = X_all[[-1]]

        model = IsolationForest(n_estimators=200, contamination=0.08, random_state=42, n_jobs=-1)
        model.fit(X_train)
        pred  = model.predict(X_new)[0]
        score = float(model.decision_function(X_new)[0])
        is_foreign = bool(enriched.iloc[-1]["is_foreign"])

        ml_fraud = bool(pred == -1)   # cast numpy.bool_ -> Python bool
        ml_confidence = round(min(max((0.08 - score) / 0.2, 0.0), 1.0), 2) if ml_fraud else round(max(score + 0.1, 0.0), 2)
        ml_result = {
            "is_fraud":   ml_fraud,
            "confidence": float(ml_confidence),
            "reason": (
                f"Isolation Forest anomaly score: {score:.4f}. "
                f"Amount ${amount:,.2f}, {'foreign' if is_foreign else 'domestic'} location."
            ) if ml_fraud else f"Transaction appears statistically normal (score: {score:.4f}).",
        }
    else:
        ml_result = None

    # ── Decide final verdict ──────────────────────────────────────────────────
    if method == "both" and llm_result and ml_result:
        # Combined: flag if either detector says fraud
        is_fraud   = llm_result["is_fraud"] or ml_result["is_fraud"]
        confidence = round((llm_result["confidence"] + ml_result["confidence"]) / 2, 2)
        reason     = f"LLM: {llm_result['reason']} | ML: {ml_result['reason']}"
        used_method = "LLM + Isolation Forest (combined)"
    elif method == "ml" and ml_result:
        is_fraud   = ml_result["is_fraud"]
        confidence = ml_result["confidence"]
        reason     = ml_result["reason"]
        used_method = "Isolation Forest (ML)"
    else:  # llm
        is_fraud   = llm_result["is_fraud"]
        confidence = llm_result["confidence"]
        reason     = llm_result["reason"]
        used_method = "LLM (Gemini)" if USE_REAL_API else "LLM Simulation"

    return jsonify({
        "is_fraud":      bool(is_fraud),
        "confidence":    float(confidence),
        "reason":        str(reason),
        "method":        used_method,
        "verdict_color": "red" if is_fraud else "green",
        "input": txn,
    })


# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 60)
    print(" AI Financial Fraud Detector — Flask Backend")
    print(" http://localhost:5000")
    print("=" * 60)
    app.run(debug=True, port=5000, host="0.0.0.0")

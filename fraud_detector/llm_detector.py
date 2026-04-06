"""
llm_detector.py  —  Option B: LLM API Fraud Detection (Gemini / OpenAI style)
-------------------------------------------------------------------------------
Simulates sending transaction context to an external LLM API for contextual
fraud analysis.  Set USE_REAL_API = True and provide your API key to use
the actual Gemini API; leave False to run a fully offline simulation.

Also imported by:  app.py
"""

import os
import sqlite3
import json
import re
import requests
import pandas as pd

DB_PATH     = os.path.join(os.path.dirname(__file__), "fraud_detector.db")

# ── Toggle between real API and simulation ─────────────────────────────────────
USE_REAL_API = True                          # ← set True to call Gemini API
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "AIzaSyD9Whaka184NC8t7KPDfpzPSkOu_MHiKow")
GEMINI_URL  = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "gemini-2.0-flash:generateContent?key=" + GEMINI_API_KEY
)


# ── Prompt builder ─────────────────────────────────────────────────────────────
def _build_prompt(txn: dict, history_summary: dict) -> str:
    return f"""
You are an AI financial fraud analyst. Analyze the following transaction and
determine whether it is likely fraudulent based on the user's normal spending
behavior. Respond ONLY with a valid JSON object — no markdown, no explanation.

## User's Normal Behavior (last 90 days):
- Average transaction amount: ${history_summary['avg_amount']:.2f}
- Most common categories: {', '.join(history_summary['top_categories'])}
- Typical locations: {', '.join(history_summary['typical_locations'])}
- Max normal transaction: ${history_summary['max_normal']:.2f}

## Transaction Under Review:
- Merchant:  {txn['merchant']}
- Amount:    ${txn['amount']:.2f}
- Category:  {txn['category']}
- Location:  {txn['location']}
- Timestamp: {txn['timestamp']}

## Required JSON Response Format:
{{
  "is_fraud": true | false,
  "confidence": 0.0 to 1.0,
  "reason": "short plain-English explanation"
}}
""".strip()


# ── Offline simulation ─────────────────────────────────────────────────────────
_FRAUD_KEYWORDS = [
    "nigeria", "russia", "casino", "crypto", "bitcoin",
    "wire transfer", "private jet", "diamond", "swiss",
    "dubai", "macau", "zurich", "london",
]

def _simulate_llm_response(txn: dict, history_summary: dict) -> dict:
    """
    Rule-based simulation of what an LLM would return.
    Flags transactions that are >5× the user's average OR contain
    known high-risk keywords in merchant / location.
    """
    amount     = txn["amount"]
    avg        = history_summary["avg_amount"]
    text       = (txn["merchant"] + " " + txn["location"]).lower()

    is_keyword = any(kw in text for kw in _FRAUD_KEYWORDS)
    is_large   = amount > max(avg * 5, 1000)

    if is_keyword and is_large:
        confidence = 0.97
        reason = (
            f"Transaction at '{txn['merchant']}' in {txn['location']} for "
            f"${amount:,.2f} is {amount/avg:.1f}× the user's average spend "
            f"and involves a high-risk merchant/region — very likely fraudulent."
        )
        return {"is_fraud": True, "confidence": confidence, "reason": reason}

    if is_large:
        confidence = round(min(0.55 + (amount / avg) * 0.04, 0.88), 2)
        reason = (
            f"Amount ${amount:,.2f} is {amount/avg:.1f}× above the user's "
            f"normal average of ${avg:.2f}. Flagged for review."
        )
        return {"is_fraud": True, "confidence": confidence, "reason": reason}

    if is_keyword:
        confidence = 0.72
        reason = (
            f"Merchant/location '{txn['merchant']} — {txn['location']}' matches "
            f"known high-risk patterns even though the amount (${amount:,.2f}) "
            f"is not unusually large."
        )
        return {"is_fraud": True, "confidence": confidence, "reason": reason}

    return {
        "is_fraud": False,
        "confidence": round(0.05 + (amount / (avg * 10)) * 0.1, 3),
        "reason": f"Transaction appears consistent with user's normal behavior.",
    }


# ── Real Gemini call ───────────────────────────────────────────────────────────
def _call_gemini(prompt: str, txn: dict = None, history: dict = None) -> dict:
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 256},
    }
    try:
        resp = requests.post(GEMINI_URL, json=payload, timeout=15)
        resp.raise_for_status()
        raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        # Strip markdown fences if present
        raw_text = re.sub(r"```json|```", "", raw_text).strip()
        return json.loads(raw_text)
    except requests.exceptions.HTTPError as e:
        # 429 rate limit or quota error -> fall back to rule-based simulation
        if e.response is not None and e.response.status_code in (429, 403):
            print(f"[LLM] Gemini quota hit ({e.response.status_code}) — falling back to simulation.")
            if txn and history:
                return _simulate_llm_response(txn, history)
            return {"is_fraud": False, "confidence": 0.0, "reason": "Gemini quota exceeded; simulation unavailable without context."}
        return {"is_fraud": False, "confidence": 0.0, "reason": f"API error: {e}"}
    except Exception as e:
        return {"is_fraud": False, "confidence": 0.0, "reason": f"API error: {e}"}


# ── User history summariser ────────────────────────────────────────────────────
def _get_user_history(user_id: int, exclude_id: int) -> dict:
    conn = sqlite3.connect(DB_PATH)
    df   = pd.read_sql_query(
        "SELECT amount, category, location FROM transactions "
        "WHERE user_id = ? AND id != ? AND is_flagged = 0",
        conn,
        params=(user_id, exclude_id),
    )
    conn.close()

    if df.empty:
        return {
            "avg_amount": 50.0,
            "max_normal": 200.0,
            "top_categories": ["Groceries"],
            "typical_locations": ["New York, USA"],
        }

    top_cats  = df["category"].value_counts().head(3).index.tolist()
    top_locs  = df["location"].value_counts().head(3).index.tolist()
    return {
        "avg_amount":       round(df["amount"].mean(), 2),
        "max_normal":       round(df["amount"].quantile(0.95), 2),
        "top_categories":   top_cats,
        "typical_locations": top_locs,
    }


# ── Core detection function ────────────────────────────────────────────────────
def run_llm_detection() -> dict:
    """
    Iterate over every transaction, build a user-context prompt, call the
    LLM (real or simulated), and write results to the DB.

    Returns:
        dict with keys: total, flagged, updated
    """
    conn = sqlite3.connect(DB_PATH)
    df   = pd.read_sql_query(
        "SELECT id, user_id, amount, merchant, category, location, timestamp "
        "FROM transactions",
        conn,
    )
    conn.close()

    if df.empty:
        return {"total": 0, "flagged": 0, "updated": 0}

    conn    = sqlite3.connect(DB_PATH)
    cur     = conn.cursor()
    flagged = 0

    # Reset all flags
    cur.execute("UPDATE transactions SET is_flagged = 0, flag_reason = NULL")

    for _, row in df.iterrows():
        txn     = row.to_dict()
        history = _get_user_history(int(row["user_id"]), int(row["id"]))
        prompt  = _build_prompt(txn, history)

        if USE_REAL_API:
            result = _call_gemini(prompt)
        else:
            result = _simulate_llm_response(txn, history)

        if result.get("is_fraud"):
            reason = (
                f"[LLM | confidence {result['confidence']:.0%}] "
                f"{result['reason']}"
            )
            cur.execute(
                "UPDATE transactions SET is_flagged = 1, flag_reason = ? WHERE id = ?",
                (reason, int(row["id"])),
            )
            flagged += 1

    conn.commit()
    conn.close()

    print(f"[LLM] Detection complete — {flagged}/{len(df)} transactions flagged.")
    return {"total": len(df), "flagged": flagged, "updated": flagged}


# ── Standalone run ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    result = run_llm_detection()
    print(f"[LLM] Result: {result}")

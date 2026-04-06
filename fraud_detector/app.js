/**
 * app.js — FraudShield Frontend Logic
 * Fetches from Flask REST API, renders transactions,
 * shows fraud alert modals, and handles user responses.
 */

const API = "http://localhost:5000/api";

// ── State ──────────────────────────────────────────────────────────────────
let allTransactions  = [];
let currentFilter    = "all";   // "all" | "flagged"
let currentUserId    = "all";
let activeAlertTxn   = null;    // transaction currently shown in modal

// ── Category → emoji map ──────────────────────────────────────────────────
const CATEGORY_ICON = {
  "Groceries":    "🛒",
  "Food & Drink": "🍔",
  "Subscription": "📺",
  "Fuel":         "⛽",
  "Health":       "💊",
  "Shopping":     "🛍️",
  "Transport":    "🚗",
  "Utilities":    "💡",
  "Transfer":     "🏦",
  "Gambling":     "🎰",
  "Crypto":       "₿",
  "Travel":       "✈️",
  "Luxury":       "💎",
  "Cash":         "💵",
};

// ── Helpers ───────────────────────────────────────────────────────────────
const $ = id => document.getElementById(id);
const fmt = amount => `$${Number(amount).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const fmtDate = ts => {
  const d = new Date(ts);
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) +
    " " + d.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" });
};

function showToast(msg, type = "") {
  const t = $("toast");
  t.textContent = msg;
  t.className   = `toast ${type}`;
  t.style.display = "block";
  setTimeout(() => { t.style.display = "none"; }, 3500);
}

// ── Load Users ────────────────────────────────────────────────────────────
async function loadUsers() {
  try {
    const res   = await fetch(`${API}/users`);
    const users = await res.json();
    const sel   = $("user-select");
    const chkSel = $("chk-user");
    users.forEach(u => {
      // main selector
      const opt = document.createElement("option");
      opt.value = u.id;
      opt.textContent = `${u.name} (${u.account_no})${u.frozen ? " 🔒" : ""}`;
      sel.appendChild(opt);
      // checker selector
      const opt2 = document.createElement("option");
      opt2.value = u.id;
      opt2.textContent = `${u.name}`;
      chkSel.appendChild(opt2);
    });
  } catch (e) {
    console.error("Failed to load users:", e);
  }
}

// ── Checker Panel Toggle ──────────────────────────────────────────────────
function toggleChecker() {
  const body  = $("checker-body");
  const caret = $("checker-caret");
  const open  = body.classList.toggle("open");
  caret.classList.toggle("open", open);
}

// ── Check Single Transaction ──────────────────────────────────────────────
async function checkTransaction() {
  const merchant = $("chk-merchant").value.trim();
  const amount   = parseFloat($("chk-amount").value);
  const category = $("chk-category").value;
  const location = $("chk-location").value.trim();
  const userId   = parseInt($("chk-user").value);
  const method   = $("chk-method").value;

  // Validate
  if (!merchant) { showToast("Please enter a merchant name", "danger"); $("chk-merchant").focus(); return; }
  if (!amount || amount <= 0) { showToast("Please enter a valid amount", "danger"); $("chk-amount").focus(); return; }
  if (!location) { showToast("Please enter a location", "danger"); $("chk-location").focus(); return; }

  // Loading state
  const btn = $("chk-btn");
  $("chk-btn-icon").textContent = "⏳";
  $("chk-btn-text").textContent = "Analysing…";
  btn.disabled = true;
  $("chk-result").style.display = "none";

  try {
    const res  = await fetch(`${API}/check-transaction`, {
      method:  "POST",
      headers: { "Content-Type": "application/json" },
      body:    JSON.stringify({ merchant, amount, category, location, user_id: userId, method }),
    });
    const data = await res.json();

    if (data.error) { showToast("Error: " + data.error, "danger"); return; }

    const isFraud   = data.is_fraud;
    const conf      = Math.round((data.confidence || 0) * 100);
    const resultEl  = $("chk-result");

    resultEl.className = `chk-result ${isFraud ? "fraud" : "safe"}`;
    resultEl.innerHTML = `
      <div class="chk-verdict">
        <span class="chk-verdict-icon">${isFraud ? "🚨" : "✅"}</span>
        <div>
          <div class="chk-verdict-title">${isFraud ? "FRAUDULENT" : "SAFE"}</div>
          <span class="chk-confidence">Confidence: ${conf}%</span>
        </div>
      </div>

      <div class="chk-details">
        <div class="chk-detail-row">
          <span class="chk-detail-label">Merchant</span>
          <span class="chk-detail-value">${merchant}</span>
        </div>
        <div class="chk-detail-row">
          <span class="chk-detail-label">Amount</span>
          <span class="chk-detail-value">${fmt(amount)}</span>
        </div>
        <div class="chk-detail-row">
          <span class="chk-detail-label">Category</span>
          <span class="chk-detail-value">${category}</span>
        </div>
        <div class="chk-detail-row">
          <span class="chk-detail-label">Location</span>
          <span class="chk-detail-value">📍 ${location}</span>
        </div>
      </div>

      <div class="chk-reason">🤖 ${data.reason}</div>
      <div class="chk-method-tag">Analysed by: ${data.method}</div>
    `;
    resultEl.style.display = "block";
    resultEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (e) {
    showToast("Failed to reach backend. Is Flask running?", "danger");
  } finally {
    $("chk-btn-icon").textContent = "🔍";
    $("chk-btn-text").textContent = "Analyse Transaction";
    btn.disabled = false;
  }
}

// ── Load Stats ────────────────────────────────────────────────────────────
async function loadStats() {
  try {
    const res  = await fetch(`${API}/stats`);
    const data = await res.json();
    $("stat-total").textContent   = data.total_transactions.toLocaleString();
    $("stat-flagged").textContent = data.flagged_transactions;
    $("stat-volume").textContent  = `$${(data.total_volume_usd / 1000).toFixed(1)}K`;
    $("stat-rate").textContent    = `${data.fraud_rate_pct}%`;
    $("stat-frozen").textContent  = data.frozen_accounts;
    $("alert-badge").textContent  = data.flagged_transactions;
  } catch (e) {
    console.error("Failed to load stats:", e);
  }
}

// ── Load & Render Transactions ────────────────────────────────────────────
async function loadTransactions() {
  $("loading").style.display    = "flex";
  $("txn-list").style.display   = "none";

  try {
    let url = currentFilter === "flagged"
      ? `${API}/transactions/flagged`
      : `${API}/transactions?limit=150${currentUserId !== "all" ? `&user_id=${currentUserId}` : ""}`;

    const res = await fetch(url);
    allTransactions = await res.json();
    renderTransactions(allTransactions);
    renderAlertSidebar(allTransactions.filter(t => t.is_flagged));
  } catch (e) {
    $("loading").innerHTML = `<p style="color:var(--danger)">⚠️ Cannot reach backend. Make sure Flask is running on port 5000.</p>`;
    $("loading").style.display = "flex";
    return;
  }

  $("loading").style.display  = "none";
  $("txn-list").style.display = "block";
}

function renderTransactions(txns) {
  const list = $("txn-list");
  if (!txns.length) {
    list.innerHTML = `<p class="empty-state">No transactions found.</p>`;
    return;
  }

  list.innerHTML = txns.map(t => {
    const icon    = CATEGORY_ICON[t.category] || "💳";
    const flagged = t.is_flagged;
    const big     = t.amount > 3000;
    return `
      <div class="txn-item ${flagged ? "flagged" : ""}"
           data-id="${t.id}" onclick="handleTxnClick(${t.id})">
        <div class="txn-icon">${icon}</div>
        <div class="txn-info">
          <div class="txn-merchant">${t.merchant}</div>
          <div class="txn-meta">
            ${t.category} &bull; ${t.location}
            ${t.user_name ? `&bull; <strong>${t.user_name}</strong>` : ""}
          </div>
          <div class="txn-meta">${fmtDate(t.timestamp)}</div>
        </div>
        <div class="txn-right">
          <div class="txn-amount ${big ? "large" : ""}">${fmt(t.amount)}</div>
          ${flagged
            ? `<div class="fraud-badge">🚨 Fraud Alert</div>`
            : `<div style="font-size:11px;color:var(--text-muted);margin-top:3px;">✔ Normal</div>`
          }
        </div>
      </div>`;
  }).join("");
}

// ── Alert Sidebar ─────────────────────────────────────────────────────────
function renderAlertSidebar(flagged) {
  const list = $("alert-list");
  $("alert-badge").textContent = flagged.length;

  if (!flagged.length) {
    list.innerHTML = `<p class="empty-state">No active alerts.<br>Run detection to scan transactions.</p>`;
    return;
  }

  list.innerHTML = flagged.map(t => `
    <div class="alert-item" onclick="openFraudModal(${t.id})">
      <div class="alert-merchant">${t.merchant}</div>
      <div class="alert-details">${t.location} &bull; ${t.user_name || ""}</div>
      <div class="alert-amount">${fmt(t.amount)}</div>
    </div>
  `).join("");
}

// ── Click a transaction row ───────────────────────────────────────────────
function handleTxnClick(id) {
  const txn = allTransactions.find(t => t.id === id);
  if (txn?.is_flagged) openFraudModal(id);
}

// ── Fraud Modal ───────────────────────────────────────────────────────────
function openFraudModal(txnId) {
  const txn = allTransactions.find(t => t.id === txnId);
  if (!txn) return;

  activeAlertTxn = txn;

  // Populate card
  $("modal-txn-card").innerHTML = `
    <div class="modal-txn-row">
      <span class="label">Merchant</span>
      <span class="value">${CATEGORY_ICON[txn.category] || "💳"} ${txn.merchant}</span>
    </div>
    <div class="modal-txn-row">
      <span class="label">Amount</span>
      <span class="value red">${fmt(txn.amount)}</span>
    </div>
    <div class="modal-txn-row">
      <span class="label">Category</span>
      <span class="value">${txn.category}</span>
    </div>
    <div class="modal-txn-row">
      <span class="label">Location</span>
      <span class="value">📍 ${txn.location}</span>
    </div>
    <div class="modal-txn-row">
      <span class="label">Account</span>
      <span class="value">${txn.user_name || "—"} · ${txn.account_no || "—"}</span>
    </div>
    <div class="modal-txn-row">
      <span class="label">Date</span>
      <span class="value">${fmtDate(txn.timestamp)}</span>
    </div>`;

  // AI reason
  $("modal-reason").innerHTML = txn.flag_reason
    ? `🤖 <em>${txn.flag_reason}</em>`
    : "🤖 <em>AI detected this as a statistical anomaly.</em>";

  $("fraud-modal").style.display = "flex";
  document.body.style.overflow   = "hidden";
}

function closeFraudModal() {
  $("fraud-modal").style.display = "none";
  document.body.style.overflow   = "";
  activeAlertTxn = null;
}

// Close modal on overlay click
$("fraud-modal").addEventListener("click", e => {
  if (e.target === $("fraud-modal")) closeFraudModal();
});

// ── User Response: Confirm / Freeze ───────────────────────────────────────
async function respondToAlert(action) {
  if (!activeAlertTxn) return;

  const txnId = activeAlertTxn.id;
  const btns  = [$("btn-confirm"), $("btn-freeze")];
  btns.forEach(b => b.disabled = true);

  try {
    const res  = await fetch(`${API}/transactions/${txnId}/respond`, {
      method:  "POST",
      headers: { "Content-Type": "application/json" },
      body:    JSON.stringify({ action }),
    });
    const data = await res.json();

    closeFraudModal();

    if (action === "confirm") {
      showToast("✅ " + data.message, "success");
    } else {
      showToast("🔒 " + data.message, "danger");
      // Re-load users so account shows frozen
      $("user-select").innerHTML = '<option value="all">All Users</option>';
      await loadUsers();
    }

    // Refresh everything
    await loadStats();
    await loadTransactions();
  } catch (e) {
    showToast("⚠️ Failed to send response. Is the server running?", "danger");
  } finally {
    btns.forEach(b => b.disabled = false);
  }
}

// ── Run Detection ─────────────────────────────────────────────────────────
async function runDetection(method) {
  const btn = method === "ml" ? $("btn-detect-ml") : $("btn-detect-llm");
  const orig = btn.innerHTML;
  btn.disabled  = true;
  btn.innerHTML = method === "ml"
    ? "<span>⚡</span> Running ML…"
    : "<span>🤖</span> Running LLM…";

  showToast(`Running ${method.toUpperCase()} detection…`);

  try {
    const res  = await fetch(`${API}/detect?method=${method}`, { method: "POST" });
    const data = await res.json();
    showToast(
      `✅ ${data.method}: ${data.flagged} of ${data.total} transactions flagged`,
      "success"
    );
    await loadStats();
    await loadTransactions();

    // Auto-open the first fraud modal alert after detection
    const first = allTransactions.find(t => t.is_flagged);
    if (first) setTimeout(() => openFraudModal(first.id), 600);
  } catch (e) {
    showToast("⚠️ Detection failed. Is the Flask server running?", "danger");
  } finally {
    btn.disabled  = false;
    btn.innerHTML = orig;
  }
}

// ── Event Wiring ──────────────────────────────────────────────────────────
$("btn-detect-ml").addEventListener("click",  () => runDetection("ml"));
$("btn-detect-llm").addEventListener("click", () => runDetection("llm"));
$("btn-confirm").addEventListener("click",    () => respondToAlert("confirm"));
$("btn-freeze").addEventListener("click",     () => respondToAlert("freeze"));

$("user-select").addEventListener("change", e => {
  currentUserId = e.target.value;
  loadTransactions();
});

document.querySelectorAll(".tab").forEach(tab => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
    tab.classList.add("active");
    currentFilter = tab.dataset.filter;
    loadTransactions();
  });
});

// Escape key closes modal
document.addEventListener("keydown", e => {
  if (e.key === "Escape") closeFraudModal();
});

// ── Boot ──────────────────────────────────────────────────────────────────
(async () => {
  await loadUsers();
  await loadStats();
  await loadTransactions();
})();

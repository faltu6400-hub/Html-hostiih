import os
import re
import uuid
import sqlite3
import secrets
from datetime import datetime
from functools import wraps

from flask import (
    Flask,
    request,
    jsonify,
    render_template_string,
    send_from_directory,
    session,
    abort,
)
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()

# ================= CONFIGURATION =================
SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret-key-in-render")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "xenonask9").lstrip("@")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
HOST_COST = int(os.environ.get("HOST_COST", "10"))
DEFAULT_REF_REWARD = int(os.environ.get("DEFAULT_REF_REWARD", "5"))
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

UPLOAD_DIR = os.path.abspath("hosted_pages")
DB_PATH = os.path.abspath("website_data.db")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_SIZE


# ================= DATABASE =================
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                is_admin INTEGER DEFAULT 0,
                balance INTEGER DEFAULT 0,
                ref_code TEXT UNIQUE NOT NULL,
                referred_by INTEGER,
                referral_count INTEGER DEFAULT 0,
                created_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS hosted_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                user_id INTEGER NOT NULL,
                display_name TEXT NOT NULL,
                original_filename TEXT,
                created_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                url TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES ('ref_reward', ?)",
            (str(DEFAULT_REF_REWARD),),
        )
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES ('host_cost', ?)",
            (str(HOST_COST),),
        )
        # Seed default Admin account
        admin = conn.execute(
            "SELECT id FROM users WHERE LOWER(username) = LOWER(?)",
            (ADMIN_USERNAME,),
        ).fetchone()
        if not admin:
            conn.execute(
                """
                INSERT INTO users (username, password_hash, is_admin, balance, ref_code, created_at)
                VALUES (?, ?, 1, 999999, ?, ?)
                """,
                (
                    ADMIN_USERNAME,
                    generate_password_hash(ADMIN_PASSWORD),
                    "ADMIN-" + secrets.token_hex(3).upper(),
                    datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
                ),
            )
        conn.commit()


def get_setting(key, default="0"):
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key, value):
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, str(value)),
        )
        conn.commit()


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    with get_conn() as conn:
        return conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return jsonify({"error": "Pehle login karein."}), 401
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        u = current_user()
        if not u or not u["is_admin"]:
            return jsonify({"error": "Sirf Admin access kar sakta hai."}), 403
        return fn(*args, **kwargs)
    return wrapper


def make_unique_slug(name):
    base = re.sub(r"[^a-z0-9-]+", "-", (name or "site").lower()).strip("-")[:40]
    if not base:
        base = "site"
    slug = base
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM hosted_files WHERE slug = ?", (slug,)).fetchone()
        if exists:
            slug = f"{base}-{uuid.uuid4().hex[:4]}"
    return slug


def get_base_url():
    env_url = os.environ.get("BASE_URL", "").strip().rstrip("/")
    if env_url:
        return env_url
    return request.host_url.rstrip("/")


INDEX_HTML = r'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>HTML Host Pro — Instant Web Hosting</title>
  <style>
    :root {
      --bg: #070b14;
      --surface: #0f172a;
      --card: #162033;
      --border: #26354d;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-2: #6366f1;
      --success: #22c55e;
      --danger: #ef4444;
      --gold: #facc15;
    }
    * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif; }
    body {
      margin: 0;
      background: radial-gradient(circle at top right, #132245 0%, var(--bg) 55%);
      color: var(--text);
      min-height: 100vh;
    }
    .container { max-width: 1040px; margin: 0 auto; padding: 18px; }
    .topbar {
      display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
      background: rgba(15, 23, 42, 0.85); border: 1px solid var(--border);
      border-radius: 16px; padding: 14px 18px; margin-bottom: 18px; backdrop-filter: blur(8px);
    }
    .brand { font-size: 20px; font-weight: 800; letter-spacing: -0.02em; }
    .brand span { color: var(--accent); }
    .topbar-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .pill {
      background: rgba(56, 189, 248, 0.14); color: var(--accent);
      border: 1px solid rgba(56, 189, 248, 0.3); padding: 6px 12px;
      border-radius: 999px; font-size: 13px; font-weight: 700;
    }
    .pill.gold { background: rgba(250, 204, 21, 0.14); color: var(--gold); border-color: rgba(250, 204, 21, 0.3); }
    .btn {
      border: none; border-radius: 10px; padding: 10px 16px; font-weight: 700; font-size: 14px;
      cursor: pointer; background: linear-gradient(135deg, var(--accent), var(--accent-2)); color: #fff;
      transition: transform 0.1s ease, opacity 0.15s ease;
    }
    .btn:active { transform: scale(0.97); }
    .btn-ghost { background: #1e293b; color: var(--text); border: 1px solid var(--border); }
    .btn-danger { background: rgba(239, 68, 68, 0.18); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.35); }
    .btn-sm { padding: 7px 12px; font-size: 12px; border-radius: 8px; }
    .tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 18px; }
    .tab {
      background: var(--surface); border: 1px solid var(--border); color: var(--muted);
      padding: 10px 16px; border-radius: 12px; font-weight: 700; font-size: 14px; cursor: pointer;
    }
    .tab.active { background: var(--accent); color: #06101e; border-color: var(--accent); }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
    .card {
      background: var(--card); border: 1px solid var(--border); border-radius: 16px;
      padding: 18px; margin-bottom: 16px;
    }
    h2 { margin: 0 0 12px; font-size: 18px; }
    h3 { margin: 0 0 10px; font-size: 15px; color: var(--accent); }
    label { display: block; font-size: 13px; color: var(--muted); margin-bottom: 6px; }
    input, textarea {
      width: 100%; padding: 11px 12px; border-radius: 10px;
      border: 1px solid var(--border); background: var(--bg); color: var(--text);
      margin-bottom: 12px; font-size: 14px; outline: none;
    }
    input:focus, textarea:focus { border-color: var(--accent); }
    .toast {
      position: fixed; bottom: 20px; right: 20px; background: var(--surface);
      border: 1px solid var(--accent); color: var(--text); padding: 12px 18px;
      border-radius: 12px; font-size: 14px; font-weight: 600; box-shadow: 0 10px 30px rgba(0,0,0,0.45);
      display: none; z-index: 99; max-width: 340px;
    }
    .toast.err { border-color: var(--danger); color: #fecaca; }
    .toast.ok { border-color: var(--success); color: #bbf7d0; }
    .item-row {
      display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
      background: var(--bg); border: 1px solid var(--border); border-radius: 12px;
      padding: 12px; margin-bottom: 10px;
    }
    .item-meta { min-width: 0; flex: 1; }
    .item-title { font-weight: 700; font-size: 14px; }
    .item-sub { font-size: 12px; color: var(--muted); margin-top: 3px; word-break: break-all; }
    .item-sub a { color: var(--accent); text-decoration: none; }
    .channel-bar {
      display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 16px;
    }
    .channel-chip {
      display: inline-flex; align-items: center; gap: 6px; text-decoration: none;
      background: rgba(99, 102, 241, 0.16); color: #c7d2fe; border: 1px solid rgba(99, 102, 241, 0.35);
      padding: 7px 12px; border-radius: 999px; font-size: 13px; font-weight: 600;
    }
    .stats-row {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; margin-bottom: 16px;
    }
    .stat-box {
      background: var(--bg); border: 1px solid var(--border); border-radius: 12px; padding: 14px;
    }
    .stat-num { font-size: 24px; font-weight: 800; color: var(--accent); }
    .stat-lbl { font-size: 12px; color: var(--muted); margin-top: 4px; }
    .hidden { display: none !important; }
    .auth-wrap { max-width: 440px; margin: 40px auto; }
  </style>
</head>
<body>
  <div class="container">
    <div class="topbar">
      <div class="brand">🌐 HTML <span>Host Pro</span></div>
      <div class="topbar-right" id="topbarRight"></div>
    </div>

    <div id="channelsBar" class="channel-bar hidden"></div>

    <!-- AUTH VIEW -->
    <div id="authView" class="auth-wrap hidden">
      <div class="card">
        <div class="tabs" style="margin-bottom:14px;">
          <button class="tab active" id="authLoginTab" type="button" onclick="switchAuth('login')">Login</button>
          <button class="tab" id="authRegTab" type="button" onclick="switchAuth('register')">Register</button>
        </div>
        <div id="loginBox">
          <h2>Welcome Back</h2>
          <label>Username</label>
          <input id="loginUser" type="text" placeholder="Apna username" />
          <label>Password</label>
          <input id="loginPass" type="password" placeholder="Password" />
          <button class="btn" style="width:100%;" type="button" onclick="doLogin()">Login Karein</button>
        </div>
        <div id="regBox" class="hidden">
          <h2>Naya Account Banayein</h2>
          <label>Username</label>
          <input id="regUser" type="text" placeholder="e.g. rohit123" />
          <label>Password</label>
          <input id="regPass" type="password" placeholder="Min 4 characters" />
          <label>Referral Code (Optional)</label>
          <input id="regRef" type="text" placeholder="Friend ka referral code" />
          <button class="btn" style="width:100%;" type="button" onclick="doRegister()">Create Account</button>
        </div>
      </div>
    </div>

    <!-- APP VIEW -->
    <div id="appView" class="hidden">
      <div class="tabs" id="mainTabs">
        <button class="tab active" data-tab="host" type="button" onclick="showTab('host')">🌐 Host HTML</button>
        <button class="tab" data-tab="files" type="button" onclick="showTab('files')">🗑️ My Files</button>
        <button class="tab" data-tab="refer" type="button" onclick="showTab('refer')">🎁 Refer & Earn</button>
        <button class="tab" data-tab="money" type="button" onclick="showTab('money')">💰 Add Money</button>
        <button class="tab hidden" id="adminTabBtn" data-tab="admin" type="button" onclick="showTab('admin')">👑 Admin Panel</button>
      </div>

      <!-- HOST TAB -->
      <div id="tab-host" class="card">
        <h2>🚀 Host New HTML Page</h2>
        <p style="font-size:13px;color:var(--muted);margin-top:0;" id="hostCostHint"></p>
        <label>Site Name</label>
        <input id="siteName" type="text" placeholder="e.g. my-portfolio" />
        <label>Upload .html File</label>
        <input id="htmlFile" type="file" accept=".html,.htm" />
        <label>Ya HTML Code Paste Karein</label>
        <textarea id="htmlCode" rows="6" placeholder="<h1>Hello World</h1>"></textarea>
        <button class="btn" type="button" id="hostBtn" onclick="hostSite()">🌐 Host Now & Get Link</button>
        <div id="lastHostedBox" class="hidden" style="margin-top:16px;"></div>
      </div>

      <!-- MY FILES TAB -->
      <div id="tab-files" class="card hidden">
        <h2>📂 Meri Hosted Files</h2>
        <div id="myFilesList"></div>
      </div>

      <!-- REFER TAB -->
      <div id="tab-refer" class="card hidden">
        <h2>🎁 Refer & Earn</h2>
        <p style="font-size:14px;color:var(--muted);" id="refDesc"></p>
        <div class="stats-row">
          <div class="stat-box">
            <div class="stat-num" id="refCount">0</div>
            <div class="stat-lbl">Total Referrals</div>
          </div>
          <div class="stat-box">
            <div class="stat-num" id="refCodeVal">—</div>
            <div class="stat-lbl">Aapka Ref Code</div>
          </div>
        </div>
        <label>Aapka Referral Link</label>
        <div style="display:flex;gap:8px;">
          <input id="refLinkInput" type="text" readonly style="margin:0;" />
          <button class="btn btn-sm" type="button" onclick="copyText(document.getElementById('refLinkInput').value)">Copy</button>
        </div>
      </div>

      <!-- ADD MONEY TAB -->
      <div id="tab-money" class="card hidden">
        <h2>💰 Add Money</h2>
        <p style="font-size:14px;color:var(--muted);">
          Balance add karwane ke liye Admin se Telegram par contact karein aur apna <b>User ID / Username</b> bhejein.
        </p>
        <div class="stats-row">
          <div class="stat-box">
            <div class="stat-num" id="myBalanceBig">0</div>
            <div class="stat-lbl">Current Balance</div>
          </div>
          <div class="stat-box">
            <div class="stat-num" id="myUserIdBig">#0</div>
            <div class="stat-lbl">Aapka User ID</div>
          </div>
        </div>
        <a class="btn" style="display:inline-block;text-decoration:none;" href="https://t.me/{{ admin_username }}" target="_blank">
          💬 Contact Admin (@{{ admin_username }})
        </a>
      </div>

      <!-- ADMIN TAB -->
      <div id="tab-admin" class="hidden">
        <div class="grid">
          <div class="card">
            <h3>⚙️ Pricing & Referral Settings</h3>
            <label>Referral Reward (per user)</label>
            <input id="admRefReward" type="number" min="0" />
            <label>User Host Cost (per site)</label>
            <input id="admHostCost" type="number" min="0" />
            <button class="btn" type="button" onclick="admSaveSettings()">Save Settings</button>
          </div>
          <div class="card">
            <h3>💵 Add Money to User</h3>
            <label>User ID ya Username</label>
            <input id="admMoneyTarget" type="text" placeholder="e.g. 2 ya rohit123" />
            <label>Amount (+/-)</label>
            <input id="admMoneyAmt" type="number" placeholder="e.g. 50" />
            <button class="btn" type="button" onclick="admAddMoney()">Add Balance</button>
          </div>
        </div>

        <div class="card">
          <h3>📢 Manage Channels</h3>
          <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:start;">
            <input id="admChName" type="text" placeholder="Channel Name" style="margin:0;" />
            <input id="admChUrl" type="text" placeholder="https://t.me/..." style="margin:0;" />
            <button class="btn" type="button" onclick="admAddChannel()">Add</button>
          </div>
          <div id="admChannelsList" style="margin-top:12px;"></div>
        </div>

        <div class="card">
          <h3>📂 All Hosted Files</h3>
          <div id="admFilesList"></div>
        </div>

        <div class="card">
          <h3>👥 All Users</h3>
          <div id="admUsersList"></div>
        </div>
      </div>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    let STATE = null;

    function toast(msg, isErr = false) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.className = "toast " + (isErr ? "err" : "ok");
      el.style.display = "block";
      setTimeout(() => { el.style.display = "none"; }, 3200);
    }

    function copyText(txt) {
      if (navigator.clipboard) {
        navigator.clipboard.writeText(txt).then(() => toast("Link copied!")).catch(() => fallbackCopy(txt));
      } else {
        fallbackCopy(txt);
      }
    }

    function fallbackCopy(txt) {
      const ta = document.createElement("textarea");
      ta.value = txt;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      toast("Copied!");
    }

    function switchAuth(mode) {
      document.getElementById("authLoginTab").classList.toggle("active", mode === "login");
      document.getElementById("authRegTab").classList.toggle("active", mode === "register");
      document.getElementById("loginBox").classList.toggle("hidden", mode !== "login");
      document.getElementById("regBox").classList.toggle("hidden", mode !== "register");
    }

    function showTab(name) {
      document.querySelectorAll("#mainTabs .tab").forEach(b => {
        b.classList.toggle("active", b.dataset.tab === name);
      });
      ["host", "files", "refer", "money", "admin"].forEach(t => {
        document.getElementById("tab-" + t).classList.toggle("hidden", t !== name);
      });
      if (name === "admin") loadAdmin();
    }

    async function loadMe() {
      const res = await fetch("/api/me");
      const data = await res.json();
      STATE = data;

      const chBar = document.getElementById("channelsBar");
      if (data.channels && data.channels.length) {
        chBar.classList.remove("hidden");
        chBar.innerHTML = data.channels.map(c =>
          `<a class="channel-chip" href="${c.url}" target="_blank">📢 ${c.name}</a>`
        ).join("");
      } else {
        chBar.classList.add("hidden");
      }

      const topRight = document.getElementById("topbarRight");
      if (!data.logged_in) {
        document.getElementById("authView").classList.remove("hidden");
        document.getElementById("appView").classList.add("hidden");
        topRight.innerHTML = `<span class="pill">Per Host: ₹${data.host_cost}</span>`;
        const refParam = new URLSearchParams(location.search).get("ref");
        if (refParam) {
          switchAuth("register");
          document.getElementById("regRef").value = refParam;
        }
        return;
      }

      document.getElementById("authView").classList.add("hidden");
      document.getElementById("appView").classList.remove("hidden");

      const u = data.user;
      topRight.innerHTML = `
        <span class="pill gold">${u.is_admin ? "👑 Admin (Unlimited)" : "💰 ₹" + u.balance}</span>
        <span class="pill">${u.username}</span>
        <button class="btn btn-ghost btn-sm" type="button" onclick="doLogout()">Logout</button>
      `;
      document.getElementById("adminTabBtn").classList.toggle("hidden", !u.is_admin);
      document.getElementById("hostCostHint").textContent = u.is_admin
        ? "Admin Mode: Aap unlimited free HTML pages host kar sakte hain."
        : `Ek HTML page host karne ka charge: ₹${data.host_cost}`;

      document.getElementById("refDesc").textContent =
        `Apne doston ko invite karein aur har ek signup par ₹${data.ref_reward} kamaayein!`;
      document.getElementById("refCount").textContent = u.referral_count;
      document.getElementById("refCodeVal").textContent = u.ref_code;
      document.getElementById("refLinkInput").value = u.ref_link;
      document.getElementById("myBalanceBig").textContent = u.is_admin ? "Unlimited" : "₹" + u.balance;
      document.getElementById("myUserIdBig").textContent = "#" + u.id;

      const list = document.getElementById("myFilesList");
      if (!data.files.length) {
        list.innerHTML = `<p style="color:var(--muted);font-size:14px;">Abhi tak koi file host nahi ki gayi.</p>`;
      } else {
        list.innerHTML = data.files.map(f => `
          <div class="item-row">
            <div class="item-meta">
              <div class="item-title">${f.display_name}</div>
              <div class="item-sub"><a href="${f.url}" target="_blank">${f.url}</a> • ${f.created_at}</div>
            </div>
            <div style="display:flex;gap:6px;">
              <button class="btn btn-ghost btn-sm" type="button" onclick="copyText('${f.url}')">Copy</button>
              <button class="btn btn-danger btn-sm" type="button" onclick="deleteFile(${f.id})">Delete</button>
            </div>
          </div>
        `).join("");
      }
    }

    async function doLogin() {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: document.getElementById("loginUser").value,
          password: document.getElementById("loginPass").value
        })
      });
      const data = await res.json();
      if (!res.ok) return toast(data.error || "Login failed", true);
      toast("Login ho gaya!");
      loadMe();
    }

    async function doRegister() {
      const res = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: document.getElementById("regUser").value,
          password: document.getElementById("regPass").value,
          ref_code: document.getElementById("regRef").value
        })
      });
      const data = await res.json();
      if (!res.ok) return toast(data.error || "Register failed", true);
      toast("Account ban gaya!");
      loadMe();
    }

    async function doLogout() {
      await fetch("/api/auth/logout", { method: "POST" });
      showTab("host");
      loadMe();
    }

    async function hostSite() {
      const name = document.getElementById("siteName").value.trim();
      const fileInput = document.getElementById("htmlFile");
      const code = document.getElementById("htmlCode").value.trim();
      if (!name) return toast("Site ka naam daalein!", true);
      if (!fileInput.files.length && !code) return toast("HTML file ya code daalein!", true);

      const form = new FormData();
      form.append("name", name);
      if (fileInput.files.length) form.append("file", fileInput.files[0]);
      if (code) form.append("html_code", code);

      const btn = document.getElementById("hostBtn");
      btn.disabled = true;
      btn.textContent = "Hosting...";
      const res = await fetch("/api/host", { method: "POST", body: form });
      const data = await res.json();
      btn.disabled = false;
      btn.textContent = "🌐 Host Now & Get Link";

      if (!res.ok) return toast(data.error || "Hosting failed", true);
      toast("Site live ho gayi!");
      document.getElementById("siteName").value = "";
      document.getElementById("htmlFile").value = "";
      document.getElementById("htmlCode").value = "";
      const box = document.getElementById("lastHostedBox");
      box.classList.remove("hidden");
      box.innerHTML = `
        <div class="item-row" style="border-color:var(--success);">
          <div class="item-meta">
            <div class="item-title">✅ Live Link Ready!</div>
            <div class="item-sub"><a href="${data.url}" target="_blank">${data.url}</a></div>
          </div>
          <button class="btn btn-sm" type="button" onclick="copyText('${data.url}')">Copy Link</button>
        </div>
      `;
      loadMe();
    }

    async function deleteFile(id) {
      const res = await fetch(`/api/files/${id}/delete`, { method: "POST" });
      if (!res.ok) return toast("Delete failed", true);
      toast("File delete ho gayi.");
      loadMe();
      if (STATE && STATE.user && STATE.user.is_admin) loadAdmin();
    }

    async function loadAdmin() {
      const res = await fetch("/api/admin/overview");
      if (!res.ok) return;
      const d = await res.json();
      document.getElementById("admRefReward").value = d.ref_reward;
      document.getElementById("admHostCost").value = d.host_cost;

      document.getElementById("admChannelsList").innerHTML = d.channels.length
        ? d.channels.map(c => `
          <div class="item-row">
            <div class="item-meta">
              <div class="item-title">${c.name}</div>
              <div class="item-sub"><a href="${c.url}" target="_blank">${c.url}</a></div>
            </div>
            <button class="btn btn-danger btn-sm" type="button" onclick="admDelChannel(${c.id})">Remove</button>
          </div>
        `).join("")
        : `<p style="color:var(--muted);font-size:13px;">Koi channel add nahi hai.</p>`;

      document.getElementById("admFilesList").innerHTML = d.files.length
        ? d.files.map(f => `
          <div class="item-row">
            <div class="item-meta">
              <div class="item-title">${f.display_name} (${f.original_filename || "code"})</div>
              <div class="item-sub">User: ${f.username || "?"} (#${f.user_id}) • ${f.created_at}<br><a href="${f.url}" target="_blank">${f.url}</a></div>
            </div>
            <button class="btn btn-danger btn-sm" type="button" onclick="deleteFile(${f.id})">Delete</button>
          </div>
        `).join("")
        : `<p style="color:var(--muted);font-size:13px;">Koi file host nahi hui.</p>`;

      document.getElementById("admUsersList").innerHTML = d.users.map(u => `
        <div class="item-row">
          <div class="item-meta">
            <div class="item-title">${u.username} ${u.is_admin ? "👑" : ""} (#${u.id})</div>
            <div class="item-sub">Balance: ₹${u.balance} • Refs: ${u.referral_count} • Joined: ${u.created_at}</div>
          </div>
        </div>
      `).join("");
    }

    async function admSaveSettings() {
      const res = await fetch("/api/admin/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ref_reward: Number(document.getElementById("admRefReward").value),
          host_cost: Number(document.getElementById("admHostCost").value)
        })
      });
      if (!res.ok) return toast("Settings save nahi hui", true);
      toast("Settings update ho gayi!");
      loadMe();
    }

    async function admAddMoney() {
      const res = await fetch("/api/admin/add-money", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target: document.getElementById("admMoneyTarget").value,
          amount: Number(document.getElementById("admMoneyAmt").value)
        })
      });
      const data = await res.json();
      if (!res.ok) return toast(data.error || "Error", true);
      toast(`${data.username} ke account mein balance update ho gaya!`);
      document.getElementById("admMoneyTarget").value = "";
      document.getElementById("admMoneyAmt").value = "";
      loadAdmin();
    }

    async function admAddChannel() {
      const res = await fetch("/api/admin/channels", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: document.getElementById("admChName").value,
          url: document.getElementById("admChUrl").value
        })
      });
      const data = await res.json();
      if (!res.ok) return toast(data.error || "Error", true);
      toast("Channel add ho gaya!");
      document.getElementById("admChName").value = "";
      document.getElementById("admChUrl").value = "";
      loadMe();
      loadAdmin();
    }

    async function admDelChannel(id) {
      await fetch(`/api/admin/channels/${id}/delete`, { method: "POST" });
      toast("Channel removed!");
      loadMe();
      loadAdmin();
    }

    loadMe();
  </script>
</body>
</html>
'''

# ================= PAGES =================
@app.route("/")
def index():
    return render_template_string(INDEX_HTML, admin_username=ADMIN_USERNAME)


@app.route("/site/<slug>")
def serve_site(slug):
    if not re.match(r"^[a-z0-9-]+$", slug):
        abort(404)
    filename = f"{slug}.html"
    filepath = os.path.join(UPLOAD_DIR, filename)
    if not os.path.exists(filepath):
        abort(404)
    return send_from_directory(UPLOAD_DIR, filename, mimetype="text/html")


# ================= AUTH API =================
@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    ref_code_used = (data.get("ref_code") or "").strip().upper()

    if len(username) < 3 or not re.match(r"^[a-zA-Z0-9_]+$", username):
        return jsonify({"error": "Username kam se kam 3 letters/numbers ka hona chahiye (bina space)."}), 400
    if len(password) < 4:
        return jsonify({"error": "Password kam se kam 4 characters ka hona chahiye."}), 400

    with get_conn() as conn:
        exists = conn.execute("SELECT id FROM users WHERE LOWER(username) = LOWER(?)", (username,)).fetchone()
        if exists:
            return jsonify({"error": "Ye username pehle se liya ja chuka hai."}), 400

        referred_by = None
        if ref_code_used:
            ref_user = conn.execute(
                "SELECT id FROM users WHERE UPPER(ref_code) = ?", (ref_code_used,)
            ).fetchone()
            if ref_user:
                referred_by = ref_user["id"]
                reward = int(get_setting("ref_reward", str(DEFAULT_REF_REWARD)))
                conn.execute(
                    "UPDATE users SET balance = balance + ?, referral_count = referral_count + 1 WHERE id = ?",
                    (reward, referred_by),
                )

        new_ref_code = username[:4].upper() + "-" + secrets.token_hex(2).upper()
        cur = conn.execute(
            """
            INSERT INTO users (username, password_hash, is_admin, balance, ref_code, referred_by, created_at)
            VALUES (?, ?, 0, 0, ?, ?, ?)
            """,
            (
                username,
                generate_password_hash(password),
                new_ref_code,
                referred_by,
                datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
            ),
        )
        conn.commit()
        session["user_id"] = cur.lastrowid

    return jsonify({"success": True})


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    with get_conn() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE LOWER(username) = LOWER(?)", (username,)
        ).fetchone()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Username ya password galat hai."}), 401

    session["user_id"] = user["id"]
    return jsonify({"success": True})


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"success": True})


# ================= USER API =================
@app.route("/api/me")
def api_me():
    host_cost = int(get_setting("host_cost", str(HOST_COST)))
    ref_reward = int(get_setting("ref_reward", str(DEFAULT_REF_REWARD)))
    with get_conn() as conn:
        channels = [dict(c) for c in conn.execute("SELECT id, name, url FROM channels ORDER BY id DESC").fetchall()]

    u = current_user()
    if not u:
        return jsonify({
            "logged_in": False,
            "host_cost": host_cost,
            "ref_reward": ref_reward,
            "admin_username": ADMIN_USERNAME,
            "channels": channels,
        })

    base_url = get_base_url()
    with get_conn() as conn:
        files = [
            {
                **dict(f),
                "url": f"{base_url}/site/{f['slug']}",
            }
            for f in conn.execute(
                "SELECT id, slug, display_name, original_filename, created_at FROM hosted_files WHERE user_id = ? ORDER BY id DESC",
                (u["id"],),
            ).fetchall()
        ]

    return jsonify({
        "logged_in": True,
        "user": {
            "id": u["id"],
            "username": u["username"],
            "is_admin": bool(u["is_admin"]),
            "balance": u["balance"],
            "ref_code": u["ref_code"],
            "referral_count": u["referral_count"],
            "ref_link": f"{base_url}/?ref={u['ref_code']}",
        },
        "host_cost": host_cost,
        "ref_reward": ref_reward,
        "admin_username": ADMIN_USERNAME,
        "channels": channels,
        "files": files,
    })


@app.route("/api/host", methods=["POST"])
@login_required
def api_host():
    u = current_user()
    host_cost = int(get_setting("host_cost", str(HOST_COST)))

    if not u["is_admin"] and u["balance"] < host_cost:
        return jsonify({"error": f"Balance kam hai! Host karne ke liye ₹{host_cost} chahiye."}), 400

    site_name = (request.form.get("name") or "").strip()
    if not site_name:
        return jsonify({"error": "Site ka naam daalna zaroori hai."}), 400

    html_file = request.files.get("file")
    html_code = (request.form.get("html_code") or "").strip()

    if html_file and html_file.filename:
        if not html_file.filename.lower().endswith((".html", ".htm")):
            return jsonify({"error": "Sirf .html ya .htm file allowed hai."}), 400
        html_bytes = html_file.read()
        orig_name = html_file.filename
    elif html_code:
        html_bytes = html_code.encode("utf-8")
        orig_name = f"{site_name}.html"
    else:
        return jsonify({"error": "HTML file select karein ya code paste karein."}), 400

    if len(html_bytes) > MAX_FILE_SIZE:
        return jsonify({"error": "File 5 MB se chhoti honi chahiye."}), 400

    slug = make_unique_slug(site_name)
    filepath = os.path.join(UPLOAD_DIR, f"{slug}.html")
    with open(filepath, "wb") as f:
        f.write(html_bytes)

    with get_conn() as conn:
        if not u["is_admin"]:
            conn.execute("UPDATE users SET balance = balance - ? WHERE id = ?", (host_cost, u["id"]))
        conn.execute(
            """
            INSERT INTO hosted_files (slug, user_id, display_name, original_filename, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (slug, u["id"], site_name, orig_name, datetime.utcnow().strftime("%Y-%m-%d %H:%M")),
        )
        conn.commit()

    live_url = f"{get_base_url()}/site/{slug}"
    return jsonify({"success": True, "slug": slug, "url": live_url})


@app.route("/api/files/<int:file_id>/delete", methods=["POST"])
@login_required
def api_delete_file(file_id):
    u = current_user()
    with get_conn() as conn:
        if u["is_admin"]:
            row = conn.execute("SELECT * FROM hosted_files WHERE id = ?", (file_id,)).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM hosted_files WHERE id = ? AND user_id = ?",
                (file_id, u["id"]),
            ).fetchone()
        if not row:
            return jsonify({"error": "File nahi mili."}), 404
        filepath = os.path.join(UPLOAD_DIR, f"{row['slug']}.html")
        if os.path.exists(filepath):
            os.remove(filepath)
        conn.execute("DELETE FROM hosted_files WHERE id = ?", (file_id,))
        conn.commit()
    return jsonify({"success": True})


# ================= ADMIN API =================
@app.route("/api/admin/overview")
@admin_required
def api_admin_overview():
    base_url = get_base_url()
    with get_conn() as conn:
        users = [
            dict(r)
            for r in conn.execute(
                "SELECT id, username, is_admin, balance, ref_code, referral_count, created_at FROM users ORDER BY id DESC"
            ).fetchall()
        ]
        files = [
            {
                **dict(f),
                "url": f"{base_url}/site/{f['slug']}",
            }
            for f in conn.execute(
                """
                SELECT h.id, h.slug, h.display_name, h.original_filename, h.created_at, h.user_id, u.username
                FROM hosted_files h
                LEFT JOIN users u ON h.user_id = u.id
                ORDER BY h.id DESC
                """
            ).fetchall()
        ]
        channels = [dict(c) for c in conn.execute("SELECT id, name, url FROM channels ORDER BY id DESC").fetchall()]

    return jsonify({
        "users": users,
        "files": files,
        "channels": channels,
        "host_cost": int(get_setting("host_cost", str(HOST_COST))),
        "ref_reward": int(get_setting("ref_reward", str(DEFAULT_REF_REWARD))),
    })


@app.route("/api/admin/settings", methods=["POST"])
@admin_required
def api_admin_settings():
    data = request.get_json(silent=True) or {}
    if "ref_reward" in data:
        val = int(data["ref_reward"])
        if val < 0:
            return jsonify({"error": "Invalid referral reward."}), 400
        set_setting("ref_reward", val)
    if "host_cost" in data:
        val = int(data["host_cost"])
        if val < 0:
            return jsonify({"error": "Invalid host cost."}), 400
        set_setting("host_cost", val)
    return jsonify({"success": True})


@app.route("/api/admin/add-money", methods=["POST"])
@admin_required
def api_admin_add_money():
    data = request.get_json(silent=True) or {}
    target = str(data.get("target") or "").strip()
    try:
        amount = int(data.get("amount"))
    except (TypeError, ValueError):
        return jsonify({"error": "Sahi amount daalein."}), 400

    with get_conn() as conn:
        if target.isdigit():
            user = conn.execute("SELECT * FROM users WHERE id = ?", (int(target),)).fetchone()
        else:
            user = conn.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(?)", (target,)).fetchone()
        if not user:
            return jsonify({"error": "User nahi mila."}), 404
        conn.execute("UPDATE users SET balance = balance + ? WHERE id = ?", (amount, user["id"]))
        conn.commit()
    return jsonify({"success": True, "username": user["username"]})


@app.route("/api/admin/channels", methods=["POST"])
@admin_required
def api_admin_add_channel():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    url = (data.get("url") or "").strip()
    if not name or not url.startswith(("https://", "http://")):
        return jsonify({"error": "Channel ka naam aur valid https:// link daalein."}), 400
    with get_conn() as conn:
        conn.execute("INSERT INTO channels (name, url) VALUES (?, ?)", (name, url))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/admin/channels/<int:ch_id>/delete", methods=["POST"])
@admin_required
def api_admin_del_channel(ch_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM channels WHERE id = ?", (ch_id,))
        conn.commit()
    return jsonify({"success": True})


init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

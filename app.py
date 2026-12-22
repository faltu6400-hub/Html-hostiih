import os
import re
import json
import hmac
import uuid
import time
import hashlib
import random
import sqlite3
import threading
from datetime import datetime
from functools import wraps
from urllib.parse import parse_qsl

import requests
from flask import Flask, request, jsonify, render_template_string, send_from_directory, session, abort
from dotenv import load_dotenv

load_dotenv()

# ================= CONFIG =================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
SECRET_KEY = os.environ.get("SECRET_KEY", "html-host-vip-miniapp-secret-change-me")
SUPPORT_USERNAME = os.environ.get("SUPPORT_USERNAME", "xenonask9").lstrip("@")
DEFAULT_ADMIN_ID = os.environ.get("ADMIN_ID", "6192397919").strip()
ADMIN_IDS = {int(x.strip()) for x in DEFAULT_ADMIN_ID.split(",") if x.strip().isdigit()}
if not ADMIN_IDS:
    ADMIN_IDS = {6192397919}

DEFAULT_HOST_COST = float(os.environ.get("HOST_COST", "10"))
DEFAULT_LOGIN_BONUS = float(os.environ.get("DEFAULT_LOGIN_BONUS", "10"))
DEFAULT_REFER_BONUS = float(os.environ.get("REFER_BONUS", "5.5"))
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

UPLOAD_DIR = os.path.abspath("hosted_pages")
DB_PATH = os.path.abspath("website_data.db")
os.makedirs(UPLOAD_DIR, exist_ok=True)

WEBHOOK_SECRET = hashlib.sha256((BOT_TOKEN + SECRET_KEY).encode("utf-8")).hexdigest()[:24]
BOT_USERNAME_CACHE = {"value": os.environ.get("BOT_USERNAME", "").lstrip("@")}

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_SIZE


# ================= HELPERS =================
def fmt_money(val):
    try:
        v = round(float(val), 2)
    except (TypeError, ValueError):
        return "0"
    if v == int(v):
        return str(int(v))
    return f"{v:.2f}".rstrip("0").rstrip(".")


def get_base_url():
    for k in ("BASE_URL", "RENDER_EXTERNAL_URL"):
        v = os.environ.get(k, "").strip().rstrip("/")
        if v:
            return v
    try:
        url = request.host_url.rstrip("/")
        if url.startswith("http://") and "onrender.com" in url:
            url = "https://" + url[len("http://"):]
        return url
    except RuntimeError:
        return ""


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def gen_unique_public_id(conn):
    for _ in range(60):
        pid = str(random.randint(100000, 999999))
        if not conn.execute("SELECT 1 FROM users WHERE public_id = ?", (pid,)).fetchone():
            return pid
    return str(random.randint(1000000, 9999999))


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id INTEGER UNIQUE,
                public_id TEXT UNIQUE,
                username TEXT,
                display_name TEXT,
                is_admin INTEGER DEFAULT 0,
                is_banned INTEGER DEFAULT 0,
                balance REAL DEFAULT 0,
                referred_by INTEGER,
                refer_count INTEGER DEFAULT 0,
                refer_earned REAL DEFAULT 0,
                theme TEXT DEFAULT 'cyber',
                avatar TEXT DEFAULT '',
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
                views INTEGER DEFAULT 0,
                created_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS cloned_bots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_user_id INTEGER,
                owner_tg_id INTEGER,
                admin_tg_id INTEGER NOT NULL,
                bot_token TEXT UNIQUE NOT NULL,
                bot_username TEXT,
                webhook_secret TEXT UNIQUE NOT NULL,
                is_active INTEGER DEFAULT 1,
                refer_bonus REAL DEFAULT 5.5,
                host_cost REAL DEFAULT 10,
                login_bonus REAL DEFAULT 10,
                notice TEXT DEFAULT '',
                created_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS bot_members (
                bot_id INTEGER NOT NULL,
                tg_id INTEGER NOT NULL,
                PRIMARY KEY (bot_id, tg_id)
            )
        """)
        conn.execute("CREATE TABLE IF NOT EXISTS channels (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, url TEXT NOT NULL, chat_id TEXT DEFAULT '')")
        conn.execute("CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, amount REAL NOT NULL, note TEXT, created_at TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS chat_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, message TEXT NOT NULL, created_at TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS promo_codes (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL, amount REAL NOT NULL, max_uses INTEGER DEFAULT 50, used_count INTEGER DEFAULT 0)")
        conn.execute("CREATE TABLE IF NOT EXISTS promo_claims (promo_id INTEGER, user_id INTEGER, PRIMARY KEY(promo_id, user_id))")
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS bot_states (tg_id INTEGER PRIMARY KEY, state TEXT, data TEXT)")

        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('login_bonus', ?)", (str(DEFAULT_LOGIN_BONUS),))
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('host_cost', ?)", (str(DEFAULT_HOST_COST),))
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('refer_bonus', ?)", (str(DEFAULT_REFER_BONUS),))
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('notice', '')")
        conn.commit()


def get_setting(key, default=""):
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key, value):
    with get_conn() as conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
        conn.commit()


def log_tx(conn, user_id, amount, note):
    conn.execute(
        "INSERT INTO transactions (user_id, amount, note, created_at) VALUES (?, ?, ?, ?)",
        (user_id, round(float(amount), 2), note, datetime.utcnow().strftime("%Y-%m-%d %H:%M")),
    )


def set_bot_state(tg_id, state="", data=None):
    with get_conn() as conn:
        if not state:
            conn.execute("DELETE FROM bot_states WHERE tg_id = ?", (tg_id,))
        else:
            conn.execute(
                "INSERT OR REPLACE INTO bot_states (tg_id, state, data) VALUES (?, ?, ?)",
                (tg_id, state, json.dumps(data or {})),
            )
        conn.commit()


def get_bot_state(tg_id):
    with get_conn() as conn:
        row = conn.execute("SELECT state, data FROM bot_states WHERE tg_id = ?", (tg_id,)).fetchone()
    if not row:
        return "", {}
    try:
        return row["state"] or "", json.loads(row["data"] or "{}")
    except Exception:
        return row["state"] or "", {}


def record_bot_member(bot_id, tg_id):
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO bot_members (bot_id, tg_id) VALUES (?, ?)", (int(bot_id), int(tg_id)))
        conn.commit()


def make_unique_slug(name):
    base = re.sub(r"[^a-z0-9-]+", "-", (name or "site").lower()).strip("-")[:40] or "site"
    slug = base
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM hosted_files WHERE slug = ?", (slug,)).fetchone():
            slug = f"{base}-{uuid.uuid4().hex[:4]}"
    return slug


def extract_chat_id_from_url(url, explicit=""):
    if explicit:
        return explicit.strip()
    m = re.search(r"t\.me/([a-zA-Z0-9_]+)", url or "")
    if m and m.group(1) not in ("joinchat", "share", "s"):
        return "@" + m.group(1)
    return ""


def get_bot_ctx_main():
    return {
        "id": 0,
        "token": BOT_TOKEN,
        "username": get_bot_username(),
        "admin_ids": ADMIN_IDS,
        "is_clone": False,
        "refer_bonus": float(get_setting("refer_bonus", str(DEFAULT_REFER_BONUS))),
        "host_cost": float(get_setting("host_cost", str(DEFAULT_HOST_COST))),
        "login_bonus": float(get_setting("login_bonus", str(DEFAULT_LOGIN_BONUS))),
        "notice": get_setting("notice", ""),
    }


def get_bot_ctx_clone(row):
    return {
        "id": row["id"],
        "token": row["bot_token"],
        "username": row["bot_username"] or "",
        "admin_ids": {int(row["admin_tg_id"])} | ADMIN_IDS,
        "owner_admin_id": int(row["admin_tg_id"]),
        "is_clone": True,
        "refer_bonus": float(row["refer_bonus"]),
        "host_cost": float(row["host_cost"]),
        "login_bonus": float(row["login_bonus"]),
        "notice": row["notice"] or "",
    }


# ================= TELEGRAM BOT API =================
def tg_api(method, payload=None, files=None, timeout=15, token=None):
    tk = (token or BOT_TOKEN).strip()
    if not tk:
        return {"ok": False, "description": "BOT_TOKEN not set"}
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{tk}/{method}",
            json=payload if files is None else None,
            data=payload if files is not None else None,
            files=files,
            timeout=timeout,
        )
        return r.json()
    except Exception as e:
        return {"ok": False, "description": str(e)}


def get_bot_username():
    if BOT_USERNAME_CACHE["value"]:
        return BOT_USERNAME_CACHE["value"]
    res = tg_api("getMe")
    if res.get("ok"):
        BOT_USERNAME_CACHE["value"] = res["result"].get("username", "")
    return BOT_USERNAME_CACHE["value"]


def tg_send(chat_id, text, reply_markup=None, parse_mode="HTML", token=None):
    payload = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    if parse_mode:
        payload["parse_mode"] = parse_mode
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_api("sendMessage", payload, token=token)


def tg_answer_cb(cb_id, text="", show_alert=False, token=None):
    return tg_api("answerCallbackQuery", {"callback_query_id": cb_id, "text": text, "show_alert": show_alert}, token=token)


def tg_download_file(file_id, token=None):
    tk = (token or BOT_TOKEN).strip()
    info = tg_api("getFile", {"file_id": file_id}, token=tk)
    if not info.get("ok"):
        return None
    fpath = info["result"].get("file_path")
    if not fpath:
        return None
    try:
        r = requests.get(f"https://api.telegram.org/file/bot{tk}/{fpath}", timeout=20)
        return r.content if r.status_code == 200 else None
    except Exception:
        return None


def setup_webhook_now(base_url=None, token=None, webhook_path=None):
    url_base = (base_url or get_base_url()).rstrip("/")
    tk = (token or BOT_TOKEN).strip()
    if not tk or not url_base or not url_base.startswith("https://"):
        return {"ok": False, "description": "Need BOT_TOKEN and HTTPS BASE_URL"}
    wh_url = f"{url_base}{webhook_path or f'/tg-webhook/{WEBHOOK_SECRET}'}"
    res = tg_api("setWebhook", {"url": wh_url, "allowed_updates": ["message", "callback_query"]}, token=tk)
    tg_api("setChatMenuButton", {
        "menu_button": {
            "type": "web_app",
            "text": "🚀 Open App",
            "web_app": {"url": f"{url_base}/miniapp"},
        }
    }, token=tk)
    return res


def register_clone_bot(owner_user, admin_tg_id, bot_token):
    token = (bot_token or "").strip()
    if not re.match(r"^\d+:[A-Za-z0-9_-]{20,}$", token):
        return None, "Valid Bot Token daalein (BotFather format: 123456:ABC...)."
    if token == BOT_TOKEN:
        return None, "Ye main bot ka token hai! Apna alag naya bot token daalein."
    try:
        adm_id = int(str(admin_tg_id).strip())
    except ValueError:
        return None, "Valid numeric Telegram Admin ID daalein."

    me = tg_api("getMe", token=token)
    if not me.get("ok"):
        return None, "Bot Token invalid hai ya BotFather me revoke ho chuka hai."
    bot_username = me["result"].get("username", "")
    secret = hashlib.sha256(f"{token}:{SECRET_KEY}:{time.time()}".encode("utf-8")).hexdigest()[:24]

    try:
        with get_conn() as conn:
            cur = conn.execute(
                """INSERT INTO cloned_bots
                   (owner_user_id, owner_tg_id, admin_tg_id, bot_token, bot_username, webhook_secret, is_active, refer_bonus, host_cost, login_bonus, notice, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, '', ?)""",
                (
                    owner_user["id"], owner_user["tg_id"], adm_id, token, bot_username, secret,
                    float(get_setting("refer_bonus", str(DEFAULT_REFER_BONUS))),
                    float(get_setting("host_cost", str(DEFAULT_HOST_COST))),
                    float(get_setting("login_bonus", str(DEFAULT_LOGIN_BONUS))),
                    datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
                ),
            )
            clone_id = cur.lastrowid
            conn.commit()
    except sqlite3.IntegrityError:
        return None, "Ye bot token pehle se cloned hai!"

    wh_res = setup_webhook_now(token=token, webhook_path=f"/tg-webhook/clone/{secret}")
    return {
        "id": clone_id,
        "bot_username": bot_username,
        "admin_tg_id": adm_id,
        "webhook_ok": bool(wh_res.get("ok")),
    }, None


def broadcast_all_bots(text, include_clones=True, only_bot_id=None):
    sent_total = 0
    tried_total = 0
    bot_tokens = {}
    if only_bot_id == 0 or (only_bot_id is None):
        bot_tokens[0] = BOT_TOKEN
    if include_clones:
        with get_conn() as conn:
            q = "SELECT id, bot_token FROM cloned_bots WHERE is_active = 1"
            params = ()
            if only_bot_id is not None and only_bot_id > 0:
                q += " AND id = ?"
                params = (only_bot_id,)
            for r in conn.execute(q, params).fetchall():
                bot_tokens[r["id"]] = r["bot_token"]

    with get_conn() as conn:
        for bid, tk in bot_tokens.items():
            if not tk:
                continue
            rows = conn.execute("SELECT tg_id FROM bot_members WHERE bot_id = ?", (bid,)).fetchall()
            tg_ids = {r["tg_id"] for r in rows}
            if bid == 0:
                for u in conn.execute("SELECT tg_id FROM users WHERE tg_id IS NOT NULL").fetchall():
                    tg_ids.add(u["tg_id"])
            for tid in tg_ids:
                tried_total += 1
                res = tg_send(tid, f"📣 <b>Announcement</b>\n\n{text}", token=tk)
                if res.get("ok"):
                    sent_total += 1
    return sent_total, tried_total, len(bot_tokens)


# ================= USER CREATION / REFERRAL =================
def get_or_create_tg_user(tg_user, ref_tg_id=None, refer_bonus_override=None, login_bonus_override=None):
    tg_id = int(tg_user["id"])
    username = (tg_user.get("username") or f"user_{tg_id}").strip()
    first = (tg_user.get("first_name") or "").strip()
    last = (tg_user.get("last_name") or "").strip()
    display_name = (f"{first} {last}".strip() or username)[:32]
    is_admin = 1 if tg_id in ADMIN_IDS else 0

    reward_info = None
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,)).fetchone()
        if row:
            if is_admin and not row["is_admin"]:
                conn.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (row["id"],))
            if username and username != row["username"]:
                conn.execute("UPDATE users SET username = ? WHERE id = ?", (username, row["id"]))
            conn.commit()
            return conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone(), None

        bonus = float(login_bonus_override if login_bonus_override is not None else get_setting("login_bonus", str(DEFAULT_LOGIN_BONUS)))
        refer_bonus = float(refer_bonus_override if refer_bonus_override is not None else get_setting("refer_bonus", str(DEFAULT_REFER_BONUS)))
        pid = gen_unique_public_id(conn)
        valid_ref_user = None
        if ref_tg_id and int(ref_tg_id) != tg_id:
            valid_ref_user = conn.execute("SELECT * FROM users WHERE tg_id = ?", (int(ref_tg_id),)).fetchone()

        cur = conn.execute(
            """INSERT INTO users (tg_id, public_id, username, display_name, is_admin, is_banned, balance, referred_by, refer_count, refer_earned, theme, avatar, created_at)
               VALUES (?, ?, ?, ?, ?, 0, ?, ?, 0, 0, 'cyber', '', ?)""",
            (
                tg_id, pid, username, display_name, is_admin,
                round(bonus, 2),
                valid_ref_user["tg_id"] if valid_ref_user else None,
                datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
            ),
        )
        new_uid = cur.lastrowid
        if bonus > 0:
            log_tx(conn, new_uid, bonus, "🎁 Welcome Bonus")

        if valid_ref_user and refer_bonus > 0:
            conn.execute(
                """UPDATE users
                   SET balance = ROUND(balance + ?, 2),
                       refer_count = COALESCE(refer_count, 0) + 1,
                       refer_earned = ROUND(COALESCE(refer_earned, 0) + ?, 2)
                   WHERE id = ?""",
                (refer_bonus, refer_bonus, valid_ref_user["id"]),
            )
            log_tx(conn, valid_ref_user["id"], refer_bonus, f"👥 Refer Bonus ({display_name})")
            reward_info = (valid_ref_user["tg_id"], display_name, refer_bonus)

        conn.commit()
        return conn.execute("SELECT * FROM users WHERE id = ?", (new_uid,)).fetchone(), reward_info


def host_html_for_user(user, site_name, html_bytes, orig_name, host_cost_override=None):
    host_cost = float(host_cost_override if host_cost_override is not None else get_setting("host_cost", str(DEFAULT_HOST_COST)))
    if not user["is_admin"] and float(user["balance"]) < host_cost:
        return None, f"Balance कम है! Host करने के लिए ₹{fmt_money(host_cost)} चाहिए।"
    if len(html_bytes) > MAX_FILE_SIZE:
        return None, "File 5 MB से छोटी होनी चाहिए।"
    slug = make_unique_slug(site_name)
    with open(os.path.join(UPLOAD_DIR, f"{slug}.html"), "wb") as f:
        f.write(html_bytes)
    with get_conn() as conn:
        if not user["is_admin"]:
            conn.execute("UPDATE users SET balance = ROUND(balance - ?, 2) WHERE id = ?", (host_cost, user["id"]))
            log_tx(conn, user["id"], -host_cost, f"🌐 Hosted: {site_name}")
        conn.execute(
            "INSERT INTO hosted_files (slug, user_id, display_name, original_filename, views, created_at) VALUES (?, ?, ?, ?, 0, ?)",
            (slug, user["id"], site_name, orig_name, datetime.utcnow().strftime("%Y-%m-%d %H:%M")),
        )
        conn.commit()
    return {"slug": slug, "url": f"{get_base_url()}/site/{slug}"}, None


def check_force_join(tg_id, ctx):
    if ctx["is_clone"] or tg_id in ctx["admin_ids"]:
        return True, []
    with get_conn() as conn:
        channels = conn.execute("SELECT id, name, url, chat_id FROM channels ORDER BY id ASC").fetchall()
    missing = []
    for c in channels:
        cid = extract_chat_id_from_url(c["url"], c["chat_id"])
        if not cid:
            continue
        res = tg_api("getChatMember", {"chat_id": cid, "user_id": tg_id}, token=ctx["token"])
        if res.get("ok") and res["result"].get("status", "") in ("left", "kicked"):
            missing.append(dict(c))
    return len(missing) == 0, missing


def main_menu_kb(tg_id, ctx):
    base = get_base_url()
    app_url = f"{base}/miniapp" if base.startswith("https://") else base
    rows = [
        [{"text": "🚀 Open Mini App (Prime UI)", "web_app": {"url": app_url}}],
        [
            {"text": "🌐 Host Site", "callback_data": "menu_host"},
            {"text": "📂 My Sites", "callback_data": "menu_files"},
        ],
        [
            {"text": "🎁 Refer & Earn", "callback_data": "menu_refer"},
            {"text": "🤖 Clone Bot", "callback_data": "menu_clone"},
        ],
        [
            {"text": "💰 Wallet", "callback_data": "menu_wallet"},
            {"text": "🎟️ Redeem Code", "callback_data": "menu_redeem"},
        ],
        [{"text": "🎧 Support", "url": f"https://t.me/{SUPPORT_USERNAME}"}],
    ]
    if tg_id in ctx["admin_ids"]:
        rows.append([{"text": "👑 Admin Panel", "callback_data": "menu_admin"}])
    return {"inline_keyboard": rows}


def admin_menu_kb(ctx):
    rows = [
        [
            {"text": "💸 Set Refer ₹", "callback_data": "adm_set_refer"},
            {"text": "🌐 Set Host ₹", "callback_data": "adm_set_cost"},
        ],
        [
            {"text": "🎁 Set Bonus ₹", "callback_data": "adm_set_bonus"},
            {"text": "📣 Set Notice", "callback_data": "adm_notice"},
        ],
    ]
    if not ctx["is_clone"]:
        rows.extend([
            [
                {"text": "➕ Add/Cut Money", "callback_data": "adm_money"},
                {"text": "🎟️ Create Promo", "callback_data": "adm_promo"},
            ],
            [
                {"text": "📢 Add Channel", "callback_data": "adm_add_ch"},
                {"text": "🗑 Remove Channel", "callback_data": "adm_list_ch"},
            ],
            [
                {"text": "📣 Broadcast ALL Bots", "callback_data": "adm_broadcast_all"},
                {"text": "🤖 All Cloned Bots", "callback_data": "adm_clones"},
            ],
            [{"text": "🚫 Ban/Unban User", "callback_data": "adm_ban"}],
        ])
    else:
        rows.append([{"text": "📣 Broadcast My Bot", "callback_data": "adm_broadcast_one"}])
    rows.append([{"text": "⬅️ Back to Menu", "callback_data": "menu_home"}])
    return {"inline_keyboard": rows}


def send_home(chat_id, user, tg_id, ctx):
    refer_bonus = fmt_money(ctx["refer_bonus"])
    host_cost = fmt_money(ctx["host_cost"])
    notice = ctx["notice"].strip()
    notice_txt = f"\n\n📣 <b>Notice:</b> {notice}" if notice else ""
    bal_txt = "∞ (Admin)" if (user["is_admin"] or tg_id in ctx["admin_ids"]) else f"₹{fmt_money(user['balance'])}"
    label = f"@{ctx['username']}" if ctx["username"] else "HTML HOST VIP"
    txt = (
        f"⚡ <b>{label} — Prime Bot + Mini App</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"👋 स्वागत है, <b>{user['display_name']}</b>!\n"
        f"🆔 User ID: <code>{user['public_id']}</code>\n"
        f"💰 Balance: <b>{bal_txt}</b>\n"
        f"🌐 Per Host: <b>₹{host_cost}</b> | 🎁 Per Refer: <b>₹{refer_bonus}</b>"
        f"{notice_txt}\n\n"
        f"👇 नीचे <b>Open Mini App</b> से Prime UI खोलें, साइट होस्ट करें या अपना <b>Bot Clone</b> बनाएं!"
    )
    tg_send(chat_id, txt, reply_markup=main_menu_kb(tg_id, ctx), token=ctx["token"])


def send_refer_card(chat_id, user, ctx):
    bot_user = ctx["username"] or get_bot_username() or "YourBot"
    ref_link = f"https://t.me/{bot_user}?start=ref_{user['tg_id']}"
    refer_bonus = fmt_money(ctx["refer_bonus"])
    txt = (
        f"🎁 <b>Refer &amp; Earn Program</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"💸 हर 1 valid refer पर पाएं: <b>₹{refer_bonus}</b>\n"
        f"👥 Total Refers: <b>{user['refer_count'] or 0}</b>\n"
        f"💰 Total Earned: <b>₹{fmt_money(user['refer_earned'] or 0)}</b>\n\n"
        f"🔗 <b>आपका Refer Link:</b>\n<code>{ref_link}</code>"
    )
    share_url = f"https://t.me/share/url?url={requests.utils.quote(ref_link)}&text={requests.utils.quote(f'Free HTML Hosting + ₹{refer_bonus} Bonus!')}"
    kb = {"inline_keyboard": [[{"text": "📤 Share Link", "url": share_url}], [{"text": "⬅️ Back", "callback_data": "menu_home"}]]}
    tg_send(chat_id, txt, reply_markup=kb, token=ctx["token"])


def send_admin_home(chat_id, ctx):
    with get_conn() as conn:
        u_cnt = conn.execute("SELECT COUNT(*) FROM bot_members WHERE bot_id = ?", (ctx["id"],)).fetchone()[0]
        if ctx["id"] == 0:
            u_cnt = max(u_cnt, conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
        f_cnt = conn.execute("SELECT COUNT(*) FROM hosted_files").fetchone()[0]
        c_cnt = conn.execute("SELECT COUNT(*) FROM cloned_bots WHERE is_active = 1").fetchone()[0]
    title = "👑 Master Admin Panel" if not ctx["is_clone"] else f"👑 Clone Admin (@{ctx['username']})"
    extra = f"\n🤖 Active Clones: <b>{c_cnt}</b>" if not ctx["is_clone"] else ""
    txt = (
        f"<b>{title}</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"👥 Bot Users: <b>{u_cnt}</b> | 📂 Sites: <b>{f_cnt}</b>{extra}\n"
        f"💸 Refer Bonus: <b>₹{fmt_money(ctx['refer_bonus'])}</b>\n"
        f"🌐 Host Cost: <b>₹{fmt_money(ctx['host_cost'])}</b>\n"
        f"🎁 Welcome Bonus: <b>₹{fmt_money(ctx['login_bonus'])}</b>\n\n"
        f"👇 चुनें क्या अपडेट करना है:"
    )
    tg_send(chat_id, txt, reply_markup=admin_menu_kb(ctx), token=ctx["token"])


def handle_tg_update(update, ctx):
    tk = ctx["token"]
    if "callback_query" in update:
        cb = update["callback_query"]
        cb_id, data, from_u = cb["id"], cb.get("data", ""), cb["from"]
        tg_id, chat_id = int(from_u["id"]), cb["message"]["chat"]["id"]
        user, _ = get_or_create_tg_user(from_u, refer_bonus_override=ctx["refer_bonus"], login_bonus_override=ctx["login_bonus"])
        record_bot_member(ctx["id"], tg_id)

        if user["is_banned"] and tg_id not in ctx["admin_ids"]:
            return tg_answer_cb(cb_id, "🚫 आपका account ban है।", show_alert=True, token=tk)

        if data == "check_join":
            ok, _ = check_force_join(tg_id, ctx)
            if ok:
                tg_answer_cb(cb_id, "✅ Verified!", token=tk)
                return send_home(chat_id, user, tg_id, ctx)
            return tg_answer_cb(cb_id, "अभी सभी channels join नहीं हुए!", show_alert=True, token=tk)

        ok, missing = check_force_join(tg_id, ctx)
        if not ok:
            tg_answer_cb(cb_id, token=tk)
            rows = [[{"text": f"📢 Join {c['name']}", "url": c["url"]}] for c in missing]
            rows.append([{"text": "✅ Joined! Check Again", "callback_data": "check_join"}])
            return tg_send(chat_id, "⚠️ <b>पहले हमारे channels join करें:</b>", reply_markup={"inline_keyboard": rows}, token=tk)

        tg_answer_cb(cb_id, token=tk)
        set_bot_state(tg_id, "")

        if data == "menu_home":
            return send_home(chat_id, user, tg_id, ctx)
        if data == "menu_host":
            set_bot_state(tg_id, "wait_host_html", {"bot_id": ctx["id"]})
            return tg_send(chat_id, "🚀 सीधे अपनी <b>.html file</b> भेजें या <b>HTML code paste</b> करें! (/cancel)", token=tk)
        if data == "menu_clone":
            set_bot_state(tg_id, "wait_clone_token", {"bot_id": ctx["id"]})
            return tg_send(
                chat_id,
                f"🤖 <b>अपना खुद का Clone Bot बनाएं!</b>\n\nFormat भेजें:\n<code>ADMIN_TG_ID BOT_TOKEN</code>\n\nया सिर्फ <code>BOT_TOKEN</code> भेजें (आपकी ID <code>{tg_id}</code> अपने आप admin बन जाएगी)।\n\n<i>(@BotFather से नया bot बनाकर token लें)</i>",
                token=tk,
            )
        if data == "menu_files":
            with get_conn() as conn:
                files = conn.execute("SELECT id, slug, display_name, COALESCE(views,0) as views FROM hosted_files WHERE user_id = ? ORDER BY id DESC LIMIT 15", (user["id"],)).fetchall()
            if not files:
                return tg_send(chat_id, "📂 अभी आपकी कोई site hosted नहीं है।", token=tk)
            base = get_base_url()
            lines = ["📂 <b>आपकी Hosted Sites:</b>\n"]
            kb_rows = []
            for f in files:
                u = f"{base}/site/{f['slug']}"
                lines.append(f"• <b>{f['display_name']}</b> (👁 {f['views']})\n  {u}")
                kb_rows.append([{"text": f"🌐 {f['display_name'][:18]}", "url": u}, {"text": "🗑 Del", "callback_data": f"delfile_{f['id']}"}])
            kb_rows.append([{"text": "⬅️ Back", "callback_data": "menu_home"}])
            return tg_send(chat_id, "\n".join(lines), reply_markup={"inline_keyboard": kb_rows}, token=tk)
        if data.startswith("delfile_"):
            fid = int(data.split("_")[1])
            with get_conn() as conn:
                row = conn.execute("SELECT * FROM hosted_files WHERE id = ? AND (user_id = ? OR ?)", (fid, user["id"], user["is_admin"])).fetchone()
                if row:
                    fp = os.path.join(UPLOAD_DIR, f"{row['slug']}.html")
                    if os.path.exists(fp):
                        os.remove(fp)
                    conn.execute("DELETE FROM hosted_files WHERE id = ?", (fid,))
                    conn.commit()
                    return tg_send(chat_id, f"🗑 <b>{row['display_name']}</b> delete हो गई!", reply_markup=main_menu_kb(tg_id, ctx), token=tk)
        if data == "menu_refer":
            return send_refer_card(chat_id, user, ctx)
        if data == "menu_wallet":
            bal = "∞" if (user["is_admin"] or tg_id in ctx["admin_ids"]) else f"₹{fmt_money(user['balance'])}"
            return tg_send(chat_id, f"💰 <b>Wallet Info</b>\n🆔 Unique ID: <code>{user['public_id']}</code>\n💵 Balance: <b>{bal}</b>\n👥 Refers: <b>{user['refer_count'] or 0}</b> (₹{fmt_money(user['refer_earned'] or 0)})", reply_markup={"inline_keyboard": [[{"text": "💸 Add Money", "url": f"https://t.me/{SUPPORT_USERNAME}"}], [{"text": "⬅️ Back", "callback_data": "menu_home"}]]}, token=tk)
        if data == "menu_redeem":
            set_bot_state(tg_id, "wait_redeem", {"bot_id": ctx["id"]})
            return tg_send(chat_id, "🎟️ अपना Promo / Gift Code भेजें:", token=tk)

        # Admin callbacks
        if tg_id not in ctx["admin_ids"]:
            return
        if data == "menu_admin":
            return send_admin_home(chat_id, ctx)
        if data == "adm_set_refer":
            set_bot_state(tg_id, "adm_refer", {"bot_id": ctx["id"]})
            return tg_send(chat_id, "💸 नया <b>Refer Bonus (₹)</b> भेजें (जैसे <code>5.5</code>):", token=tk)
        if data == "adm_set_cost":
            set_bot_state(tg_id, "adm_cost", {"bot_id": ctx["id"]})
            return tg_send(chat_id, "🌐 नया <b>Host Cost (₹)</b> भेजें:", token=tk)
        if data == "adm_set_bonus":
            set_bot_state(tg_id, "adm_bonus", {"bot_id": ctx["id"]})
            return tg_send(chat_id, "🎁 नया <b>Welcome Bonus (₹)</b> भेजें:", token=tk)
        if data == "adm_notice":
            set_bot_state(tg_id, "adm_notice", {"bot_id": ctx["id"]})
            return tg_send(chat_id, "📣 नया Notice भेजें (हटाने के लिए <code>off</code>):", token=tk)
        if data == "adm_broadcast_one":
            set_bot_state(tg_id, "adm_broadcast_one", {"bot_id": ctx["id"]})
            return tg_send(chat_id, "📣 अपने Bot के सभी users को भेजने के लिए message लिखें:", token=tk)

        if ctx["is_clone"]:
            return
        if data == "adm_money":
            set_bot_state(tg_id, "adm_money", {"bot_id": 0})
            return tg_send(chat_id, "➕ Format: <code>USER_ID AMOUNT</code>", token=tk)
        if data == "adm_promo":
            set_bot_state(tg_id, "adm_promo", {"bot_id": 0})
            return tg_send(chat_id, "🎟️ Format: <code>CODE AMOUNT MAX_USES</code>", token=tk)
        if data == "adm_add_ch":
            set_bot_state(tg_id, "adm_add_ch", {"bot_id": 0})
            return tg_send(chat_id, "📢 Format: <code>Channel Name | https://t.me/username</code>", token=tk)
        if data == "adm_list_ch":
            with get_conn() as conn:
                chs = conn.execute("SELECT id, name FROM channels ORDER BY id DESC").fetchall()
            if not chs:
                return tg_send(chat_id, "कोई channel added नहीं है।", reply_markup=admin_menu_kb(ctx), token=tk)
            rows = [[{"text": f"🗑 {c['name']}", "callback_data": f"adm_delch_{c['id']}"}] for c in chs]
            rows.append([{"text": "⬅️ Admin", "callback_data": "menu_admin"}])
            return tg_send(chat_id, "हटाने के लिए channel चुनें:", reply_markup={"inline_keyboard": rows}, token=tk)
        if data.startswith("adm_delch_"):
            cid = int(data.split("_")[2])
            with get_conn() as conn:
                conn.execute("DELETE FROM channels WHERE id = ?", (cid,))
                conn.commit()
            return tg_send(chat_id, "✅ Channel हटा दिया गया!", reply_markup=admin_menu_kb(ctx), token=tk)
        if data == "adm_broadcast_all":
            set_bot_state(tg_id, "adm_broadcast_all", {"bot_id": 0})
            return tg_send(chat_id, "📣 <b>ALL Bots Broadcast</b> (Main + सभी Cloned Bots के users को जाएगा):\nMessage लिखें:", token=tk)
        if data == "adm_clones":
            with get_conn() as conn:
                cls = conn.execute("SELECT id, bot_username, admin_tg_id, is_active FROM cloned_bots ORDER BY id DESC LIMIT 20").fetchall()
            if not cls:
                return tg_send(chat_id, "अभी कोई cloned bot नहीं है।", reply_markup=admin_menu_kb(ctx), token=tk)
            lines = ["🤖 <b>All Cloned Bots:</b>\n"]
            rows = []
            for c in cls:
                st = "🟢 ON" if c["is_active"] else "🔴 OFF"
                lines.append(f"• @{c['bot_username']} — Admin: <code>{c['admin_tg_id']}</code> ({st})")
                rows.append([{"text": f"{'Pause' if c['is_active'] else 'Resume'} @{c['bot_username']}", "callback_data": f"adm_togcl_{c['id']}"}])
            rows.append([{"text": "⬅️ Admin", "callback_data": "menu_admin"}])
            return tg_send(chat_id, "\n".join(lines), reply_markup={"inline_keyboard": rows}, token=tk)
        if data.startswith("adm_togcl_"):
            cid = int(data.split("_")[2])
            with get_conn() as conn:
                row = conn.execute("SELECT is_active FROM cloned_bots WHERE id = ?", (cid,)).fetchone()
                if row:
                    ns = 0 if row["is_active"] else 1
                    conn.execute("UPDATE cloned_bots SET is_active = ? WHERE id = ?", (ns, cid))
                    conn.commit()
            return tg_send(chat_id, "✅ Clone bot status updated!", reply_markup=admin_menu_kb(ctx), token=tk)
        if data == "adm_ban":
            set_bot_state(tg_id, "adm_ban", {"bot_id": 0})
            return tg_send(chat_id, "🚫 User का 6-digit ID / TG ID / username भेजें:", token=tk)
        return

    msg = update.get("message")
    if not msg or "from" not in msg:
        return
    from_u = msg["from"]
    tg_id, chat_id = int(from_u["id"]), msg["chat"]["id"]
    text = (msg.get("text") or "").strip()

    ref_tg_id = None
    if text.startswith("/start"):
        parts = text.split(maxsplit=1)
        if len(parts) > 1 and parts[1].startswith("ref_") and parts[1][4:].isdigit():
            ref_tg_id = int(parts[1][4:])

    user, reward_info = get_or_create_tg_user(from_u, ref_tg_id=ref_tg_id, refer_bonus_override=ctx["refer_bonus"], login_bonus_override=ctx["login_bonus"])
    record_bot_member(ctx["id"], tg_id)
    if reward_info:
        ref_owner_id, new_name, amt = reward_info
        tg_send(ref_owner_id, f"🎉 <b>नया रेफरल!</b> {new_name} ने join किया।\n💰 आपको <b>+₹{fmt_money(amt)}</b> मिले!", token=tk)

    if user["is_banned"] and tg_id not in ctx["admin_ids"]:
        return tg_send(chat_id, "🚫 आपका account Admin ने ban किया है।", token=tk)

    if text == "/cancel":
        set_bot_state(tg_id, "")
        return send_home(chat_id, user, tg_id, ctx)
    if text.startswith("/start"):
        set_bot_state(tg_id, "")
        ok, missing = check_force_join(tg_id, ctx)
        if not ok:
            rows = [[{"text": f"📢 Join {c['name']}", "url": c["url"]}] for c in missing]
            rows.append([{"text": "✅ Joined! Check Again", "callback_data": "check_join"}])
            return tg_send(chat_id, "⚠️ <b>पहले हमारे channels join करें:</b>", reply_markup={"inline_keyboard": rows}, token=tk)
        return send_home(chat_id, user, tg_id, ctx)
    if text == "/admin" and tg_id in ctx["admin_ids"]:
        set_bot_state(tg_id, "")
        return send_admin_home(chat_id, ctx)
    if text == "/refer":
        return send_refer_card(chat_id, user, ctx)

    state, _ = get_bot_state(tg_id)

    doc = msg.get("document")
    if doc and (doc.get("file_name", "").lower().endswith((".html", ".htm")) or state == "wait_host_html"):
        if not doc.get("file_name", "").lower().endswith((".html", ".htm")):
            return tg_send(chat_id, "⚠️ सिर्फ <b>.html</b> या <b>.htm</b> file भेजें।", token=tk)
        content = tg_download_file(doc["file_id"], token=tk)
        if not content:
            return tg_send(chat_id, "❌ File download fail.", token=tk)
        res, err = host_html_for_user(user, os.path.splitext(doc["file_name"])[0], content, doc["file_name"], host_cost_override=ctx["host_cost"])
        set_bot_state(tg_id, "")
        if err:
            return tg_send(chat_id, f"❌ {err}", token=tk)
        return tg_send(chat_id, f"✅ <b>Site Live!</b>\n🔗 {res['url']}", reply_markup={"inline_keyboard": [[{"text": "🌐 Open Site", "url": res["url"]}]]}, token=tk)

    if state == "wait_host_html" and text:
        if "<" in text and ">" in text:
            res, err = host_html_for_user(user, f"page-{random.randint(100,999)}", text.encode("utf-8"), "paste.html", host_cost_override=ctx["host_cost"])
            set_bot_state(tg_id, "")
            if err:
                return tg_send(chat_id, f"❌ {err}", token=tk)
            return tg_send(chat_id, f"✅ <b>Site Live!</b>\n🔗 {res['url']}", reply_markup={"inline_keyboard": [[{"text": "🌐 Open Site", "url": res["url"]}]]}, token=tk)
        return tg_send(chat_id, "कृपया valid HTML file या code भेजें।", token=tk)

    if state == "wait_clone_token" and text:
        set_bot_state(tg_id, "")
        parts = text.split()
        if len(parts) >= 2 and parts[0].isdigit():
            adm_id, btok = parts[0], parts[1]
        else:
            adm_id, btok = str(tg_id), parts[0]
        res, err = register_clone_bot(user, adm_id, btok)
        if err:
            return tg_send(chat_id, f"❌ {err}", reply_markup=main_menu_kb(tg_id, ctx), token=tk)
        return tg_send(
            chat_id,
            f"🎉 <b>आपका Bot Clone Live हो गया!</b>\n\n🤖 Bot: @{res['bot_username']}\n👑 Admin ID: <code>{res['admin_tg_id']}</code>\n\nअब @{res['bot_username']} खोलकर <b>/start</b> या <b>/admin</b> भेजें!",
            reply_markup=main_menu_kb(tg_id, ctx),
            token=tk,
        )

    if state == "wait_redeem" and text:
        set_bot_state(tg_id, "")
        code = text.strip().upper()
        with get_conn() as conn:
            p = conn.execute("SELECT * FROM promo_codes WHERE UPPER(code) = ?", (code,)).fetchone()
            if not p:
                return tg_send(chat_id, "❌ Invalid promo code.", token=tk)
            if p["used_count"] >= p["max_uses"]:
                return tg_send(chat_id, "❌ Code expire हो गया।", token=tk)
            if conn.execute("SELECT 1 FROM promo_claims WHERE promo_id = ? AND user_id = ?", (p["id"], user["id"])).fetchone():
                return tg_send(chat_id, "❌ पहले ही claim कर चुके हैं।", token=tk)
            conn.execute("INSERT INTO promo_claims (promo_id, user_id) VALUES (?, ?)", (p["id"], user["id"]))
            conn.execute("UPDATE promo_codes SET used_count = used_count + 1 WHERE id = ?", (p["id"],))
            conn.execute("UPDATE users SET balance = ROUND(balance + ?, 2) WHERE id = ?", (p["amount"], user["id"]))
            log_tx(conn, user["id"], p["amount"], f"🎟️ Promo: {code}")
            conn.commit()
        return tg_send(chat_id, f"🎉 <b>+₹{fmt_money(p['amount'])}</b> added!", reply_markup=main_menu_kb(tg_id, ctx), token=tk)

    if tg_id in ctx["admin_ids"] and state:
        set_bot_state(tg_id, "")
        if state in ("adm_refer", "adm_cost", "adm_bonus"):
            try:
                v = max(0.0, round(float(text), 2))
            except ValueError:
                return tg_send(chat_id, "❌ सही number भेजें।", token=tk)
            col = {"adm_refer": "refer_bonus", "adm_cost": "host_cost", "adm_bonus": "login_bonus"}[state]
            if ctx["is_clone"]:
                with get_conn() as conn:
                    conn.execute(f"UPDATE cloned_bots SET {col} = ? WHERE id = ?", (v, ctx["id"]))
                    conn.commit()
            else:
                set_setting(col, v)
            return tg_send(chat_id, f"✅ Updated <b>{col}</b> = <b>₹{fmt_money(v)}</b>", reply_markup=admin_menu_kb(ctx), token=tk)
        if state == "adm_notice":
            val = "" if text.lower() == "off" else text[:240]
            if ctx["is_clone"]:
                with get_conn() as conn:
                    conn.execute("UPDATE cloned_bots SET notice = ? WHERE id = ?", (val, ctx["id"]))
                    conn.commit()
            else:
                set_setting("notice", val)
            return tg_send(chat_id, "✅ Notice updated!", reply_markup=admin_menu_kb(ctx), token=tk)
        if state == "adm_broadcast_one":
            s, t, _ = broadcast_all_bots(text, include_clones=True, only_bot_id=ctx["id"])
            return tg_send(chat_id, f"✅ Broadcast sent: <b>{s}/{t}</b> users!", reply_markup=admin_menu_kb(ctx), token=tk)
        if state == "adm_broadcast_all" and not ctx["is_clone"]:
            s, t, bc = broadcast_all_bots(text, include_clones=True)
            return tg_send(chat_id, f"📣 <b>All-Bots Broadcast Complete!</b>\n🤖 Bots: <b>{bc}</b>\n✅ Sent: <b>{s}/{t}</b> users!", reply_markup=admin_menu_kb(ctx), token=tk)
        if state == "adm_money" and not ctx["is_clone"]:
            parts = text.split()
            if len(parts) != 2:
                return tg_send(chat_id, "❌ Format: <code>USER_ID AMOUNT</code>", token=tk)
            try:
                amt = round(float(parts[1]), 2)
            except ValueError:
                return tg_send(chat_id, "❌ Valid amount भेजें।", token=tk)
            t = parts[0].lstrip("@")
            with get_conn() as conn:
                u = conn.execute("SELECT * FROM users WHERE public_id = ? OR CAST(tg_id AS TEXT) = ? OR LOWER(username) = LOWER(?)", (t, t, t)).fetchone()
                if not u:
                    return tg_send(chat_id, "❌ User नहीं मिला।", token=tk)
                conn.execute("UPDATE users SET balance = ROUND(balance + ?, 2) WHERE id = ?", (amt, u["id"]))
                log_tx(conn, u["id"], amt, "👑 Admin Balance Update")
                conn.commit()
            tg_send(u["tg_id"], f"💰 Admin update: <b>{'+' if amt>=0 else ''}₹{fmt_money(amt)}</b>", token=BOT_TOKEN)
            return tg_send(chat_id, f"✅ Updated <b>{u['display_name']}</b>!", reply_markup=admin_menu_kb(ctx), token=tk)
        if state == "adm_promo" and not ctx["is_clone"]:
            parts = text.split()
            if len(parts) < 2:
                return tg_send(chat_id, "❌ Format: <code>CODE AMOUNT MAX_USES</code>", token=tk)
            code = parts[0].upper()
            try:
                amt = round(float(parts[1]), 2)
                mx = int(parts[2]) if len(parts) > 2 else 50
            except ValueError:
                return tg_send(chat_id, "❌ Valid numbers भेजें।", token=tk)
            try:
                with get_conn() as conn:
                    conn.execute("INSERT INTO promo_codes (code, amount, max_uses, used_count) VALUES (?, ?, ?, 0)", (code, amt, max(1, mx)))
                    conn.commit()
                return tg_send(chat_id, f"✅ Promo <code>{code}</code> created!", reply_markup=admin_menu_kb(ctx), token=tk)
            except sqlite3.IntegrityError:
                return tg_send(chat_id, "❌ Duplicate code.", token=tk)
        if state == "adm_add_ch" and not ctx["is_clone"]:
            if "|" not in text:
                return tg_send(chat_id, "❌ Format: <code>Name | https://t.me/channel</code>", token=tk)
            name, url = [x.strip() for x in text.split("|", 1)]
            if not url.startswith(("https://", "http://")):
                return tg_send(chat_id, "❌ Valid URL भेजें।", token=tk)
            with get_conn() as conn:
                conn.execute("INSERT INTO channels (name, url, chat_id) VALUES (?, ?, ?)", (name, url, extract_chat_id_from_url(url)))
                conn.commit()
            return tg_send(chat_id, f"✅ Channel <b>{name}</b> added!", reply_markup=admin_menu_kb(ctx), token=tk)
        if state == "adm_ban" and not ctx["is_clone"]:
            t = text.lstrip("@")
            with get_conn() as conn:
                u = conn.execute("SELECT * FROM users WHERE public_id = ? OR CAST(tg_id AS TEXT) = ? OR LOWER(username) = LOWER(?)", (t, t, t)).fetchone()
                if not u or u["is_admin"]:
                    return tg_send(chat_id, "❌ User नहीं मिला।", token=tk)
                ns = 0 if u["is_banned"] else 1
                conn.execute("UPDATE users SET is_banned = ? WHERE id = ?", (ns, u["id"]))
                conn.commit()
            return tg_send(chat_id, f"{'🚫 Banned' if ns else '✅ Unbanned'}: <b>{u['display_name']}</b>", reply_markup=admin_menu_kb(ctx), token=tk)

    send_home(chat_id, user, tg_id, ctx)


# ================= MINI APP AUTH =================
def verify_telegram_init_data(init_data_raw):
    if not init_data_raw or not BOT_TOKEN:
        return None
    try:
        parsed = dict(parse_qsl(init_data_raw, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()
        calc_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc_hash, received_hash):
            return None
        user_json = parsed.get("user")
        return json.loads(user_json) if user_json else None
    except Exception:
        return None


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    with get_conn() as conn:
        return conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        u = current_user()
        if not u:
            return jsonify({"error": "Telegram Bot se Mini App open karein."}), 401
        if u["is_banned"] and u["tg_id"] not in ADMIN_IDS:
            session.clear()
            return jsonify({"error": "🚫 Aapka account ban hai."}), 403
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        u = current_user()
        if not u or (not u["is_admin"] and u["tg_id"] not in ADMIN_IDS):
            return jsonify({"error": "Sirf Master Admin access kar sakta hai."}), 403
        return fn(*args, **kwargs)
    return wrapper


# ================= PRIME MINI APP UI =================
MINIAPP_HTML = r"""<!DOCTYPE html>
<html lang="en" data-theme="cyber">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>HTML HOST VIP — Prime Mini App</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <style>
    :root, [data-theme="cyber"] { --bg:#020510; --accent:#00f2fe; --accent-2:#6366f1; --accent-3:#f43f5e; --orb1:#00f2fe; --orb2:#6366f1; --glow:rgba(0,242,254,0.38); }
    [data-theme="purple"] { --bg:#080214; --accent:#d946ef; --accent-2:#7c3aed; --accent-3:#38bdf8; --orb1:#d946ef; --orb2:#7c3aed; --glow:rgba(217,70,239,0.4); }
    [data-theme="emerald"] { --bg:#020c09; --accent:#10b981; --accent-2:#06b6d4; --accent-3:#facc15; --orb1:#10b981; --orb2:#06b6d4; --glow:rgba(16,185,129,0.4); }
    [data-theme="gold"] { --bg:#0c0701; --accent:#facc15; --accent-2:#f97316; --accent-3:#ef4444; --orb1:#facc15; --orb2:#f97316; --glow:rgba(250,204,21,0.36); }
    [data-theme="rose"] { --bg:#10020a; --accent:#fb7185; --accent-2:#ec4899; --accent-3:#8b5cf6; --orb1:#fb7185; --orb2:#ec4899; --glow:rgba(251,113,133,0.4); }

    * { box-sizing:border-box; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Inter,sans-serif; -webkit-tap-highlight-color:transparent; }
    html,body { margin:0; padding:0; min-height:100vh; background:var(--bg); color:#f8fafc; overflow-x:hidden; }
    #bgCanvas { position:fixed; inset:0; width:100%; height:100%; z-index:0; pointer-events:none; will-change:transform; }
    .aurora { position:fixed; border-radius:50%; opacity:0.24; pointer-events:none; z-index:0; will-change:transform; animation:drift 11s ease-in-out infinite alternate; }
    .a1 { width:340px; height:340px; background:radial-gradient(circle,var(--orb1) 0%,transparent 68%); top:-90px; left:-70px; }
    .a2 { width:380px; height:380px; background:radial-gradient(circle,var(--orb2) 0%,transparent 68%); bottom:-95px; right:-75px; animation-delay:-5s; }
    @keyframes drift { 0%{transform:translate3d(0,0,0) scale(1)} 100%{transform:translate3d(26px,-22px,0) scale(1.12)} }

    #topLoader { position:fixed; top:0; left:0; height:3px; width:0; z-index:200; background:linear-gradient(90deg,var(--accent),var(--accent-2),var(--accent-3)); box-shadow:0 0 12px var(--glow); transition:width 0.22s ease,opacity 0.22s ease; opacity:0; pointer-events:none; }
    #topLoader.active { opacity:1; width:82%; }
    #globalLoader { position:fixed; inset:0; z-index:180; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:14px; background:rgba(2,5,16,0.9); backdrop-filter:blur(8px); }
    #globalLoader.hidden { display:none !important; }
    .spinner { width:48px; height:48px; border-radius:50%; border:3px solid rgba(255,255,255,0.12); border-top-color:var(--accent); border-right-color:var(--accent-2); animation:spin 0.7s linear infinite; box-shadow:0 0 22px var(--glow); }
    @keyframes spin { to { transform:rotate(360deg); } }

    .container { position:relative; z-index:2; max-width:960px; margin:0 auto; padding:12px 12px 110px; contain:layout style; }
    .glass { background:linear-gradient(145deg,rgba(255,255,255,0.1),rgba(255,255,255,0.03)); backdrop-filter:blur(12px); -webkit-backdrop-filter:blur(12px); border:1px solid rgba(255,255,255,0.16); box-shadow:0 14px 38px rgba(0,0,0,0.48),inset 0 1px 0 rgba(255,255,255,0.22); }

    .topbar { display:flex; justify-content:space-between; align-items:center; gap:8px; border-radius:20px; padding:10px 14px; margin-bottom:12px; animation:slideDown 0.36s cubic-bezier(0.22,1,0.36,1); }
    @keyframes slideDown { from{opacity:0;transform:translateY(-14px)} to{opacity:1;transform:translateY(0)} }
    .brand { display:flex; align-items:center; gap:9px; font-size:17px; font-weight:900; }
    .brand-icon { width:34px; height:34px; border-radius:11px; display:grid; place-items:center; background:linear-gradient(135deg,var(--accent),var(--accent-2)); box-shadow:0 0 18px var(--glow); font-size:17px; animation:pulseGlow 2.6s ease-in-out infinite; }
    @keyframes pulseGlow { 0%,100%{box-shadow:0 0 14px var(--glow)} 50%{box-shadow:0 0 26px var(--glow),0 0 6px #fff} }
    .brand-txt { background:linear-gradient(90deg,#fff,var(--accent),#fff); background-size:200% auto; -webkit-background-clip:text; -webkit-text-fill-color:transparent; animation:shimmer 3.8s linear infinite; }
    @keyframes shimmer { to { background-position:200% center; } }
    .pill { padding:5px 11px; border-radius:999px; font-size:12px; font-weight:900; background:rgba(255,255,255,0.08); border:1px solid var(--accent); color:var(--accent); box-shadow:0 0 12px rgba(0,0,0,0.3); }
    .mini-avatar { width:34px; height:34px; border-radius:50%; object-fit:cover; border:2px solid var(--accent); box-shadow:0 0 12px var(--glow); cursor:pointer; }

    .notice-bar { border-radius:14px; padding:9px 13px; margin-bottom:11px; background:linear-gradient(90deg,rgba(250,204,21,0.18),rgba(244,63,94,0.16)); border:1px solid rgba(250,204,21,0.45); color:#fef08a; font-size:12.5px; font-weight:700; }
    .channel-bar { display:flex; gap:7px; flex-wrap:wrap; margin-bottom:11px; }
    .channel-chip { text-decoration:none; font-size:11.5px; font-weight:700; color:#fff; padding:5px 11px; border-radius:999px; background:rgba(255,255,255,0.08); border:1px solid var(--accent); transition:transform 0.16s ease; }
    .channel-chip:active { transform:scale(0.95); }

    .card { border-radius:22px; padding:17px; margin-bottom:13px; animation:cardPop 0.34s cubic-bezier(0.22,1,0.36,1); }
    @keyframes cardPop { from{opacity:0;transform:translateY(14px) scale(0.975)} to{opacity:1;transform:translateY(0) scale(1)} }
    .glow-frame { padding:1.5px; border-radius:23px; margin-bottom:13px; background:linear-gradient(135deg,var(--accent),var(--accent-2),var(--accent-3),var(--accent)); background-size:300% 300%; animation:gradMove 5.5s ease infinite; box-shadow:0 0 28px var(--glow); }
    @keyframes gradMove { 0%{background-position:0% 50%} 50%{background-position:100% 50%} 100%{background-position:0% 50%} }
    .glow-frame > .card { margin:0; border:none; border-radius:22px; background:rgba(6,10,22,0.92); }

    h2 { margin:0 0 7px; font-size:19px; font-weight:900; letter-spacing:0.01em; }
    h3 { margin:0 0 9px; font-size:12px; font-weight:800; color:var(--accent); text-transform:uppercase; letter-spacing:0.06em; }
    .muted { color:#94a3b8; font-size:12.5px; }
    label { display:block; font-size:11px; font-weight:800; color:#cbd5e1; margin-bottom:4px; text-transform:uppercase; letter-spacing:0.04em; }
    input, textarea { width:100%; padding:11px 13px; border-radius:13px; background:rgba(0,0,0,0.46); border:1px solid rgba(255,255,255,0.16); color:#fff; font-size:14px; outline:none; margin-bottom:10px; transition:border-color 0.2s,box-shadow 0.2s; }
    input:focus, textarea:focus { border-color:var(--accent); box-shadow:0 0 16px var(--glow); }

    .btn { position:relative; overflow:hidden; border:none; border-radius:13px; padding:11px 14px; font-weight:800; font-size:12.5px; cursor:pointer; color:#fff; text-decoration:none; display:inline-flex; align-items:center; justify-content:center; gap:6px; transition:transform 0.14s cubic-bezier(0.22,1,0.36,1),filter 0.18s ease; }
    .btn::after { content:""; position:absolute; top:0; left:-120%; width:50%; height:100%; background:linear-gradient(90deg,transparent,rgba(255,255,255,0.32),transparent); transform:skewX(-20deg); transition:left 0.5s ease; }
    .btn:hover::after { left:150%; }
    .btn:active { transform:scale(0.94); }
    .btn-primary { background:linear-gradient(135deg,var(--accent),var(--accent-2)); color:#040b18; box-shadow:0 6px 20px var(--glow); }
    .btn-gold { background:linear-gradient(135deg,#facc15,#f97316); color:#1c1000; }
    .btn-green { background:linear-gradient(135deg,#10b981,#06b6d4); color:#022c22; }
    .btn-danger { background:linear-gradient(135deg,#f43f5e,#be123c); color:#fff; }
    .btn-purple { background:linear-gradient(135deg,#a855f7,#6366f1); color:#fff; }
    .btn-glass { background:rgba(255,255,255,0.09); border:1px solid rgba(255,255,255,0.2); color:#fff; }
    .btn-sm { padding:6px 10px; font-size:11px; border-radius:9px; }

    .stats-row { display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin-bottom:13px; }
    .stat-box { border-radius:15px; padding:11px 6px; text-align:center; background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.14); transition:transform 0.2s ease,border-color 0.2s ease; }
    .stat-box:hover { transform:translateY(-2px); border-color:var(--accent); }
    .stat-num { font-size:17px; font-weight:900; color:var(--accent); }
    .stat-lbl { font-size:9px; color:#94a3b8; margin-top:2px; text-transform:uppercase; font-weight:800; }

    .live-preview-wrap { border:1px solid rgba(255,255,255,0.18); border-radius:14px; overflow:hidden; margin-bottom:11px; background:#fff; }
    .live-preview-head { background:#0b1224; color:var(--accent); font-size:11px; font-weight:800; padding:6px 11px; display:flex; justify-content:space-between; align-items:center; }
    .live-preview-frame { width:100%; height:165px; border:none; display:block; background:#fff; }

    .item-row { display:flex; justify-content:space-between; align-items:center; gap:9px; flex-wrap:wrap; background:rgba(0,0,0,0.34); border:1px solid rgba(255,255,255,0.12); border-radius:14px; padding:11px; margin-bottom:8px; transition:border-color 0.18s ease,transform 0.16s ease; }
    .item-row:hover { border-color:var(--accent); }
    .item-meta { flex:1; min-width:0; }
    .item-title { font-weight:800; font-size:13.5px; display:flex; align-items:center; gap:6px; flex-wrap:wrap; }
    .item-sub { font-size:11.5px; color:#94a3b8; margin-top:2px; word-break:break-all; }
    .item-sub a { color:var(--accent); text-decoration:none; }
    .badge { padding:2px 7px; border-radius:999px; font-size:10px; font-weight:800; background:rgba(16,185,129,0.2); color:#6ee7b7; border:1px solid rgba(16,185,129,0.4); }
    .badge.ban { background:rgba(244,63,94,0.22); color:#fda4af; border-color:rgba(244,63,94,0.45); }

    .refer-box, .clone-hero { padding:14px; border-radius:17px; background:linear-gradient(135deg,rgba(16,185,129,0.16),rgba(0,242,254,0.12)); border:1px solid rgba(16,185,129,0.45); margin-bottom:13px; }
    .clone-hero { background:linear-gradient(135deg,rgba(168,85,247,0.18),rgba(0,242,254,0.12)); border-color:rgba(168,85,247,0.48); }
    .refer-link { background:rgba(0,0,0,0.45); border:1px dashed var(--accent); border-radius:10px; padding:9px 11px; font-size:12px; word-break:break-all; color:#e2e8f0; margin:8px 0 10px; }

    .bottom-dock {
      position:fixed; bottom:10px; left:50%; transform:translateX(-50%);
      width:calc(100% - 14px); max-width:650px; z-index:50;
      display:flex; justify-content:space-around; align-items:center; gap:2px; padding:6px; border-radius:22px;
      background:rgba(7,11,26,0.86); backdrop-filter:blur(16px); -webkit-backdrop-filter:blur(16px);
      border:1px solid rgba(255,255,255,0.22);
      box-shadow:0 16px 42px rgba(0,0,0,0.7),0 0 24px var(--glow),inset 0 1px 0 rgba(255,255,255,0.24);
      will-change:transform; animation:dockUp 0.42s cubic-bezier(0.22,1,0.36,1);
    }
    @keyframes dockUp { from{opacity:0;transform:translate(-50%,28px)} to{opacity:1;transform:translate(-50%,0)} }
    .dock-btn {
      flex:1; min-width:0; border:none; background:transparent; color:#94a3b8; border-radius:14px;
      padding:7px 2px; cursor:pointer; display:flex; flex-direction:column; align-items:center; gap:2px;
      font-size:8.5px; font-weight:800; text-transform:uppercase; letter-spacing:0.02em;
      transition:transform 0.16s cubic-bezier(0.22,1,0.36,1),background 0.22s ease,color 0.22s ease;
    }
    .dock-btn .ico { font-size:17px; line-height:1; transition:transform 0.2s cubic-bezier(0.22,1,0.36,1); }
    .dock-btn.active { background:linear-gradient(135deg,var(--accent),var(--accent-2)); color:#040b18; box-shadow:0 4px 16px var(--glow); transform:translateY(-3px); }
    .dock-btn.active .ico { transform:scale(1.14); }
    .dock-btn:active { transform:scale(0.92); }

    .profile-hero { display:flex; align-items:center; gap:14px; flex-wrap:wrap; margin-bottom:12px; }
    .avatar-big { width:72px; height:72px; border-radius:50%; object-fit:cover; border:3px solid var(--accent); box-shadow:0 0 20px var(--glow); }
    .theme-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(82px,1fr)); gap:7px; }
    .theme-chip { border-radius:11px; padding:9px 5px; border:1px solid rgba(255,255,255,0.16); background:rgba(0,0,0,0.4); color:#fff; font-size:11.5px; font-weight:800; cursor:pointer; display:flex; align-items:center; justify-content:center; gap:5px; }
    .theme-dot { width:10px; height:10px; border-radius:50%; }

    .chat-box { height:49vh; min-height:260px; max-height:460px; overflow-y:auto; display:flex; flex-direction:column; gap:8px; padding:10px; border-radius:15px; background:rgba(0,0,0,0.34); border:1px solid rgba(255,255,255,0.12); margin-bottom:10px; scroll-behavior:smooth; contain:layout; }
    .chat-msg { display:flex; gap:8px; align-items:flex-end; max-width:88%; animation:msgIn 0.22s ease; }
    @keyframes msgIn { from{opacity:0;transform:translateY(6px)} to{opacity:1;transform:translateY(0)} }
    .chat-msg.me { align-self:flex-end; flex-direction:row-reverse; }
    .chat-av { width:28px; height:28px; border-radius:50%; object-fit:cover; border:2px solid var(--u-color,var(--accent)); flex-shrink:0; }
    .chat-bubble { border-radius:14px 14px 14px 4px; padding:8px 11px; font-size:13px; line-height:1.4; word-break:break-word; border-left:3px solid var(--u-color,var(--accent)); background:var(--u-bg,rgba(255,255,255,0.08)); }
    .chat-msg.me .chat-bubble { border-radius:14px 14px 4px 14px; border:1px solid rgba(255,255,255,0.22); border-right:3px solid var(--u-color,var(--accent)); }
    .chat-msg.sticker-msg .chat-bubble { background:transparent !important; border:none !important; padding:2px 4px !important; }
    .chat-meta { font-size:10px; opacity:0.86; margin-bottom:3px; display:flex; align-items:center; gap:5px; }
    .chat-user-dot { width:7px; height:7px; border-radius:50%; display:inline-block; }
    .chat-del { background:rgba(244,63,94,0.16); border:1px solid rgba(244,63,94,0.35); color:#fda4af; border-radius:6px; cursor:pointer; font-size:10px; padding:1px 5px; }
    .sticker-card { display:inline-flex; flex-direction:column; align-items:center; gap:2px; min-width:92px; padding:9px 11px; border-radius:16px; background:linear-gradient(145deg,rgba(255,255,255,0.13),rgba(255,255,255,0.04)); border:1.5px solid var(--s-col,var(--accent)); }
    .sticker-emoji { font-size:36px; line-height:1.05; }
    .sticker-lbl { font-size:9.5px; font-weight:900; text-transform:uppercase; color:var(--s-col,#fff); }
    .sticker-picker { display:grid; grid-template-columns:repeat(4,1fr); gap:6px; padding:9px; margin-bottom:9px; border-radius:15px; background:rgba(8,12,26,0.96); border:1px solid rgba(255,255,255,0.18); max-height:200px; overflow-y:auto; }
    .sticker-pick-btn { border:1px solid rgba(255,255,255,0.14); border-radius:12px; padding:7px 3px; cursor:pointer; background:rgba(255,255,255,0.05); color:#fff; display:flex; flex-direction:column; align-items:center; gap:2px; }
    .sticker-pick-btn .em { font-size:23px; }
    .sticker-pick-btn .tx { font-size:9px; font-weight:800; }
    .chat-input-row { display:flex; gap:7px; align-items:center; }
    .chat-input-row input { margin:0; flex:1; }

    .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); gap:12px; }
    .toast { position:fixed; top:14px; left:50%; transform:translateX(-50%); z-index:99; padding:10px 18px; border-radius:14px; font-size:12.5px; font-weight:800; background:rgba(8,12,26,0.96); border:1px solid var(--accent); color:#fff; display:none; box-shadow:0 10px 28px rgba(0,0,0,0.55); animation:slideDown 0.2s ease; }
    .toast.err { border-color:#f43f5e; color:#fecdd3; }
    .toast.ok { border-color:#10b981; color:#a7f3d0; }
    .modal { position:fixed; inset:0; background:rgba(0,0,0,0.84); backdrop-filter:blur(7px); display:flex; align-items:center; justify-content:center; padding:12px; z-index:80; }
    .modal-box { width:100%; max-width:740px; max-height:86vh; border-radius:20px; background:#0a1024; border:1px solid var(--accent); display:flex; flex-direction:column; overflow:hidden; animation:cardPop 0.24s ease; }
    .modal-box.sm { max-width:340px; }
    .modal-head { display:flex; justify-content:space-between; align-items:center; padding:11px 15px; border-bottom:1px solid rgba(255,255,255,0.14); }
    .modal-body { padding:14px; overflow:auto; }
    .hidden { display:none !important; }
    .open-tg-card { max-width:410px; margin:60px auto; text-align:center; padding:28px 20px; border-radius:24px; }
  </style>
</head>
<body>
  <div id="topLoader"></div>
  <div id="globalLoader">
    <div class="spinner"></div>
    <div style="font-size:13px;font-weight:800;letter-spacing:0.05em;color:var(--accent);" id="globalLoaderText">Connecting Prime App...</div>
  </div>
  <canvas id="bgCanvas"></canvas>
  <div class="aurora a1"></div>
  <div class="aurora a2"></div>

  <div class="container">
    <div class="topbar glass">
      <div class="brand">
        <div class="brand-icon">⚡</div>
        <div class="brand-txt">HTML HOST VIP</div>
      </div>
      <div style="display:flex;align-items:center;gap:7px;" id="topbarRight"></div>
    </div>

    <div id="noticeBar" class="notice-bar hidden"></div>
    <div id="channelsBar" class="channel-bar hidden"></div>

    <div id="outsideTgView" class="card glass open-tg-card hidden">
      <div style="font-size:50px;margin-bottom:8px;">🤖</div>
      <h2>Open in Telegram Bot</h2>
      <p class="muted" style="margin-bottom:16px;">Login page की ज़रूरत नहीं! इस Mini App को सीधे अपने Telegram Bot के <b>Open App</b> बटन से खोलें।</p>
      <a class="btn btn-primary" id="openBotLink" href="https://t.me/{{ support_username }}" target="_blank" style="width:100%;padding:13px;">🚀 Open Telegram Bot</a>
    </div>

    <div id="appView" class="hidden">
      <div id="tab-host" class="glow-frame">
        <div class="card glass">
          <h2>🚀 Host New HTML Site</h2>
          <p class="muted" id="hostCostHint" style="margin-top:0;"></p>
          <div class="stats-row">
            <div class="stat-box"><div class="stat-num" id="dashBalance">0</div><div class="stat-lbl">Balance</div></div>
            <div class="stat-box"><div class="stat-num" id="dashSitesCount">0</div><div class="stat-lbl">Sites</div></div>
            <div class="stat-box"><div class="stat-num" id="dashTotalViews">0</div><div class="stat-lbl">Views</div></div>
            <div class="stat-box"><div class="stat-num" id="dashReferCount">0</div><div class="stat-lbl">Refers</div></div>
          </div>
          <label>Site Name</label>
          <input id="siteName" type="text" placeholder="e.g. cyber-game" />
          <label>Upload .html File</label>
          <input id="htmlFile" type="file" accept=".html,.htm" />
          <label>Ya Direct HTML Code Paste Karein</label>
          <textarea id="htmlCode" rows="4" placeholder="<h1 style='font-family:sans-serif;text-align:center;color:#00f2fe;margin-top:40px;'>Hello VIP!</h1>"></textarea>
          <div class="live-preview-wrap">
            <div class="live-preview-head">
              <span>👁️ LIVE PREVIEW</span>
              <button class="btn btn-glass btn-sm" id="togglePreviewBtn" type="button">Hide</button>
            </div>
            <iframe id="liveSplitFrame" class="live-preview-frame" sandbox="allow-scripts"></iframe>
          </div>
          <button class="btn btn-primary" style="width:100%;padding:13px;" id="hostBtn" type="button">⚡ Host Now & Get Live Link</button>
          <div id="lastHostedBox" class="hidden" style="margin-top:12px;"></div>
        </div>
      </div>

      <div id="tab-files" class="card glass hidden">
        <h2>📂 Meri Hosted Sites</h2>
        <input id="myFileSearch" type="text" placeholder="🔍 Search site..." />
        <div id="myFilesList"></div>
      </div>

      <div id="tab-chat" class="card glass hidden">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:9px;">
          <div>
            <h2 style="margin:0;">💬 Global Chat</h2>
            <div class="muted" style="font-size:11px;">Unique colors • Stickers • Self-Delete</div>
          </div>
          <div style="display:flex;gap:6px;">
            <button class="btn btn-glass btn-sm" id="chatRefreshBtn" type="button">↻</button>
            <button class="btn btn-danger btn-sm hidden" id="chatClearBtn" type="button">Clear</button>
          </div>
        </div>
        <div class="chat-box" id="chatBox"><p class="muted" style="text-align:center;margin:auto;">Loading chat...</p></div>
        <div id="stickerPicker" class="sticker-picker hidden"></div>
        <div class="chat-input-row">
          <button class="btn btn-glass" id="stickerToggleBtn" type="button" style="padding:9px 11px;font-size:16px;">😊</button>
          <input id="chatInput" type="text" maxlength="500" placeholder="Message likhein..." />
          <button class="btn btn-primary" id="chatSendBtn" type="button">Send</button>
        </div>
      </div>

      <div id="tab-wallet" class="card glass hidden">
        <h2>🎁 Refer &amp; Wallet</h2>
        <div class="stats-row" style="grid-template-columns:repeat(3,1fr);">
          <div class="stat-box"><div class="stat-num" id="myBalanceBig">0</div><div class="stat-lbl">Balance</div></div>
          <div class="stat-box"><div class="stat-num" id="myPublicIdBig">000000</div><div class="stat-lbl">Unique ID</div></div>
          <div class="stat-box"><div class="stat-num" id="myReferEarnedBig">₹0</div><div class="stat-lbl">Earned</div></div>
        </div>
        <div class="refer-box">
          <div style="font-weight:900;font-size:15px;">🎁 Per Refer: <span id="referBonusLbl">₹5.5</span></div>
          <div class="muted">Apna link share karein aur har valid join par bonus paayein!</div>
          <div class="refer-link" id="referLinkBox">Loading...</div>
          <div style="display:flex;gap:7px;flex-wrap:wrap;">
            <button class="btn btn-primary btn-sm" id="copyRefBtn" type="button">📋 Copy Link</button>
            <a class="btn btn-green btn-sm" id="shareRefBtn" target="_blank">📤 Share TG</a>
          </div>
        </div>
        <div style="display:flex;gap:7px;flex-wrap:wrap;margin-bottom:13px;">
          <a class="btn btn-gold" href="https://t.me/{{ support_username }}" target="_blank">💸 Add Money (@{{ support_username }})</a>
          <button class="btn btn-glass" id="copyIdBtn" type="button">Copy ID</button>
        </div>
        <h3>🎟️ Redeem Promo Code</h3>
        <div style="display:flex;gap:7px;margin-bottom:13px;">
          <input id="redeemInput" type="text" placeholder="Enter code" style="margin:0;text-transform:uppercase;" />
          <button class="btn btn-purple" id="redeemBtn" type="button">Claim</button>
        </div>
        <h3>📜 Activity Log</h3>
        <div id="txList"></div>
      </div>

      <div id="tab-clone" class="card glass hidden">
        <h2>🤖 Clone Your Own Bot</h2>
        <div class="clone-hero">
          <div style="font-weight:900;font-size:14.5px;margin-bottom:4px;">⚡ Instant Same-to-Same Bot Clone</div>
          <div class="muted">BotFather se naya bot banakar uska <b>API Token</b> aur apna <b>Telegram Admin ID</b> daalein—aapka apna Admin Panel aur Mini App turant live ho jayega!</div>
        </div>
        <label>Your Admin Telegram User ID</label>
        <input id="cloneAdminId" type="number" placeholder="e.g. 6192397919" />
        <label>Telegram Bot Token (from @BotFather)</label>
        <input id="cloneBotToken" type="text" placeholder="1234567890:AAH..." autocomplete="off" />
        <button class="btn btn-purple" style="width:100%;padding:13px;" id="cloneSubmitBtn" type="button">🚀 Launch My Clone Bot</button>
        <h3 style="margin-top:16px;">🤖 My Cloned Bots</h3>
        <div id="myClonesList"><p class="muted">Abhi koi cloned bot nahi hai.</p></div>
      </div>

      <div id="tab-profile" class="card glass hidden">
        <h2>👤 My Profile</h2>
        <div class="profile-hero">
          <img id="profileAvatarImg" class="avatar-big" alt="Avatar" />
          <div style="flex:1;min-width:160px;">
            <div style="font-size:19px;font-weight:900;" id="profileDisplayTitle">User</div>
            <div class="muted" id="profileSubInfo">ID: —</div>
            <div style="margin-top:8px;display:flex;gap:7px;flex-wrap:wrap;">
              <label class="btn btn-primary btn-sm" style="margin:0;cursor:pointer;">📸 Photo<input id="avatarInput" type="file" accept="image/*" style="display:none;" /></label>
              <button class="btn btn-glass btn-sm" id="copyProfileIdBtn" type="button">Copy ID</button>
            </div>
          </div>
        </div>
        <label>Display Name</label>
        <div style="display:flex;gap:7px;margin-bottom:13px;">
          <input id="displayNameInput" type="text" style="margin:0;" />
          <button class="btn btn-primary" id="saveNameBtn" type="button">Save</button>
        </div>
        <h3>🎨 Prime Glass Theme</h3>
        <div class="theme-grid">
          <button class="theme-chip" data-set-theme="cyber" type="button"><span class="theme-dot" style="background:#00f2fe"></span>Cyber</button>
          <button class="theme-chip" data-set-theme="purple" type="button"><span class="theme-dot" style="background:#d946ef"></span>Purple</button>
          <button class="theme-chip" data-set-theme="emerald" type="button"><span class="theme-dot" style="background:#10b981"></span>Emerald</button>
          <button class="theme-chip" data-set-theme="gold" type="button"><span class="theme-dot" style="background:#facc15"></span>Gold</button>
          <button class="theme-chip" data-set-theme="rose" type="button"><span class="theme-dot" style="background:#fb7185"></span>Rose</button>
        </div>
      </div>

      <div id="tab-admin" class="hidden">
        <div class="card glass">
          <h3>📣 Broadcast to ALL Bots (Main + All Clones)</h3>
          <textarea id="admBroadcastAll" rows="2" placeholder="Sabhi users (main bot + saare cloned bots) ko message bhejein..."></textarea>
          <button class="btn btn-danger" style="width:100%;" id="admBroadcastAllBtn" type="button">🚀 Send Global Broadcast</button>
        </div>
        <div class="card glass">
          <h3>🤖 All Cloned Bots</h3>
          <div id="admClonesList"></div>
        </div>
        <div class="card glass">
          <h3>📣 Notice Banner</h3>
          <input id="admNoticeInput" type="text" placeholder="Empty = hide" />
          <button class="btn btn-gold btn-sm" id="admNoticeBtn" type="button">Update Notice</button>
        </div>
        <div class="grid">
          <div class="card glass">
            <h3>⚙️ Refer, Bonus &amp; Host Cost</h3>
            <label>Per Refer Bonus (₹)</label><input id="admReferBonus" type="number" step="0.1" min="0" />
            <label>Welcome Bonus (₹)</label><input id="admLoginBonus" type="number" step="0.1" min="0" />
            <label>Host Cost (₹)</label><input id="admHostCost" type="number" step="0.1" min="0" />
            <button class="btn btn-primary" style="width:100%;" id="admSaveBtn" type="button">💾 Save Settings</button>
          </div>
          <div class="card glass">
            <h3>💵 Add / Cut Money</h3>
            <label>6-digit ID / TG ID / Username</label><input id="admMoneyTarget" type="text" />
            <label>Amount (+/-)</label><input id="admMoneyAmt" type="number" step="0.1" />
            <button class="btn btn-gold" style="width:100%;" id="admMoneyBtn" type="button">⚡ Update Balance</button>
          </div>
        </div>
        <div class="card glass">
          <h3>🎟️ Promo Codes</h3>
          <div style="display:grid;grid-template-columns:1fr 1fr 1fr auto;gap:6px;">
            <input id="admPromoCode" type="text" placeholder="CODE" style="margin:0;text-transform:uppercase;" />
            <input id="admPromoAmt" type="number" step="0.1" placeholder="₹" style="margin:0;" />
            <input id="admPromoMax" type="number" value="50" style="margin:0;" />
            <button class="btn btn-purple" id="admPromoBtn" type="button">Add</button>
          </div>
          <div id="admPromosList" style="margin-top:9px;"></div>
        </div>
        <div class="card glass">
          <h3>📢 Main Bot Channels</h3>
          <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:6px;">
            <input id="admChName" type="text" placeholder="Name" style="margin:0;" />
            <input id="admChUrl" type="text" placeholder="https://t.me/..." style="margin:0;" />
            <button class="btn btn-primary" id="admAddChBtn" type="button">Add</button>
          </div>
          <div id="admChannelsList" style="margin-top:9px;"></div>
        </div>
        <div class="card glass">
          <h3>📂 All Files</h3>
          <input id="admFileSearch" type="text" placeholder="🔍 Search..." />
          <div id="admFilesList"></div>
        </div>
        <div class="card glass">
          <h3>👥 All Users</h3>
          <div id="admUsersList"></div>
        </div>
      </div>
    </div>
  </div>

  <nav class="bottom-dock hidden" id="bottomDock">
    <button class="dock-btn active" data-tab="host" type="button"><span class="ico">🌐</span>Host</button>
    <button class="dock-btn" data-tab="files" type="button"><span class="ico">📂</span>Files</button>
    <button class="dock-btn" data-tab="chat" type="button"><span class="ico">💬</span>Chat</button>
    <button class="dock-btn" data-tab="wallet" type="button"><span class="ico">🎁</span>Refer</button>
    <button class="dock-btn" data-tab="clone" type="button"><span class="ico">🤖</span>Clone</button>
    <button class="dock-btn" data-tab="profile" type="button"><span class="ico">👤</span>Me</button>
    <button class="dock-btn hidden" id="adminDockBtn" data-tab="admin" type="button"><span class="ico">👑</span>Admin</button>
  </nav>

  <div class="modal hidden" id="editModal">
    <div class="modal-box">
      <div class="modal-head"><b id="editModalTitle">✏️ Edit Site</b><button class="btn btn-danger btn-sm" id="closeEditBtn" type="button">Close</button></div>
      <div class="modal-body">
        <label>Site Name</label><input id="editSiteName" type="text" />
        <label>Upload Replacement .html</label><input id="editHtmlFile" type="file" accept=".html,.htm" />
        <label>HTML Code</label><textarea id="editHtmlCode" rows="9"></textarea>
        <button class="btn btn-primary" style="width:100%;" id="saveEditBtn" type="button">💾 Save Update</button>
      </div>
    </div>
  </div>

  <div class="modal hidden" id="qrModal">
    <div class="modal-box sm">
      <div class="modal-head"><b>📱 QR Code</b><button class="btn btn-danger btn-sm" id="closeQrBtn" type="button">Close</button></div>
      <div class="modal-body" style="text-align:center;">
        <img id="qrImg" alt="QR" style="width:190px;height:190px;border-radius:12px;background:#fff;padding:7px;margin-bottom:8px;" />
        <div class="muted" id="qrUrlText" style="word-break:break-all;margin-bottom:10px;"></div>
        <div style="display:flex;gap:7px;justify-content:center;">
          <button class="btn btn-primary btn-sm" id="qrCopyBtn" type="button">Copy</button>
          <a class="btn btn-green btn-sm" id="qrShareBtn" target="_blank">Share TG</a>
        </div>
      </div>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
    if (tg) { try { tg.ready(); tg.expand(); } catch (e) {} }
    function haptic(type = "light") { try { tg?.HapticFeedback?.impactOccurred(type); } catch (e) {} }

    const DEFAULT_AVATAR = "data:image/svg+xml;utf8," + encodeURIComponent(
      `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop stop-color='#00f2fe'/><stop offset='1' stop-color='#7c3aed'/></linearGradient></defs><rect width='100' height='100' rx='50' fill='url(#g)'/><circle cx='50' cy='38' r='18' fill='#fff'/><path d='M20 84c6-18 22-24 30-24s24 6 30 24' fill='#fff'/></svg>`
    );

    (function () {
      const c = document.getElementById("bgCanvas"), ctx = c.getContext("2d");
      let w = 0, h = 0, pts = [];
      function resize() {
        w = c.width = window.innerWidth; h = c.height = window.innerHeight;
        pts = Array.from({ length: Math.min(20, Math.floor((w * h) / 48000)) }, () => ({ x: Math.random()*w, y: Math.random()*h, vx: (Math.random()-0.5)*0.35, vy: (Math.random()-0.5)*0.35, r: Math.random()*2+0.8 }));
      }
      function draw() {
        if (document.hidden) { requestAnimationFrame(draw); return; }
        const ac = window.__vipAccent || "#00f2fe";
        ctx.clearRect(0, 0, w, h);
        for (const p of pts) {
          p.x += p.vx; p.y += p.vy;
          if (p.x < 0 || p.x > w) p.vx *= -1; if (p.y < 0 || p.y > h) p.vy *= -1;
          ctx.fillStyle = ac; ctx.globalAlpha = 0.45; ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI*2); ctx.fill();
        }
        ctx.globalAlpha = 1; requestAnimationFrame(draw);
      }
      window.addEventListener("resize", resize); resize(); draw();
    })();

    function fmtM(v) { const n = Math.round(Number(v||0)*100)/100; return Number.isInteger(n) ? String(n) : String(n); }
    function applyTheme(t) { document.documentElement.setAttribute("data-theme", t || "cyber"); window.__vipAccent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#00f2fe"; }
    function setTopLoading(on) { const el = document.getElementById("topLoader"); if (on) el.classList.add("active"); else { el.style.width="100%"; setTimeout(()=>{ el.classList.remove("active"); el.style.width="0"; }, 220); } }
    function setGlobalLoading(on, text) { if (text) document.getElementById("globalLoaderText").textContent = text; document.getElementById("globalLoader").classList.toggle("hidden", !on); }
    function toast(msg, isErr=false) { const el = document.getElementById("toast"); el.textContent = msg; el.className = "toast "+(isErr?"err":"ok"); el.style.display = "block"; setTimeout(()=>{ el.style.display="none"; }, 2800); }
    function copyText(txt) { haptic("light"); if (navigator.clipboard) navigator.clipboard.writeText(txt).then(()=>toast("Copied!")).catch(()=>{}); else toast(txt); }
    function escHtml(s) { return String(s||"").replace(/[&<>"']/g, m => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m])); }
    function showTab(name) {
      haptic("light");
      document.querySelectorAll("#bottomDock .dock-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
      ["host","files","chat","wallet","clone","profile","admin"].forEach(t => document.getElementById("tab-"+t).classList.toggle("hidden", t !== name));
      window.scrollTo({ top: 0, behavior: "smooth" });
    }

    const USER_COLORS = ["#38bdf8","#a78bfa","#34d399","#fbbf24","#fb7185","#22d3ee","#c084fc","#4ade80","#fb923c","#f472b6","#60a5fa","#2dd4bf","#facc15","#e879f9"];
    function getUserColor(seed) { const s = String(seed||"u"); let h=0; for(let i=0;i<s.length;i++) h=((h<<5)-h)+s.charCodeAt(i); return USER_COLORS[Math.abs(h)%USER_COLORS.length]; }
    function hexToRgba(hex,a) { const n=parseInt(hex.replace("#",""),16); return `rgba(${(n>>16)&255},${(n>>8)&255},${n&255},${a})`; }

    const STICKERS = [
      {id:"fire",em:"🔥",label:"OP Bhai",col:"#fb923c"},{id:"king",em:"👑",label:"VIP King",col:"#facc15"},
      {id:"love",em:"❤️",label:"Love",col:"#fb7185"},{id:"haha",em:"😂",label:"Haha",col:"#fde047"},
      {id:"rocket",em:"🚀",label:"Pro Dev",col:"#38bdf8"},{id:"gem",em:"💎",label:"Rich VIP",col:"#22d3ee"},
      {id:"hi",em:"👋",label:"Hello!",col:"#4ade80"},{id:"thanks",em:"🙏",label:"Thanks",col:"#c084fc"},
      {id:"party",em:"🎉",label:"Party",col:"#f472b6"},{id:"cool",em:"😎",label:"Swag",col:"#60a5fa"},
      {id:"hundred",em:"💯",label:"100%",col:"#f87171"},{id:"bolt",em:"⚡",label:"Fast!",col:"#00f2fe"},
      {id:"deal",em:"🤝",label:"Done!",col:"#34d399"},{id:"omg",em:"😱",label:"OMG!",col:"#a78bfa"},
      {id:"salute",em:"🫡",label:"Respect",col:"#2dd4bf"},{id:"boom",em:"💥",label:"Boom!",col:"#fb923c"}
    ];
    const STICKER_MAP = Object.fromEntries(STICKERS.map(s=>[s.id,s]));

    let STATE=null, ADMIN_CACHE=null, EDITING_ID=null, __chatTimer=null, __chatActive=false, __lastChatSig="";

    document.querySelectorAll("#bottomDock .dock-btn").forEach(b => b.addEventListener("click", () => {
      showTab(b.dataset.tab);
      __chatActive = (b.dataset.tab === "chat");
      clearInterval(__chatTimer);
      if (__chatActive) { loadChat(true); __chatTimer = setInterval(()=>{ if(!document.hidden && __chatActive) loadChat(false); }, 3500); }
      if (b.dataset.tab === "clone") loadMyClones();
      if (b.dataset.tab === "admin") loadAdmin();
    }));

    document.getElementById("closeEditBtn").addEventListener("click", ()=>document.getElementById("editModal").classList.add("hidden"));
    document.getElementById("closeQrBtn").addEventListener("click", ()=>document.getElementById("qrModal").classList.add("hidden"));

    const liveFrame = document.getElementById("liveSplitFrame"), htmlCodeInput = document.getElementById("htmlCode");
    function updateSplitPreview() { liveFrame.srcdoc = htmlCodeInput.value.trim() || "<body style='font-family:sans-serif;display:grid;place-items:center;height:100vh;margin:0;color:#64748b'>Live Preview ⚡</body>"; }
    let __pvT=null; htmlCodeInput.addEventListener("input", ()=>{ clearTimeout(__pvT); __pvT=setTimeout(updateSplitPreview,220); });
    updateSplitPreview();
    document.getElementById("togglePreviewBtn").addEventListener("click", e => { const h=liveFrame.classList.toggle("hidden"); e.target.textContent=h?"Show":"Hide"; });
    document.getElementById("htmlFile").addEventListener("change", async e => { const f=e.target.files[0]; if(f) liveFrame.srcdoc = await f.text(); });

    function openQr(url) {
      document.getElementById("qrImg").src = "https://api.qrserver.com/v1/create-qr-code/?size=200x200&data="+encodeURIComponent(url);
      document.getElementById("qrUrlText").textContent = url;
      document.getElementById("qrShareBtn").href = "https://t.me/share/url?url="+encodeURIComponent(url);
      document.getElementById("qrCopyBtn").onclick = ()=>copyText(url);
      document.getElementById("qrModal").classList.remove("hidden");
    }

    function renderStickerPicker() {
      const p = document.getElementById("stickerPicker");
      if (p.dataset.ready) return;
      p.innerHTML = STICKERS.map(s=>`<button class="sticker-pick-btn" data-stk="${s.id}" type="button"><span class="em">${s.em}</span><span class="tx">${s.label}</span></button>`).join("");
      p.querySelectorAll("[data-stk]").forEach(btn=>btn.addEventListener("click", ()=>{ p.classList.add("hidden"); sendChatRaw(`[STICKER:${btn.dataset.stk}]`); }));
      p.dataset.ready = "1";
    }
    document.getElementById("stickerToggleBtn").addEventListener("click", ()=>{ renderStickerPicker(); document.getElementById("stickerPicker").classList.toggle("hidden"); });

    async function loadChat(forceScroll=false) {
      if (!STATE?.logged_in) return;
      const r = await fetch("/api/chat"); if (!r.ok) return;
      const d = await r.json(), box = document.getElementById("chatBox"), me = STATE.user;
      document.getElementById("chatClearBtn").classList.toggle("hidden", !me.is_admin);
      const sig = d.messages.map(m=>m.id).join(",");
      if (!forceScroll && sig === __lastChatSig && d.messages.length) return;
      if (!d.messages.length) { box.innerHTML = `<p class="muted" style="text-align:center;margin:auto;">Pehla message ya sticker bhejein! 👋</p>`; __lastChatSig=""; return; }
      const nearBottom = (box.scrollHeight - box.scrollTop - box.clientHeight) < 130, isFirst = __lastChatSig==="";
      box.innerHTML = d.messages.map(m => {
        const isMe = m.user_id === me.id, canDel = isMe || me.is_admin;
        const uc = getUserColor(m.user_id || m.username), ub = hexToRgba(uc, isMe?0.18:0.11);
        const delBtn = canDel ? `<button class="chat-del" data-cdel="${m.id}" type="button">🗑️</button>` : "";
        const sm = String(m.message||"").match(/^\[STICKER:([a-z0-9_]+)\]$/i);
        const stk = sm ? STICKER_MAP[sm[1].toLowerCase()] : null;
        const body = stk ? `<div class="sticker-card" style="--s-col:${stk.col}"><span class="sticker-emoji">${stk.em}</span><span class="sticker-lbl">${escHtml(stk.label)}</span></div>` : `<div>${escHtml(m.message)}</div>`;
        return `<div class="chat-msg ${isMe?'me':''} ${stk?'sticker-msg':''}" style="--u-color:${uc};--u-bg:${ub}">
          <img class="chat-av" src="${m.avatar||DEFAULT_AVATAR}" alt="av" />
          <div class="chat-bubble"><div class="chat-meta" style="justify-content:${isMe?'flex-end':'flex-start'}"><span class="chat-user-dot" style="background:${uc}"></span><b style="color:${uc}">${escHtml(m.display_name||m.username)}${m.is_admin?' 👑':''}</b><span>${escHtml(m.created_at)}</span>${delBtn}</div>${body}</div></div>`;
      }).join("");
      box.querySelectorAll("[data-cdel]").forEach(b=>b.addEventListener("click", async ()=>{
        const rr = await fetch(`/api/chat/${b.dataset.cdel}/delete`, {method:"POST"});
        if(!rr.ok) return toast("Delete fail",true);
        __lastChatSig="__f__"; loadChat(false);
      }));
      if (forceScroll || isFirst || nearBottom) box.scrollTop = box.scrollHeight;
      __lastChatSig = sig;
    }
    async function sendChatRaw(msg) {
      if (!msg) return;
      haptic("light");
      const r = await fetch("/api/chat", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({message:msg})});
      const d = await r.json(); if(!r.ok) return toast(d.error||"Send fail",true);
      __lastChatSig="__f__"; loadChat(true);
    }
    async function sendChatMsg() { const i=document.getElementById("chatInput"),m=i.value.trim(); if(!m) return; i.value=""; document.getElementById("stickerPicker").classList.add("hidden"); await sendChatRaw(m); }
    document.getElementById("chatSendBtn").addEventListener("click", sendChatMsg);
    document.getElementById("chatInput").addEventListener("keydown", e=>{ if(e.key==="Enter") sendChatMsg(); });
    document.getElementById("chatRefreshBtn").addEventListener("click", ()=>{ __lastChatSig="__f__"; loadChat(true); });
    document.getElementById("chatClearBtn").addEventListener("click", async ()=>{ await fetch("/api/chat/clear",{method:"POST"}); __lastChatSig=""; loadChat(true); });

    async function loadMyClones() {
      const r = await fetch("/api/clones/mine"); if(!r.ok) return;
      const d = await r.json();
      const el = document.getElementById("myClonesList");
      el.innerHTML = d.clones?.length ? d.clones.map(c => `
        <div class="item-row">
          <div class="item-meta">
            <div class="item-title">🤖 @${escHtml(c.bot_username)} <span class="badge ${c.is_active?'':'ban'}">${c.is_active?'ACTIVE':'PAUSED'}</span></div>
            <div class="item-sub">Admin ID: ${c.admin_tg_id} • ${c.created_at}</div>
          </div>
          <div style="display:flex;gap:5px;">
            <a class="btn btn-primary btn-sm" href="https://t.me/${c.bot_username}" target="_blank">Open</a>
            <button class="btn btn-danger btn-sm" data-cdelbot="${c.id}" type="button">Del</button>
          </div>
        </div>`).join("") : `<p class="muted">Abhi koi cloned bot nahi hai.</p>`;
      el.querySelectorAll("[data-cdelbot]").forEach(b=>b.addEventListener("click", async ()=>{
        await fetch(`/api/clones/${b.dataset.cdelbot}/delete`, {method:"POST"});
        toast("🗑️ Clone bot deleted"); loadMyClones();
      }));
    }
    document.getElementById("cloneSubmitBtn").addEventListener("click", async ()=>{
      const admin_tg_id = document.getElementById("cloneAdminId").value.trim() || String(STATE?.user?.tg_id || "");
      const bot_token = document.getElementById("cloneBotToken").value.trim();
      if (!bot_token) return toast("Bot Token daalein!", true);
      setTopLoading(true);
      const r = await fetch("/api/clones/create", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({admin_tg_id, bot_token})});
      const d = await r.json(); setTopLoading(false);
      if (!r.ok) return toast(d.error || "Clone failed", true);
      haptic("medium");
      toast(`🎉 @${d.bot_username} Clone Live!`);
      document.getElementById("cloneBotToken").value = "";
      loadMyClones();
    });

    async function loadMe() {
      setTopLoading(true);
      try {
        const res = await fetch("/api/me"), data = await res.json();
        STATE = data;
        if (data.bot_username) document.getElementById("openBotLink").href = "https://t.me/"+data.bot_username;
        const nb = document.getElementById("noticeBar");
        if (data.notice) { nb.classList.remove("hidden"); nb.textContent = "📣 "+data.notice; } else nb.classList.add("hidden");
        const cb = document.getElementById("channelsBar");
        if (data.channels?.length) { cb.classList.remove("hidden"); cb.innerHTML = data.channels.map(c=>`<a class="channel-chip" href="${c.url}" target="_blank">📢 ${escHtml(c.name)}</a>`).join(""); } else cb.classList.add("hidden");

        if (!data.logged_in) {
          document.getElementById("outsideTgView").classList.remove("hidden");
          document.getElementById("appView").classList.add("hidden");
          document.getElementById("bottomDock").classList.add("hidden");
          return;
        }
        const u = data.user; applyTheme(u.theme);
        document.getElementById("outsideTgView").classList.add("hidden");
        document.getElementById("appView").classList.remove("hidden");
        document.getElementById("bottomDock").classList.remove("hidden");
        document.getElementById("adminDockBtn").classList.toggle("hidden", !u.is_admin);
        document.getElementById("cloneAdminId").value = u.tg_id || "";
        const av = u.avatar || DEFAULT_AVATAR;
        document.getElementById("topbarRight").innerHTML = `<span class="pill">${u.is_admin?'👑 VIP':'₹'+fmtM(u.balance)}</span><img src="${av}" class="mini-avatar" id="topAv" />`;
        document.getElementById("topAv").addEventListener("click", ()=>showTab("profile"));

        const views = data.files.reduce((s,f)=>s+(f.views||0),0);
        document.getElementById("hostCostHint").textContent = u.is_admin ? "👑 Master Admin: Unlimited Free Hosting!" : `Per host: ₹${fmtM(data.host_cost)} • Refer bonus: ₹${fmtM(data.refer_bonus)}`;
        document.getElementById("dashBalance").textContent = u.is_admin ? "∞" : "₹"+fmtM(u.balance);
        document.getElementById("dashSitesCount").textContent = data.files.length;
        document.getElementById("dashTotalViews").textContent = views;
        document.getElementById("dashReferCount").textContent = u.refer_count || 0;
        document.getElementById("myBalanceBig").textContent = u.is_admin ? "∞" : "₹"+fmtM(u.balance);
        document.getElementById("myPublicIdBig").textContent = u.public_id;
        document.getElementById("myReferEarnedBig").textContent = "₹"+fmtM(u.refer_earned||0);
        document.getElementById("referBonusLbl").textContent = "₹"+fmtM(data.refer_bonus);
        const refLink = data.bot_username ? `https://t.me/${data.bot_username}?start=ref_${u.tg_id}` : "";
        document.getElementById("referLinkBox").textContent = refLink || "Set BOT_TOKEN first";
        document.getElementById("copyRefBtn").onclick = ()=>copyText(refLink);
        document.getElementById("shareRefBtn").href = `https://t.me/share/url?url=${encodeURIComponent(refLink)}&text=${encodeURIComponent("Free HTML Hosting + ₹"+fmtM(data.refer_bonus)+" Bonus!")}`;

        document.getElementById("profileAvatarImg").src = av;
        document.getElementById("profileDisplayTitle").textContent = u.display_name || u.username;
        document.getElementById("profileSubInfo").textContent = `@${u.username} • ID: ${u.public_id}`;
        document.getElementById("displayNameInput").value = u.display_name || u.username;
        document.getElementById("txList").innerHTML = data.transactions?.length ? data.transactions.map(t=>`<div class="item-row"><div class="item-meta"><div class="item-title">${escHtml(t.note)}</div><div class="item-sub">${t.created_at}</div></div><b style="color:${t.amount>=0?'#10b981':'#f43f5e'}">${t.amount>=0?'+':''}₹${fmtM(t.amount)}</b></div>`).join("") : `<p class="muted">No activity yet.</p>`;
        renderMyFiles();
      } finally {
        setTopLoading(false); setGlobalLoading(false);
      }
    }

    function renderMyFiles() {
      const q = document.getElementById("myFileSearch").value.trim().toLowerCase();
      const files = (STATE?.files||[]).filter(f=>f.display_name.toLowerCase().includes(q)||f.slug.includes(q));
      const el = document.getElementById("myFilesList");
      el.innerHTML = files.length ? files.map(f=>`<div class="item-row"><div class="item-meta"><div class="item-title">${escHtml(f.display_name)} <span class="badge">👁️ ${f.views}</span></div><div class="item-sub"><a href="${f.url}" target="_blank">${f.url}</a></div></div>
        <div style="display:flex;gap:5px;flex-wrap:wrap;"><a class="btn btn-primary btn-sm" href="${f.url}" target="_blank">Open</a><button class="btn btn-purple btn-sm" data-edit="${f.id}" type="button">Edit</button><button class="btn btn-gold btn-sm" data-qr="${f.url}" type="button">QR</button><button class="btn btn-danger btn-sm" data-del="${f.id}" type="button">Del</button></div></div>`).join("") : `<p class="muted">No files found.</p>`;
      el.querySelectorAll("[data-qr]").forEach(b=>b.addEventListener("click",()=>openQr(b.dataset.qr)));
      el.querySelectorAll("[data-edit]").forEach(b=>b.addEventListener("click",()=>openEditModal(Number(b.dataset.edit))));
      el.querySelectorAll("[data-del]").forEach(b=>b.addEventListener("click",()=>deleteFile(b.dataset.del)));
    }
    document.getElementById("myFileSearch").addEventListener("input", renderMyFiles);
    document.getElementById("copyIdBtn").addEventListener("click", ()=>STATE?.user && copyText(STATE.user.public_id));
    document.getElementById("copyProfileIdBtn").addEventListener("click", ()=>STATE?.user && copyText(STATE.user.public_id));

    document.querySelectorAll("[data-set-theme]").forEach(btn=>btn.addEventListener("click", async ()=>{
      haptic("light"); applyTheme(btn.dataset.setTheme);
      await fetch("/api/profile",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({theme:btn.dataset.setTheme})});
      toast("🎨 Theme saved!");
    }));
    document.getElementById("saveNameBtn").addEventListener("click", async ()=>{
      const n=document.getElementById("displayNameInput").value.trim(); if(!n) return;
      await fetch("/api/profile",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({display_name:n})});
      toast("✅ Name updated!"); loadMe();
    });
    document.getElementById("avatarInput").addEventListener("change", e=>{
      const f=e.target.files[0]; if(!f||f.size>1024*1024) return toast("Photo 1MB se chhota rakhein!",true);
      const r=new FileReader(); r.onload=async()=>{ await fetch("/api/profile",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({avatar:r.result})}); toast("📸 Updated!"); loadMe(); }; r.readAsDataURL(f);
    });
    document.getElementById("redeemBtn").addEventListener("click", async ()=>{
      const code=document.getElementById("redeemInput").value.trim().toUpperCase(); if(!code) return;
      const r=await fetch("/api/redeem",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({code})});
      const d=await r.json(); if(!r.ok) return toast(d.error||"Invalid",true);
      toast(`🎉 +₹${fmtM(d.amount)} added!`); document.getElementById("redeemInput").value=""; loadMe();
    });

    async function openEditModal(id) {
      EDITING_ID=id;
      const r=await fetch(`/api/files/${id}`), d=await r.json();
      if(!r.ok) return toast(d.error||"Fail",true);
      document.getElementById("editModalTitle").textContent="✏️ Edit: "+d.display_name;
      document.getElementById("editSiteName").value=d.display_name;
      document.getElementById("editHtmlCode").value=d.html;
      document.getElementById("editModal").classList.remove("hidden");
    }
    document.getElementById("saveEditBtn").addEventListener("click", async ()=>{
      if(!EDITING_ID) return;
      const form=new FormData(); form.append("name",document.getElementById("editSiteName").value.trim()); form.append("html_code",document.getElementById("editHtmlCode").value);
      const f=document.getElementById("editHtmlFile").files[0]; if(f) form.append("file",f);
      const r=await fetch(`/api/files/${EDITING_ID}/update`,{method:"POST",body:form});
      if(!r.ok) return toast("Update fail",true);
      toast("✅ Site updated!"); document.getElementById("editModal").classList.add("hidden"); loadMe();
    });
    async function deleteFile(id) { await fetch(`/api/files/${id}/delete`,{method:"POST"}); toast("🗑️ Deleted!"); loadMe(); if(STATE?.user?.is_admin) loadAdmin(); }

    document.getElementById("hostBtn").addEventListener("click", async ()=>{
      const name=document.getElementById("siteName").value.trim(), f=document.getElementById("htmlFile"), code=document.getElementById("htmlCode").value.trim();
      if(!name) return toast("Site ka naam daalein!",true);
      if(!f.files.length&&!code) return toast("HTML file ya code daalein!",true);
      const form=new FormData(); form.append("name",name); if(f.files.length) form.append("file",f.files[0]); if(code) form.append("html_code",code);
      setTopLoading(true);
      const r=await fetch("/api/host",{method:"POST",body:form}), d=await r.json();
      setTopLoading(false);
      if(!r.ok) return toast(d.error||"Error",true);
      haptic("medium");
      toast("✅ Site live ho gayi!"); document.getElementById("siteName").value=""; f.value=""; document.getElementById("htmlCode").value=""; updateSplitPreview();
      const box=document.getElementById("lastHostedBox"); box.classList.remove("hidden");
      box.innerHTML=`<div class="item-row" style="border-color:#10b981"><div class="item-meta"><div class="item-title">🎉 Live Link!</div><div class="item-sub"><a href="${d.url}" target="_blank">${d.url}</a></div></div><button class="btn btn-primary btn-sm" id="cpNew" type="button">Copy</button></div>`;
      document.getElementById("cpNew").onclick=()=>copyText(d.url);
      loadMe();
    });

    async function loadAdmin() {
      const r=await fetch("/api/admin/overview"); if(!r.ok) return;
      const d=await r.json(); ADMIN_CACHE=d;
      document.getElementById("admNoticeInput").value=d.notice||"";
      document.getElementById("admReferBonus").value=d.refer_bonus;
      document.getElementById("admLoginBonus").value=d.login_bonus;
      document.getElementById("admHostCost").value=d.host_cost;
      document.getElementById("admClonesList").innerHTML = d.clones?.length ? d.clones.map(c=>`<div class="item-row"><div class="item-meta"><b>🤖 @${escHtml(c.bot_username)}</b> <span class="badge ${c.is_active?'':'ban'}">${c.is_active?'ON':'OFF'}</span><div class="item-sub">Owner: ${c.owner_tg_id} • Admin: ${c.admin_tg_id}</div></div><div style="display:flex;gap:5px;"><button class="btn btn-gold btn-sm" data-togcl="${c.id}" type="button">${c.is_active?'Pause':'Resume'}</button><button class="btn btn-danger btn-sm" data-delcl="${c.id}" type="button">Del</button></div></div>`).join("") : `<p class="muted">No cloned bots yet.</p>`;
      document.querySelectorAll("[data-togcl]").forEach(b=>b.addEventListener("click",async()=>{ await fetch(`/api/admin/clones/${b.dataset.togcl}/toggle`,{method:"POST"}); loadAdmin(); }));
      document.querySelectorAll("[data-delcl]").forEach(b=>b.addEventListener("click",async()=>{ await fetch(`/api/admin/clones/${b.dataset.delcl}/delete`,{method:"POST"}); loadAdmin(); }));
      document.getElementById("admPromosList").innerHTML = d.promos.length ? d.promos.map(p=>`<div class="item-row"><div class="item-meta"><b>🎟️ ${p.code}</b> ₹${fmtM(p.amount)} (${p.used_count}/${p.max_uses})</div><button class="btn btn-danger btn-sm" data-dp="${p.id}" type="button">Del</button></div>`).join("") : `<p class="muted">No promos.</p>`;
      document.querySelectorAll("[data-dp]").forEach(b=>b.addEventListener("click",async()=>{ await fetch(`/api/admin/promos/${b.dataset.dp}/delete`,{method:"POST"}); loadAdmin(); }));
      document.getElementById("admChannelsList").innerHTML = d.channels.length ? d.channels.map(c=>`<div class="item-row"><div class="item-meta"><b>${escHtml(c.name)}</b><div class="item-sub">${escHtml(c.url)}</div></div><button class="btn btn-danger btn-sm" data-dc="${c.id}" type="button">Del</button></div>`).join("") : `<p class="muted">No channels.</p>`;
      document.querySelectorAll("[data-dc]").forEach(b=>b.addEventListener("click",async()=>{ await fetch(`/api/admin/channels/${b.dataset.dc}/delete`,{method:"POST"}); loadMe(); loadAdmin(); }));
      renderAdminFiles();
      document.getElementById("admUsersList").innerHTML = d.users.map(u=>`<div class="item-row"><div class="item-meta"><b>${escHtml(u.display_name||u.username)}</b> ${u.is_admin?'👑':''} ${u.is_banned?'<span class="badge ban">BAN</span>':''}<div class="item-sub">ID: ${u.public_id} • TG: ${u.tg_id} • ₹${fmtM(u.balance)}</div></div><div style="display:flex;gap:5px;"><button class="btn btn-gold btn-sm" data-pick="${u.public_id}" type="button">ID</button>${u.is_admin?'':`<button class="btn ${u.is_banned?'btn-green':'btn-danger'} btn-sm" data-ban="${u.id}" type="button">${u.is_banned?'Unban':'Ban'}</button>`}</div></div>`).join("");
      document.querySelectorAll("[data-pick]").forEach(b=>b.addEventListener("click",()=>{ document.getElementById("admMoneyTarget").value=b.dataset.pick; toast("ID filled!"); }));
      document.querySelectorAll("[data-ban]").forEach(b=>b.addEventListener("click",async()=>{ await fetch(`/api/admin/users/${b.dataset.ban}/toggle-ban`,{method:"POST"}); loadAdmin(); }));
    }
    function renderAdminFiles() {
      if(!ADMIN_CACHE) return;
      const q=document.getElementById("admFileSearch").value.trim().toLowerCase();
      const files=ADMIN_CACHE.files.filter(f=>f.display_name.toLowerCase().includes(q)||(f.username||"").toLowerCase().includes(q));
      document.getElementById("admFilesList").innerHTML = files.length ? files.map(f=>`<div class="item-row"><div class="item-meta"><b>${escHtml(f.display_name)}</b> <span class="badge">👁 ${f.views}</span><div class="item-sub">${escHtml(f.username)} • <a href="${f.url}" target="_blank">${f.url}</a></div></div><button class="btn btn-danger btn-sm" data-ad="${f.id}" type="button">Del</button></div>`).join("") : `<p class="muted">No files.</p>`;
      document.querySelectorAll("[data-ad]").forEach(b=>b.addEventListener("click",()=>deleteFile(b.dataset.ad)));
    }
    document.getElementById("admFileSearch").addEventListener("input", renderAdminFiles);
    document.getElementById("admBroadcastAllBtn").addEventListener("click", async ()=>{
      const msg=document.getElementById("admBroadcastAll").value.trim(); if(!msg) return toast("Message likhein!",true);
      setTopLoading(true);
      const r=await fetch("/api/admin/broadcast-all",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({message:msg})});
      const d=await r.json(); setTopLoading(false);
      if(!r.ok) return toast(d.error||"Fail",true);
      toast(`📣 Sent ${d.sent}/${d.total} across ${d.bots} bots!`);
      document.getElementById("admBroadcastAll").value="";
    });
    document.getElementById("admNoticeBtn").addEventListener("click", async ()=>{ await fetch("/api/admin/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({notice:document.getElementById("admNoticeInput").value.trim()})}); toast("✅ Updated!"); loadMe(); });
    document.getElementById("admSaveBtn").addEventListener("click", async ()=>{ await fetch("/api/admin/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({refer_bonus:Number(document.getElementById("admReferBonus").value),login_bonus:Number(document.getElementById("admLoginBonus").value),host_cost:Number(document.getElementById("admHostCost").value)})}); toast("✅ Saved!"); loadMe(); });
    document.getElementById("admMoneyBtn").addEventListener("click", async ()=>{ const r=await fetch("/api/admin/add-money",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({target:document.getElementById("admMoneyTarget").value,amount:Number(document.getElementById("admMoneyAmt").value)})}); if(!r.ok) return toast("Err",true); toast("✅ Updated!"); loadAdmin(); });
    document.getElementById("admPromoBtn").addEventListener("click", async ()=>{ const r=await fetch("/api/admin/promos",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({code:document.getElementById("admPromoCode").value,amount:Number(document.getElementById("admPromoAmt").value),max_uses:Number(document.getElementById("admPromoMax").value)})}); if(!r.ok) return toast("Err",true); toast("✅ Added!"); loadAdmin(); });
    document.getElementById("admAddChBtn").addEventListener("click", async ()=>{ const r=await fetch("/api/admin/channels",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name:document.getElementById("admChName").value,url:document.getElementById("admChUrl").value})}); if(!r.ok) return toast("Err",true); toast("✅ Added!"); loadMe(); loadAdmin(); });

    async function bootMiniApp() {
      if (tg && tg.initData) {
        try {
          const r = await fetch("/api/auth/telegram", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({initData:tg.initData})});
          if (!r.ok) { const d = await r.json().catch(()=>({})); toast(d.error||"Auth fail",true); }
        } catch (e) {}
      }
      await loadMe();
    }
    bootMiniApp();
  </script>
</body>
</html>
"""


# ================= ROUTES =================
@app.route("/")
@app.route("/miniapp")
def miniapp_index():
    return render_template_string(MINIAPP_HTML, support_username=SUPPORT_USERNAME)


@app.route("/setup-webhook")
def route_setup_webhook():
    res = setup_webhook_now()
    clone_results = []
    with get_conn() as conn:
        for c in conn.execute("SELECT bot_username, bot_token, webhook_secret FROM cloned_bots WHERE is_active = 1").fetchall():
            cr = setup_webhook_now(token=c["bot_token"], webhook_path=f"/tg-webhook/clone/{c['webhook_secret']}")
            clone_results.append({"bot": c["bot_username"], "ok": bool(cr.get("ok"))})
    return jsonify({"main_webhook": res, "clones": clone_results, "base_url": get_base_url(), "bot_username": get_bot_username()})


@app.route(f"/tg-webhook/{WEBHOOK_SECRET}", methods=["POST"])
def tg_webhook_main():
    update = request.get_json(silent=True) or {}
    try:
        handle_tg_update(update, get_bot_ctx_main())
    except Exception as e:
        print("Main webhook error:", e)
    return "OK", 200


@app.route("/tg-webhook/clone/<secret>", methods=["POST"])
def tg_webhook_clone(secret):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM cloned_bots WHERE webhook_secret = ?", (secret,)).fetchone()
    if not row or not row["is_active"]:
        return "OK", 200
    update = request.get_json(silent=True) or {}
    try:
        handle_tg_update(update, get_bot_ctx_clone(row))
    except Exception as e:
        print("Clone webhook error:", e)
    return "OK", 200


@app.route("/site/<slug>")
def serve_site(slug):
    if not re.match(r"^[a-z0-9-]+$", slug):
        abort(404)
    fp = os.path.join(UPLOAD_DIR, f"{slug}.html")
    if not os.path.exists(fp):
        abort(404)
    with get_conn() as conn:
        conn.execute("UPDATE hosted_files SET views = COALESCE(views, 0) + 1 WHERE slug = ?", (slug,))
        conn.commit()
    return send_from_directory(UPLOAD_DIR, f"{slug}.html", mimetype="text/html")


@app.route("/api/auth/telegram", methods=["POST"])
def api_tg_auth():
    init_data = (request.get_json(silent=True) or {}).get("initData", "")
    tg_user = verify_telegram_init_data(init_data)
    if not tg_user:
        return jsonify({"error": "Invalid Telegram session."}), 401
    user, _ = get_or_create_tg_user(tg_user)
    record_bot_member(0, user["tg_id"])
    if user["is_banned"] and user["tg_id"] not in ADMIN_IDS:
        return jsonify({"error": "🚫 Aapka account ban hai."}), 403
    session["user_id"] = user["id"]
    return jsonify({"success": True, "public_id": user["public_id"]})


@app.route("/api/me")
def api_me():
    host_cost = float(get_setting("host_cost", str(DEFAULT_HOST_COST)))
    login_bonus = float(get_setting("login_bonus", str(DEFAULT_LOGIN_BONUS)))
    refer_bonus = float(get_setting("refer_bonus", str(DEFAULT_REFER_BONUS)))
    notice = get_setting("notice", "")
    bot_username = get_bot_username()
    with get_conn() as conn:
        channels = [dict(c) for c in conn.execute("SELECT id, name, url FROM channels ORDER BY id DESC").fetchall()]
    u = current_user()
    if not u or (u["is_banned"] and u["tg_id"] not in ADMIN_IDS):
        return jsonify({"logged_in": False, "bot_username": bot_username, "notice": notice, "channels": channels, "refer_bonus": refer_bonus, "host_cost": host_cost})
    base = get_base_url()
    with get_conn() as conn:
        files = [{**dict(f), "url": f"{base}/site/{f['slug']}"} for f in conn.execute("SELECT id, slug, display_name, COALESCE(views,0) as views, created_at FROM hosted_files WHERE user_id = ? ORDER BY id DESC", (u["id"],)).fetchall()]
        txs = [dict(t) for t in conn.execute("SELECT amount, note, created_at FROM transactions WHERE user_id = ? ORDER BY id DESC LIMIT 15", (u["id"],)).fetchall()]
    return jsonify({
        "logged_in": True, "bot_username": bot_username,
        "user": {
            "id": u["id"], "tg_id": u["tg_id"], "public_id": u["public_id"],
            "username": u["username"], "display_name": u["display_name"] or u["username"],
            "is_admin": bool(u["is_admin"] or u["tg_id"] in ADMIN_IDS),
            "balance": round(float(u["balance"]), 2),
            "refer_count": u["refer_count"] or 0, "refer_earned": round(float(u["refer_earned"] or 0), 2),
            "theme": u["theme"] or "cyber", "avatar": u["avatar"] or "",
        },
        "host_cost": host_cost, "login_bonus": login_bonus, "refer_bonus": refer_bonus,
        "notice": notice, "channels": channels, "files": files, "transactions": txs,
    })


@app.route("/api/clones/mine", methods=["GET"])
@login_required
def api_my_clones():
    u = current_user()
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT id, bot_username, admin_tg_id, is_active, created_at FROM cloned_bots WHERE owner_user_id = ? ORDER BY id DESC",
            (u["id"],),
        ).fetchall()]
    return jsonify({"clones": rows})


@app.route("/api/clones/create", methods=["POST"])
@login_required
def api_create_clone():
    u = current_user()
    d = request.get_json(silent=True) or {}
    res, err = register_clone_bot(u, d.get("admin_tg_id") or u["tg_id"], d.get("bot_token") or "")
    if err:
        return jsonify({"error": err}), 400
    return jsonify({"success": True, **res})


@app.route("/api/clones/<int:cid>/delete", methods=["POST"])
@login_required
def api_del_my_clone(cid):
    u = current_user()
    with get_conn() as conn:
        conn.execute("DELETE FROM cloned_bots WHERE id = ? AND (owner_user_id = ? OR ?)", (cid, u["id"], 1 if u["tg_id"] in ADMIN_IDS else 0))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/host", methods=["POST"])
@login_required
def api_host():
    u = current_user()
    site_name = (request.form.get("name") or "").strip()
    if not site_name:
        return jsonify({"error": "Site ka naam daalein."}), 400
    f = request.files.get("file")
    code = (request.form.get("html_code") or "").strip()
    if f and f.filename:
        if not f.filename.lower().endswith((".html", ".htm")):
            return jsonify({"error": "Sirf .html ya .htm file allowed hai."}), 400
        html_bytes, orig = f.read(), f.filename
    elif code:
        html_bytes, orig = code.encode("utf-8"), f"{site_name}.html"
    else:
        return jsonify({"error": "HTML file ya code daalein."}), 400
    res, err = host_html_for_user(u, site_name, html_bytes, orig)
    if err:
        return jsonify({"error": err}), 400
    return jsonify({"success": True, **res})


@app.route("/api/files/<int:file_id>", methods=["GET"])
@login_required
def api_get_file(file_id):
    u = current_user()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM hosted_files WHERE id = ? AND (user_id = ? OR ?)", (file_id, u["id"], u["is_admin"])).fetchone()
    if not row:
        return jsonify({"error": "File nahi mili."}), 404
    fp = os.path.join(UPLOAD_DIR, f"{row['slug']}.html")
    html = open(fp, "r", encoding="utf-8", errors="ignore").read() if os.path.exists(fp) else ""
    return jsonify({"id": row["id"], "display_name": row["display_name"], "slug": row["slug"], "html": html})


@app.route("/api/files/<int:file_id>/update", methods=["POST"])
@login_required
def api_update_file(file_id):
    u = current_user()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM hosted_files WHERE id = ? AND (user_id = ? OR ?)", (file_id, u["id"], u["is_admin"])).fetchone()
        if not row:
            return jsonify({"error": "File nahi mili."}), 404
        new_name = (request.form.get("name") or row["display_name"]).strip()
        f = request.files.get("file")
        data = f.read() if (f and f.filename) else (request.form.get("html_code") or "").encode("utf-8")
        if len(data) > MAX_FILE_SIZE:
            return jsonify({"error": "File 5MB se badi hai."}), 400
        with open(os.path.join(UPLOAD_DIR, f"{row['slug']}.html"), "wb") as out:
            out.write(data)
        conn.execute("UPDATE hosted_files SET display_name = ? WHERE id = ?", (new_name, file_id))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/files/<int:file_id>/delete", methods=["POST"])
@login_required
def api_delete_file(file_id):
    u = current_user()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM hosted_files WHERE id = ? AND (user_id = ? OR ?)", (file_id, u["id"], u["is_admin"])).fetchone()
        if not row:
            return jsonify({"error": "File nahi mili."}), 404
        fp = os.path.join(UPLOAD_DIR, f"{row['slug']}.html")
        if os.path.exists(fp):
            os.remove(fp)
        conn.execute("DELETE FROM hosted_files WHERE id = ?", (file_id,))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/profile", methods=["POST"])
@login_required
def api_profile():
    u = current_user()
    data = request.get_json(silent=True) or {}
    with get_conn() as conn:
        if "display_name" in data and str(data["display_name"]).strip():
            conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (str(data["display_name"]).strip()[:32], u["id"]))
        if "theme" in data and data["theme"] in {"cyber", "purple", "emerald", "gold", "rose"}:
            conn.execute("UPDATE users SET theme = ? WHERE id = ?", (data["theme"], u["id"]))
        if "avatar" in data:
            av = str(data["avatar"])
            if av.startswith("data:image/") and len(av) <= 1_600_000:
                conn.execute("UPDATE users SET avatar = ? WHERE id = ?", (av, u["id"]))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/redeem", methods=["POST"])
@login_required
def api_redeem():
    u = current_user()
    code = str((request.get_json(silent=True) or {}).get("code") or "").strip().upper()
    with get_conn() as conn:
        p = conn.execute("SELECT * FROM promo_codes WHERE UPPER(code) = ?", (code,)).fetchone()
        if not p:
            return jsonify({"error": "Invalid promo code."}), 404
        if p["used_count"] >= p["max_uses"]:
            return jsonify({"error": "Code expire ho gaya."}), 400
        if conn.execute("SELECT 1 FROM promo_claims WHERE promo_id = ? AND user_id = ?", (p["id"], u["id"])).fetchone():
            return jsonify({"error": "Pehle hi claim kar chuke hain."}), 400
        conn.execute("INSERT INTO promo_claims (promo_id, user_id) VALUES (?, ?)", (p["id"], u["id"]))
        conn.execute("UPDATE promo_codes SET used_count = used_count + 1 WHERE id = ?", (p["id"],))
        conn.execute("UPDATE users SET balance = ROUND(balance + ?, 2) WHERE id = ?", (p["amount"], u["id"]))
        log_tx(conn, u["id"], p["amount"], f"🎟️ Promo: {code}")
        conn.commit()
    return jsonify({"success": True, "amount": float(p["amount"])})


@app.route("/api/chat", methods=["GET"])
@login_required
def api_chat_list():
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT c.id, c.user_id, c.message, c.created_at, u.username, u.display_name, u.avatar, u.is_admin
               FROM chat_messages c LEFT JOIN users u ON c.user_id = u.id ORDER BY c.id DESC LIMIT 80"""
        ).fetchall()
    return jsonify({"messages": [dict(r) for r in reversed(rows)]})


@app.route("/api/chat", methods=["POST"])
@login_required
def api_chat_send():
    u = current_user()
    msg = str((request.get_json(silent=True) or {}).get("message") or "").strip()
    if not msg or len(msg) > 500:
        return jsonify({"error": "Message 1–500 chars ka rakhein."}), 400
    with get_conn() as conn:
        conn.execute("INSERT INTO chat_messages (user_id, message, created_at) VALUES (?, ?, ?)", (u["id"], msg, datetime.utcnow().strftime("%H:%M")))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/chat/<int:msg_id>/delete", methods=["POST"])
@login_required
def api_chat_delete(msg_id):
    u = current_user()
    with get_conn() as conn:
        row = conn.execute("SELECT user_id FROM chat_messages WHERE id = ?", (msg_id,)).fetchone()
        if not row:
            return jsonify({"error": "Message nahi mila."}), 404
        if not u["is_admin"] and row["user_id"] != u["id"]:
            return jsonify({"error": "Sirf apna message delete kar sakte hain."}), 403
        conn.execute("DELETE FROM chat_messages WHERE id = ?", (msg_id,))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/chat/clear", methods=["POST"])
@admin_required
def api_chat_clear():
    with get_conn() as conn:
        conn.execute("DELETE FROM chat_messages")
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/admin/overview")
@admin_required
def api_admin_overview():
    base = get_base_url()
    with get_conn() as conn:
        users = [dict(r) for r in conn.execute("SELECT id, tg_id, public_id, username, display_name, is_admin, is_banned, balance, refer_count, refer_earned FROM users ORDER BY id DESC").fetchall()]
        files = [{**dict(f), "url": f"{base}/site/{f['slug']}"} for f in conn.execute("SELECT h.id, h.slug, h.display_name, COALESCE(h.views,0) as views, u.username FROM hosted_files h LEFT JOIN users u ON h.user_id = u.id ORDER BY h.id DESC").fetchall()]
        channels = [dict(c) for c in conn.execute("SELECT id, name, url FROM channels ORDER BY id DESC").fetchall()]
        promos = [dict(p) for p in conn.execute("SELECT * FROM promo_codes ORDER BY id DESC").fetchall()]
        clones = [dict(c) for c in conn.execute("SELECT id, owner_tg_id, admin_tg_id, bot_username, is_active, created_at FROM cloned_bots ORDER BY id DESC").fetchall()]
    return jsonify({
        "users": users, "files": files, "channels": channels, "promos": promos, "clones": clones,
        "refer_bonus": float(get_setting("refer_bonus", str(DEFAULT_REFER_BONUS))),
        "host_cost": float(get_setting("host_cost", str(DEFAULT_HOST_COST))),
        "login_bonus": float(get_setting("login_bonus", str(DEFAULT_LOGIN_BONUS))),
        "notice": get_setting("notice", ""),
    })


@app.route("/api/admin/broadcast-all", methods=["POST"])
@admin_required
def api_admin_broadcast_all():
    msg = str((request.get_json(silent=True) or {}).get("message") or "").strip()
    if not msg:
        return jsonify({"error": "Message likhein."}), 400
    sent, total, bots = broadcast_all_bots(msg, include_clones=True)
    return jsonify({"success": True, "sent": sent, "total": total, "bots": bots})


@app.route("/api/admin/clones/<int:cid>/toggle", methods=["POST"])
@admin_required
def api_admin_toggle_clone(cid):
    with get_conn() as conn:
        row = conn.execute("SELECT is_active FROM cloned_bots WHERE id = ?", (cid,)).fetchone()
        if not row:
            return jsonify({"error": "Not found."}), 404
        ns = 0 if row["is_active"] else 1
        conn.execute("UPDATE cloned_bots SET is_active = ? WHERE id = ?", (ns, cid))
        conn.commit()
    return jsonify({"success": True, "is_active": bool(ns)})


@app.route("/api/admin/clones/<int:cid>/delete", methods=["POST"])
@admin_required
def api_admin_del_clone(cid):
    with get_conn() as conn:
        conn.execute("DELETE FROM cloned_bots WHERE id = ?", (cid,))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/admin/settings", methods=["POST"])
@admin_required
def api_admin_settings():
    data = request.get_json(silent=True) or {}
    for k in ("refer_bonus", "login_bonus", "host_cost"):
        if k in data:
            set_setting(k, max(0.0, round(float(data[k]), 2)))
    if "notice" in data:
        set_setting("notice", str(data["notice"]).strip()[:240])
    return jsonify({"success": True})


@app.route("/api/admin/add-money", methods=["POST"])
@admin_required
def api_admin_add_money():
    data = request.get_json(silent=True) or {}
    t = str(data.get("target") or "").strip().lstrip("@")
    amt = round(float(data.get("amount")), 2)
    with get_conn() as conn:
        u = conn.execute("SELECT * FROM users WHERE public_id = ? OR CAST(tg_id AS TEXT) = ? OR LOWER(username) = LOWER(?)", (t, t, t)).fetchone()
        if not u:
            return jsonify({"error": "User nahi mila."}), 404
        conn.execute("UPDATE users SET balance = ROUND(balance + ?, 2) WHERE id = ?", (amt, u["id"]))
        log_tx(conn, u["id"], amt, "👑 Admin Balance Update")
        conn.commit()
    tg_send(u["tg_id"], f"💰 Admin update: <b>{'+' if amt>=0 else ''}₹{fmt_money(amt)}</b>")
    return jsonify({"success": True})


@app.route("/api/admin/users/<int:user_id>/toggle-ban", methods=["POST"])
@admin_required
def api_admin_ban(user_id):
    with get_conn() as conn:
        u = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not u or u["is_admin"]:
            return jsonify({"error": "Cannot modify."}), 400
        ns = 0 if u["is_banned"] else 1
        conn.execute("UPDATE users SET is_banned = ? WHERE id = ?", (ns, user_id))
        conn.commit()
    return jsonify({"success": True, "is_banned": bool(ns)})


@app.route("/api/admin/promos", methods=["POST"])
@admin_required
def api_admin_add_promo():
    d = request.get_json(silent=True) or {}
    code = str(d.get("code") or "").strip().upper()
    amt = round(float(d.get("amount", 0)), 2)
    mx = max(1, int(d.get("max_uses", 50)))
    if not code or amt <= 0:
        return jsonify({"error": "Invalid promo."}), 400
    try:
        with get_conn() as conn:
            conn.execute("INSERT INTO promo_codes (code, amount, max_uses, used_count) VALUES (?, ?, ?, 0)", (code, amt, mx))
            conn.commit()
    except sqlite3.IntegrityError:
        return jsonify({"error": "Duplicate code."}), 400
    return jsonify({"success": True})


@app.route("/api/admin/promos/<int:pid>/delete", methods=["POST"])
@admin_required
def api_admin_del_promo(pid):
    with get_conn() as conn:
        conn.execute("DELETE FROM promo_claims WHERE promo_id = ?", (pid,))
        conn.execute("DELETE FROM promo_codes WHERE id = ?", (pid,))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/admin/channels", methods=["POST"])
@admin_required
def api_admin_add_ch():
    d = request.get_json(silent=True) or {}
    name, url = (d.get("name") or "").strip(), (d.get("url") or "").strip()
    if not name or not url.startswith(("https://", "http://")):
        return jsonify({"error": "Invalid channel."}), 400
    with get_conn() as conn:
        conn.execute("INSERT INTO channels (name, url, chat_id) VALUES (?, ?, ?)", (name, url, extract_chat_id_from_url(url)))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/admin/channels/<int:cid>/delete", methods=["POST"])
@admin_required
def api_admin_del_ch(cid):
    with get_conn() as conn:
        conn.execute("DELETE FROM channels WHERE id = ?", (cid,))
        conn.commit()
    return jsonify({"success": True})


init_db()

if BOT_TOKEN and get_base_url().startswith("https://"):
    threading.Thread(target=lambda: (time.sleep(2), setup_webhook_now()), daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))

import os
import re
import hmac
import json
import uuid
import hashlib
import sqlite3
import threading
from datetime import datetime
from urllib.parse import parse_qsl

from dotenv import load_dotenv
from flask import Flask, request, jsonify, render_template, send_from_directory, abort
import telebot
from telebot.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
)

load_dotenv()

# ================= CONFIGURATION =================
BOT_TOKEN = os.environ.get("8656702030:AAFgNpQM3_dZBrBJo1RMozkOxKHmVj54f2c", "").strip()
ADMIN_ID = int(os.environ.get("ADMIN_ID", "6192397919"))
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "xenonask9").lstrip("@")
BASE_URL = os.environ.get("BASE_URL", "http://localhost:8080").rstrip("/")
HOST_COST = int(os.environ.get("HOST_COST", "10"))
DEFAULT_REF_REWARD = int(os.environ.get("DEFAULT_REF_REWARD", "5"))
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable set nahi hai! .env file check karein.")

UPLOAD_DIR = os.path.abspath("hosted_pages")
DB_PATH = os.path.abspath("bot_data.db")
os.makedirs(UPLOAD_DIR, exist_ok=True)

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
app = Flask(__name__)

# User conversation states (in-memory)
user_states = {}
state_lock = threading.Lock()
db_lock = threading.Lock()


# ================= DATABASE HELPERS =================
def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db_lock, get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                balance INTEGER DEFAULT 0,
                referred_by INTEGER,
                referral_rewarded INTEGER DEFAULT 0,
                referral_count INTEGER DEFAULT 0,
                joined_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS hosted_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                user_id INTEGER NOT NULL,
                original_filename TEXT,
                display_name TEXT,
                created_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS channels (
                channel_id TEXT PRIMARY KEY,
                title TEXT,
                invite_link TEXT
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
        conn.commit()


def get_setting(key, default="0"):
    with db_lock, get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key, value):
    with db_lock, get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, str(value)),
        )
        conn.commit()


def ensure_user(user_id, username="", first_name="", referred_by=None):
    with db_lock, get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            ref_by = referred_by if (referred_by and referred_by != user_id) else None
            conn.execute(
                """
                INSERT INTO users (user_id, username, first_name, balance, referred_by, joined_at)
                VALUES (?, ?, ?, 0, ?, ?)
                """,
                (user_id, username or "", first_name or "", ref_by, datetime.utcnow().isoformat()),
            )
            conn.commit()
            return conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone(), True
        else:
            conn.execute(
                "UPDATE users SET username = ?, first_name = ? WHERE user_id = ?",
                (username or "", first_name or "", user_id),
            )
            conn.commit()
            return conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone(), False


def get_user(user_id):
    with db_lock, get_conn() as conn:
        return conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()


def add_balance(user_id, amount):
    with db_lock, get_conn() as conn:
        conn.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
        conn.commit()


def process_referral_if_eligible(user_id):
    reward = int(get_setting("ref_reward", str(DEFAULT_REF_REWARD)))
    referrer_id = None
    with db_lock, get_conn() as conn:
        user = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if user and user["referred_by"] and user["referral_rewarded"] == 0:
            referrer_id = user["referred_by"]
            ref_exists = conn.execute("SELECT user_id FROM users WHERE user_id = ?", (referrer_id,)).fetchone()
            if ref_exists:
                conn.execute(
                    "UPDATE users SET balance = balance + ?, referral_count = referral_count + 1 WHERE user_id = ?",
                    (reward, referrer_id),
                )
                conn.execute("UPDATE users SET referral_rewarded = 1 WHERE user_id = ?", (user_id,))
                conn.commit()
            else:
                referrer_id = None
    if referrer_id:
        try:
            bot.send_message(
                referrer_id,
                f"🎉 <b>Referral Bonus!</b>\nAapke link se naya user join hua hai. Aapko <b>{reward} coins</b> mile hain!",
            )
        except Exception:
            pass


def make_unique_slug(name):
    base = re.sub(r"[^a-z0-9-]+", "-", (name or "site").lower()).strip("-")
    if not base:
        base = "site"
    base = base[:40]
    slug = base
    with db_lock, get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM hosted_files WHERE slug = ?", (slug,)).fetchone()
        if exists:
            slug = f"{base}-{uuid.uuid4().hex[:4]}"
    return slug


def save_hosted_file(user_id, original_filename, display_name, html_bytes):
    slug = make_unique_slug(display_name)
    filepath = os.path.join(UPLOAD_DIR, f"{slug}.html")
    with open(filepath, "wb") as f:
        f.write(html_bytes)
    with db_lock, get_conn() as conn:
        conn.execute(
            """
            INSERT INTO hosted_files (slug, user_id, original_filename, display_name, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (slug, user_id, original_filename, display_name, datetime.utcnow().strftime("%Y-%m-%d %H:%M")),
        )
        conn.commit()
    return slug


def delete_hosted_file(file_id, requester_id):
    with db_lock, get_conn() as conn:
        if requester_id == ADMIN_ID:
            row = conn.execute("SELECT * FROM hosted_files WHERE id = ?", (file_id,)).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM hosted_files WHERE id = ? AND user_id = ?",
                (file_id, requester_id),
            ).fetchone()
        if not row:
            return None
        filepath = os.path.join(UPLOAD_DIR, f"{row['slug']}.html")
        if os.path.exists(filepath):
            os.remove(filepath)
        conn.execute("DELETE FROM hosted_files WHERE id = ?", (file_id,))
        conn.commit()
        return row


# ================= CHANNEL FORCE-JOIN =================
def get_channels():
    with db_lock, get_conn() as conn:
        return conn.execute("SELECT * FROM channels").fetchall()


def check_user_joined_all(user_id):
    if user_id == ADMIN_ID:
        return True, []
    channels = get_channels()
    not_joined = []
    for ch in channels:
        try:
            member = bot.get_chat_member(ch["channel_id"], user_id)
            if member.status in ("left", "kicked"):
                not_joined.append(ch)
        except Exception:
            # Agar bot channel mein admin nahi hai ya error aaye to skip
            continue
    return len(not_joined) == 0, not_joined


def force_join_markup(not_joined):
    kb = InlineKeyboardMarkup(row_width=1)
    for ch in not_joined:
        url = ch["invite_link"]
        if not url and str(ch["channel_id"]).startswith("@"):
            url = f"https://t.me/{ch['channel_id'].lstrip('@')}"
        if url:
            kb.add(InlineKeyboardButton(f"📢 Join {ch['title'] or ch['channel_id']}", url=url))
    kb.add(InlineKeyboardButton("✅ Joined! Verify Karein", callback_data="verify_join"))
    return kb


# ================= KEYBOARDS =================
def main_menu_markup(user_id):
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("🌐 Host HTML File", callback_data="host_html"),
        InlineKeyboardButton("🗑️ Delete File", callback_data="delete_list"),
    )
    if BASE_URL.startswith("https://"):
        kb.add(InlineKeyboardButton("📱 Open Mini App", web_app=WebAppInfo(url=f"{BASE_URL}/webapp")))
    kb.add(
        InlineKeyboardButton("🎁 Refer & Earn", callback_data="refer_earn"),
        InlineKeyboardButton("💰 Add Money", callback_data="add_money"),
    )
    kb.add(InlineKeyboardButton("👤 My Account", callback_data="my_account"))
    if user_id == ADMIN_ID:
        kb.add(InlineKeyboardButton("👑 Admin Panel", callback_data="admin_panel"))
    return kb


def back_home_markup():
    kb = InlineKeyboardMarkup()
    kb.add(InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu"))
    return kb


def set_state(user_id, state, data=None):
    with state_lock:
        user_states[user_id] = {"state": state, "data": data or {}}


def get_state(user_id):
    with state_lock:
        return user_states.get(user_id)


def clear_state(user_id):
    with state_lock:
        user_states.pop(user_id, None)


# ================= BOT HANDLERS =================
@bot.message_handler(commands=["start"])
def cmd_start(message):
    user = message.from_user
    clear_state(user.id)

    referred_by = None
    parts = message.text.split(maxsplit=1)
    if len(parts) > 1 and parts[1].startswith("ref_"):
        try:
            referred_by = int(parts[1].replace("ref_", "").strip())
        except ValueError:
            referred_by = None

    db_user, _ = ensure_user(user.id, user.username, user.first_name, referred_by)

    joined, not_joined = check_user_joined_all(user.id)
    if not joined:
        bot.send_message(
            message.chat.id,
            "🔒 <b>Bot use karne ke liye pehle hamare channels join karein:</b>",
            reply_markup=force_join_markup(not_joined),
        )
        return

    process_referral_if_eligible(user.id)
    send_home(message.chat.id, user.id, user.first_name)


def send_home(chat_id, user_id, first_name="User", message_id=None):
    db_user = get_user(user_id)
    host_cost = int(get_setting("host_cost", str(HOST_COST)))
    role_text = "👑 <b>Admin (Unlimited Free)</b>" if user_id == ADMIN_ID else f"💰 Balance: <b>{db_user['balance']}</b> (Per Host: {host_cost})"

    text = (
        f"👋 <b>Namaste {first_name}!</b>\n\n"
        f"🌐 <b>HTML Hosting Bot</b> mein aapka swagat hai.\n"
        f"Yahan aap apni <code>.html</code> file upload karke turant live website link pa sakte hain.\n\n"
        f"{role_text}\n\n"
        f"👇 Neeche se option chunein:"
    )
    if message_id:
        try:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=main_menu_markup(user_id))
            return
        except Exception:
            pass
    bot.send_message(chat_id, text, reply_markup=main_menu_markup(user_id))


@bot.message_handler(commands=["admin"])
def cmd_admin(message):
    if message.from_user.id != ADMIN_ID:
        bot.reply_to(message, "⛔ Ye command sirf Admin ke liye hai.")
        return
    show_admin_panel(message.chat.id)


def show_admin_panel(chat_id, message_id=None):
    with db_lock, get_conn() as conn:
        total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total_files = conn.execute("SELECT COUNT(*) FROM hosted_files").fetchone()[0]
        total_channels = conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0]
    ref_reward = get_setting("ref_reward", str(DEFAULT_REF_REWARD))
    host_cost = get_setting("host_cost", str(HOST_COST))

    text = (
        "👑 <b>ADMIN PANEL</b>\n\n"
        f"👥 Total Users: <b>{total_users}</b>\n"
        f"🌐 Total Hosted Files: <b>{total_files}</b>\n"
        f"🎁 Referral Reward: <b>{ref_reward}</b>\n"
        f"💳 User Host Cost: <b>{host_cost}</b>\n"
        f"📢 Force-Join Channels: <b>{total_channels}</b>\n"
    )
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("🎁 Change Ref Price", callback_data="adm_set_ref"),
        InlineKeyboardButton("💵 Add Money to User", callback_data="adm_add_money"),
    )
    kb.add(
        InlineKeyboardButton("📂 All Hosted Files", callback_data="adm_all_files_0"),
        InlineKeyboardButton("📣 Broadcast", callback_data="adm_broadcast"),
    )
    kb.add(
        InlineKeyboardButton("📢 Add Channel", callback_data="adm_add_channel"),
        InlineKeyboardButton("❌ Remove Channel", callback_data="adm_del_channel"),
    )
    kb.add(InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu"))

    if message_id:
        bot.edit_message_text(text, chat_id, message_id, reply_markup=kb)
    else:
        bot.send_message(chat_id, text, reply_markup=kb)


@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    uid = call.from_user.id
    cid = call.message.chat.id
    mid = call.message.message_id
    data = call.data

    ensure_user(uid, call.from_user.username, call.from_user.first_name)

    if data == "verify_join":
        joined, not_joined = check_user_joined_all(uid)
        if not joined:
            bot.answer_callback_query(call.id, "❌ Abhi aapne sabhi channels join nahi kiye!", show_alert=True)
            return
        bot.answer_callback_query(call.id, "✅ Verified!")
        process_referral_if_eligible(uid)
        send_home(cid, uid, call.from_user.first_name, mid)
        return

    # Force join check for normal users
    joined, not_joined = check_user_joined_all(uid)
    if not joined:
        bot.edit_message_text(
            "🔒 <b>Bot use karne ke liye pehle hamare channels join karein:</b>",
            cid,
            mid,
            reply_markup=force_join_markup(not_joined),
        )
        return

    if data == "main_menu":
        clear_state(uid)
        send_home(cid, uid, call.from_user.first_name, mid)

    elif data == "host_html":
        host_cost = int(get_setting("host_cost", str(HOST_COST)))
        db_user = get_user(uid)
        if uid != ADMIN_ID and db_user["balance"] < host_cost:
            kb = InlineKeyboardMarkup(row_width=2)
            kb.add(
                InlineKeyboardButton("💰 Add Money", callback_data="add_money"),
                InlineKeyboardButton("🎁 Refer & Earn", callback_data="refer_earn"),
            )
            kb.add(InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu"))
            bot.edit_message_text(
                f"❌ <b>Insufficient Balance!</b>\n\n"
                f"Ek HTML file host karne ke liye <b>{host_cost}</b> chahiye.\n"
                f"Aapka current balance: <b>{db_user['balance']}</b>\n\n"
                f"Balance badhane ke liye <b>Add Money</b> ya <b>Refer & Earn</b> use karein.",
                cid,
                mid,
                reply_markup=kb,
            )
            return
        set_state(uid, "awaiting_html")
        bot.edit_message_text(
            "📄 <b>Step 1/2: HTML File Bhejein</b>\n\n"
            "Kripya apni <code>.html</code> ya <code>.htm</code> file yahan upload karein (Max 5 MB).",
            cid,
            mid,
            reply_markup=back_home_markup(),
        )

    elif data == "delete_list":
        with db_lock, get_conn() as conn:
            files = conn.execute(
                "SELECT * FROM hosted_files WHERE user_id = ? ORDER BY id DESC",
                (uid,),
            ).fetchall()
        if not files:
            bot.edit_message_text(
                "📭 Aapne abhi tak koi HTML file host nahi ki hai.",
                cid,
                mid,
                reply_markup=back_home_markup(),
            )
            return
        kb = InlineKeyboardMarkup(row_width=1)
        for f in files:
            kb.add(
                InlineKeyboardButton(
                    f"🗑️ {f['display_name']} (/site/{f['slug']})",
                    callback_data=f"del_file_{f['id']}",
                )
            )
        kb.add(InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu"))
        bot.edit_message_text(
            "🗑️ <b>Delete File</b>\n\nJis file ko hatana hai us par tap karein:",
            cid,
            mid,
            reply_markup=kb,
        )

    elif data.startswith("del_file_"):
        file_id = int(data.replace("del_file_", ""))
        deleted = delete_hosted_file(file_id, uid)
        if deleted:
            bot.answer_callback_query(call.id, "✅ File delete ho gayi!")
            bot.edit_message_text(
                f"✅ <b>{deleted['display_name']}</b> delete kar di gayi hai.",
                cid,
                mid,
                reply_markup=back_home_markup(),
            )
        else:
            bot.answer_callback_query(call.id, "❌ File nahi mili!", show_alert=True)

    elif data == "refer_earn":
        db_user = get_user(uid)
        ref_reward = get_setting("ref_reward", str(DEFAULT_REF_REWARD))
        bot_username = bot.get_me().username
        ref_link = f"https://t.me/{bot_username}?start=ref_{uid}"
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton(
                "📤 Share Referral Link",
                url=f"https://t.me/share/url?url={ref_link}&text=Free+HTML+Host+Bot+join+karein!",
            )
        )
        kb.add(InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu"))
        bot.edit_message_text(
            f"🎁 <b>REFER & EARN</b>\n\n"
            f"Har ek friend ko invite karne par aapko <b>{ref_reward}</b> milenge!\n\n"
            f"👥 Total Referrals: <b>{db_user['referral_count']}</b>\n"
            f"🔗 Aapka Referral Link:\n<code>{ref_link}</code>",
            cid,
            mid,
            reply_markup=kb,
        )

    elif data == "add_money":
        db_user = get_user(uid)
        host_cost = get_setting("host_cost", str(HOST_COST))
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(InlineKeyboardButton(f"💬 Contact Admin (@{ADMIN_USERNAME})", url=f"https://t.me/{ADMIN_USERNAME}"))
        kb.add(InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu"))
        bot.edit_message_text(
            f"💰 <b>ADD MONEY</b>\n\n"
            f"Aapka Current Balance: <b>{db_user['balance']}</b>\n"
            f"Per HTML Host Charge: <b>{host_cost}</b>\n\n"
            f"Agar balance add karwana hai to Admin <b>@{ADMIN_USERNAME}</b> se baat karein aur apna User ID bhejein:\n"
            f"🆔 Aapka User ID: <code>{uid}</code>",
            cid,
            mid,
            reply_markup=kb,
        )

    elif data == "my_account":
        db_user = get_user(uid)
        with db_lock, get_conn() as conn:
            count = conn.execute("SELECT COUNT(*) FROM hosted_files WHERE user_id = ?", (uid,)).fetchone()[0]
        bot.edit_message_text(
            f"👤 <b>MY ACCOUNT</b>\n\n"
            f"🆔 User ID: <code>{uid}</code>\n"
            f"💰 Balance: <b>{db_user['balance']}</b>\n"
            f"🌐 Hosted Sites: <b>{count}</b>\n"
            f"👥 Referrals: <b>{db_user['referral_count']}</b>",
            cid,
            mid,
            reply_markup=back_home_markup(),
        )

    # ================= ADMIN CALLBACKS =================
    elif data == "admin_panel" and uid == ADMIN_ID:
        clear_state(uid)
        show_admin_panel(cid, mid)

    elif data == "adm_set_ref" and uid == ADMIN_ID:
        set_state(uid, "adm_set_ref")
        bot.edit_message_text(
            "🎁 <b>Change Referral Reward</b>\n\nNaya referral amount likh kar bhejein (e.g. <code>5</code> ya <code>10</code>):",
            cid,
            mid,
            reply_markup=back_home_markup(),
        )

    elif data == "adm_add_money" and uid == ADMIN_ID:
        set_state(uid, "adm_add_money")
        bot.edit_message_text(
            "💵 <b>Add Money to User</b>\n\nUser ID aur Amount space dekar bhejein.\nExample: <code>123456789 50</code>",
            cid,
            mid,
            reply_markup=back_home_markup(),
        )

    elif data.startswith("adm_all_files_") and uid == ADMIN_ID:
        page = int(data.replace("adm_all_files_", ""))
        per_page = 6
        offset = page * per_page
        with db_lock, get_conn() as conn:
            files = conn.execute(
                """
                SELECT h.*, u.username, u.first_name
                FROM hosted_files h
                LEFT JOIN users u ON h.user_id = u.user_id
                ORDER BY h.id DESC LIMIT ? OFFSET ?
                """,
                (per_page, offset),
            ).fetchall()
            total = conn.execute("SELECT COUNT(*) FROM hosted_files").fetchone()[0]

        if not files:
            bot.edit_message_text("📭 Koi hosted file nahi mili.", cid, mid, reply_markup=back_home_markup())
            return

        text = f"📂 <b>ALL HOSTED FILES (Total: {total})</b>\n\n"
        kb = InlineKeyboardMarkup(row_width=1)
        for f in files:
            uname = f"@{f['username']}" if f["username"] else (f["first_name"] or "User")
            link = f"{BASE_URL}/site/{f['slug']}"
            text += (
                f"• <b>{f['display_name']}</b> (<code>{f['original_filename']}</code>)\n"
                f"  👤 {uname} (<code>{f['user_id']}</code>) | 🕒 {f['created_at']}\n"
                f"  🔗 {link}\n\n"
            )
            kb.add(InlineKeyboardButton(f"🗑️ Delete: {f['display_name']} ({f['slug']})", callback_data=f"adm_del_{f['id']}_{page}"))

        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"adm_all_files_{page-1}"))
        if offset + per_page < total:
            nav.append(InlineKeyboardButton("Next ➡️", callback_data=f"adm_all_files_{page+1}"))
        if nav:
            kb.row(*nav)
        kb.add(InlineKeyboardButton("👑 Back to Admin", callback_data="admin_panel"))
        bot.edit_message_text(text, cid, mid, reply_markup=kb, disable_web_page_preview=True)

    elif data.startswith("adm_del_") and uid == ADMIN_ID:
        parts = data.split("_")
        file_id = int(parts[2])
        page = int(parts[3])
        deleted = delete_hosted_file(file_id, ADMIN_ID)
        if deleted:
            bot.answer_callback_query(call.id, "✅ Host deleted by Admin!")
        else:
            bot.answer_callback_query(call.id, "❌ File not found!")
        # Refresh list
        call.data = f"adm_all_files_{page}"
        handle_callbacks(call)

    elif data == "adm_add_channel" and uid == ADMIN_ID:
        set_state(uid, "adm_add_channel")
        bot.edit_message_text(
            "📢 <b>Add Force-Join Channel</b>\n\n"
            "Channel ka username bhejein (e.g. <code>@mychannel</code>).\n"
            "⚠️ Dhyaan rahe: Bot ko us channel mein <b>Admin</b> banana zaroori hai.",
            cid,
            mid,
            reply_markup=back_home_markup(),
        )

    elif data == "adm_del_channel" and uid == ADMIN_ID:
        channels = get_channels()
        if not channels:
            bot.edit_message_text("📭 Koi channel add nahi hai.", cid, mid, reply_markup=back_home_markup())
            return
        kb = InlineKeyboardMarkup(row_width=1)
        for ch in channels:
            kb.add(InlineKeyboardButton(f"❌ Remove {ch['channel_id']}", callback_data=f"adm_rm_ch_{ch['channel_id']}"))
        kb.add(InlineKeyboardButton("👑 Back to Admin", callback_data="admin_panel"))
        bot.edit_message_text("Kisi channel ko hatane ke liye tap karein:", cid, mid, reply_markup=kb)

    elif data.startswith("adm_rm_ch_") and uid == ADMIN_ID:
        ch_id = data.replace("adm_rm_ch_", "")
        with db_lock, get_conn() as conn:
            conn.execute("DELETE FROM channels WHERE channel_id = ?", (ch_id,))
            conn.commit()
        bot.answer_callback_query(call.id, "✅ Channel removed!")
        show_admin_panel(cid, mid)

    elif data == "adm_broadcast" and uid == ADMIN_ID:
        set_state(uid, "adm_broadcast")
        bot.edit_message_text(
            "📣 <b>Broadcast Message</b>\n\nWo message likhein jo aap sabhi users ko bhejna chahte hain:",
            cid,
            mid,
            reply_markup=back_home_markup(),
        )


# ================= DOCUMENT & TEXT HANDLERS =================
@bot.message_handler(content_types=["document"])
def handle_document(message):
    uid = message.from_user.id
    st = get_state(uid)
    if not st or st["state"] != "awaiting_html":
        bot.reply_to(message, "HTML file host karne ke liye pehle <b>🌐 Host HTML File</b> button dabayein.")
        return

    doc = message.document
    fname = (doc.file_name or "").lower()
    if not (fname.endswith(".html") or fname.endswith(".htm")):
        bot.reply_to(message, "❌ Kripya sirf <code>.html</code> ya <code>.htm</code> file hi bhejein.")
        return

    if doc.file_size > MAX_FILE_SIZE:
        bot.reply_to(message, "❌ File 5 MB se chhoti honi chahiye.")
        return

    file_info = bot.get_file(doc.file_id)
    html_bytes = bot.download_file(file_info.file_path)

    set_state(uid, "awaiting_name", {"html_bytes": html_bytes, "orig_name": doc.file_name})
    bot.reply_to(
        message,
        "✏️ <b>Step 2/2: Site ka Naam Batayein</b>\n\n"
        "Apni site ke liye ek chhota naam likhein (e.g. <code>my-portfolio</code> ya <code>gift-page</code>):",
    )


@bot.message_handler(content_types=["text"])
def handle_text(message):
    uid = message.from_user.id
    st = get_state(uid)
    if not st:
        return

    state = st["state"]
    text = message.text.strip()

    if state == "awaiting_name":
        host_cost = int(get_setting("host_cost", str(HOST_COST)))
        db_user = get_user(uid)
        if uid != ADMIN_ID and db_user["balance"] < host_cost:
            clear_state(uid)
            bot.reply_to(message, "❌ Aapka balance kam hai.")
            return

        html_bytes = st["data"]["html_bytes"]
        orig_name = st["data"]["orig_name"]

        if uid != ADMIN_ID:
            add_balance(uid, -host_cost)

        slug = save_hosted_file(uid, orig_name, text, html_bytes)
        clear_state(uid)

        live_url = f"{BASE_URL}/site/{slug}"
        kb = InlineKeyboardMarkup()
        kb.add(InlineKeyboardButton("🔗 Open Hosted Site", url=live_url))
        kb.add(InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu"))
        bot.reply_to(
            message,
            f"✅ <b>Aapki HTML Site Live Ho Gayi Hai!</b>\n\n"
            f"📛 Name: <b>{text}</b>\n"
            f"🔗 Link: {live_url}",
            reply_markup=kb,
        )

    elif state == "adm_set_ref" and uid == ADMIN_ID:
        if not text.isdigit():
            bot.reply_to(message, "❌ Sirf number bhejein (e.g. <code>5</code>).")
            return
        set_setting("ref_reward", text)
        clear_state(uid)
        bot.reply_to(message, f"✅ Referral reward ab <b>{text}</b> set kar diya gaya hai.", reply_markup=back_home_markup())

    elif state == "adm_add_money" and uid == ADMIN_ID:
        parts = text.split()
        if len(parts) != 2 or not parts[0].lstrip("-").isdigit() or not parts[1].lstrip("-").isdigit():
            bot.reply_to(message, "❌ Format galat hai. Aise bhejein: <code>123456789 50</code>")
            return
        target_id = int(parts[0])
        amount = int(parts[1])
        target_user = get_user(target_id)
        if not target_user:
            bot.reply_to(message, "❌ Ye User ID bot ke database mein nahi mili (user ne abhi tak /start nahi kiya).")
            return
        add_balance(target_id, amount)
        clear_state(uid)
        bot.reply_to(message, f"✅ User <code>{target_id}</code> ke account mein <b>{amount}</b> add kar diye gaye!", reply_markup=back_home_markup())
        try:
            bot.send_message(target_id, f"💰 <b>Balance Added!</b>\nAdmin ne aapke account mein <b>{amount}</b> add kiye hain.")
        except Exception:
            pass

    elif state == "adm_add_channel" and uid == ADMIN_ID:
        ch_input = text
        try:
            chat = bot.get_chat(ch_input)
            invite = chat.invite_link or (f"https://t.me/{chat.username}" if chat.username else "")
            with db_lock, get_conn() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO channels (channel_id, title, invite_link) VALUES (?, ?, ?)",
                    (ch_input, chat.title or ch_input, invite),
                )
                conn.commit()
            clear_state(uid)
            bot.reply_to(message, f"✅ Channel <b>{chat.title or ch_input}</b> add ho gaya!", reply_markup=back_home_markup())
        except Exception as e:
            bot.reply_to(message, f"❌ Channel add nahi ho paya. Make sure bot channel mein Admin hai.\nError: <code>{e}</code>")

    elif state == "adm_broadcast" and uid == ADMIN_ID:
        clear_state(uid)
        with db_lock, get_conn() as conn:
            users = conn.execute("SELECT user_id FROM users").fetchall()
        sent = 0
        for u in users:
            try:
                bot.send_message(u["user_id"], f"📣 <b>Announcement</b>\n\n{text}")
                sent += 1
            except Exception:
                pass
        bot.reply_to(message, f"✅ Broadcast complete! <b>{sent}</b> users ko message bheja gaya.", reply_markup=back_home_markup())


# ================= FLASK ROUTES & MINI APP =================
def verify_telegram_webapp(init_data: str):
    if not init_data:
        return None
    try:
        parsed = dict(parse_qsl(init_data, strict_parsing=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated_hash, received_hash):
            return None
        user_data = json.loads(parsed.get("user", "{}"))
        return user_data
    except Exception:
        return None


@app.route("/")
def index():
    return "HTML Hosting Bot & Mini App is running!"


@app.route("/site/<slug>")
def serve_site(slug):
    if not re.match(r"^[a-z0-9-]+$", slug):
        abort(404)
    filename = f"{slug}.html"
    filepath = os.path.join(UPLOAD_DIR, filename)
    if not os.path.exists(filepath):
        abort(404)
    return send_from_directory(UPLOAD_DIR, filename, mimetype="text/html")


@app.route("/webapp")
def webapp_page():
    return render_template("webapp.html", admin_username=ADMIN_USERNAME)


@app.route("/api/me", methods=["POST"])
def api_me():
    init_data = request.headers.get("X-Telegram-Init-Data", "")
    tg_user = verify_telegram_webapp(init_data)
    if not tg_user:
        return jsonify({"error": "Unauthorized"}), 401

    uid = tg_user["id"]
    db_user, _ = ensure_user(uid, tg_user.get("username", ""), tg_user.get("first_name", ""))
    host_cost = int(get_setting("host_cost", str(HOST_COST)))
    ref_reward = int(get_setting("ref_reward", str(DEFAULT_REF_REWARD)))

    with db_lock, get_conn() as conn:
        files = conn.execute(
            "SELECT id, slug, display_name, original_filename, created_at FROM hosted_files WHERE user_id = ? ORDER BY id DESC",
            (uid,),
        ).fetchall()

    return jsonify({
        "user_id": uid,
        "first_name": tg_user.get("first_name", "User"),
        "is_admin": uid == ADMIN_ID,
        "balance": db_user["balance"],
        "host_cost": host_cost,
        "ref_reward": ref_reward,
        "admin_username": ADMIN_USERNAME,
        "base_url": BASE_URL,
        "files": [dict(f) for f in files],
    })


@app.route("/api/host", methods=["POST"])
def api_host():
    init_data = request.headers.get("X-Telegram-Init-Data", "")
    tg_user = verify_telegram_webapp(init_data)
    if not tg_user:
        return jsonify({"error": "Unauthorized"}), 401

    uid = tg_user["id"]
    db_user = get_user(uid)
    host_cost = int(get_setting("host_cost", str(HOST_COST)))

    if uid != ADMIN_ID and db_user["balance"] < host_cost:
        return jsonify({"error": f"Insufficient balance! Host karne ke liye {host_cost} chahiye."}), 400

    site_name = (request.form.get("name") or "").strip()
    if not site_name:
        return jsonify({"error": "Site ka naam daalna zaroori hai."}), 400

    html_file = request.files.get("file")
    html_code = request.form.get("html_code", "").strip()

    if html_file and html_file.filename:
        if not html_file.filename.lower().endswith((".html", ".htm")):
            return jsonify({"error": "Sirf .html ya .htm file allowed hai."}), 400
        html_bytes = html_file.read()
        orig_name = html_file.filename
    elif html_code:
        html_bytes = html_code.encode("utf-8")
        orig_name = f"{site_name}.html"
    else:
        return jsonify({"error": "HTML file select karein ya HTML code paste karein."}), 400

    if len(html_bytes) > MAX_FILE_SIZE:
        return jsonify({"error": "File 5 MB se badi hai."}), 400

    if uid != ADMIN_ID:
        add_balance(uid, -host_cost)

    slug = save_hosted_file(uid, orig_name, site_name, html_bytes)
    return jsonify({
        "success": True,
        "slug": slug,
        "url": f"{BASE_URL}/site/{slug}",
    })


@app.route("/api/delete/<int:file_id>", methods=["POST"])
def api_delete(file_id):
    init_data = request.headers.get("X-Telegram-Init-Data", "")
    tg_user = verify_telegram_webapp(init_data)
    if not tg_user:
        return jsonify({"error": "Unauthorized"}), 401

    deleted = delete_hosted_file(file_id, tg_user["id"])
    if not deleted:
        return jsonify({"error": "File nahi mili."}), 404
    return jsonify({"success": True})


def run_bot():
    bot.infinity_polling(skip_pending=True)


if __name__ == "__main__":
    init_db()
    threading.Thread(target=run_bot, daemon=True).start()
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

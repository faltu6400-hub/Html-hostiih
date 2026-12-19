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
    render_template,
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


# ================= PAGES =================
@app.route("/")
def index():
    return render_template("index.html", admin_username=ADMIN_USERNAME)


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

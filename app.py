import os
import re
import uuid
import random
import sqlite3
from datetime import datetime
from functools import wraps

from flask import Flask, request, jsonify, render_template_string, send_from_directory, session, abort
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret-key-in-render")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "sonusha333").lstrip("@")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "sonusha333")
SUPPORT_USERNAME = os.environ.get("SUPPORT_USERNAME", "xenonask9").lstrip("@")
DEFAULT_HOST_COST = int(os.environ.get("HOST_COST", "10"))
DEFAULT_LOGIN_BONUS = int(os.environ.get("DEFAULT_LOGIN_BONUS", "10"))
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

UPLOAD_DIR = os.path.abspath("hosted_pages")
DB_PATH = os.path.abspath("website_data.db")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_SIZE

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en" data-theme="cyber">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0" />
  <title>HTML HOST VIP — Ultimate Glass Edition</title>
  <style>
    :root, [data-theme="cyber"] { --bg:#030612; --accent:#00f2fe; --accent-2:#4f46e5; --accent-3:#f43f5e; --orb1:#00f2fe; --orb2:#6366f1; --orb3:#f43f5e; --glow:rgba(0,242,254,0.36); }
    [data-theme="purple"] { --bg:#090314; --accent:#d946ef; --accent-2:#7c3aed; --accent-3:#38bdf8; --orb1:#d946ef; --orb2:#7c3aed; --orb3:#38bdf8; --glow:rgba(217,70,239,0.38); }
    [data-theme="emerald"] { --bg:#020d0a; --accent:#10b981; --accent-2:#06b6d4; --accent-3:#facc15; --orb1:#10b981; --orb2:#06b6d4; --orb3:#34d399; --glow:rgba(16,185,129,0.38); }
    [data-theme="gold"] { --bg:#0d0802; --accent:#facc15; --accent-2:#f97316; --accent-3:#ef4444; --orb1:#facc15; --orb2:#f97316; --orb3:#f43f5e; --glow:rgba(250,204,21,0.34); }
    [data-theme="rose"] { --bg:#10030b; --accent:#fb7185; --accent-2:#ec4899; --accent-3:#8b5cf6; --orb1:#fb7185; --orb2:#ec4899; --orb3:#8b5cf6; --glow:rgba(251,113,133,0.38); }

    * { box-sizing:border-box; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Inter,sans-serif; }
    html,body { margin:0; padding:0; min-height:100vh; background:var(--bg); color:#f8fafc; overflow-x:hidden; transition:background 0.45s ease; }

    #bgCanvas { position:fixed; inset:0; width:100%; height:100%; z-index:0; pointer-events:none; }
    .aurora { position:fixed; border-radius:50%; opacity:0.22; pointer-events:none; z-index:0; background:radial-gradient(circle, var(--orb1) 0%, transparent 68%) !important; transition:background 0.5s ease; }
    .a1 { width:340px; height:340px; background:var(--orb1); top:-90px; left:-70px; }
    .a2 { width:380px; height:380px; background:radial-gradient(circle, var(--orb2) 0%, transparent 68%) !important; bottom:-100px; right:-80px; }
    .a3 { display:none; }
    @keyframes floatAurora { 0%{transform:translate(0,0) scale(1)} 100%{transform:translate(38px,-28px) scale(1.16)} }

    .container { position:relative; z-index:2; max-width:980px; margin:0 auto; padding:14px 14px 106px; }
    .glass {
      background:linear-gradient(145deg,rgba(255,255,255,0.09),rgba(255,255,255,0.03));
      backdrop-filter:blur(10px); -webkit-backdrop-filter:blur(10px);
      border:1px solid rgba(255,255,255,0.16);
      box-shadow:0 12px 36px rgba(0,0,0,0.42), inset 0 1px 0 rgba(255,255,255,0.22);
    }

    .topbar { display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; border-radius:20px; padding:11px 15px; margin-bottom:12px; }
    .brand { display:flex; align-items:center; gap:10px; font-size:18px; font-weight:900; letter-spacing:0.03em; }
    .brand-icon { width:34px; height:34px; border-radius:11px; display:grid; place-items:center; background:linear-gradient(135deg,var(--accent),var(--accent-2)); box-shadow:0 0 18px var(--glow); font-size:16px; }
    .brand-txt { background:linear-gradient(90deg,#fff,var(--accent),#fff); background-size:200% auto; -webkit-background-clip:text; -webkit-text-fill-color:transparent; animation:shimmer 4s linear infinite; }
    @keyframes shimmer { to { background-position:200% center; } }
    .live-dot { width:8px; height:8px; border-radius:50%; background:#22c55e; box-shadow:0 0 10px #22c55e; animation:pulse 1.6s infinite; }
    @keyframes pulse { 0%,100%{transform:scale(1);opacity:1} 50%{transform:scale(1.45);opacity:0.5} }
    .topbar-right { display:flex; align-items:center; gap:8px; }
    .pill { padding:6px 11px; border-radius:999px; font-size:12px; font-weight:800; background:rgba(255,255,255,0.08); border:1px solid rgba(255,255,255,0.18); color:#fff; display:inline-flex; align-items:center; gap:6px; }
    .pill.accent { border-color:var(--accent); color:var(--accent); box-shadow:0 0 14px var(--glow); }
    .mini-avatar { width:34px; height:34px; border-radius:50%; object-fit:cover; border:2px solid var(--accent); box-shadow:0 0 12px var(--glow); cursor:pointer; }

    .notice-bar {
      display:flex; align-items:center; gap:8px; border-radius:14px; padding:10px 14px; margin-bottom:12px;
      background:linear-gradient(90deg,rgba(250,204,21,0.16),rgba(244,63,94,0.16));
      border:1px solid rgba(250,204,21,0.45); color:#fef08a; font-size:13px; font-weight:700;
      animation:pulseSoft 2.8s infinite;
    }
    @keyframes pulseSoft { 0%,100%{box-shadow:0 0 0 transparent} 50%{box-shadow:0 0 18px rgba(250,204,21,0.28)} }

    .card { border-radius:22px; padding:18px; margin-bottom:14px; animation:cardIn 0.28s ease; }
    @keyframes cardIn { from{opacity:0;transform:translateY(10px) scale(0.985)} to{opacity:1;transform:translateY(0) scale(1)} }
    .glow-frame { padding:1.5px; border-radius:23px; margin-bottom:14px; background:linear-gradient(135deg,var(--accent),var(--accent-2),var(--accent-3),var(--accent)); background-size:300% 300%; animation:gradMove 6s ease infinite; box-shadow:0 0 30px var(--glow); }
    @keyframes gradMove { 0%{background-position:0% 50%} 50%{background-position:100% 50%} 100%{background-position:0% 50%} }
    .glow-frame > .card { margin:0; border:none; border-radius:22px; background:rgba(6,10,22,0.88); }

    h2 { margin:0 0 8px; font-size:19px; font-weight:900; }
    h3 { margin:0 0 10px; font-size:13px; font-weight:800; color:var(--accent); text-transform:uppercase; letter-spacing:0.06em; }
    .muted { color:#94a3b8; font-size:13px; }
    label { display:block; font-size:11px; font-weight:800; color:#cbd5e1; margin-bottom:5px; text-transform:uppercase; letter-spacing:0.05em; }
    input, textarea { width:100%; padding:11px 13px; border-radius:13px; background:rgba(0,0,0,0.44); border:1px solid rgba(255,255,255,0.16); color:#fff; font-size:14px; outline:none; margin-bottom:11px; transition:border-color 0.2s, box-shadow 0.2s; }
    input:focus, textarea:focus { border-color:var(--accent); box-shadow:0 0 16px var(--glow); }

    .btn {
      position:relative; overflow:hidden; border:none; border-radius:13px; padding:10px 15px; font-weight:800; font-size:12px;
      letter-spacing:0.03em; cursor:pointer; color:#fff; text-decoration:none; display:inline-flex; align-items:center; justify-content:center; gap:6px;
      transition:transform 0.14s ease, filter 0.2s ease;
    }
    .btn::after { content:""; position:absolute; top:0; left:-120%; width:55%; height:100%; background:linear-gradient(90deg,transparent,rgba(255,255,255,0.3),transparent); transform:skewX(-20deg); transition:left 0.45s ease; }
    .btn:hover::after { left:150%; }
    .btn:hover { transform:translateY(-2px); filter:brightness(1.08); }
    .btn:active { transform:scale(0.96); }
    .btn-primary { background:linear-gradient(135deg,var(--accent),var(--accent-2)); box-shadow:0 6px 20px var(--glow); color:#050b16; }
    .btn-gold { background:linear-gradient(135deg,#facc15,#f97316); color:#1c1000; box-shadow:0 6px 18px rgba(250,204,21,0.35); }
    .btn-green { background:linear-gradient(135deg,#10b981,#06b6d4); color:#022c22; box-shadow:0 6px 18px rgba(16,185,129,0.32); }
    .btn-danger { background:linear-gradient(135deg,#f43f5e,#be123c); color:#fff; box-shadow:0 6px 18px rgba(244,63,94,0.35); }
    .btn-purple { background:linear-gradient(135deg,#a855f7,#6366f1); color:#fff; }
    .btn-glass { background:rgba(255,255,255,0.09); border:1px solid rgba(255,255,255,0.2); color:#fff; }
    .btn-sm { padding:6px 10px; font-size:11px; border-radius:9px; }

    .live-preview-wrap { border:1px solid rgba(255,255,255,0.18); border-radius:14px; overflow:hidden; margin-bottom:12px; background:#fff; }
    .live-preview-head { background:#0b1224; color:var(--accent); font-size:11px; font-weight:800; padding:6px 12px; display:flex; justify-content:space-between; align-items:center; }
    .live-preview-frame { width:100%; height:190px; border:none; display:block; background:#fff; }

    .bottom-dock {
      position:fixed; bottom:14px; left:50%; transform:translateX(-50%); width:calc(100% - 24px); max-width:620px; z-index:40;
      display:flex; justify-content:space-around; align-items:center; gap:4px; padding:8px; border-radius:22px;
      background:rgba(8,12,26,0.74); backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px);
      border:1px solid rgba(255,255,255,0.2); box-shadow:0 14px 40px rgba(0,0,0,0.6), 0 0 24px var(--glow), inset 0 1px 0 rgba(255,255,255,0.24);
    }
    .dock-btn { flex:1; border:none; background:transparent; color:#94a3b8; border-radius:15px; padding:8px 4px; cursor:pointer; display:flex; flex-direction:column; align-items:center; gap:3px; font-size:10px; font-weight:800; text-transform:uppercase; transition:all 0.2s ease; }
    .dock-btn .ico { font-size:18px; line-height:1; }
    .dock-btn.active { background:linear-gradient(135deg,var(--accent),var(--accent-2)); color:#050b16; box-shadow:0 4px 18px var(--glow); }

    .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:14px; }
    .stats-row { display:grid; grid-template-columns:repeat(auto-fit,minmax(105px,1fr)); gap:10px; margin-bottom:14px; }
    .stat-box { border-radius:16px; padding:12px 8px; text-align:center; background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.14); }
    .stat-num { font-size:20px; font-weight:900; color:var(--accent); }
    .stat-lbl { font-size:10px; color:#94a3b8; margin-top:3px; text-transform:uppercase; }
    .item-row { display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; background:rgba(0,0,0,0.34); border:1px solid rgba(255,255,255,0.12); border-radius:15px; padding:12px; margin-bottom:9px; }
    .item-row:hover { border-color:var(--accent); }
    .item-meta { flex:1; min-width:0; }
    .item-title { font-weight:800; font-size:14px; display:flex; align-items:center; gap:6px; flex-wrap:wrap; }
    .item-sub { font-size:12px; color:#94a3b8; margin-top:3px; word-break:break-all; }
    .item-sub a { color:var(--accent); text-decoration:none; }
    .badge { padding:2px 7px; border-radius:999px; font-size:10px; font-weight:800; background:rgba(16,185,129,0.2); color:#6ee7b7; border:1px solid rgba(16,185,129,0.4); }
    .badge.ban { background:rgba(244,63,94,0.22); color:#fda4af; border-color:rgba(244,63,94,0.45); }

    .profile-hero { display:flex; align-items:center; gap:16px; flex-wrap:wrap; margin-bottom:14px; }
    .avatar-big { width:80px; height:80px; border-radius:50%; object-fit:cover; border:3px solid var(--accent); box-shadow:0 0 24px var(--glow); }
    .theme-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(92px,1fr)); gap:8px; }
    .theme-chip { border-radius:12px; padding:10px 6px; border:1px solid rgba(255,255,255,0.16); background:rgba(0,0,0,0.4); color:#fff; font-size:12px; font-weight:800; cursor:pointer; display:flex; align-items:center; justify-content:center; gap:6px; }
    .theme-dot { width:11px; height:11px; border-radius:50%; }

    .channel-bar { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:12px; }
    .channel-chip { text-decoration:none; font-size:12px; font-weight:700; color:#fff; padding:6px 12px; border-radius:999px; background:rgba(255,255,255,0.08); border:1px solid var(--accent); }
    .auth-wrap { max-width:430px; margin:20px auto; }
    .bonus-pill { text-align:center; padding:10px; border-radius:13px; font-size:13px; font-weight:800; background:rgba(250,204,21,0.14); border:1px solid rgba(250,204,21,0.45); color:#facc15; margin-bottom:14px; }
    .demo-banner { border-radius:12px; padding:8px 13px; font-size:12px; margin-bottom:12px; background:rgba(255,255,255,0.07); border:1px solid rgba(255,255,255,0.16); color:#e2e8f0; }

    .toast { position:fixed; top:18px; left:50%; transform:translateX(-50%); z-index:99; padding:11px 18px; border-radius:14px; font-size:13px; font-weight:800; background:rgba(8,12,26,0.95); border:1px solid var(--accent); color:#fff; display:none; box-shadow:0 10px 30px rgba(0,0,0,0.55); }
    .toast.err { border-color:#f43f5e; color:#fecdd3; }
    .toast.ok { border-color:#10b981; color:#a7f3d0; }

    .modal { position:fixed; inset:0; background:rgba(0,0,0,0.82); backdrop-filter:blur(8px); display:flex; align-items:center; justify-content:center; padding:14px; z-index:80; }
    .modal-box { width:100%; max-width:780px; max-height:86vh; border-radius:20px; background:#0a1024; border:1px solid var(--accent); display:flex; flex-direction:column; overflow:hidden; }
    .modal-box.sm { max-width:360px; }
    .modal-head { display:flex; justify-content:space-between; align-items:center; padding:12px 16px; border-bottom:1px solid rgba(255,255,255,0.14); }
    .modal-body { padding:16px; overflow:auto; }
    .modal-frame { width:100%; height:62vh; border:none; background:#fff; }
    .hidden { display:none !important; }
    @media (max-width:600px) { .ch-form,.promo-form { grid-template-columns:1fr !important; } }
  
    .chat-box {
      height: 52vh; min-height: 290px; max-height: 500px; overflow-y: auto;
      display: flex; flex-direction: column; gap: 9px; padding: 10px;
      border-radius: 16px; background: rgba(0,0,0,0.34); border: 1px solid rgba(255,255,255,0.12);
      margin-bottom: 11px; scroll-behavior: smooth;
    }
    .chat-msg {
      display: flex; gap: 8px; align-items: flex-end; max-width: 86%;
    }
    .chat-msg.me { align-self: flex-end; flex-direction: row-reverse; }
    .chat-av { width: 28px; height: 28px; border-radius: 50%; object-fit: cover; border: 1.5px solid var(--accent); flex-shrink: 0; }
    .chat-bubble {
      background: rgba(255,255,255,0.09); border: 1px solid rgba(255,255,255,0.16);
      border-radius: 14px 14px 14px 4px; padding: 8px 12px; font-size: 13px; line-height: 1.4;
      word-break: break-word;
    }
    .chat-msg.me .chat-bubble {
      background: linear-gradient(135deg, var(--accent), var(--accent-2)); color: #050b16;
      border: none; border-radius: 14px 14px 4px 14px; font-weight: 600;
    }
    .chat-meta { font-size: 10px; opacity: 0.78; margin-bottom: 3px; display: flex; align-items: center; gap: 5px; }
    .chat-del { background: transparent; border: none; color: #f43f5e; cursor: pointer; font-size: 11px; padding: 0 2px; }
    .chat-input-row { display: flex; gap: 8px; align-items: center; }
    .chat-input-row input { margin: 0; flex: 1; }
    .dock-btn { padding: 7px 2px; font-size: 9px; }
    .dock-btn .ico { font-size: 16px; }

    /* === SMOOTH PERFORMANCE & LOADING === */
    .aurora, #bgCanvas, .bottom-dock { will-change: transform; }
    .container { contain: layout style; }
    #topLoader {
      position:fixed; top:0; left:0; height:3px; width:0; z-index:200;
      background:linear-gradient(90deg,var(--accent),var(--accent-2),var(--accent-3));
      box-shadow:0 0 12px var(--glow); transition:width 0.25s ease, opacity 0.25s ease; opacity:0; pointer-events:none;
    }
    #topLoader.active { opacity:1; width:78%; }
    #globalLoader {
      position:fixed; inset:0; z-index:180; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:12px;
      background:rgba(3,6,18,0.82); backdrop-filter:blur(6px); -webkit-backdrop-filter:blur(6px);
      transition:opacity 0.22s ease;
    }
    #globalLoader.hidden { opacity:0; pointer-events:none; display:none !important; }
    .spinner {
      width:44px; height:44px; border-radius:50%;
      border:3px solid rgba(255,255,255,0.14); border-top-color:var(--accent);
      animation:spin 0.72s linear infinite; box-shadow:0 0 18px var(--glow);
    }
    .btn-spin {
      width:14px; height:14px; border-radius:50%; display:inline-block;
      border:2px solid rgba(0,0,0,0.25); border-top-color:currentColor; animation:spin 0.65s linear infinite;
    }
    @keyframes spin { to { transform:rotate(360deg); } }

    /* === UPGRADED AUTH / LOGIN UI === */
    .auth-wrap { max-width:440px; margin:16px auto; }
    .auth-logo {
      width:64px; height:64px; margin:0 auto 10px; border-radius:20px; display:grid; place-items:center; font-size:30px;
      background:linear-gradient(135deg,var(--accent),var(--accent-2));
      box-shadow:0 0 28px var(--glow), inset 0 1px 0 rgba(255,255,255,0.45);
    }
    .auth-features { display:flex; justify-content:center; gap:6px; flex-wrap:wrap; margin:8px 0 14px; }
    .auth-feat-pill {
      font-size:10.5px; font-weight:700; color:#e2e8f0; padding:4px 9px; border-radius:999px;
      background:rgba(255,255,255,0.06); border:1px solid rgba(255,255,255,0.14);
    }
    .auth-tabs {
      display:grid; grid-template-columns:1fr 1fr; gap:6px; padding:5px; border-radius:15px;
      background:rgba(0,0,0,0.42); border:1px solid rgba(255,255,255,0.12); margin-bottom:15px;
    }
    .auth-tabs .btn { border-radius:11px; padding:10px 8px; }
    .pass-wrap { position:relative; margin-bottom:11px; }
    .pass-wrap input { margin-bottom:0; padding-right:44px; }
    .eye-btn {
      position:absolute; right:6px; top:50%; transform:translateY(-50%);
      width:34px; height:34px; border:none; border-radius:10px; background:rgba(255,255,255,0.06);
      color:#cbd5e1; cursor:pointer; display:grid; place-items:center; transition:background 0.18s, color 0.18s;
    }
    .eye-btn:hover { background:rgba(255,255,255,0.14); color:var(--accent); }
    .eye-btn svg { width:18px; height:18px; }

    /* === CHAT STICKERS & COLORED USERS === */
    .chat-box { contain: layout; }
    .chat-msg { transition:opacity 0.18s ease, transform 0.18s ease; }
    .chat-av { border-width:2px; border-style:solid; }
    .chat-bubble { border-left:3px solid var(--u-color, var(--accent)); background:var(--u-bg, rgba(255,255,255,0.08)); }
    .chat-msg.me .chat-bubble {
      background:linear-gradient(135deg, rgba(0,242,254,0.22), rgba(79,70,229,0.28));
      border:1px solid rgba(255,255,255,0.22); border-right:3px solid var(--u-color, var(--accent)); border-left:1px solid rgba(255,255,255,0.22);
      color:#f8fafc; font-weight:500;
    }
    .chat-msg.sticker-msg .chat-bubble {
      background:transparent !important; border:none !important; padding:2px 4px !important; box-shadow:none !important;
    }
    .sticker-card {
      display:inline-flex; flex-direction:column; align-items:center; justify-content:center; gap:3px;
      min-width:96px; padding:10px 12px; border-radius:18px;
      background:linear-gradient(145deg, rgba(255,255,255,0.13), rgba(255,255,255,0.04));
      border:1.5px solid var(--s-col, var(--accent));
      box-shadow:0 8px 22px rgba(0,0,0,0.42), 0 0 14px rgba(0,0,0,0.25);
      user-select:none;
    }
    .sticker-emoji { font-size:38px; line-height:1.05; filter:drop-shadow(0 4px 8px rgba(0,0,0,0.35)); }
    .sticker-lbl { font-size:10px; font-weight:900; letter-spacing:0.04em; text-transform:uppercase; color:var(--s-col, #fff); }
    .sticker-picker {
      display:grid; grid-template-columns:repeat(4, 1fr); gap:7px; padding:10px; margin-bottom:10px;
      border-radius:16px; background:rgba(8,12,26,0.92); border:1px solid rgba(255,255,255,0.18);
      max-height:210px; overflow-y:auto;
    }
    .sticker-pick-btn {
      border:1px solid rgba(255,255,255,0.14); border-radius:13px; padding:8px 4px; cursor:pointer;
      background:rgba(255,255,255,0.05); color:#fff; display:flex; flex-direction:column; align-items:center; gap:3px;
      transition:transform 0.14s ease, border-color 0.14s ease, background 0.14s ease;
    }
    .sticker-pick-btn:hover { transform:translateY(-2px) scale(1.04); border-color:var(--s-col, var(--accent)); background:rgba(255,255,255,0.12); }
    .sticker-pick-btn .em { font-size:24px; line-height:1; }
    .sticker-pick-btn .tx { font-size:9px; font-weight:800; color:#e2e8f0; }
    .chat-del {
      background:rgba(244,63,94,0.14); border:1px solid rgba(244,63,94,0.35); color:#fda4af;
      border-radius:6px; cursor:pointer; font-size:10px; padding:1px 5px; margin-left:4px;
      transition:background 0.15s;
    }
    .chat-del:hover { background:rgba(244,63,94,0.35); color:#fff; }
    .chat-user-dot { width:7px; height:7px; border-radius:50%; display:inline-block; flex-shrink:0; }
    @media (max-width:480px) { .sticker-picker { grid-template-columns:repeat(4, 1fr); gap:5px; } .sticker-card { min-width:86px; padding:8px 10px; } }

  </style>
</head>
<body>
  <div id="topLoader"></div>
  <div id="globalLoader">
    <div class="spinner"></div>
    <div style="font-size:13px;font-weight:800;letter-spacing:0.06em;color:var(--accent);" id="globalLoaderText">Loading VIP Dashboard...</div>
  </div>
  <canvas id="bgCanvas"></canvas>
  <div class="aurora a1"></div>
  <div class="aurora a2"></div>
  <div class="aurora a3"></div>

  <div class="container">
    <div class="topbar glass">
      <div class="brand">
        <div class="brand-icon">⚡</div>
        <div class="brand-txt">HTML HOST VIP</div>
        <div class="live-dot"></div>
      </div>
      <div class="topbar-right" id="topbarRight"></div>
    </div>

    
    <div id="noticeBar" class="notice-bar hidden"></div>
    <div id="channelsBar" class="channel-bar hidden"></div>

    <!-- AUTH VIEW -->
    <div id="authView" class="auth-wrap hidden">
      <div class="glow-frame">
        <div class="card glass" style="padding:24px 20px;">
          <div style="text-align:center;">
            <div class="auth-logo">⚡</div>
            <h2 style="font-size:24px;margin-bottom:3px;letter-spacing:0.02em;">HTML HOST VIP</h2>
            <p class="muted" style="margin:0;">Fastest Glass Hosting &amp; Live Community</p>
            <div class="auth-features">
              <span class="auth-feat-pill">⚡ Live Link</span>
              <span class="auth-feat-pill">💬 Stickers Chat</span>
              <span class="auth-feat-pill">🎨 5 Themes</span>
            </div>
          </div>
          <div class="bonus-pill" id="authBonusBanner">🎁 New Account Bonus: FREE ₹10!</div>
          <div class="auth-tabs">
            <button class="btn btn-primary" id="authLoginTab" type="button">🔑 Login</button>
            <button class="btn btn-glass" id="authRegTab" type="button">🚀 Register</button>
          </div>
          <div id="loginBox">
            <label>Username ya 6-digit User ID</label>
            <input id="loginUser" type="text" placeholder="Enter username or ID" autocomplete="username" />
            <label>Password</label>
            <div class="pass-wrap">
              <input id="loginPass" type="password" placeholder="Enter password" autocomplete="current-password" />
              <button class="eye-btn" type="button" data-toggle-pass="loginPass" aria-label="Show password"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg></button>
            </div>
            <button class="btn btn-primary" style="width:100%;padding:13px;font-size:13px;" id="loginSubmitBtn" type="button">⚡ Enter Dashboard</button>
          </div>
          <div id="regBox" class="hidden">
            <label>Username</label>
            <input id="regUser" type="text" placeholder="e.g. rohit_gamer" autocomplete="username" />
            <label>Display Name (Optional)</label>
            <input id="regDisplay" type="text" placeholder="e.g. Rohit YT" />
            <label>Password</label>
            <div class="pass-wrap">
              <input id="regPass" type="password" placeholder="Min 4 characters" autocomplete="new-password" />
              <button class="eye-btn" type="button" data-toggle-pass="regPass" aria-label="Show password"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg></button>
            </div>
            <button class="btn btn-primary" style="width:100%;padding:13px;font-size:13px;" id="regSubmitBtn" type="button">🎁 Create Account &amp; Claim Bonus</button>
          </div>
          <div style="text-align:center;margin-top:15px;display:flex;justify-content:center;gap:8px;flex-wrap:wrap;">
            <a class="btn btn-green btn-sm" href="https://t.me/{{ support_username }}" target="_blank">💬 Support (@{{ support_username }})</a>
          </div>
        </div>
      </div>
    </div>

    <!-- APP VIEW -->
    <div id="appView" class="hidden">
      <!-- HOST TAB -->
      <div id="tab-host" class="glow-frame">
        <div class="card glass">
          <h2>🚀 Host New HTML Site</h2>
          <p class="muted" id="hostCostHint" style="margin-top:0;"></p>
          <div class="stats-row">
            <div class="stat-box"><div class="stat-num" id="dashBalance">0</div><div class="stat-lbl">Balance</div></div>
            <div class="stat-box"><div class="stat-num" id="dashSitesCount">0</div><div class="stat-lbl">My Sites</div></div>
            <div class="stat-box"><div class="stat-num" id="dashTotalViews">0</div><div class="stat-lbl">Total Views</div></div>
            <div class="stat-box"><div class="stat-num" id="dashHostCost">₹10</div><div class="stat-lbl">Per Host</div></div>
          </div>
          <label>Site Name</label>
          <input id="siteName" type="text" placeholder="e.g. neon-game" />
          <label>Upload .html File</label>
          <input id="htmlFile" type="file" accept=".html,.htm" />
          <label>Ya Direct HTML Code Paste / Edit Karein (Live Preview neeche dikhega)</label>
          <textarea id="htmlCode" rows="5" placeholder="<h1 style='font-family:sans-serif;text-align:center;color:#00f2fe;margin-top:40px;'>Hello VIP World!</h1>"></textarea>

          <div class="live-preview-wrap" id="livePreviewWrap">
            <div class="live-preview-head">
              <span>👁️ LIVE SPLIT PREVIEW</span>
              <button class="btn btn-glass btn-sm" id="togglePreviewBtn" type="button">Hide</button>
            </div>
            <iframe id="liveSplitFrame" class="live-preview-frame" sandbox="allow-scripts"></iframe>
          </div>

          <button class="btn btn-primary" style="width:100%;padding:14px;" id="hostBtn" type="button">⚡ Host Now & Get Live Link</button>
          <div id="lastHostedBox" class="hidden" style="margin-top:14px;"></div>
        </div>
      </div>

      <!-- MY FILES TAB -->
      <div id="tab-files" class="card glass hidden">
        <h2>📂 Meri Hosted Sites</h2>
        <input id="myFileSearch" type="text" placeholder="🔍 Site naam se search karein..." />
        <div id="myFilesList"></div>
      </div>

      <!-- CHAT TAB -->
      <div id="tab-chat" class="card glass hidden">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;flex-wrap:wrap;">
          <div>
            <h2 style="margin:0;">💬 Global User Chat</h2>
            <div class="muted" style="font-size:11px;">Sabhi users ek saath live baat karein • Spam na karein</div>
          </div>
          <div style="display:flex;gap:6px;">
            <button class="btn btn-glass btn-sm" id="chatRefreshBtn" type="button">↻ Refresh</button>
            <button class="btn btn-danger btn-sm hidden" id="chatClearBtn" type="button">Clear All</button>
          </div>
        </div>
        <div class="chat-box" id="chatBox"><p class="muted" style="text-align:center;margin:auto;">Loading chat...</p></div>
        <div id="stickerPicker" class="sticker-picker hidden"></div>
        <div class="chat-input-row">
          <button class="btn btn-glass" id="stickerToggleBtn" type="button" title="Stickers" style="padding:10px 12px;font-size:17px;">😊</button>
          <input id="chatInput" type="text" maxlength="500" placeholder="Message likhein..." />
          <button class="btn btn-primary" id="chatSendBtn" type="button">Send ➤</button>
        </div>
      </div>

      <!-- WALLET TAB -->
      <div id="tab-wallet" class="card glass hidden">
        <h2>💰 Wallet, Promo & Support</h2>
        <div class="stats-row">
          <div class="stat-box"><div class="stat-num" id="myBalanceBig">0</div><div class="stat-lbl">Wallet Balance</div></div>
          <div class="stat-box"><div class="stat-num" id="myPublicIdBig">000000</div><div class="stat-lbl">Aapka Unique ID</div></div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px;">
          <a class="btn btn-gold" href="https://t.me/{{ support_username }}" target="_blank">💸 Add Money (@{{ support_username }})</a>
          <button class="btn btn-glass" id="copyIdBtn" type="button">📋 Copy My ID</button>
          <a class="btn btn-green" href="https://t.me/{{ support_username }}" target="_blank">🎧 Support</a>
        </div>

        <h3>🎟️ Redeem Promo / Gift Code</h3>
        <div style="display:flex;gap:8px;margin-bottom:16px;">
          <input id="redeemInput" type="text" placeholder="Enter code e.g. VIP10" style="margin:0;text-transform:uppercase;" />
          <button class="btn btn-purple" id="redeemBtn" type="button">Claim</button>
        </div>

        <h3>📜 Recent Activity</h3>
        <div id="txList"></div>
      </div>

      <!-- PROFILE TAB -->
      <div id="tab-profile" class="card glass hidden">
        <h2>👤 My VIP Profile</h2>
        <div class="profile-hero">
          <img id="profileAvatarImg" class="avatar-big" alt="Avatar" />
          <div style="flex:1;min-width:180px;">
            <div style="font-size:20px;font-weight:900;" id="profileDisplayTitle">User</div>
            <div class="muted" id="profileSubInfo">ID: —</div>
            <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap;">
              <label class="btn btn-primary btn-sm" style="margin:0;cursor:pointer;">
                📸 Upload Photo
                <input id="avatarInput" type="file" accept="image/*" style="display:none;" />
              </label>
              <button class="btn btn-glass btn-sm" id="copyProfileIdBtn" type="button">Copy ID</button>
              <button class="btn btn-danger btn-sm" id="profileLogoutBtn" type="button">Logout</button>
            </div>
          </div>
        </div>
        <label>Change Display Name</label>
        <div style="display:flex;gap:8px;margin-bottom:14px;">
          <input id="displayNameInput" type="text" placeholder="Apna naya naam" style="margin:0;" />
          <button class="btn btn-primary" id="saveNameBtn" type="button">Save</button>
        </div>
        <h3>🎨 Choose Glass Theme</h3>
        <div class="theme-grid">
          <button class="theme-chip" data-set-theme="cyber" type="button"><span class="theme-dot" style="background:#00f2fe"></span>Cyber</button>
          <button class="theme-chip" data-set-theme="purple" type="button"><span class="theme-dot" style="background:#d946ef"></span>Purple</button>
          <button class="theme-chip" data-set-theme="emerald" type="button"><span class="theme-dot" style="background:#10b981"></span>Emerald</button>
          <button class="theme-chip" data-set-theme="gold" type="button"><span class="theme-dot" style="background:#facc15"></span>Gold</button>
          <button class="theme-chip" data-set-theme="rose" type="button"><span class="theme-dot" style="background:#fb7185"></span>Rose</button>
        </div>
      </div>

      <!-- ADMIN PANEL -->
      <div id="tab-admin" class="hidden">
        <div class="card glass">
          <h3>📣 Announcement Notice Banner</h3>
          <input id="admNoticeInput" type="text" placeholder="Sabhi users ke liye notice likhein (empty rakhkar Save karein to hide hoga)" />
          <button class="btn btn-gold btn-sm" id="admNoticeBtn" type="button">Update Notice</button>
        </div>
        <div class="grid">
          <div class="card glass">
            <h3>⚙️ Bonus & Host Cost</h3>
            <label>New User Login Bonus (₹)</label>
            <input id="admLoginBonus" type="number" min="0" />
            <label>User Host Cost (₹)</label>
            <input id="admHostCost" type="number" min="0" />
            <button class="btn btn-primary" style="width:100%;" id="admSaveBtn" type="button">💾 Save Settings</button>
          </div>
          <div class="card glass">
            <h3>💵 Add Money by User ID</h3>
            <label>User ka 6-digit ID (ya username)</label>
            <input id="admMoneyTarget" type="text" placeholder="e.g. 482913" />
            <label>Amount (+/-)</label>
            <input id="admMoneyAmt" type="number" placeholder="e.g. 50" />
            <button class="btn btn-gold" style="width:100%;" id="admMoneyBtn" type="button">⚡ Update Balance</button>
          </div>
        </div>

        <div class="card glass">
          <h3>🎟️ Create Promo / Gift Code</h3>
          <div class="promo-form" style="display:grid;grid-template-columns:1fr 1fr 1fr auto;gap:8px;align-items:start;">
            <input id="admPromoCode" type="text" placeholder="Code e.g. VIP10" style="margin:0;text-transform:uppercase;" />
            <input id="admPromoAmt" type="number" placeholder="Reward ₹" style="margin:0;" />
            <input id="admPromoMax" type="number" placeholder="Max Uses" style="margin:0;" value="50" />
            <button class="btn btn-purple" id="admPromoBtn" type="button">Create</button>
          </div>
          <div id="admPromosList" style="margin-top:12px;"></div>
        </div>

        <div class="card glass">
          <h3>📢 Manage Channels</h3>
          <div class="ch-form" style="display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:start;">
            <input id="admChName" type="text" placeholder="Channel Name" style="margin:0;" />
            <input id="admChUrl" type="text" placeholder="https://t.me/..." style="margin:0;" />
            <button class="btn btn-primary" id="admAddChBtn" type="button">Add</button>
          </div>
          <div id="admChannelsList" style="margin-top:12px;"></div>
        </div>

        <div class="card glass">
          <h3>📂 All Hosted Files</h3>
          <input id="admFileSearch" type="text" placeholder="🔍 File ya user se search karein..." />
          <div id="admFilesList"></div>
        </div>

        <div class="card glass">
          <h3>👥 All Users (Ban / Unban & IDs)</h3>
          <div id="admUsersList"></div>
        </div>
      </div>
    </div>
  </div>

  <nav class="bottom-dock hidden" id="bottomDock">
    <button class="dock-btn active" data-tab="host" type="button"><span class="ico">🌐</span>Host</button>
    <button class="dock-btn" data-tab="files" type="button"><span class="ico">📂</span>Files</button>
    <button class="dock-btn" data-tab="chat" type="button"><span class="ico">💬</span>Chat</button>
    <button class="dock-btn" data-tab="wallet" type="button"><span class="ico">💰</span>Wallet</button>
    <button class="dock-btn" data-tab="profile" type="button"><span class="ico">👤</span>Profile</button>
    <button class="dock-btn hidden" id="adminDockBtn" data-tab="admin" type="button"><span class="ico">👑</span>Admin</button>
  </nav>

  <!-- EDIT SITE MODAL -->
  <div class="modal hidden" id="editModal">
    <div class="modal-box">
      <div class="modal-head">
        <b id="editModalTitle">✏️ Edit Hosted Site</b>
        <button class="btn btn-danger btn-sm" id="closeEditBtn" type="button">Close</button>
      </div>
      <div class="modal-body">
        <label>Site Display Name</label>
        <input id="editSiteName" type="text" />
        <label>Upload Replacement .html File (Optional)</label>
        <input id="editHtmlFile" type="file" accept=".html,.htm" />
        <label>HTML Code Editor</label>
        <textarea id="editHtmlCode" rows="10"></textarea>
        <button class="btn btn-primary" style="width:100%;" id="saveEditBtn" type="button">💾 Save & Update Live Site</button>
      </div>
    </div>
  </div>

  <!-- QR CODE MODAL -->
  <div class="modal hidden" id="qrModal">
    <div class="modal-box sm">
      <div class="modal-head">
        <b>📱 Scan QR Code</b>
        <button class="btn btn-danger btn-sm" id="closeQrBtn" type="button">Close</button>
      </div>
      <div class="modal-body" style="text-align:center;">
        <img id="qrImg" alt="QR Code" style="width:200px;height:200px;border-radius:12px;background:#fff;padding:8px;margin-bottom:10px;" />
        <div class="muted" id="qrUrlText" style="word-break:break-all;margin-bottom:12px;"></div>
        <div style="display:flex;gap:8px;justify-content:center;">
          <button class="btn btn-primary btn-sm" id="qrCopyBtn" type="button">Copy Link</button>
          <a class="btn btn-green btn-sm" id="qrShareBtn" target="_blank">Share TG</a>
        </div>
      </div>
    </div>
  </div>

  <!-- PREVIEW MODAL -->
  <div class="modal hidden" id="previewModal">
    <div class="modal-box">
      <div class="modal-head">
        <b id="previewTitle">Preview</b>
        <button class="btn btn-danger btn-sm" id="closePreviewBtn" type="button">Close</button>
      </div>
      <iframe id="previewFrame" class="modal-frame" sandbox="allow-scripts"></iframe>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    const DEFAULT_AVATAR = "data:image/svg+xml;utf8," + encodeURIComponent(
      `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>
        <defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop stop-color='#00f2fe'/><stop offset='1' stop-color='#7c3aed'/></linearGradient></defs>
        <rect width='100' height='100' rx='50' fill='url(#g)'/>
        <circle cx='50' cy='38' r='18' fill='#fff'/>
        <path d='M20 84c6-18 22-24 30-24s24 6 30 24' fill='#fff'/>
      </svg>`
    );

    // LIVE PARTICLES
    (function () {
      const c = document.getElementById("bgCanvas"), ctx = c.getContext("2d");
      let w = 0, h = 0, pts = [];
      function resize() {
        w = c.width = window.innerWidth; h = c.height = window.innerHeight;
        pts = Array.from({ length: Math.min(24, Math.floor((w * h) / 42000)) }, () => ({
          x: Math.random() * w, y: Math.random() * h,
          vx: (Math.random() - 0.5) * 0.4, vy: (Math.random() - 0.5) * 0.4, r: Math.random() * 2 + 0.8
        }));
      }
      function draw() {
        if (document.hidden) { requestAnimationFrame(draw); return; }
        const ac = window.__vipAccent || "#00f2fe";
        ctx.clearRect(0, 0, w, h);
        for (let i = 0; i < pts.length; i++) {
          const p = pts[i]; p.x += p.vx; p.y += p.vy;
          if (p.x < 0 || p.x > w) p.vx *= -1;
          if (p.y < 0 || p.y > h) p.vy *= -1;
          ctx.fillStyle = ac; ctx.globalAlpha = 0.5;
          ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2); ctx.fill();
          for (let j = i + 1; j < pts.length; j++) {
            const q = pts[j], d = Math.hypot(p.x - q.x, p.y - q.y);
            if (d < 105) { ctx.strokeStyle = ac; ctx.globalAlpha = (1 - d / 105) * 0.14; ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(q.x, q.y); ctx.stroke(); }
          }
        }
        ctx.globalAlpha = 1; requestAnimationFrame(draw);
      }
      window.addEventListener("resize", resize); resize(); draw();
    })();

    function applyTheme(t) {
      document.documentElement.setAttribute("data-theme", t || "cyber");
      window.__vipAccent = getComputedStyle(document.documentElement).getPropertyValue("--accent").trim() || "#00f2fe";
      try { localStorage.setItem("vip_theme", t || "cyber"); } catch (e) {}
    }
    try { applyTheme(localStorage.getItem("vip_theme") || "cyber"); } catch (e) {}

    function toast(msg, isErr = false) {
      const el = document.getElementById("toast");
      el.textContent = msg; el.className = "toast " + (isErr ? "err" : "ok"); el.style.display = "block";
      setTimeout(() => { el.style.display = "none"; }, 2900);
    }
    function copyText(txt) {
      if (navigator.clipboard) navigator.clipboard.writeText(txt).then(() => toast("Copied!")).catch(() => fbCopy(txt));
      else fbCopy(txt);
    }
    function fbCopy(txt) {
      const ta = document.createElement("textarea"); ta.value = txt; document.body.appendChild(ta);
      ta.select(); document.execCommand("copy"); document.body.removeChild(ta); toast("Copied!");
    }
    function showTab(name) {
      document.querySelectorAll("#bottomDock .dock-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
      ["host", "files", "chat", "wallet", "profile", "admin"].forEach(t => document.getElementById("tab-" + t).classList.toggle("hidden", t !== name));
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
    function switchAuth(mode) {
      document.getElementById("authLoginTab").className = mode === "login" ? "btn btn-primary" : "btn btn-glass";
      document.getElementById("authRegTab").className = mode === "register" ? "btn btn-primary" : "btn btn-glass";
      document.getElementById("loginBox").classList.toggle("hidden", mode !== "login");
      document.getElementById("regBox").classList.toggle("hidden", mode !== "register");
    }
    document.getElementById("authLoginTab").addEventListener("click", () => switchAuth("login"));
    document.getElementById("authRegTab").addEventListener("click", () => switchAuth("register"));
    document.getElementById("closePreviewBtn").addEventListener("click", () => { document.getElementById("previewModal").classList.add("hidden"); document.getElementById("previewFrame").srcdoc = ""; });
    document.getElementById("closeEditBtn").addEventListener("click", () => document.getElementById("editModal").classList.add("hidden"));
    document.getElementById("closeQrBtn").addEventListener("click", () => document.getElementById("qrModal").classList.add("hidden"));

    // LIVE SPLIT PREVIEW
    const liveFrame = document.getElementById("liveSplitFrame");
    const htmlCodeInput = document.getElementById("htmlCode");
    function updateSplitPreview() {
      const code = htmlCodeInput.value.trim();
      liveFrame.srcdoc = code || "<body style='font-family:sans-serif;display:grid;place-items:center;height:100vh;margin:0;color:#64748b'>Type HTML code above to see live preview ⚡</body>";
    }
    let __pvT = null; htmlCodeInput.addEventListener("input", () => { clearTimeout(__pvT); __pvT = setTimeout(updateSplitPreview, 220); });
    updateSplitPreview();
    document.getElementById("togglePreviewBtn").addEventListener("click", (e) => {
      const hidden = liveFrame.classList.toggle("hidden");
      e.target.textContent = hidden ? "Show" : "Hide";
    });
    document.getElementById("htmlFile").addEventListener("change", async (e) => {
      const f = e.target.files[0]; if (!f) return;
      try { const txt = await f.text(); liveFrame.srcdoc = txt; } catch (err) {}
    });

    function openQr(url) {
      document.getElementById("qrImg").src = "https://api.qrserver.com/v1/create-qr-code/?size=220x220&data=" + encodeURIComponent(url);
      document.getElementById("qrUrlText").textContent = url;
      document.getElementById("qrShareBtn").href = "https://t.me/share/url?url=" + encodeURIComponent(url) + "&text=Check+out+my+hosted+site!";
      document.getElementById("qrCopyBtn").onclick = () => copyText(url);
      document.getElementById("qrModal").classList.remove("hidden");
    }
    function readAvatarFile(file, cb) {
      if (!file) return;
      if (file.size > 1024 * 1024) return toast("Photo 1 MB se chhota hona chahiye!", true);
      const r = new FileReader(); r.onload = () => cb(r.result); r.readAsDataURL(file);
    }

    
    // === LOADING HELPERS ===
    function setTopLoading(on) {
      const el = document.getElementById("topLoader");
      if (!el) return;
      if (on) el.classList.add("active");
      else { el.style.width = "100%"; setTimeout(() => { el.classList.remove("active"); el.style.width = "0"; }, 220); }
    }
    function setGlobalLoading(on, text = "Loading...") {
      const el = document.getElementById("globalLoader");
      const tx = document.getElementById("globalLoaderText");
      if (tx && text) tx.textContent = text;
      if (el) el.classList.toggle("hidden", !on);
    }
    function setBtnLoading(btn, on, label) {
      if (!btn) return;
      if (on) {
        btn.dataset.origHtml = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = `<span class="btn-spin"></span> ${label || "Please wait..."}`;
      } else {
        btn.disabled = false;
        if (btn.dataset.origHtml) btn.innerHTML = btn.dataset.origHtml;
      }
    }

    // === PASSWORD SHOW / HIDE EYE TOGGLE ===
    const EYE_OPEN_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>';
    const EYE_OFF_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c6.5 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.52 13.52 0 0 0 2 12s3.5 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" x2="22" y1="2" y2="22"/></svg>';
    document.querySelectorAll("[data-toggle-pass]").forEach(btn => {
      btn.addEventListener("click", () => {
        const inp = document.getElementById(btn.dataset.togglePass);
        if (!inp) return;
        const show = inp.type === "password";
        inp.type = show ? "text" : "password";
        btn.innerHTML = show ? EYE_OFF_SVG : EYE_OPEN_SVG;
        btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      });
    });

    // === UNIQUE COLOR PER USER ===
    const USER_COLORS = [
      "#38bdf8", "#a78bfa", "#34d399", "#fbbf24", "#fb7185",
      "#22d3ee", "#c084fc", "#4ade80", "#fb923c", "#f472b6",
      "#60a5fa", "#2dd4bf", "#facc15", "#e879f9"
    ];
    function getUserColor(seed) {
      const s = String(seed || "u");
      let h = 0;
      for (let i = 0; i < s.length; i++) h = ((h << 5) - h) + s.charCodeAt(i);
      return USER_COLORS[Math.abs(h) % USER_COLORS.length];
    }
    function hexToRgba(hex, a) {
      const c = hex.replace("#", "");
      const n = parseInt(c, 16);
      return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
    }

    // === BUILT-IN STICKER PACK ===
    const STICKERS = [
      { id: "fire", em: "🔥", label: "OP Bhai", col: "#fb923c" },
      { id: "king", em: "👑", label: "VIP King", col: "#facc15" },
      { id: "love", em: "❤️", label: "Love", col: "#fb7185" },
      { id: "haha", em: "😂", label: "Haha", col: "#fde047" },
      { id: "rocket", em: "🚀", label: "Pro Dev", col: "#38bdf8" },
      { id: "gem", em: "💎", label: "Rich VIP", col: "#22d3ee" },
      { id: "hi", em: "👋", label: "Hello!", col: "#4ade80" },
      { id: "thanks", em: "🙏", label: "Thanks", col: "#c084fc" },
      { id: "party", em: "🎉", label: "Party", col: "#f472b6" },
      { id: "cool", em: "😎", label: "Swag", col: "#60a5fa" },
      { id: "hundred", em: "💯", label: "100%", col: "#f87171" },
      { id: "bolt", em: "⚡", label: "Fast!", col: "#00f2fe" },
      { id: "deal", em: "🤝", label: "Done!", col: "#34d399" },
      { id: "omg", em: "😱", label: "OMG!", col: "#a78bfa" },
      { id: "salute", em: "🫡", label: "Respect", col: "#2dd4bf" },
      { id: "boom", em: "💥", label: "Boom!", col: "#fb923c" }
    ];
    const STICKER_MAP = Object.fromEntries(STICKERS.map(s => [s.id, s]));
    function renderStickerPicker() {
      const p = document.getElementById("stickerPicker");
      if (!p || p.dataset.ready) return;
      p.innerHTML = STICKERS.map(s => `
        <button class="sticker-pick-btn" style="--s-col:${s.col}" data-stk="${s.id}" type="button">
          <span class="em">${s.em}</span>
          <span class="tx">${s.label}</span>
        </button>`).join("");
      p.querySelectorAll("[data-stk]").forEach(btn => btn.addEventListener("click", () => {
        p.classList.add("hidden");
        sendChatRaw(`[STICKER:${btn.dataset.stk}]`);
      }));
      p.dataset.ready = "1";
    }
    document.getElementById("stickerToggleBtn").addEventListener("click", () => {
      renderStickerPicker();
      document.getElementById("stickerPicker").classList.toggle("hidden");
    });

    let STATE = null, ADMIN_CACHE = null, EDITING_ID = null;

    document.querySelectorAll("#bottomDock .dock-btn").forEach(b => b.addEventListener("click", () => {
      showTab(b.dataset.tab);
      __chatActive = (b.dataset.tab === "chat");
      clearInterval(__chatTimer);
      if (__chatActive) {
        loadChat(true);
        __chatTimer = setInterval(() => { if (!document.hidden && __chatActive) loadChat(false); }, 3500);
      }
      if (b.dataset.tab === "admin") loadAdmin();
    }));
    let __chatTimer = null, __chatActive = false, __lastChatSig = "";

    function escHtml(s) {
      return String(s || "").replace(/[&<>"']/g, m => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[m]));
    }

    async function loadChat(forceScroll = false) {
      if (!STATE?.logged_in) return;
      try {
        const r = await fetch("/api/chat");
        if (!r.ok) return;
        const d = await r.json();
        const box = document.getElementById("chatBox");
        const me = STATE.user;
        document.getElementById("chatClearBtn").classList.toggle("hidden", !me.is_admin);
        const sig = d.messages.map(m => m.id).join(",");
        if (!forceScroll && sig === __lastChatSig && d.messages.length > 0) return;

        if (!d.messages.length) {
          box.innerHTML = `<p class="muted" style="text-align:center;margin:auto;">Abhi koi message nahi hai. Pehla Hi ya Sticker bhejein! 👋</p>`;
          __lastChatSig = "";
          return;
        }
        const nearBottom = (box.scrollHeight - box.scrollTop - box.clientHeight) < 130;
        const isFirst = __lastChatSig === "";
        box.innerHTML = d.messages.map(m => {
          const isMe = m.user_id === me.id;
          const canDel = isMe || me.is_admin;
          const uColor = getUserColor(m.user_id || m.username);
          const uBg = hexToRgba(uColor, isMe ? 0.18 : 0.11);
          const delBtn = canDel ? `<button class="chat-del" data-cdel="${m.id}" title="Delete message" type="button">🗑️</button>` : "";
          const stkMatch = String(m.message || "").match(/^\[STICKER:([a-z0-9_]+)\]$/i);
          const stk = stkMatch ? STICKER_MAP[stkMatch[1].toLowerCase()] : null;
          const bodyHtml = stk
            ? `<div class="sticker-card" style="--s-col:${stk.col}"><span class="sticker-emoji">${stk.em}</span><span class="sticker-lbl">${escHtml(stk.label)}</span></div>`
            : `<div>${escHtml(m.message)}</div>`;
          return `
            <div class="chat-msg ${isMe ? 'me' : ''} ${stk ? 'sticker-msg' : ''}" style="--u-color:${uColor};--u-bg:${uBg}">
              <img class="chat-av" style="border-color:${uColor}" src="${m.avatar || DEFAULT_AVATAR}" alt="av" />
              <div class="chat-bubble">
                <div class="chat-meta" style="justify-content:${isMe ? 'flex-end' : 'flex-start'};">
                  <span class="chat-user-dot" style="background:${uColor}"></span>
                  <b style="color:${uColor};">${escHtml(m.display_name || m.username)}${m.is_admin ? ' 👑' : ''}</b>
                  <span>${escHtml(m.created_at)}</span>
                  ${delBtn}
                </div>
                ${bodyHtml}
              </div>
            </div>`;
        }).join("");
        box.querySelectorAll("[data-cdel]").forEach(b => b.addEventListener("click", async () => {
          setTopLoading(true);
          const rr = await fetch(`/api/chat/${b.dataset.cdel}/delete`, { method: "POST" });
          setTopLoading(false);
          if (!rr.ok) { const dd = await rr.json().catch(() => ({})); return toast(dd.error || "Delete fail", true); }
          toast("🗑️ Message deleted");
          __lastChatSig = "__force__";
          loadChat(false);
        }));
        if (forceScroll || isFirst || nearBottom) {
          box.scrollTop = box.scrollHeight;
        }
        __lastChatSig = sig;
      } catch (e) {}
    }

    async function sendChatRaw(msg) {
      if (!msg) return;
      const sendBtn = document.getElementById("chatSendBtn");
      setBtnLoading(sendBtn, true, "...");
      try {
        const r = await fetch("/api/chat", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: msg })
        });
        const d = await r.json();
        if (!r.ok) return toast(d.error || "Send failed", true);
        __lastChatSig = "__force__";
        loadChat(true);
      } finally {
        setBtnLoading(sendBtn, false);
      }
    }

    async function sendChatMsg() {
      const inp = document.getElementById("chatInput");
      const msg = inp.value.trim();
      if (!msg) return;
      inp.value = "";
      document.getElementById("stickerPicker").classList.add("hidden");
      await sendChatRaw(msg);
    }

    document.getElementById("chatSendBtn").addEventListener("click", sendChatMsg);
    document.getElementById("chatInput").addEventListener("keydown", (e) => { if (e.key === "Enter") sendChatMsg(); });
    document.getElementById("chatRefreshBtn").addEventListener("click", () => { __lastChatSig = "__force__"; loadChat(true); });
    document.getElementById("chatClearBtn").addEventListener("click", async () => {
      setTopLoading(true);
      await fetch("/api/chat/clear", { method: "POST" });
      setTopLoading(false);
      toast("🧹 Chat cleared!");
      __lastChatSig = "";
      loadChat(true);
    });

    document.getElementById("copyIdBtn").addEventListener("click", () => STATE?.user && copyText(STATE.user.public_id));
    document.getElementById("copyProfileIdBtn").addEventListener("click", () => STATE?.user && copyText(STATE.user.public_id));
    document.getElementById("profileLogoutBtn").addEventListener("click", async () => {
      await fetch("/api/auth/logout", { method: "POST" }); showTab("host"); loadMe();
    });
    document.getElementById("myFileSearch").addEventListener("input", () => renderMyFiles());
    document.getElementById("admFileSearch").addEventListener("input", () => renderAdminFiles());

    document.querySelectorAll("[data-set-theme]").forEach(btn => btn.addEventListener("click", async () => {
      const t = btn.dataset.setTheme; applyTheme(t);
      if (STATE?.logged_in) {
        await fetch("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ theme: t }) });
        toast("🎨 Theme saved!");
      }
    }));

    document.getElementById("saveNameBtn").addEventListener("click", async () => {
      const name = document.getElementById("displayNameInput").value.trim();
      if (!name) return toast("Naam likhein!", true);
      const r = await fetch("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ display_name: name }) });
      if (!r.ok) return toast("Update fail", true); toast("✅ Name updated!"); loadMe();
    });

    document.getElementById("avatarInput").addEventListener("change", (e) => {
      readAvatarFile(e.target.files[0], async (dataUrl) => {
        const r = await fetch("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ avatar: dataUrl }) });
        if (!r.ok) return toast("Photo save nahi hua", true); toast("📸 Photo updated!"); loadMe();
      });
    });

    document.getElementById("redeemBtn").addEventListener("click", async () => {
      const code = document.getElementById("redeemInput").value.trim().toUpperCase();
      if (!code) return toast("Code daalein!", true);
      const r = await fetch("/api/redeem", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) });
      const d = await r.json();
      if (!r.ok) return toast(d.error || "Invalid code", true);
      toast(`🎉 +₹${d.amount} added from ${code}!`);
      document.getElementById("redeemInput").value = ""; loadMe();
    });

    async function openEditModal(id) {
      EDITING_ID = id;
      const r = await fetch(`/api/files/${id}`);
      const d = await r.json();
      if (!r.ok) return toast(d.error || "Load fail", true);
      document.getElementById("editModalTitle").textContent = `✏️ Edit: ${d.display_name}`;
      document.getElementById("editSiteName").value = d.display_name;
      document.getElementById("editHtmlCode").value = d.html;
      document.getElementById("editHtmlFile").value = "";
      document.getElementById("editModal").classList.remove("hidden");
    }

    document.getElementById("saveEditBtn").addEventListener("click", async () => {
      if (!EDITING_ID) return;
      const form = new FormData();
      form.append("name", document.getElementById("editSiteName").value.trim());
      form.append("html_code", document.getElementById("editHtmlCode").value);
      const f = document.getElementById("editHtmlFile").files[0];
      if (f) form.append("file", f);
      const r = await fetch(`/api/files/${EDITING_ID}/update`, { method: "POST", body: form });
      const d = await r.json();
      if (!r.ok) return toast(d.error || "Update fail", true);
      toast("✅ Site updated! Same link live hai.");
      document.getElementById("editModal").classList.add("hidden");
      loadMe(); if (STATE?.user?.is_admin) loadAdmin();
    });

    function renderMyFiles() {
      const q = document.getElementById("myFileSearch").value.trim().toLowerCase();
      const files = (STATE?.files || []).filter(f => f.display_name.toLowerCase().includes(q) || f.slug.includes(q));
      const el = document.getElementById("myFilesList");
      el.innerHTML = files.length ? files.map(f => `
        <div class="item-row">
          <div class="item-meta">
            <div class="item-title">${f.display_name} <span class="badge">👁️ ${f.views} views</span></div>
            <div class="item-sub"><a href="${f.url}" target="_blank">${f.url}</a> • ${f.created_at}</div>
          </div>
          <div style="display:flex;gap:5px;flex-wrap:wrap;">
            <a class="btn btn-primary btn-sm" href="${f.url}" target="_blank">Open</a>
            <button class="btn btn-purple btn-sm" data-edit="${f.id}" type="button">Edit</button>
            <button class="btn btn-gold btn-sm" data-qr="${f.url}" type="button">QR</button>
            <button class="btn btn-glass btn-sm" data-cp="${f.url}" type="button">Copy</button>
            <button class="btn btn-danger btn-sm" data-del="${f.id}" type="button">Del</button>
          </div>
        </div>`).join("") : `<p class="muted">Koi file nahi mili.</p>`;
      el.querySelectorAll("[data-cp]").forEach(b => b.addEventListener("click", () => copyText(b.dataset.cp)));
      el.querySelectorAll("[data-qr]").forEach(b => b.addEventListener("click", () => openQr(b.dataset.qr)));
      el.querySelectorAll("[data-edit]").forEach(b => b.addEventListener("click", () => openEditModal(Number(b.dataset.edit))));
      el.querySelectorAll("[data-del]").forEach(b => b.addEventListener("click", () => deleteFile(b.dataset.del)));
    }

    function renderAdminFiles() {
      if (!ADMIN_CACHE) return;
      const q = document.getElementById("admFileSearch").value.trim().toLowerCase();
      const files = ADMIN_CACHE.files.filter(f => f.display_name.toLowerCase().includes(q) || (f.username || "").toLowerCase().includes(q) || String(f.public_id || "").includes(q));
      const el = document.getElementById("admFilesList");
      el.innerHTML = files.length ? files.map(f => `
        <div class="item-row">
          <div class="item-meta">
            <div class="item-title">${f.display_name} <span class="badge">👁️ ${f.views}</span></div>
            <div class="item-sub">User: ${f.username} (ID: ${f.public_id}) • ${f.created_at}<br><a href="${f.url}" target="_blank">${f.url}</a></div>
          </div>
          <div style="display:flex;gap:5px;">
            <button class="btn btn-purple btn-sm" data-edit="${f.id}" type="button">Edit</button>
            <button class="btn btn-danger btn-sm" data-admdel="${f.id}" type="button">Delete</button>
          </div>
        </div>`).join("") : `<p class="muted">Koi file nahi mili.</p>`;
      el.querySelectorAll("[data-edit]").forEach(b => b.addEventListener("click", () => openEditModal(Number(b.dataset.edit))));
      el.querySelectorAll("[data-admdel]").forEach(b => b.addEventListener("click", () => deleteFile(b.dataset.admdel)));
    }

    async function loadMe(showOverlay = false) {
      if (showOverlay) setGlobalLoading(true, "Connecting to server...");
      setTopLoading(true);
      try {
      const res = await fetch("/api/me"); const data = await res.json(); STATE = data;
      document.getElementById("authBonusBanner").textContent = `🎁 New Account Bonus: FREE ₹${data.login_bonus}!`;
      const nb = document.getElementById("noticeBar");
      if (data.notice) { nb.classList.remove("hidden"); nb.textContent = "📣 " + data.notice; } else nb.classList.add("hidden");
      const cb = document.getElementById("channelsBar");
      if (data.channels?.length) { cb.classList.remove("hidden"); cb.innerHTML = data.channels.map(c => `<a class="channel-chip" href="${c.url}" target="_blank">📢 ${c.name}</a>`).join(""); } else cb.classList.add("hidden");

      const tr = document.getElementById("topbarRight");
      if (!data.logged_in) {
        document.getElementById("authView").classList.remove("hidden"); document.getElementById("appView").classList.add("hidden"); document.getElementById("bottomDock").classList.add("hidden");
        tr.innerHTML = `<span class="pill accent">🎁 Bonus ₹${data.login_bonus}</span>`; return;
      }

      const u = data.user; if (u.theme) applyTheme(u.theme);
      document.getElementById("authView").classList.add("hidden"); document.getElementById("appView").classList.remove("hidden");
      document.getElementById("bottomDock").classList.remove("hidden"); document.getElementById("adminDockBtn").classList.toggle("hidden", !u.is_admin);
      const av = u.avatar || DEFAULT_AVATAR;
      tr.innerHTML = `<span class="pill accent">${u.is_admin ? "👑 VIP" : "₹" + u.balance}</span><img src="${av}" class="mini-avatar" id="topAv" />`;
      document.getElementById("topAv").addEventListener("click", () => showTab("profile"));

      const totalViews = data.files.reduce((s, f) => s + (f.views || 0), 0);
      document.getElementById("hostCostHint").textContent = u.is_admin ? "👑 Admin Mode: Unlimited free hosting!" : `Per HTML site charge: ₹${data.host_cost}`;
      document.getElementById("dashBalance").textContent = u.is_admin ? "∞" : "₹" + u.balance;
      document.getElementById("dashSitesCount").textContent = data.files.length;
      document.getElementById("dashTotalViews").textContent = totalViews;
      document.getElementById("dashHostCost").textContent = u.is_admin ? "FREE" : "₹" + data.host_cost;
      document.getElementById("myBalanceBig").textContent = u.is_admin ? "∞" : "₹" + u.balance;
      document.getElementById("myPublicIdBig").textContent = u.public_id;
      document.getElementById("profileAvatarImg").src = av;
      document.getElementById("profileDisplayTitle").textContent = u.display_name || u.username;
      document.getElementById("profileSubInfo").textContent = `@${u.username} • Unique ID: ${u.public_id}`;
      document.getElementById("displayNameInput").value = u.display_name || u.username;
      document.getElementById("txList").innerHTML = data.transactions?.length ? data.transactions.map(t => `
        <div class="item-row"><div class="item-meta"><div class="item-title">${t.note}</div><div class="item-sub">${t.created_at}</div></div>
        <div style="font-weight:900;color:${t.amount >= 0 ? '#10b981' : '#f43f5e'}">${t.amount >= 0 ? '+' : ''}₹${t.amount}</div></div>`).join("") : `<p class="muted">Abhi koi activity nahi hai.</p>`;
      renderMyFiles();
      } catch (err) {
        toast("Server connect nahi hua, retry karein.", true);
      } finally {
        setTopLoading(false);
        setGlobalLoading(false);
      }
    }

    async function doLogin() {
      const btn = document.getElementById("loginSubmitBtn");
      const username = document.getElementById("loginUser").value.trim();
      const password = document.getElementById("loginPass").value;
      if (!username || !password) return toast("Username aur password daalein!", true);
      setBtnLoading(btn, true, "Logging in...");
      setTopLoading(true);
      try {
        const r = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username, password }) });
        const d = await r.json();
        if (!r.ok) return toast(d.error || "Login fail", true);
        toast("⚡ Welcome back!");
        await loadMe(true);
      } catch (e) { toast("Network error, dubara try karein.", true); }
      finally { setBtnLoading(btn, false); setTopLoading(false); }
    }
    async function doRegister() {
      const btn = document.getElementById("regSubmitBtn");
      const username = document.getElementById("regUser").value.trim();
      const display_name = document.getElementById("regDisplay").value.trim();
      const password = document.getElementById("regPass").value;
      if (!username || !password) return toast("Username aur password daalein!", true);
      setBtnLoading(btn, true, "Creating account...");
      setTopLoading(true);
      try {
        const r = await fetch("/api/auth/register", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username, display_name, password }) });
        const d = await r.json();
        if (!r.ok) return toast(d.error || "Register fail", true);
        toast(`🎉 ID: ${d.public_id} | ₹${d.bonus} Bonus!`);
        await loadMe(true);
      } catch (e) { toast("Network error, dubara try karein.", true); }
      finally { setBtnLoading(btn, false); setTopLoading(false); }
    }
    document.getElementById("loginSubmitBtn").addEventListener("click", doLogin);
    document.getElementById("regSubmitBtn").addEventListener("click", doRegister);
    ["loginUser", "loginPass"].forEach(id => document.getElementById(id).addEventListener("keydown", e => { if (e.key === "Enter") doLogin(); }));
    ["regUser", "regDisplay", "regPass"].forEach(id => document.getElementById(id).addEventListener("keydown", e => { if (e.key === "Enter") doRegister(); }));

    document.getElementById("hostBtn").addEventListener("click", async () => {
      const name = document.getElementById("siteName").value.trim();
      const f = document.getElementById("htmlFile"); const code = document.getElementById("htmlCode").value.trim();
      if (!name) return toast("Site ka naam daalein!", true);
      if (!f.files.length && !code) return toast("HTML file ya code daalein!", true);
      const form = new FormData(); form.append("name", name);
      if (f.files.length) form.append("file", f.files[0]); if (code) form.append("html_code", code);
      const btn = document.getElementById("hostBtn"); btn.disabled = true; btn.textContent = "Launching...";
      const r = await fetch("/api/host", { method: "POST", body: form }); const d = await r.json();
      btn.disabled = false; btn.textContent = "⚡ Host Now & Get Live Link";
      if (!r.ok) return toast(d.error || "Error", true);
      toast("✅ Site live ho gayi!"); document.getElementById("siteName").value = ""; f.value = ""; document.getElementById("htmlCode").value = ""; updateSplitPreview();
      const box = document.getElementById("lastHostedBox"); box.classList.remove("hidden");
      box.innerHTML = `<div class="item-row" style="border-color:#10b981"><div class="item-meta"><div class="item-title">🎉 Live Link!</div><div class="item-sub"><a href="${d.url}" target="_blank">${d.url}</a></div></div>
        <div style="display:flex;gap:6px;"><button class="btn btn-gold btn-sm" id="qrNew" type="button">QR</button><button class="btn btn-primary btn-sm" id="cpNew" type="button">Copy</button></div></div>`;
      document.getElementById("cpNew").addEventListener("click", () => copyText(d.url));
      document.getElementById("qrNew").addEventListener("click", () => openQr(d.url));
      loadMe();
    });

    async function deleteFile(id) {
      const r = await fetch(`/api/files/${id}/delete`, { method: "POST" });
      if (!r.ok) return toast("Delete fail", true); toast("🗑️ Deleted!"); loadMe(); if (STATE?.user?.is_admin) loadAdmin();
    }

    async function loadAdmin() {
      const r = await fetch("/api/admin/overview"); if (!r.ok) return;
      const d = await r.json(); ADMIN_CACHE = d;
      document.getElementById("admNoticeInput").value = d.notice || "";
      document.getElementById("admLoginBonus").value = d.login_bonus;
      document.getElementById("admHostCost").value = d.host_cost;

      const pl = document.getElementById("admPromosList");
      pl.innerHTML = d.promos.length ? d.promos.map(p => `
        <div class="item-row"><div class="item-meta"><div class="item-title">🎟️ ${p.code} <span class="badge">₹${p.amount}</span></div>
        <div class="item-sub">Used: ${p.used_count} / ${p.max_uses}</div></div>
        <button class="btn btn-danger btn-sm" data-dp="${p.id}" type="button">Del</button></div>`).join("") : `<p class="muted">Koi promo code nahi hai.</p>`;
      pl.querySelectorAll("[data-dp]").forEach(b => b.addEventListener("click", async () => {
        await fetch(`/api/admin/promos/${b.dataset.dp}/delete`, { method: "POST" }); toast("Deleted!"); loadAdmin();
      }));

      const ch = document.getElementById("admChannelsList");
      ch.innerHTML = d.channels.length ? d.channels.map(c => `
        <div class="item-row"><div class="item-meta"><div class="item-title">${c.name}</div><div class="item-sub">${c.url}</div></div>
        <button class="btn btn-danger btn-sm" data-dc="${c.id}" type="button">Remove</button></div>`).join("") : `<p class="muted">Koi channel nahi hai.</p>`;
      ch.querySelectorAll("[data-dc]").forEach(b => b.addEventListener("click", async () => {
        await fetch(`/api/admin/channels/${b.dataset.dc}/delete`, { method: "POST" }); toast("Removed!"); loadMe(); loadAdmin();
      }));

      renderAdminFiles();
      document.getElementById("admUsersList").innerHTML = d.users.map(u => `
        <div class="item-row">
          <img src="${u.avatar || DEFAULT_AVATAR}" class="mini-avatar" style="cursor:default;" />
          <div class="item-meta">
            <div class="item-title">${u.display_name || u.username} ${u.is_admin ? "👑" : ""} ${u.is_banned ? '<span class="badge ban">BANNED</span>' : ''}</div>
            <div class="item-sub">ID: <b>${u.public_id}</b> • @${u.username} • ₹${u.balance}</div>
          </div>
          <div style="display:flex;gap:5px;">
            <button class="btn btn-gold btn-sm" data-pick="${u.public_id}" type="button">Use ID</button>
            ${u.is_admin ? '' : `<button class="btn ${u.is_banned ? 'btn-green' : 'btn-danger'} btn-sm" data-ban="${u.id}" type="button">${u.is_banned ? 'Unban' : 'Ban'}</button>`}
          </div>
        </div>`).join("");
      document.querySelectorAll("[data-pick]").forEach(b => b.addEventListener("click", () => { document.getElementById("admMoneyTarget").value = b.dataset.pick; toast("ID filled!"); }));
      document.querySelectorAll("[data-ban]").forEach(b => b.addEventListener("click", async () => {
        const rr = await fetch(`/api/admin/users/${b.dataset.ban}/toggle-ban`, { method: "POST" });
        const dd = await rr.json(); toast(dd.is_banned ? "🚫 User Banned" : "✅ User Unbanned"); loadAdmin();
      }));
    }

    document.getElementById("admNoticeBtn").addEventListener("click", async () => {
      await fetch("/api/admin/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ notice: document.getElementById("admNoticeInput").value.trim() }) });
      toast("✅ Notice updated!"); loadMe();
    });
    document.getElementById("admSaveBtn").addEventListener("click", async () => {
      await fetch("/api/admin/settings", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ login_bonus: Number(document.getElementById("admLoginBonus").value), host_cost: Number(document.getElementById("admHostCost").value) }) });
      toast("✅ Settings saved!"); loadMe();
    });
    document.getElementById("admMoneyBtn").addEventListener("click", async () => {
      const r = await fetch("/api/admin/add-money", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target: document.getElementById("admMoneyTarget").value, amount: Number(document.getElementById("admMoneyAmt").value) }) });
      const d = await r.json(); if (!r.ok) return toast(d.error || "Error", true);
      toast(`✅ ${d.username} (${d.public_id}) updated!`); document.getElementById("admMoneyTarget").value = ""; document.getElementById("admMoneyAmt").value = ""; loadAdmin();
    });
    document.getElementById("admPromoBtn").addEventListener("click", async () => {
      const r = await fetch("/api/admin/promos", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: document.getElementById("admPromoCode").value, amount: Number(document.getElementById("admPromoAmt").value), max_uses: Number(document.getElementById("admPromoMax").value) }) });
      const d = await r.json(); if (!r.ok) return toast(d.error || "Error", true);
      toast("✅ Promo created!"); document.getElementById("admPromoCode").value = ""; document.getElementById("admPromoAmt").value = ""; loadAdmin();
    });
    document.getElementById("admAddChBtn").addEventListener("click", async () => {
      const r = await fetch("/api/admin/channels", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: document.getElementById("admChName").value, url: document.getElementById("admChUrl").value }) });
      const d = await r.json(); if (!r.ok) return toast(d.error || "Error", true);
      toast("✅ Channel added!"); document.getElementById("admChName").value = ""; document.getElementById("admChUrl").value = ""; loadMe(); loadAdmin();
    });

    loadMe(true);

  </script>
</body>
</html>
"""


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def gen_unique_public_id(conn):
    for _ in range(50):
        pid = str(random.randint(100000, 999999))
        if not conn.execute("SELECT 1 FROM users WHERE public_id = ?", (pid,)).fetchone():
            return pid
    return str(random.randint(1000000, 9999999))


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                public_id TEXT UNIQUE,
                username TEXT UNIQUE NOT NULL,
                display_name TEXT,
                password_hash TEXT NOT NULL,
                is_admin INTEGER DEFAULT 0,
                is_banned INTEGER DEFAULT 0,
                balance INTEGER DEFAULT 0,
                theme TEXT DEFAULT 'cyber',
                avatar TEXT DEFAULT '',
                created_at TEXT
            )
        """)
        ucols = [r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
        for col, ddl in [
            ("public_id", "ALTER TABLE users ADD COLUMN public_id TEXT"),
            ("display_name", "ALTER TABLE users ADD COLUMN display_name TEXT"),
            ("is_banned", "ALTER TABLE users ADD COLUMN is_banned INTEGER DEFAULT 0"),
            ("theme", "ALTER TABLE users ADD COLUMN theme TEXT DEFAULT 'cyber'"),
            ("avatar", "ALTER TABLE users ADD COLUMN avatar TEXT DEFAULT ''"),
        ]:
            if col not in ucols:
                conn.execute(ddl)
        for row in conn.execute("SELECT id, username FROM users WHERE public_id IS NULL OR public_id = ''").fetchall():
            conn.execute("UPDATE users SET public_id = ?, display_name = COALESCE(display_name, ?) WHERE id = ?",
                         (gen_unique_public_id(conn), row["username"], row["id"]))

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
        fcols = [r["name"] for r in conn.execute("PRAGMA table_info(hosted_files)").fetchall()]
        if "views" not in fcols:
            conn.execute("ALTER TABLE hosted_files ADD COLUMN views INTEGER DEFAULT 0")

        conn.execute("CREATE TABLE IF NOT EXISTS channels (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, url TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, amount INTEGER NOT NULL, note TEXT, created_at TEXT)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS promo_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                amount INTEGER NOT NULL,
                max_uses INTEGER DEFAULT 50,
                used_count INTEGER DEFAULT 0
            )
        """)
        conn.execute("CREATE TABLE IF NOT EXISTS promo_claims (promo_id INTEGER, user_id INTEGER, PRIMARY KEY(promo_id, user_id))")
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('login_bonus', ?)", (str(DEFAULT_LOGIN_BONUS),))
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('host_cost', ?)", (str(DEFAULT_HOST_COST),))
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('notice', '')")

        existing_admin = conn.execute("SELECT id FROM users WHERE LOWER(username) = LOWER(?)", (ADMIN_USERNAME,)).fetchone()
        if not existing_admin:
            adm_pid = "990001" if not conn.execute("SELECT 1 FROM users WHERE public_id = '990001'").fetchone() else gen_unique_public_id(conn)
            conn.execute(
                """INSERT INTO users (public_id, username, display_name, password_hash, is_admin, is_banned, balance, theme, avatar, created_at)
                   VALUES (?, ?, ?, ?, 1, 0, 999999, 'cyber', '', ?)""",
                (adm_pid, ADMIN_USERNAME, "Sonu Admin", generate_password_hash(ADMIN_PASSWORD), datetime.utcnow().strftime("%Y-%m-%d %H:%M")),
            )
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
    conn.execute("INSERT INTO transactions (user_id, amount, note, created_at) VALUES (?, ?, ?, ?)",
                 (user_id, amount, note, datetime.utcnow().strftime("%Y-%m-%d %H:%M")))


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
            return jsonify({"error": "Pehle login karein."}), 401
        if u["is_banned"]:
            session.clear()
            return jsonify({"error": "Aapka account ban hai."}), 403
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
    base = re.sub(r"[^a-z0-9-]+", "-", (name or "site").lower()).strip("-")[:40] or "site"
    slug = base
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM hosted_files WHERE slug = ?", (slug,)).fetchone():
            slug = f"{base}-{uuid.uuid4().hex[:4]}"
    return slug


def get_base_url():
    env_url = os.environ.get("BASE_URL", "").strip().rstrip("/")
    return env_url if env_url else request.host_url.rstrip("/")


@app.route("/")
def index():
    return render_template_string(INDEX_HTML, admin_username=ADMIN_USERNAME, support_username=SUPPORT_USERNAME)


@app.route("/site/<slug>")
def serve_site(slug):
    if not re.match(r"^[a-z0-9-]+$", slug):
        abort(404)
    filename = f"{slug}.html"
    if not os.path.exists(os.path.join(UPLOAD_DIR, filename)):
        abort(404)
    with get_conn() as conn:
        conn.execute("UPDATE hosted_files SET views = COALESCE(views, 0) + 1 WHERE slug = ?", (slug,))
        conn.commit()
    return send_from_directory(UPLOAD_DIR, filename, mimetype="text/html")


@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    display_name = (data.get("display_name") or username).strip()[:32]
    password = data.get("password") or ""
    if len(username) < 3 or not re.match(r"^[a-zA-Z0-9_]+$", username):
        return jsonify({"error": "Username 3+ letters/numbers ka hona chahiye."}), 400
    if len(password) < 4:
        return jsonify({"error": "Password min 4 characters ka hona chahiye."}), 400
    bonus = int(get_setting("login_bonus", str(DEFAULT_LOGIN_BONUS)))
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM users WHERE LOWER(username) = LOWER(?)", (username,)).fetchone():
            return jsonify({"error": "Ye username pehle se liya ja chuka hai."}), 400
        pid = gen_unique_public_id(conn)
        cur = conn.execute(
            """INSERT INTO users (public_id, username, display_name, password_hash, is_admin, is_banned, balance, theme, avatar, created_at)
               VALUES (?, ?, ?, ?, 0, 0, ?, 'cyber', '', ?)""",
            (pid, username, display_name, generate_password_hash(password), bonus, datetime.utcnow().strftime("%Y-%m-%d %H:%M")),
        )
        log_tx(conn, cur.lastrowid, bonus, "🎁 Welcome Login Bonus")
        conn.commit()
        session["user_id"] = cur.lastrowid
    return jsonify({"success": True, "bonus": bonus, "public_id": pid})


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    ident = (data.get("username") or "").strip()
    password = data.get("password") or ""
    with get_conn() as conn:
        user = conn.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(?) OR public_id = ?", (ident, ident)).fetchone()
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Username/ID ya password galat hai."}), 401
    if user["is_banned"]:
        return jsonify({"error": "🚫 Aapka account Admin ne ban kiya hai."}), 403
    session["user_id"] = user["id"]
    return jsonify({"success": True})


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"success": True})


@app.route("/api/profile", methods=["POST"])
@login_required
def api_profile():
    u = current_user()
    data = request.get_json(silent=True) or {}
    with get_conn() as conn:
        if "display_name" in data:
            dn = str(data["display_name"]).strip()[:32]
            if dn:
                conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (dn, u["id"]))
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
    if not code:
        return jsonify({"error": "Code daalein."}), 400
    with get_conn() as conn:
        p = conn.execute("SELECT * FROM promo_codes WHERE UPPER(code) = ?", (code,)).fetchone()
        if not p:
            return jsonify({"error": "Invalid promo code."}), 404
        if p["used_count"] >= p["max_uses"]:
            return jsonify({"error": "Ye code expire ho chuka hai."}), 400
        if conn.execute("SELECT 1 FROM promo_claims WHERE promo_id = ? AND user_id = ?", (p["id"], u["id"])).fetchone():
            return jsonify({"error": "Aap ye code pehle hi use kar chuke hain."}), 400
        conn.execute("INSERT INTO promo_claims (promo_id, user_id) VALUES (?, ?)", (p["id"], u["id"]))
        conn.execute("UPDATE promo_codes SET used_count = used_count + 1 WHERE id = ?", (p["id"],))
        conn.execute("UPDATE users SET balance = balance + ? WHERE id = ?", (p["amount"], u["id"]))
        log_tx(conn, u["id"], p["amount"], f"🎟️ Promo: {code}")
        conn.commit()
    return jsonify({"success": True, "amount": p["amount"]})


@app.route("/api/me")
def api_me():
    host_cost = int(get_setting("host_cost", str(DEFAULT_HOST_COST)))
    login_bonus = int(get_setting("login_bonus", str(DEFAULT_LOGIN_BONUS)))
    notice = get_setting("notice", "")
    with get_conn() as conn:
        channels = [dict(c) for c in conn.execute("SELECT id, name, url FROM channels ORDER BY id DESC").fetchall()]
    u = current_user()
    if not u or u["is_banned"]:
        if u and u["is_banned"]:
            session.clear()
        return jsonify({"logged_in": False, "host_cost": host_cost, "login_bonus": login_bonus, "notice": notice, "admin_username": ADMIN_USERNAME, "channels": channels})
    base_url = get_base_url()
    with get_conn() as conn:
        files = [{**dict(f), "url": f"{base_url}/site/{f['slug']}"}
                 for f in conn.execute("SELECT id, slug, display_name, original_filename, COALESCE(views,0) as views, created_at FROM hosted_files WHERE user_id = ? ORDER BY id DESC", (u["id"],)).fetchall()]
        txs = [dict(t) for t in conn.execute("SELECT amount, note, created_at FROM transactions WHERE user_id = ? ORDER BY id DESC LIMIT 15", (u["id"],)).fetchall()]
    return jsonify({
        "logged_in": True,
        "user": {"id": u["id"], "public_id": u["public_id"], "username": u["username"], "display_name": u["display_name"] or u["username"],
                 "is_admin": bool(u["is_admin"]), "balance": u["balance"], "theme": u["theme"] or "cyber", "avatar": u["avatar"] or ""},
        "host_cost": host_cost, "login_bonus": login_bonus, "notice": notice, "admin_username": ADMIN_USERNAME,
        "channels": channels, "files": files, "transactions": txs,
    })


@app.route("/api/host", methods=["POST"])
@login_required
def api_host():
    u = current_user()
    host_cost = int(get_setting("host_cost", str(DEFAULT_HOST_COST)))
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
    with open(os.path.join(UPLOAD_DIR, f"{slug}.html"), "wb") as f:
        f.write(html_bytes)
    with get_conn() as conn:
        if not u["is_admin"]:
            conn.execute("UPDATE users SET balance = balance - ? WHERE id = ?", (host_cost, u["id"]))
            log_tx(conn, u["id"], -host_cost, f"🌐 Hosted: {site_name}")
        conn.execute("INSERT INTO hosted_files (slug, user_id, display_name, original_filename, views, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                     (slug, u["id"], site_name, orig_name, datetime.utcnow().strftime("%Y-%m-%d %H:%M")))
        conn.commit()
    return jsonify({"success": True, "slug": slug, "url": f"{get_base_url()}/site/{slug}"})


@app.route("/api/files/<int:file_id>", methods=["GET"])
@login_required
def api_get_file(file_id):
    u = current_user()
    with get_conn() as conn:
        row = (conn.execute("SELECT * FROM hosted_files WHERE id = ?", (file_id,)).fetchone()
               if u["is_admin"] else conn.execute("SELECT * FROM hosted_files WHERE id = ? AND user_id = ?", (file_id, u["id"])).fetchone())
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
        row = (conn.execute("SELECT * FROM hosted_files WHERE id = ?", (file_id,)).fetchone()
               if u["is_admin"] else conn.execute("SELECT * FROM hosted_files WHERE id = ? AND user_id = ?", (file_id, u["id"])).fetchone())
        if not row:
            return jsonify({"error": "File nahi mili."}), 404
        new_name = (request.form.get("name") or row["display_name"]).strip()
        f = request.files.get("file")
        if f and f.filename:
            html_bytes = f.read()
        else:
            html_bytes = (request.form.get("html_code") or "").encode("utf-8")
        if len(html_bytes) > MAX_FILE_SIZE:
            return jsonify({"error": "File 5 MB se badi hai."}), 400
        with open(os.path.join(UPLOAD_DIR, f"{row['slug']}.html"), "wb") as out:
            out.write(html_bytes)
        conn.execute("UPDATE hosted_files SET display_name = ? WHERE id = ?", (new_name, file_id))
        conn.commit()
    return jsonify({"success": True})


@app.route("/api/files/<int:file_id>/delete", methods=["POST"])
@login_required
def api_delete_file(file_id):
    u = current_user()
    with get_conn() as conn:
        row = (conn.execute("SELECT * FROM hosted_files WHERE id = ?", (file_id,)).fetchone()
               if u["is_admin"] else conn.execute("SELECT * FROM hosted_files WHERE id = ? AND user_id = ?", (file_id, u["id"])).fetchone())
        if not row:
            return jsonify({"error": "File nahi mili."}), 404
        fp = os.path.join(UPLOAD_DIR, f"{row['slug']}.html")
        if os.path.exists(fp):
            os.remove(fp)
        conn.execute("DELETE FROM hosted_files WHERE id = ?", (file_id,))
        conn.commit()
    return jsonify({"success": True})



@app.route("/api/chat", methods=["GET"])
@login_required
def api_chat_list():
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT c.id, c.user_id, c.message, c.created_at,
                      u.username, u.display_name, u.avatar, u.is_admin
               FROM chat_messages c
               LEFT JOIN users u ON c.user_id = u.id
               ORDER BY c.id DESC LIMIT 80"""
        ).fetchall()
    msgs = [dict(r) for r in reversed(rows)]
    return jsonify({"messages": msgs})


@app.route("/api/chat", methods=["POST"])
@login_required
def api_chat_send():
    u = current_user()
    msg = str((request.get_json(silent=True) or {}).get("message") or "").strip()
    if not msg:
        return jsonify({"error": "Message khali nahi ho sakta."}), 400
    if len(msg) > 500:
        return jsonify({"error": "Message 500 characters se chhota rakhein."}), 400
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO chat_messages (user_id, message, created_at) VALUES (?, ?, ?)",
            (u["id"], msg, datetime.utcnow().strftime("%H:%M")),
        )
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
    base_url = get_base_url()
    with get_conn() as conn:
        users = [dict(r) for r in conn.execute("SELECT id, public_id, username, display_name, is_admin, COALESCE(is_banned,0) as is_banned, balance, avatar, created_at FROM users ORDER BY id DESC").fetchall()]
        files = [{**dict(f), "url": f"{base_url}/site/{f['slug']}"}
                 for f in conn.execute("SELECT h.id, h.slug, h.display_name, h.original_filename, COALESCE(h.views,0) as views, h.created_at, h.user_id, u.username, u.public_id FROM hosted_files h LEFT JOIN users u ON h.user_id = u.id ORDER BY h.id DESC").fetchall()]
        channels = [dict(c) for c in conn.execute("SELECT id, name, url FROM channels ORDER BY id DESC").fetchall()]
        promos = [dict(p) for p in conn.execute("SELECT * FROM promo_codes ORDER BY id DESC").fetchall()]
    return jsonify({"users": users, "files": files, "channels": channels, "promos": promos,
                    "host_cost": int(get_setting("host_cost", str(DEFAULT_HOST_COST))),
                    "login_bonus": int(get_setting("login_bonus", str(DEFAULT_LOGIN_BONUS))),
                    "notice": get_setting("notice", "")})


@app.route("/api/admin/settings", methods=["POST"])
@admin_required
def api_admin_settings():
    data = request.get_json(silent=True) or {}
    if "login_bonus" in data:
        set_setting("login_bonus", max(0, int(data["login_bonus"])))
    if "host_cost" in data:
        set_setting("host_cost", max(0, int(data["host_cost"])))
    if "notice" in data:
        set_setting("notice", str(data["notice"]).strip()[:240])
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
        user = conn.execute("SELECT * FROM users WHERE public_id = ? OR LOWER(username) = LOWER(?)", (target, target)).fetchone()
        if not user:
            return jsonify({"error": "User ID/username nahi mila."}), 404
        conn.execute("UPDATE users SET balance = balance + ? WHERE id = ?", (amount, user["id"]))
        log_tx(conn, user["id"], amount, "👑 Admin Balance Update")
        conn.commit()
    return jsonify({"success": True, "username": user["username"], "public_id": user["public_id"]})


@app.route("/api/admin/users/<int:user_id>/toggle-ban", methods=["POST"])
@admin_required
def api_admin_toggle_ban(user_id):
    with get_conn() as conn:
        u = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not u or u["is_admin"]:
            return jsonify({"error": "Cannot modify this user."}), 400
        new_state = 0 if u["is_banned"] else 1
        conn.execute("UPDATE users SET is_banned = ? WHERE id = ?", (new_state, user_id))
        conn.commit()
    return jsonify({"success": True, "is_banned": bool(new_state)})


@app.route("/api/admin/promos", methods=["POST"])
@admin_required
def api_admin_add_promo():
    data = request.get_json(silent=True) or {}
    code = str(data.get("code") or "").strip().upper()
    try:
        amount = int(data.get("amount"))
        max_uses = max(1, int(data.get("max_uses", 50)))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid amount & max uses daalein."}), 400
    if not code or amount <= 0:
        return jsonify({"error": "Valid code aur amount daalein."}), 400
    try:
        with get_conn() as conn:
            conn.execute("INSERT INTO promo_codes (code, amount, max_uses, used_count) VALUES (?, ?, ?, 0)", (code, amount, max_uses))
            conn.commit()
    except sqlite3.IntegrityError:
        return jsonify({"error": "Ye code pehle se maujood hai."}), 400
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
def api_admin_add_channel():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    url = (data.get("url") or "").strip()
    if not name or not url.startswith(("https://", "http://")):
        return jsonify({"error": "Valid channel name & link daalein."}), 400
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
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))

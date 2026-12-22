from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from datetime import time as dtime
from html import escape
from pathlib import Path
import hashlib
import hmac
import io
import math
import re
import secrets
import sqlite3
import threading
import time
from typing import NamedTuple
import pandas as pd
import requests
import streamlit as st
from dhanhq import DhanContext, dhanhq

st.set_page_config(
    page_title="LEO QUANTA — Live DhanHQ Auto-Trading Bot",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# =============================================================================
# LOGIN GATE:  open link -> login page -> Dhan credentials -> dashboard
# =============================================================================
USERS_DB = Path(__file__).with_name("lq_users.db")
COOKIE_NAME = "lq_session"
KEEP_SECONDS = 7 * 24 * 3600          # "Keep session active" lasts 7 days
MAX_FAILS, LOCK_SECONDS = 5, 300      # 5 wrong tries -> wait 5 minutes

AUTH_CSS = """
<style>
#MainMenu, footer, [data-testid="stDecoration"], [data-testid="stAppDeployButton"], [data-testid="InputInstructions"] { display: none !important; }
header[data-testid="stHeader"] { background: transparent !important; }
.stApp { background: linear-gradient(135deg, #F8FAFC 0%, #EEF2F8 100%) !important; }
[data-testid="stMainBlockContainer"] { max-width: 1448px; padding: 3.5rem 24px 1.5rem 24px; }

/* left hero panel */
.lq-hero { background: linear-gradient(160deg, #08183A 0%, #0D2557 55%, #123C82 100%); border: 1px solid #56617A;
    border-radius: 24px; padding: 40px 40px; min-height: 645px; box-shadow: 0 18px 45px rgba(15, 23, 42, 0.18); color: #FFFFFF; }
.lq-hero .badge { display: inline-block; padding: 8px 22px; border-radius: 999px; border: 1px solid rgba(229, 193, 88, 0.45);
    background: rgba(229, 193, 88, 0.12); color: #F3D27E; font-size: 14px; font-weight: 700; letter-spacing: 0.08em; }
.lq-hero .headline { margin: 52px 0 22px 0; font-size: clamp(32px, 3.1vw, 52px); font-weight: 800; line-height: 1.27; letter-spacing: -0.01em; color: #FFFFFF; }
.lq-hero .headline span { display: block; color: #E5C158; }
.lq-hero .tagline { font-size: 19px; color: #D5DEEE; margin-bottom: 28px; }
.lq-hero .chips { display: flex; flex-wrap: wrap; gap: 15px; margin-bottom: 30px; }
.lq-hero .signal { padding: 13px 18px; border-radius: 12px; border: 1px solid rgba(255, 255, 255, 0.14);
    background: rgba(255, 255, 255, 0.06); font-size: 14px; color: #E8EEF8; }
.lq-hero .bull { color: #34D399; font-weight: 700; } .lq-hero .bear { color: #FB7185; font-weight: 700; }
.lq-hero .principles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 15px; }
.lq-hero .principle { padding: 18px; border-radius: 16px; border: 1px solid rgba(229, 193, 88, 0.26); background: rgba(255, 255, 255, 0.05); }
.lq-hero .principle small { display: block; color: #E5C158; font-size: 13px; font-weight: 700; letter-spacing: 0.08em; margin-bottom: 8px; }
.lq-hero .principle b { font-size: 18px; color: #FFFFFF; }

/* right side cards */
.lq-welcome { background: #FFFFFF; border-radius: 24px; padding: 38px 35px 46px 35px; box-shadow: 0 12px 34px rgba(15, 23, 42, 0.08); }
.lq-welcome .row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.lq-welcome .brand { font-size: 19px; font-weight: 800; letter-spacing: 0.04em; color: #0B1F4B; }
.lq-welcome .secure { font-size: 13px; font-weight: 700; color: #1D4ED8; background: #EFF6FF; border: 1px solid #BFDBFE; border-radius: 999px; padding: 5px 13px; }
.lq-welcome .title { font-size: 30px; font-weight: 800; color: #0B1F4B; line-height: 1.3; }
.lq-welcome .sub { font-size: 16px; color: #64748B; margin-top: 8px; }

/* widgets: fixed light colours, also when the device uses dark mode */
[data-testid="stTabs"] [role="tablist"] { gap: 26px; }
[data-testid="stTabs"] [role="tablist"]::after { background: #E2E8F0 !important; }
[data-testid="stTabs"] [role="tab"] p { color: #1E293B; font-size: 16px; }
[data-testid="stTabs"] [role="tab"][aria-selected="true"] p { color: #C0394B; }
.react-aria-SelectionIndicator { background: #C0394B !important; }
[data-testid="stForm"] { border: 1px solid #DCE3EC; border-radius: 12px; padding: 24px 19px 19px 19px; }
[data-testid="stForm"] [data-testid="stVerticalBlock"] { gap: 1.4rem; }
[data-testid="stForm"] label p { color: #1E293B !important; font-size: 16px; }
[data-testid="stTextInputRootElement"] { background: #F8FAF9 !important; border: 1px solid #D8DEE8 !important; border-radius: 12px !important; min-height: 50px; }
[data-testid="stTextInputRootElement"]:focus-within { border-color: #1D4ED8 !important; }
[data-testid="stTextInputRootElement"] * { background-color: transparent !important; }
[data-testid="stTextInputRootElement"] input { color: #0F172A !important; -webkit-text-fill-color: #0F172A !important; caret-color: #0F172A; font-size: 16px; padding-left: 15px; }
[data-testid="stTextInputRootElement"] input::placeholder { color: #8A94A6 !important; -webkit-text-fill-color: #8A94A6 !important; }
[data-testid="stTextInputRootElement"] button, [data-testid="stTextInputRootElement"] svg { color: #334155 !important; }
[data-testid="stFormSubmitButton"] button { width: 100%; min-height: 54px; border-radius: 14px; border: 1px solid #C9A54A !important;
    background: linear-gradient(100deg, #0B2259 0%, #1D4ED8 100%) !important; box-shadow: 0 8px 20px rgba(29, 78, 216, 0.24); }
[data-testid="stFormSubmitButton"] button p { color: #FFFFFF !important; font-size: 16px; font-weight: 600; }
.st-key-lq_logout button { background: #FFFFFF !important; border: 1px solid #CBD5E1 !important; }
.st-key-lq_logout button p { color: #334155 !important; }
.lq-msg { border-radius: 10px; padding: 11px 14px; font-size: 14px; margin-top: 6px; }
.lq-msg.error { background: #FEF2F2; border: 1px solid #FECACA; color: #991B1B; }
.lq-msg.ok { background: #ECFDF5; border: 1px solid #A7F3D0; color: #065F46; }

.lq-footer { border-top: 1px solid #E2E8F0; margin-top: 30px; padding-top: 22px; text-align: center; }
.lq-footer b { display: block; font-size: 14px; letter-spacing: 0.1em; color: #0B1F4B; margin-bottom: 9px; }
.lq-footer span { font-size: 15px; color: #475569; }
@media (max-width: 640px) { .lq-hero { min-height: 0; padding: 26px 20px; } .lq-hero .headline { margin-top: 28px; }
    .lq-hero .principles { grid-template-columns: 1fr; } }
</style>
"""

HERO_HTML = """
<div class="lq-hero">
  <div class="badge">⚡ LEO QUANTA • INSTITUTIONAL ALGO SUITE</div>
  <div class="headline">TRADE SMARTER.<span>TRADE WITH DISCIPLINE.</span></div>
  <div class="tagline">Intelligent Trading. Automated Execution. Capital Protection.</div>
  <div class="chips">
    <div class="signal"><span class="bull">▲ BULL BREAKOUT</span> • Precision Momentum</div>
    <div class="signal"><span class="bear">▼ BEAR REJECTION</span> • Risk-Controlled Exits</div>
  </div>
  <div class="principles">
    <div class="principle"><small>PRINCIPLE 01</small><b>Trade Less.</b></div>
    <div class="principle"><small>PRINCIPLE 02</small><b>Wait More.</b></div>
    <div class="principle"><small>PRINCIPLE 03</small><b>Protect Capital.</b></div>
  </div>
</div>
"""

FOOTER_HTML = """
<div class="lq-footer">
  <b>TRADE LESS • WAIT MORE • PROTECT CAPITAL</b>
  <span>LEO QUANTA | Intelligent Trading Ecosystem • © 2026 LEO QUANTA. All rights reserved.</span>
</div>
"""


def welcome_card(badge: str, title: str, subtitle: str) -> str:
    return (
        f'<div class="lq-welcome"><div class="row"><span class="brand">LEO QUANTA</span><span class="secure">{badge}</span></div>'
        f'<div class="title">{title}</div><div class="sub">{subtitle}</div></div>'
    )


def show_message(text: str, kind: str = "error"):
    st.html(f'<div class="lq-msg {kind}">{escape(text)}</div>')


def app_secret(name: str) -> str:
    try:
        return str(st.secrets.get(name, ""))
    except Exception:  # no secrets.toml yet
        return ""


@contextmanager
def users_db():
    con = sqlite3.connect(USERS_DB, timeout=10)
    try:
        with con:  # commits on success
            con.execute("CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY COLLATE NOCASE, salt BLOB, pw_hash BLOB)")
            con.execute("CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id TEXT, expires REAL)")
            yield con
    finally:
        con.close()


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def same_text(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


@st.cache_resource
def failed_attempts() -> dict:
    return {}


def is_locked(key: str) -> bool:
    recent = [t for t in failed_attempts().get(key, []) if time.time() - t < LOCK_SECONDS]
    failed_attempts()[key] = recent
    return len(recent) >= MAX_FAILS


def note_failure(key: str):
    failed_attempts().setdefault(key, []).append(time.time())


def check_login(user_id: str, password: str):
    """Returns the stored user ID when the password is right, else None."""
    admin_id, admin_pw = app_secret("ADMIN_USER_ID"), app_secret("ADMIN_PASSWORD")
    if admin_id and admin_pw and user_id.lower() == admin_id.lower():
        return admin_id if same_text(password, admin_pw) else None
    with users_db() as con:
        row = con.execute("SELECT user_id, salt, pw_hash FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if row and hmac.compare_digest(hash_password(password, row[1]), row[2]):
        return row[0]
    return None


def register_user(user_id: str, password: str, confirm: str, invite: str):
    """Creates the user. Returns an error message, or None on success."""
    code = app_secret("INVITE_CODE")
    if not code:
        return "Registration is closed. Add INVITE_CODE in the app secrets to open it."
    if is_locked("invite-code"):
        return "Too many wrong invite codes. Try again in 5 minutes."
    if not same_text(invite, code):
        note_failure("invite-code")
        return "Wrong invite code."
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,32}", user_id):
        return "User ID must be 3-32 characters: letters, numbers, dot, underscore or hyphen."
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if password != confirm:
        return "The two passwords do not match."
    if user_id.lower() == app_secret("ADMIN_USER_ID").lower():
        return "This User ID is already taken."
    salt = secrets.token_bytes(16)
    try:
        with users_db() as con:
            con.execute("INSERT INTO users VALUES (?, ?, ?)", (user_id, salt, hash_password(password, salt)))
    except sqlite3.IntegrityError:
        return "This User ID is already taken."
    return None


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(user_id: str, keep: bool):
    st.session_state["lq_user"] = user_id
    if keep:
        token = secrets.token_urlsafe(32)
        with users_db() as con:
            con.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
            con.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_hash(token), user_id, time.time() + KEEP_SECONDS))
        st.session_state["lq_token_hash"] = token_hash(token)
        st.session_state["lq_cookie"] = (token, KEEP_SECONDS)


def restore_session():
    """Signs the user back in after a page refresh, if the saved cookie is still valid."""
    token = st.context.cookies.get(COOKIE_NAME)
    if not token:
        return
    with users_db() as con:
        row = con.execute("SELECT user_id FROM sessions WHERE token_hash = ? AND expires > ?", (token_hash(token), time.time())).fetchone()
    if row:
        st.session_state["lq_user"] = row[0]
        st.session_state["lq_token_hash"] = token_hash(token)


def sync_cookie():
    """Writes or clears the keep-session cookie in the browser."""
    pending = st.session_state.pop("lq_cookie", None)
    if pending is None:
        return
    token, max_age = pending
    st.html(
        f"<script>document.cookie = '{COOKIE_NAME}={token}; Path=/; Max-Age={max_age}; SameSite=Lax'"
        " + (location.protocol === 'https:' ? '; Secure' : '');</script>",
        unsafe_allow_javascript=True,
    )


def disconnect_dhan():
    feed = st.session_state.pop("feed", None)
    if feed:
        feed.stop()
    for key in ("dhan_client_id", "dhan_access_token", "paper_orders", "real_orders"):
        st.session_state.pop(key, None)
    st.session_state["real_trade_on"] = False
    st.session_state["paper_trade_on"] = True


def logout():
    saved = st.session_state.pop("lq_token_hash", None)
    if saved:
        with users_db() as con:
            con.execute("DELETE FROM sessions WHERE token_hash = ?", (saved,))
    st.session_state.pop("lq_user", None)
    disconnect_dhan()
    st.session_state["lq_cookie"] = ("", 0)


def verify_dhan(client_id: str, access_token: str):
    """Returns None when Dhan accepts the credentials, else an error message."""
    if not client_id or not access_token:
        return "Enter both the Client ID and the Access Token."
    try:
        res = dhanhq(DhanContext(client_id, access_token)).get_fund_limits()
    except Exception as e:
        return f"Could not reach Dhan: {e}"
    if isinstance(res, dict) and res.get("status") == "success":
        return None
    remarks = res.get("remarks") if isinstance(res, dict) else res
    if isinstance(remarks, dict):
        remarks = remarks.get("error_message") or remarks.get("error_type")
    return f"Dhan did not accept these details ({remarks or 'no reason given'}). If the token has expired, generate a new one in Dhan."


def render_login_page():
    st.html(AUTH_CSS)
    left, right = st.columns([1.16, 1], gap="large")
    with left:
        st.html(HERO_HTML)
    with right:
        st.html(welcome_card("🔒 SECURE ACCESS", "Welcome Back!", "Access your intelligent trading dashboard."))
        login_tab, register_tab = st.tabs(["🔑 Login", "📝 Register New User"])
        with login_tab:
            with st.form("lq_login_form"):
                user_id = st.text_input("User ID", placeholder="Enter your User ID", autocomplete="username").strip()
                password = st.text_input("Password", type="password", placeholder="Enter your Password", autocomplete="current-password")
                keep = st.checkbox("Keep session active on this device", value=True)
                submitted = st.form_submit_button("LOGIN", width="stretch")
            if submitted:
                key = user_id.lower()
                if not user_id or not password:
                    show_message("Enter your User ID and Password.")
                elif is_locked(key):
                    show_message("Too many wrong attempts. Try again in 5 minutes.")
                else:
                    found = check_login(user_id, password)
                    if found:
                        failed_attempts().pop(key, None)
                        start_session(found, keep)
                        st.rerun()
                    note_failure(key)
                    show_message("Wrong User ID or Password.")
        with register_tab:
            with st.form("lq_register_form"):
                new_id = st.text_input("New User ID", placeholder="Choose a User ID", autocomplete="off").strip()
                new_pw = st.text_input("New Password", type="password", placeholder="At least 8 characters", autocomplete="new-password")
                confirm = st.text_input("Confirm Password", type="password", placeholder="Type the password again", autocomplete="new-password")
                invite = st.text_input("Invite Code", type="password", placeholder="Ask the app owner", autocomplete="off")
                registered = st.form_submit_button("REGISTER", width="stretch")
            if registered:
                error = register_user(new_id, new_pw, confirm, invite)
                if error:
                    show_message(error)
                else:
                    show_message("Account created. Open the Login tab and sign in.", "ok")
    st.html(FOOTER_HTML)


def render_dhan_page():
    st.html(AUTH_CSS)
    _, middle, _ = st.columns([1, 1.25, 1])
    with middle:
        st.html(welcome_card("STEP 2 OF 2", "Connect your Dhan account", "Used for this session only. Never saved to disk."))
        with st.form("lq_dhan_form"):
            client_id = st.text_input("Dhan Client ID", type="password", placeholder="Enter your Dhan Client ID", autocomplete="off").strip()
            access_token = st.text_input("Dhan Access Token", type="password", placeholder="Paste your Access Token", autocomplete="off").strip()
            connect = st.form_submit_button("CONNECT DHAN", width="stretch")
        if connect:
            with st.spinner("Checking with Dhan..."):
                error = verify_dhan(client_id, access_token)
            if error:
                show_message(error)
            else:
                st.session_state["dhan_client_id"] = client_id
                st.session_state["dhan_access_token"] = access_token
                st.rerun()
        st.button("Logout", key="lq_logout", on_click=logout)
    st.html(FOOTER_HTML)


def login_gate():
    """Stops the script here until the user is signed in and Dhan is connected."""
    if "lq_user" not in st.session_state:
        restore_session()
    # sync_cookie() goes after each page, so that it never shifts the widgets above it
    if "lq_user" not in st.session_state:
        render_login_page()
        sync_cookie()
        st.stop()
    if "dhan_access_token" not in st.session_state:
        render_dhan_page()
        sync_cookie()
        st.stop()


login_gate()

# =============================================================================
# 0. WHITE DAY THEME (NO FLASHING)
# =============================================================================
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&display=swap');
    :root { --bg-primary: #FFFFFF; --border-subtle: rgba(148, 163, 184, 0.14); --text-primary: #0F172A; }
    html, body, [class*="css"] { font-family: 'Inter', sans-serif; background-color: var(--bg-primary); color: var(--text-primary); }
    .stApp { background: #FFFFFF; }
    #MainMenu, footer, .stDeployButton, [data-testid="stDeployButton"], [data-testid="stAppDeployButton"], [data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stDecoration"] { visibility: hidden !important; display: none !important; }
    header[data-testid="stHeader"] { background: transparent !important; border-bottom: none !important; height: 1.8rem !important; }
    .block-container { padding-top: 0.9rem; padding-bottom: 2rem; max-width: 100%; }
    section[data-testid="stSidebar"] { background: #F8FAFC; border-right: 1px solid var(--border-subtle); }
    .sidebar-brand { padding: 12px 14px; border-radius: 12px; text-align: center; margin-bottom: 14px; background: #FFFFFF; border: 1px solid rgba(56, 189, 248, 0.25); }
    .sidebar-brand-title { font-size: 1.15rem; font-weight: 800; letter-spacing: 0.08em; color: #0B1F4B; }
    .sidebar-brand-sub { font-size: 0.68rem; color: #0369A1; letter-spacing: 0.14em; text-transform: uppercase; font-weight: 600; }
    .lq-header { background: #F8FAFC; border: 1px solid rgba(56, 189, 248, 0.22); border-radius: 14px; padding: 14px 20px; margin-bottom: 12px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; }
    .lq-title { font-size: 1.6rem; font-weight: 800; color: #0B1F4B; margin: 0; }
    .lq-subtitle { font-size: 0.7rem; font-weight: 600; letter-spacing: 0.16em; color: #0369A1; text-transform: uppercase; margin: 0; }
    .lq-pill { display: inline-flex; align-items: center; gap: 6px; padding: 5px 11px; border-radius: 999px; font-size: 0.72rem; font-weight: 600; font-family: 'JetBrains Mono', monospace; background: #FFFFFF; border: 1px solid rgba(148, 163, 184, 0.2); color: #1E293B; margin-left: 6px; }
    .lq-pill.green { border-color: rgba(16, 185, 129, 0.45); color: #047857; background: rgba(16, 185, 129, 0.1); }
    .lq-pill.red   { border-color: rgba(239, 68, 68, 0.45); color: #B91C1C; background: rgba(239, 68, 68, 0.1); }
    .lq-pill.blue  { border-color: rgba(56, 189, 248, 0.45); color: #0369A1; background: rgba(56, 189, 248, 0.1); }
    .lq-pill.yellow{ border-color: rgba(245, 158, 11, 0.45); color: #B45309; background: rgba(245, 158, 11, 0.1); }
    .mode-card { border-radius: 12px; padding: 12px 16px; border: 1px solid var(--border-subtle); background: #F8FAFC; margin-bottom: 6px; }
    .mode-card.paper-active { border-color: rgba(56, 189, 248, 0.75); background: rgba(2, 132, 199, 0.18); }
    .mode-card.real-active  { border-color: rgba(16, 185, 129, 0.75); background: rgba(5, 150, 105, 0.2); }
    .cap-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin: 10px 0 14px 0; }
    .cap-card { border-radius: 12px; padding: 11px 15px; background: #FFFFFF; box-shadow: 0 2px 8px rgba(15,23,42,0.07); border: 1px solid rgba(56, 189, 248, 0.22); }
    .cap-label { font-size: 0.66rem; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: #64748B; }
    .cap-value { font-size: 1.35rem; font-weight: 800; font-family: 'JetBrains Mono', monospace; color: #047857; margin-top: 3px; }
    .kpi-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; margin-bottom: 14px; }
    @media (max-width: 1100px) { .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
    .kpi-card { border-radius: 12px; padding: 12px 14px; border: 1px solid var(--border-subtle); background: #FFFFFF; box-shadow: 0 2px 8px rgba(15,23,42,0.07); }
    .kpi-label { font-size: 0.66rem; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: #64748B; margin-bottom: 5px; }
    .kpi-value { font-size: 1.35rem; font-weight: 800; font-family: 'JetBrains Mono', monospace; }
    .val-green { color: #047857; } .val-red { color: #B91C1C; } .val-blue { color: #0369A1; } .val-yellow { color: #B45309; } .val-purple { color: #7E22CE; }
    .lq-section-header { display: flex; align-items: center; gap: 10px; margin: 16px 0 8px 0; padding-bottom: 6px; border-bottom: 1px solid var(--border-subtle); }
    .lq-section-title { font-size: 0.96rem; font-weight: 700; letter-spacing: 0.04em; color: #0F172A; text-transform: uppercase; }
    .lq-section-badge { font-size: 0.65rem; font-weight: 700; padding: 2px 8px; border-radius: 999px; letter-spacing: 0.08em; text-transform: uppercase; }
    .badge-blue { background: rgba(56, 189, 248, 0.14); color: #0369A1; border: 1px solid rgba(56, 189, 248, 0.35); }
    .badge-green { background: rgba(16, 185, 129, 0.14); color: #047857; border: 1px solid rgba(16, 185, 129, 0.35); }
    .badge-purple { background: rgba(168, 85, 247, 0.14); color: #7E22CE; border: 1px solid rgba(168, 85, 247, 0.35); }
    .lq-table-wrap { overflow-x: auto; border-radius: 10px; border: 1px solid var(--border-subtle); background: #FFFFFF; margin-bottom: 12px; }
    table.lq-table { width: 100%; border-collapse: collapse; font-size: 0.79rem; font-family: 'JetBrains Mono', monospace; }
    table.lq-table thead tr { background: #F1F5F9; border-bottom: 1px solid rgba(56, 189, 248, 0.25); }
    table.lq-table th { padding: 9px 10px; text-align: left; color: #64748B; font-family: 'Inter', sans-serif; font-size: 0.68rem; font-weight: 700; text-transform: uppercase; }
    table.lq-table td { padding: 8px 10px; border-bottom: 1px solid rgba(148, 163, 184, 0.08); color: #1E293B; white-space: nowrap; }
    table.lq-table tbody tr.row-target { background: rgba(16, 185, 129, 0.08); }
    table.lq-table tbody tr.row-sl { background: rgba(239, 68, 68, 0.08); }
    table.lq-table tbody tr.row-open { background: rgba(245, 158, 11, 0.07); }
    .chip { display: inline-block; padding: 2px 7px; border-radius: 6px; font-size: 0.66rem; font-weight: 700; }
    .chip-ce { background: rgba(16, 185, 129, 0.16); color: #047857; border: 1px solid rgba(16, 185, 129, 0.38); }
    .chip-pe { background: rgba(239, 68, 68, 0.16); color: #B91C1C; border: 1px solid rgba(239, 68, 68, 0.38); }
    .chip-atm { background: rgba(56, 189, 248, 0.18); color: #0369A1; border: 1px solid rgba(56, 189, 248, 0.4); }
    .chip-itm { background: rgba(168, 85, 247, 0.18); color: #7E22CE; border: 1px solid rgba(168, 85, 247, 0.4); }
    .chip-otm { background: rgba(148, 163, 184, 0.15); color: #475569; border: 1px solid rgba(148, 163, 184, 0.3); }
    .chip-target { background: rgba(16, 185, 129, 0.22); color: #047857; border: 1px solid rgba(16, 185, 129, 0.45); }
    .chip-sl { background: rgba(239, 68, 68, 0.22); color: #B91C1C; border: 1px solid rgba(239, 68, 68, 0.45); }
    .chip-open { background: rgba(245, 158, 11, 0.22); color: #B45309; border: 1px solid rgba(245, 158, 11, 0.45); }
    .pnl-pos { color: #047857; font-weight: 700; } .pnl-neg { color: #B91C1C; font-weight: 700; } .pnl-neu { color: #64748B; }
    </style>
    """,
    unsafe_allow_html=True,
)

# =============================================================================
# 1. LEO QUANTA RULES  (the "Rule N" comments are your rules 1-11)
# =============================================================================
EPS = 1e-9  # so that "exactly 15 points" is not lost to decimal rounding


class Candle(NamedTuple):
    time: datetime  # start time of the candle, India time
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class Rules:
    lot_size: int = 65
    risk_per_trade: float = 2500
    target_amount: float = 10000
    price_min: float = 110
    price_max: float = 210
    first_candle_max: float = 30       # a bigger 9:15 candle is not used for the day low
    max_sweep_depth: float = 15        # Mode A: level this close above the day low
    min_buffer: float = 5              # Mode B: day low this far above the level below
    mode_a_candles: int = 8
    mode_b_candles: int = 4
    max_sl_pct: float = 10
    target_cooling_candles: int = 5    # next 4 candles blocked, 5th allowed
    good_move_pct: float = 1
    release_below_sl_pct: float = 5
    money_max_body_pct: float = 90
    money_max_upper_wick_pct: float | None = None  # not given in the rules: tag off
    near_r1_points: float | None = None            # not given in the rules: tag off


@dataclass
class Trade:
    strike: str
    side: str
    mode: str                          # "A" Pivot Sweep, "B" Direct Breakout
    entry_time: datetime
    entry: float
    stop: float
    target: float
    lots: int
    qty: int
    tags: str = ""
    status: str = "OPEN"
    exit_time: datetime | None = None
    pnl: float = 0.0

    def row(self) -> dict:
        """One line of the trade log."""
        return {
            "Strike": self.strike, "Type": self.side,
            "Mode": "A Pivot Sweep" if self.mode == "A" else "B Breakout",
            "Entry Time": f"{self.entry_time:%H:%M}",
            "Exit Time": f"{self.exit_time:%H:%M}" if self.exit_time else "-",
            "Entry": round(self.entry, 2), "SL": round(self.stop, 2), "Target": round(self.target, 2),
            "Lots": self.lots, "Qty": self.qty, "Status": self.status,
            "P&L (₹)": round(self.pnl, 2), "Tags": self.tags,
        }


def levels(prev_high: float, prev_low: float, prev_close: float) -> dict:
    """Rule 2: eight levels from the option's own previous day (standard floor pivots)."""
    p = (prev_high + prev_low + prev_close) / 3
    day_range = prev_high - prev_low
    return {
        "P": p,
        "R1": 2 * p - prev_low,
        "R2": p + day_range,
        "S1": 2 * p - prev_high,
        "S2": p - day_range,
        "S3": prev_low - 2 * (prev_high - p),
        "PDC": prev_close,
        "PDC/2": prev_close / 2,
    }


def choose_mode(day_low: float, lv: dict, rules: Rules) -> tuple:
    """Rule 4: ("A", level to close above), ("B", None), or (None, None) for no setup."""
    above = [v for v in lv.values() if day_low < v <= day_low + rules.max_sweep_depth + EPS]
    if above:
        return "A", min(above)  # the nearest level above the day low
    below = [v for v in lv.values() if v <= day_low]
    if not below or day_low - max(below) >= rules.min_buffer - EPS:
        return "B", None
    return None, None


def position(entry: float, day_low: float, rules: Rules) -> tuple:
    """Rules 6 and 7: stop loss, lots, quantity, target."""
    stop = max(day_low, entry * (1 - rules.max_sl_pct / 100))
    raw_lots = rules.risk_per_trade / (entry - stop) / rules.lot_size
    lots = max(1, math.floor(raw_lots + 0.5))  # nearest lot; .5 goes up, as in Pine
    qty = lots * rules.lot_size
    return stop, lots, qty, entry + rules.target_amount / qty


def tags_for(low_candle: Candle, entry: float, stop: float, lv: dict, rules: Rules) -> str:
    """Rule 11: labels only. They never change an entry or exit."""
    tags = []
    size = low_candle.high - low_candle.low
    if rules.money_max_upper_wick_pct is not None and size > 0:
        upper_wick = low_candle.high - max(low_candle.open, low_candle.close)
        body = abs(low_candle.close - low_candle.open)
        if (upper_wick <= size * rules.money_max_upper_wick_pct / 100 + EPS
                and body <= size * rules.money_max_body_pct / 100 + EPS):
            tags.append("MONEY CANDLE")
            if entry > lv["P"] and stop == low_candle.low:
                tags.append("PERFECT ENTRY")
    if rules.near_r1_points is not None and abs(entry - lv["R1"]) <= rules.near_r1_points:
        tags.append("NEAR R1")
    return ", ".join(tags)


def run_strike(candles: list, prev_day: tuple, rules: Rules, strike: str = "", side: str = "",
               unfinished_from: datetime | None = None) -> list:
    """Every trade on one option for ONE day (rule 1: each call starts from zero).

    prev_day is (high, low, close). Candles that start at or after unfinished_from
    can hit a target or SL, but they cannot give an entry yet.
    """
    lv = levels(*prev_day)
    trades = []
    trade = None            # the open trade
    peak = 0.0              # highest price since entry
    day_low = None
    low_candle = None       # the day-low candle
    low_index = -1
    mode = level = None     # mode None = no live setup
    blocked_to = -1         # last candle blocked after a target
    release_price = None    # set after an SL hit; price must fall to it

    for i, c in enumerate(candles):
        # Rule 8: exits. Target is checked first; SL needs the low to go BELOW it.
        if trade:
            peak = max(peak, c.high)
            exit_price = None
            if c.high >= trade.target:
                trade.status, exit_price = "TARGET HIT", trade.target
                blocked_to = i + rules.target_cooling_candles - 1
            elif c.low < trade.stop:
                trade.status, exit_price = "SL HIT", trade.stop
                # Rule 9: cooling only if price had moved up 1% first. Every SL hit is counted.
                if peak >= trade.entry * (1 + rules.good_move_pct / 100) - EPS:
                    release_price = trade.stop * (1 - rules.release_below_sl_pct / 100)
            if exit_price is not None:
                trade.exit_time = c.time
                trade.pnl = (exit_price - trade.entry) * trade.qty
                trade = None

        # Rule 9: cooling after an SL hit ends when price has fallen far enough.
        if release_price is not None and c.low <= release_price + EPS:
            release_price = None

        # Rule 3: day-low candle. Not updated while a trade is open.
        if trade is None:
            big_open = i == 0 and c.time.time() == dtime(9, 15) and c.high - c.low > rules.first_candle_max
            if not big_open and (day_low is None or c.low < day_low):
                day_low, low_candle, low_index = c.low, c, i
                mode, level = choose_mode(day_low, lv, rules)

        if trade or mode is None or i == low_index:
            continue

        # Rule 10: time over. Wait for a new day low.
        if i - low_index > (rules.mode_a_candles if mode == "A" else rules.mode_b_candles):
            mode = None
            continue

        # Rule 5: entry.
        if unfinished_from is not None and c.time >= unfinished_from:
            continue
        cooling = i <= blocked_to or release_price is not None
        breakout = c.close > level if mode == "A" else c.high > low_candle.high
        if cooling or not (c.close > c.open and c.low >= day_low and breakout):
            continue
        entry = c.high
        stop, lots, qty, target = position(entry, day_low, rules)
        trade = Trade(strike, side, mode, c.time, entry, stop, target, lots, qty,
                      tags=tags_for(low_candle, entry, stop, lv, rules))
        trades.append(trade)
        peak = entry
        mode = None  # one entry per day-low candle; the next needs a new day low

    if trade and candles:
        trade.pnl = (candles[-1].close - trade.entry) * trade.qty
    return trades


def scan_day(strikes: dict, rules: Rules) -> list:
    """All strikes for one day. strikes = {label: (side, (high, low, close), candles, unfinished_from)}.

    Your two extra rules: the entry price is inside price_min..price_max, and when
    several strikes on the same side (CE or PE) trigger on the same candle, only
    the one with the smallest stop distance in percent is taken.
    """
    found = []
    for label, (side, prev_day, candles, unfinished_from) in strikes.items():
        found += [t for t in run_strike(candles, prev_day, rules, label, side, unfinished_from)
                  if rules.price_min <= t.entry <= rules.price_max]
    best: dict = {}
    for t in sorted(found, key=lambda t: (t.entry - t.stop) / t.entry):
        best.setdefault((t.side, t.entry_time), t)
    return sorted(best.values(), key=lambda t: (t.entry_time, t.side))


# =============================================================================
# 2. DHAN DATA  (instrument list, 1-minute candles, live prices)
# =============================================================================
IST = timezone(timedelta(hours=5, minutes=30))
SCRIP_URL = "https://images.dhan.co/api-data/api-scrip-master.csv"
MARKET_OPEN, MARKET_CLOSE = dtime(9, 15), dtime(15, 30)
INDEXES = {
    "NIFTY": {"id": "13", "exchange": "NSE", "segment": "NSE_FNO", "step": 50},
    "SENSEX": {"id": "51", "exchange": "BSE", "segment": "BSE_FNO", "step": 100},
}


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


@st.cache_data(ttl=3600, show_spinner=False)
def load_contracts(index: str) -> pd.DataFrame:
    """All option contracts of one index from Dhan's instrument list."""
    response = requests.get(SCRIP_URL, timeout=90)
    response.raise_for_status()
    wanted = ["SEM_EXM_EXCH_ID", "SEM_SMST_SECURITY_ID", "SEM_INSTRUMENT_NAME", "SEM_TRADING_SYMBOL",
              "SEM_CUSTOM_SYMBOL", "SEM_LOT_UNITS", "SEM_EXPIRY_DATE", "SEM_STRIKE_PRICE", "SEM_OPTION_TYPE"]
    df = pd.read_csv(io.BytesIO(response.content), usecols=wanted, low_memory=False)
    df = df[(df["SEM_EXM_EXCH_ID"] == INDEXES[index]["exchange"])
            & (df["SEM_INSTRUMENT_NAME"] == "OPTIDX")
            & (df["SEM_TRADING_SYMBOL"].astype(str).str.startswith(f"{index}-")
               | df["SEM_CUSTOM_SYMBOL"].astype(str).str.startswith(f"{index} "))]
    return pd.DataFrame({
        "id": df["SEM_SMST_SECURITY_ID"].astype(int),
        "expiry": pd.to_datetime(df["SEM_EXPIRY_DATE"]).dt.date,
        "strike": df["SEM_STRIKE_PRICE"].astype(float),
        "side": df["SEM_OPTION_TYPE"].astype(str),
        "lot": df["SEM_LOT_UNITS"].astype(float).astype(int),
    }).reset_index(drop=True)


def expiries_from(contracts: pd.DataFrame, day: date) -> list:
    return sorted(e for e in contracts["expiry"].unique() if e >= day)[:8]


def default_expiry(expiries: list, day: date) -> date:
    """On expiry day use next week's contract, not the one that ends that day."""
    return next((e for e in expiries if e > day), expiries[0])


def dhan_error(res) -> str:
    remarks = res.get("remarks") if isinstance(res, dict) else res
    if isinstance(remarks, dict):
        remarks = " ".join(str(v) for v in remarks.values() if v)
    return str(remarks or "Dhan gave no reason")


def parse_candles(data, last: date) -> list:
    """Dhan's columns -> Candle list, market hours only, up to the date `last`."""
    if not data or not data.get("timestamp"):
        return []
    out = []
    for stamp, o, h, low, c in zip(data["timestamp"], data["open"], data["high"], data["low"], data["close"]):
        when = datetime.fromtimestamp(float(stamp), IST).replace(tzinfo=None)
        if when.date() <= last and MARKET_OPEN <= when.time() < MARKET_CLOSE:
            out.append(Candle(when, float(o), float(h), float(low), float(c)))
    return sorted(out)


@st.cache_resource
def request_clock(client_id: str) -> dict:
    """One per Dhan account, shared by all open tabs, so together they stay inside the limits."""
    return {"lock": threading.Lock(), "data": 0.0, "quote": 0.0}


class DhanData:
    """The Dhan data calls, spaced out to stay inside Dhan's request limits."""
    GAP = {"data": 0.22, "quote": 1.05}  # seconds: 5 a second, and 1 a second

    def __init__(self, client_id: str, access_token: str):
        self.api = dhanhq(DhanContext(client_id, access_token))
        self._clock = request_clock(client_id)

    def _wait(self, kind: str):
        with self._clock["lock"]:
            start = max(time.monotonic(), self._clock[kind])
            self._clock[kind] = start + self.GAP[kind]
        time.sleep(max(0.0, start - time.monotonic()))

    def candles(self, security_id, segment: str, instrument: str, first: date, last: date) -> list:
        """1-minute candles from `first` to `last`, both days included."""
        error = ""
        for attempt in range(3):
            self._wait("data")
            res = self.api.intraday_minute_data(str(security_id), segment, instrument,
                                                first.isoformat(), (last + timedelta(days=1)).isoformat())
            if res.get("status") == "success":
                return parse_candles(res.get("data"), last)
            error = dhan_error(res)
            if "DH-901" in error or "DH-902" in error:  # bad token or no data plan: retrying will not help
                break
            if attempt < 2:
                time.sleep(attempt + 1)  # usually the request limit
        raise RuntimeError(f"Dhan candle data failed: {error}")

    def prices(self, segment: str, ids: list) -> dict:
        """Last traded price of many contracts in one call."""
        self._wait("quote")
        res = self.api.ticker_data({segment: ids})
        if res.get("status") != "success":
            raise RuntimeError(f"Dhan live price failed: {dhan_error(res)}")
        body = res.get("data") or {}
        quotes = (body.get("data", body) or {}).get(segment) or {}
        return {int(k): float(v["last_price"]) for k, v in quotes.items() if v.get("last_price")}


def merge(old, new: Candle) -> Candle:
    """Two views of the same minute: widest high and low, newest close."""
    if old is None:
        return new
    return Candle(old.time, old.open, max(old.high, new.high), min(old.low, new.low), new.close)


def candle_start(when: datetime, minutes: int) -> datetime:
    """Start of the N-minute candle that holds `when`, counted from 9:15 like TradingView."""
    since_open = when.hour * 60 + when.minute - (9 * 60 + 15)
    return when.replace(second=0, microsecond=0) - timedelta(minutes=since_open % minutes)


def group(bars: list, minutes: int) -> list:
    """1-minute candles -> N-minute candles."""
    out = []
    for b in bars:
        start = candle_start(b.time, minutes)
        if out and out[-1].time == start:
            out[-1] = merge(out[-1], b)
        else:
            out.append(Candle(start, b.open, b.high, b.low, b.close))
    return out


def split_days(bars: list, day: date) -> tuple:
    """((previous day's high, low, close) or None, the chosen day's candles)."""
    today = [b for b in bars if b.time.date() == day]
    before = [b for b in bars if b.time.date() < day]
    if not before:
        return None, today
    previous = [b for b in before if b.time.date() == before[-1].time.date()]
    return (max(b.high for b in previous), min(b.low for b in previous), previous[-1].close), today


class DayFeed:
    """One day's 1-minute candles for the CE and PE strikes around the money.

    On a live day a background thread keeps them fresh: live prices every second,
    and Dhan's own candles again after each minute closes.
    """

    def __init__(self, data: DhanData, index: str, day: date, each_side: int, expiry: date | None = None):
        self.data, self.index, self.day, self.each_side = data, index, day, each_side
        self.wanted_expiry = expiry
        self.segment = INDEXES[index]["segment"]
        self.expiry = self.lot_size = self.updated_at = None
        self.ids, self.sides, self.prev, self.minute = {}, {}, {}, {}
        self.price, self.final_to = {}, {}
        self.failed, self.error, self.error_at = [], "", 0.0
        self.live = False
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._last_read = time.monotonic()
        self._range = (0.0, float("inf"))

    def load(self, contracts: pd.DataFrame):
        info = INDEXES[self.index]
        since = self.day - timedelta(days=10)  # far enough back to reach the previous trading day
        spot = [c for c in self.data.candles(info["id"], "IDX_I", "INDEX", since, self.day) if c.time.date() == self.day]
        if not spot:
            raise RuntimeError(f"No {self.index} candles for {self.day:%d %b %Y} yet. It may be a market holiday.")
        later = expiries_from(contracts, self.day)
        if not later:
            raise RuntimeError(f"No {self.index} option contracts found in Dhan's instrument list.")
        self.expiry = self.wanted_expiry if self.wanted_expiry in later else default_expiry(later, self.day)
        step = info["step"]
        atm = round(spot[0].open / step) * step
        near = contracts[(contracts["expiry"] == self.expiry) & (contracts["strike"] % step == 0)
                         & contracts["strike"].between(atm - self.each_side * step, atm + self.each_side * step)]
        if near.empty:
            raise RuntimeError(f"No {self.index} strikes near {atm} for expiry {self.expiry:%d %b %Y}.")
        self.lot_size = int(near["lot"].iloc[0])

        errors_in_a_row = 0
        for row in near.sort_values(["strike", "side"]).itertuples():
            label = f"{int(row.strike)} {row.side}"
            asked = now_ist()
            try:
                bars = self.data.candles(row.id, self.segment, "OPTIDX", since, self.day)
                errors_in_a_row = 0
            except Exception as e:
                errors_in_a_row += 1
                if errors_in_a_row == 3:  # something is wrong for every strike: say so now
                    raise
                self.failed.append(f"{label}: {e}")
                continue
            prev, today = split_days(bars, self.day)
            self.ids[label], self.sides[label], self.prev[label] = int(row.id), row.side, prev
            self.minute[label] = {c.time: c for c in today}
            self.final_to[label] = asked.replace(second=0, microsecond=0)
            if today:
                self.price[label] = today[-1].close
        if not any(self.minute.values()):
            raise RuntimeError("Dhan returned no option candles for this date.")
        self.updated_at = now_ist()

    # ---- live updates ---------------------------------------------------------
    def keep_live(self, price_min: float, price_max: float):
        """Called at every screen refresh of a live day: starts (or restarts) the updater."""
        self.live = True
        self._last_read = time.monotonic()
        self._range = (price_min, price_max)
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        queue, done_minute, next_quote = [], None, 0.0
        # Stops by itself 3 minutes after the screen stops asking (tab closed).
        while not self._stop.is_set() and time.monotonic() - self._last_read < 180:
            now = now_ist()
            minute = now.replace(second=0, microsecond=0)
            try:
                if minute != done_minute and now.second >= 5:
                    # A minute has closed: fetch Dhan's own candles, strikes in your price range first.
                    queue = sorted(self.ids, key=self._distance)
                    done_minute = minute
                if time.monotonic() >= next_quote and now.time() < MARKET_CLOSE:
                    next_quote = time.monotonic() + 1.05
                    self._update_prices()
                if queue:
                    self._update_candles(queue.pop(0))
                elif now.time() >= dtime(15, 31) and done_minute == minute:
                    break  # market closed and the final candles are in
                else:
                    self._stop.wait(0.2)
            except Exception as e:
                self.error, self.error_at = str(e), time.monotonic()
                self._stop.wait(1)

    def _distance(self, label: str) -> float:
        low, high = self._range
        price = self.price.get(label, 0.0)
        return max(low - price, price - high, 0.0)

    def _update_prices(self):
        prices = self.data.prices(self.segment, list(self.ids.values()))
        now = now_ist()
        minute = now.replace(second=0, microsecond=0)
        with self._lock:
            for label, security_id in self.ids.items():
                price = prices.get(security_id)
                if price is None:
                    continue
                self.price[label] = price
                if MARKET_OPEN <= minute.time() < MARKET_CLOSE:
                    self.minute[label][minute] = merge(self.minute[label].get(minute),
                                                       Candle(minute, price, price, price, price))
            self.updated_at = now

    def _update_candles(self, label: str):
        minute = now_ist().replace(second=0, microsecond=0)
        official = self.data.candles(self.ids[label], self.segment, "OPTIDX", self.day, self.day)
        bars = {c.time: c for c in official if c.time.date() == self.day}
        with self._lock:
            # Keep what live prices built for the last two minutes, in case Dhan is a little behind.
            for t, c in list(self.minute[label].items()):
                if t >= minute:
                    bars[t] = merge(bars.get(t), c)  # still forming
                elif t >= minute - timedelta(minutes=1):
                    bars.setdefault(t, c)
            self.minute[label] = bars
            self.final_to[label] = minute

    # ---- what the screen reads ------------------------------------------------
    def _settled_to(self, final_to: dict) -> datetime:
        """Up to when every strike near your price range has Dhan's own candles.

        Waiting for all of them stops the one-strike-per-side choice from jumping around.
        """
        newest = max(final_to.values())
        margin = self._range[1] * 0.25
        near = [t for label, t in final_to.items()
                if self._distance(label) <= margin and newest - t <= timedelta(minutes=2)]  # a stuck strike is skipped
        return min(near, default=newest)

    def day_view(self, timeframe: int) -> dict:
        """{strike: (CE/PE, previous day H-L-C, N-minute candles, first unfinished candle)}."""
        self._last_read = time.monotonic()
        with self._lock:
            snapshot = {label: sorted(bars.values()) for label, bars in self.minute.items()}
            final_to = dict(self.final_to)
        settled = self._settled_to(final_to)
        view = {}
        for label, bars in snapshot.items():
            if self.prev[label] is None or not bars:
                continue
            unfinished = candle_start(min(settled, final_to[label]), timeframe) if self.live else None
            view[label] = (self.sides[label], self.prev[label], group(bars, timeframe), unfinished)
        return view


# =============================================================================
# 3. MARKET STATUS + MUTUALLY EXCLUSIVE MODE STATE
# =============================================================================
def market_badge() -> tuple[str, str]:
    now = now_ist()
    t = now.strftime("%H:%M")
    if now.weekday() < 5 and "09:15" <= t <= "15:30":
        return "NSE LIVE", "green"
    if now.weekday() < 5 and "09:00" <= t < "09:15":
        return "PRE-OPEN", "yellow"
    return "MARKET CLOSED", "red"


st.session_state.setdefault("paper_trade_on", True)
st.session_state.setdefault("real_trade_on", False)


def on_paper_toggle():
    if st.session_state["paper_trade_on"]:
        st.session_state["real_trade_on"] = False


def on_real_toggle():
    if st.session_state["real_trade_on"]:
        st.session_state["paper_trade_on"] = False


# =============================================================================
# 4. TABLES
# =============================================================================
def render_strike_table_html(df: pd.DataFrame):
    rows = []
    for _, r in df.iterrows():
        opt_type = str(r.get("Type", ""))
        pnl = float(r.get("Net P&L (₹)", 0))
        type_cls = "chip-ce" if opt_type == "CE" else "chip-pe"
        pnl_cls = "pnl-pos" if pnl > 0 else ("pnl-neg" if pnl < 0 else "pnl-neu")
        pnl_str = f"+₹{pnl:,.0f}" if pnl > 0 else (f"-₹{abs(pnl):,.0f}" if pnl < 0 else "₹0")
        rows.append(
            f"<tr><td><b>{r.get('Strike','')}</b></td><td><span class='chip {type_cls}'>{opt_type}</span></td>"
            f"<td>₹{float(r.get('9:15 Price (₹)',0)):,.2f}</td>"
            f"<td>₹{float(r.get('Last Price (₹)',0)):,.2f}</td><td>{int(r.get('Entries',0))}</td>"
            f"<td class='val-green'><b>{int(r.get('Target Hit',0))}</b></td>"
            f"<td class='val-red'><b>{int(r.get('SL Hit',0))}</b></td>"
            f"<td class='{pnl_cls}'>{pnl_str}</td></tr>"
        )
    st.markdown(
        f"<div class='lq-table-wrap'><table class='lq-table'><thead><tr>"
        f"<th>Strike</th><th>Type</th><th>9:15 Price</th><th>Last Price</th>"
        f"<th>Entries</th><th>Target</th><th>SL</th><th>Net P&amp;L</th></tr></thead><tbody>"
        + "".join(rows) + "</tbody></table></div>",
        unsafe_allow_html=True,
    )

def render_trade_log_html(df: pd.DataFrame):
    rows = []
    for _, r in df.iterrows():
        status, opt_type = str(r.get("Status", "")), str(r.get("Type", ""))
        pnl = float(r.get("P&L (₹)", 0))
        row_cls, st_cls = ("row-target", "chip-target") if status == "TARGET HIT" else (("row-sl", "chip-sl") if status == "SL HIT" else ("row-open", "chip-open"))
        type_cls = "chip-ce" if opt_type == "CE" else "chip-pe"
        pnl_cls = "pnl-pos" if pnl > 0 else ("pnl-neg" if pnl < 0 else "pnl-neu")
        pnl_str = f"+₹{pnl:,.0f}" if pnl > 0 else (f"-₹{abs(pnl):,.0f}" if pnl < 0 else "₹0")
        rows.append(
            f"<tr class='{row_cls}'><td><b>{r.get('Strike','')}</b>"
            + (f" <span class='chip chip-atm'>{r.get('Tags')}</span>" if r.get('Tags') else "")
            + "</td>"
            f"<td><span class='chip {type_cls}'>{opt_type}</span></td>"
            f"<td>{r.get('Mode','')}</td><td>{r.get('Entry Time','')}</td><td>{r.get('Exit Time','')}</td>"
            f"<td>₹{float(r.get('Entry',0)):,.2f}</td><td class='val-red'>₹{float(r.get('SL',0)):,.2f}</td>"
            f"<td class='val-green'>₹{float(r.get('Target',0)):,.2f}</td><td>{int(r.get('Lots',0))}</td>"
            f"<td>{int(r.get('Qty',0))}</td><td><span class='chip {st_cls}'>{status}</span></td>"
            f"<td class='{pnl_cls}'>{pnl_str}</td></tr>"
        )
    st.markdown(
        "<div class='lq-table-wrap'><table class='lq-table'><thead><tr>"
        "<th>Strike</th><th>Opt</th><th>Mode</th><th>Entry Time</th><th>Exit Time</th>"
        "<th>Entry</th><th>SL</th><th>Target</th><th>Lots</th><th>Qty</th><th>Status</th><th>P&amp;L</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>",
        unsafe_allow_html=True,
    )

# =============================================================================
# 5. SIDEBAR
# =============================================================================
with st.sidebar:
    st.markdown('<div class="sidebar-brand"><div class="sidebar-brand-title">LEO QUANTA ⚡</div><div class="sidebar-brand-sub">Auto-Trading Bot</div></div>', unsafe_allow_html=True)
    dhan_client_id = st.session_state["dhan_client_id"]
    dhan_access_token = st.session_state["dhan_access_token"]
    with st.expander("👤 Account", expanded=False):
        st.caption(f"User: **{st.session_state['lq_user']}**  •  Dhan: ••••{dhan_client_id[-4:]}")
        st.button("Change Dhan credentials", on_click=disconnect_dhan, width="stretch")
        st.button("Logout", on_click=logout, width="stretch")
    with st.expander("⚙️ Scanner", expanded=True):
        index_choice = st.selectbox("Index", ["NIFTY", "SENSEX"])
        scan_date = st.date_input("Scan Date", value=now_ist().date())
        try:
            with st.spinner("Loading expiry list..."):
                expiries = expiries_from(load_contracts(index_choice), scan_date)
        except Exception as e:
            expiries = []
            st.caption(f"Expiry list did not load: {e}")
        expiry_choice = None
        if expiries:
            expiry_choice = st.selectbox(
                "Expiry (same as your TradingView chart)", expiries,
                index=expiries.index(default_expiry(expiries, scan_date)),
                format_func=lambda d: f"{d:%d %b %Y}", key=f"expiry_{index_choice}_{scan_date}")
        timeframe = st.selectbox("Candle (minutes)", [1, 2, 3, 5], index=0)
        price_min = st.number_input("Min option price (₹)", value=110, step=10)
        price_max = st.number_input("Max option price (₹)", value=210, step=10)
        each_side = st.slider("Strikes searched each side", 6, 20, 12)
    with st.expander("📐 LEO Quanta Rules", expanded=True):
        first_candle_max = st.number_input("Skip 9:15 candle if size above (pts)", value=30.0, step=1.0)
        mode_a_candles = st.number_input("Mode A: candles allowed after day-low candle", min_value=1, max_value=30, value=8)
        mode_b_candles = st.number_input("Mode B: candles allowed after day-low candle", min_value=1, max_value=30, value=4)
        risk_per_trade = st.number_input("Risk Per Trade (₹)", value=2500, step=500)
        target_amount = st.number_input("Target Profit (₹)", value=10000, step=500)
        max_sweep_depth = st.number_input("Max Sweep Depth (pts)", value=15.0, step=1.0)
        min_buffer = st.number_input("Min Buffer Above Pivot (pts)", value=5.0, step=0.5)
        money_wick = st.number_input("Money Candle tag: max upper wick % (0 = off)", min_value=0, max_value=100, value=0)
        near_r1 = st.number_input("Near R1 tag: within points (0 = off)", min_value=0.0, value=0.0, step=1.0)

rule_values = dict(risk_per_trade=risk_per_trade, target_amount=target_amount, price_min=price_min,
                   price_max=price_max, first_candle_max=first_candle_max, mode_a_candles=int(mode_a_candles),
                   mode_b_candles=int(mode_b_candles), max_sweep_depth=max_sweep_depth, min_buffer=min_buffer,
                   money_max_upper_wick_pct=money_wick or None, near_r1_points=near_r1 or None)

# =============================================================================
# 6. HEADER + TOGGLES
# =============================================================================
active_mode = "REAL" if st.session_state["real_trade_on"] else ("PAPER" if st.session_state["paper_trade_on"] else "OFF")
mode_label = {"REAL": "REAL (ORDERS OFF)", "PAPER": "PAPER TRADE ON", "OFF": "BOT PAUSED"}[active_mode]
mode_color = {"REAL": "yellow", "PAPER": "blue", "OFF": "yellow"}[active_mode]
mkt_label, mkt_color = market_badge()
st.markdown(
    f"""
    <div class="lq-header">
        <div><p class="lq-title">LEO QUANTA ⚡</p><p class="lq-subtitle">LIVE DHANHQ / NSE SCANNER</p></div>
        <div>
            <span class="lq-pill {mode_color}">{mode_label}</span>
            <span class="lq-pill green">DHAN CONNECTED</span>
            <span class="lq-pill {mkt_color}">{mkt_label}</span>
            <span class="lq-pill blue">{index_choice}</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)
m_left, m_right = st.columns(2)
with m_left:
    p_cls = "mode-card paper-active" if st.session_state["paper_trade_on"] else "mode-card"
    st.markdown(f'<div class="{p_cls}"><b>📝 PAPER TRADE</b> — Turning ON auto-turns Real OFF</div>', unsafe_allow_html=True)
    st.toggle("ON PAPER TRADE", key="paper_trade_on", on_change=on_paper_toggle)
with m_right:
    r_cls = "mode-card real-active" if st.session_state["real_trade_on"] else "mode-card"
    st.markdown(f'<div class="{r_cls}"><b>💸 REAL TRADE (DhanHQ NSE)</b> — Turning ON auto-turns Paper OFF</div>', unsafe_allow_html=True)
    st.toggle("ON REAL TRADE", key="real_trade_on", on_change=on_real_toggle)
if active_mode == "REAL":
    st.warning("Real orders are NOT switched on in this version. No order is sent to Dhan. Signals are shown only.")


# =============================================================================
# 7. LIVE PANEL (refreshes every second only for today's market hours)
# =============================================================================
def is_live() -> bool:
    now = now_ist()
    return scan_date == now.date() and now.weekday() < 5 and "09:15" <= now.strftime("%H:%M") <= "15:31"


@st.cache_data(ttl=60, show_spinner=False)
def fund_limits(client_id, token):
    try:
        data = dhanhq(DhanContext(client_id, token)).get_fund_limits().get("data") or {}
        return tuple(float(data.get(k) or 0) for k in ("availabelBalance", "utilizedAmount", "sodLimit"))
    except Exception:
        return None


@st.cache_data(ttl=10, show_spinner=False)
def order_book(client_id, token):
    try:
        res = dhanhq(DhanContext(client_id, token)).get_order_list()
        return res.get("data") or [] if res.get("status") == "success" else []
    except Exception:
        return []


def drop_feed():
    feed = st.session_state.pop("feed", None)
    if feed:
        feed.stop()


today = now_ist()
waiting = scan_date == today.date() and today.weekday() < 5 and today.strftime("%H:%M") < "09:16"


@st.fragment(run_every="1s" if (is_live() or waiting) else None)
def live_panel():
    funds = fund_limits(dhan_client_id, dhan_access_token) or (0.0, 0.0, 0.0)
    st.markdown(
        f"""<div class="cap-grid">
        <div class="cap-card"><div class="cap-label">Available Capital (Dhan)</div><div class="cap-value">₹{funds[0]:,.2f}</div></div>
        <div class="cap-card"><div class="cap-label">Margin Utilized</div><div class="cap-value" style="color:#B45309;">₹{funds[1]:,.2f}</div></div>
        <div class="cap-card"><div class="cap-label">Start-of-Day Limit</div><div class="cap-value" style="color:#0369A1;">₹{funds[2]:,.2f}</div></div>
        </div>""",
        unsafe_allow_html=True,
    )
    if scan_date.weekday() >= 5:
        st.warning("NSE is closed on Saturday and Sunday. Select a trading day.")
        return
    now = now_ist()
    if scan_date > now.date():
        st.info("Select today or a past trading day.")
        return
    if scan_date == now.date() and now.strftime("%H:%M") < "09:16":
        st.info(f"Waiting for the first candle. Strikes are selected at 9:16. Time now: {now:%H:%M:%S}")
        return

    signature = (dhan_client_id, dhan_access_token, index_choice, scan_date, each_side, expiry_choice)
    feed = st.session_state.get("feed")
    if st.button("🔄 Reload full day"):
        st.session_state.pop("scan_failed", None)
        feed = None
    if feed is None or st.session_state.get("feed_signature") != signature:
        failed = st.session_state.get("scan_failed")
        if failed and failed[0] == signature and time.time() - failed[1] < 15:
            st.error(failed[2] + " Retrying shortly.")
            return
        try:
            with st.spinner("Loading the day's candles for CE and PE strikes (about 20 seconds)..."):
                drop_feed()
                feed = DayFeed(DhanData(dhan_client_id, dhan_access_token), index_choice, scan_date, each_side,
                               expiry_choice)
                feed.load(load_contracts(index_choice))
        except Exception as e:
            st.session_state["scan_failed"] = (signature, time.time(), str(e))
            st.error(str(e))
            return
        st.session_state["feed"], st.session_state["feed_signature"] = feed, signature

    live = is_live()
    if live:
        feed.keep_live(price_min, price_max)
    rules = Rules(lot_size=feed.lot_size, **rule_values)
    view = feed.day_view(timeframe)
    day_trades = scan_day(view, rules)

    status = f"LIVE • last price {feed.updated_at:%H:%M:%S}" if live else "PAST / CLOSED DAY • loaded once"
    checked = list(feed.sides.values())
    st.caption(f"{status} • Expiry {feed.expiry:%d %b %Y} • Lot {feed.lot_size} • {timeframe}-min candles • "
               f"Checked every time: CE {checked.count('CE')} strikes, PE {checked.count('PE')} strikes")
    if (feed.expiry - scan_date).days > 7:
        st.warning(f"These are {feed.expiry:%d %b %Y} contracts. Make sure your TradingView chart shows the same expiry.")
    if feed.error and time.monotonic() - feed.error_at < 15:
        st.error(feed.error)
    if feed.failed:
        st.warning("Some strikes did not load. Press Reload full day. " + "; ".join(feed.failed[:3]))
    no_history = [label for label, prev in feed.prev.items() if prev is None]
    if no_history:
        st.caption(f"No previous-day data, so not checked: {', '.join(no_history)}")

    trades = pd.DataFrame([t.row() for t in day_trades])
    status_col = trades["Status"] if not trades.empty else pd.Series(dtype=str)
    t_cnt, s_cnt = int((status_col == "TARGET HIT").sum()), int((status_col == "SL HIT").sum())
    o_cnt = int((status_col == "OPEN").sum())
    net = float(trades.loc[status_col != "OPEN", "P&L (₹)"].sum()) if not trades.empty else 0.0
    win = t_cnt / (t_cnt + s_cnt) * 100 if t_cnt + s_cnt else 0.0
    st.markdown(
        f"""<div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Total Entries</div><div class="kpi-value val-blue">{len(trades)}</div></div>
        <div class="kpi-card"><div class="kpi-label">Target Hits</div><div class="kpi-value val-green">{t_cnt}</div></div>
        <div class="kpi-card"><div class="kpi-label">Stop Loss Hits</div><div class="kpi-value val-red">{s_cnt}</div></div>
        <div class="kpi-card"><div class="kpi-label">Open</div><div class="kpi-value val-yellow">{o_cnt}</div></div>
        <div class="kpi-card"><div class="kpi-label">Closed P&amp;L</div><div class="kpi-value {'val-green' if net >= 0 else 'val-red'}">₹{net:,.0f}</div></div>
        <div class="kpi-card"><div class="kpi-label">Win Rate</div><div class="kpi-value val-purple">{win:.1f}%</div></div>
        </div>""",
        unsafe_allow_html=True,
    )

    title = "📝 Paper Trade Log" if active_mode == "PAPER" else "📜 Signal Log"
    title += f" • {timeframe}-min candles • {feed.expiry:%d %b} expiry"
    st.markdown(f'<div class="lq-section-header"><span class="lq-section-title">{title}</span></div>', unsafe_allow_html=True)
    if trades.empty:
        st.info("No entry yet.")
    else:
        render_trade_log_html(trades)

    st.markdown('<div class="lq-section-header"><span class="lq-section-title">🔍 Check one strike (compare with its TradingView chart)</span></div>', unsafe_allow_html=True)
    pick = st.selectbox("Strike", sorted(view), index=None, placeholder="Choose a strike, for example 25650 PE", key="check_strike")
    if pick:
        side, prev, bars, unfinished = view[pick]
        own = run_strike(bars, prev, rules, pick, side, unfinished)
        st.caption(f"All signals of {pick}, expiry {feed.expiry:%d %b %Y}. "
                   "No price filter and no one-strike-per-side rule here.")
        if own:
            render_trade_log_html(pd.DataFrame([t.row() for t in own]))
        else:
            st.info("No entry on this strike.")
        st.caption("Levels: " + "  •  ".join(f"{name} {value:.2f}" for name, value in levels(*prev).items()))
        with st.expander("First 15 candles"):
            st.dataframe(pd.DataFrame([{"Time": f"{b.time:%H:%M}", "Open": b.open, "High": b.high,
                                        "Low": b.low, "Close": b.close} for b in bars[:15]]),
                         hide_index=True, width="stretch")

    rows, level_rows = [], []
    for label, (side, prev, bars, _) in view.items():
        mine = trades[trades["Strike"] == label] if not trades.empty else trades
        in_range = any(b.low <= price_max and b.high >= price_min for b in bars)
        if not (in_range or len(mine)):
            continue  # this strike never traded inside the price range today
        rows.append({"Strike": label, "Type": side, "9:15 Price (₹)": bars[0].open,
                     "Last Price (₹)": feed.price.get(label, bars[-1].close),
                     "Entries": len(mine),
                     "Target Hit": int((mine["Status"] == "TARGET HIT").sum()) if len(mine) else 0,
                     "SL Hit": int((mine["Status"] == "SL HIT").sum()) if len(mine) else 0,
                     "Net P&L (₹)": float(mine["P&L (₹)"].sum()) if len(mine) else 0.0})
        lv = levels(*prev)
        level_rows.append({"Strike": label, "Prev High": prev[0], "Prev Low": prev[1], "Prev Close": prev[2],
                           **{name: lv[name] for name in ("P", "R1", "R2", "S1", "S2", "S3", "PDC/2")}})
    st.markdown(f'<div class="lq-section-header"><span class="lq-section-title">🎯 Strikes that traded in ₹{price_min}-{price_max} (CE + PE)</span></div>', unsafe_allow_html=True)
    if rows:
        render_strike_table_html(pd.DataFrame(rows).sort_values("Strike"))
        with st.expander("🔎 Levels used for these strikes (compare with TradingView)"):
            st.dataframe(pd.DataFrame(level_rows).sort_values("Strike").round(2), hide_index=True, width="stretch")
    else:
        st.info("No strike has traded in your price range.")

    if active_mode == "REAL":
        st.markdown('<div class="lq-section-header"><span class="lq-section-title">📘 Live DhanHQ Order Book</span></div>', unsafe_allow_html=True)
        book = order_book(dhan_client_id, dhan_access_token)
        if book:
            st.dataframe(pd.DataFrame(book), hide_index=True, width="stretch")
        else:
            st.info("No orders in your DhanHQ order book today.")


live_panel()

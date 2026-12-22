from contextlib import contextmanager
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
import pandas as pd
import streamlit as st
from dhanhq import DhanContext, dhanhq
from live_feed import DayScan, load_scrip_master, now_ist
from strategy import Settings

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
# 1. MARKET STATUS + MUTUALLY EXCLUSIVE MODE STATE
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
# 2. TABLES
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
            f"<tr class='{row_cls}'><td><b>{r.get('Strike','')}</b></td><td><span class='chip {type_cls}'>{opt_type}</span></td>"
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
# 3. SIDEBAR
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
        timeframe = st.selectbox("Candle (minutes)", [1, 2, 3, 5], index=1)
        price_min = st.number_input("Min option price (₹)", value=110, step=10)
        price_max = st.number_input("Max option price (₹)", value=210, step=10)
        each_side = st.slider("Strikes searched each side", 6, 20, 12)
    with st.expander("📐 LEO Quanta Rules", expanded=True):
        first_candle_max = st.number_input("Skip 9:15 candle if size above (pts)", value=30.0, step=1.0)
        wait_candles = st.number_input("Candles allowed after day-low candle", min_value=1, max_value=8, value=1)
        risk_per_trade = st.number_input("Risk Per Trade (₹)", value=2500, step=500)
        target_amount = st.number_input("Target Profit (₹)", value=10000, step=500)
        max_sweep_depth = st.number_input("Max Sweep Depth (pts)", value=15.0, step=1.0)
        min_buffer = st.number_input("Min Buffer Above Pivot (pts)", value=5.0, step=0.5)

settings = Settings(lot_size=65 if index_choice == "NIFTY" else 20, risk_per_trade=risk_per_trade,
                    target_amount=target_amount, first_candle_max=first_candle_max, wait_candles=int(wait_candles),
                    max_sweep_depth=max_sweep_depth, min_buffer=min_buffer,
                    price_min=price_min, price_max=price_max)

# =============================================================================
# 4. HEADER + TOGGLES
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
# 5. LIVE PANEL (refreshes every second only for today's market hours)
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

    dhan = dhanhq(DhanContext(dhan_client_id, dhan_access_token))
    signature = (dhan_client_id, index_choice, scan_date, settings, timeframe, each_side)
    scan = st.session_state.get("scan")
    if st.button("🔄 Reload full day"):
        scan = None
    if scan is None or st.session_state.get("scan_signature") != signature:
        failed = st.session_state.get("scan_failed")
        if failed and failed[0] == signature and time.time() - failed[1] < 15:
            st.error(failed[2] + " Retrying shortly.")
            return
        try:
            with st.spinner("Loading the day's candles for CE and PE strikes (about 30 seconds)..."):
                scan = DayScan(dhan, load_scrip_master(), index_choice, scan_date, settings, timeframe, each_side)
                scan.advance(is_live())
        except Exception as e:
            st.session_state["scan_failed"] = (signature, time.time(), str(e))
            st.error(str(e))
            return
        st.session_state["scan"], st.session_state["scan_signature"] = scan, signature
        st.session_state["scan_live"] = is_live()

    live = is_live()
    if live:
        scan.refresh_live(dhan)
        st.session_state["scan_live"] = True
    elif st.session_state.get("scan_live"):
        st.session_state.pop("scan", None)  # market just closed: reload once with final candles
        st.session_state["scan_live"] = False
        st.rerun()

    status = f"LIVE • last price {scan.updated_at:%H:%M:%S}" if live else "PAST / CLOSED DAY • loaded once"
    st.caption(f"{status} • Expiry {scan.expiry} • {timeframe}-min candles • "
               f"Checked every time: CE {scan.checked['CE']} strikes, PE {scan.checked['PE']} strikes")
    if scan.error:
        st.error(scan.error)
    if scan.failed:
        st.warning("Some strikes did not load. Press Reload full day. " + "; ".join(scan.failed[:3]))
    if not scan.info:
        st.info("No option strikes found for this date.")
        return

    trades = pd.DataFrame(scan.trades(live))
    status_col = trades["Status"] if not trades.empty else pd.Series(dtype=str)
    t_cnt, s_cnt = int((status_col == "TARGET HIT").sum()), int((status_col == "SL HIT").sum())
    o_cnt = int(status_col.str.startswith("OPEN").sum()) if not trades.empty else 0
    net = float(trades.loc[~status_col.str.startswith("OPEN"), "P&L (₹)"].sum()) if not trades.empty else 0.0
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
    st.markdown(f'<div class="lq-section-header"><span class="lq-section-title">{title}</span></div>', unsafe_allow_html=True)
    if trades.empty:
        st.info("No entry yet.")
    else:
        render_trade_log_html(trades)

    rows = []
    for label, info in scan.info.items():
        mine = trades[trades["Strike"] == label] if not trades.empty else trades
        bars, price = scan.minute[label].values(), scan.price.get(label, 0.0)
        in_range = any(b[2] <= price_max and b[1] >= price_min for b in bars)
        if not (in_range or len(mine)):
            continue  # this strike never traded inside the price range today
        rows.append({"Strike": label, "Type": info["side"], "9:15 Price (₹)": info["open"], "Last Price (₹)": price,
                     "Entries": len(mine),
                     "Target Hit": int((mine["Status"] == "TARGET HIT").sum()) if len(mine) else 0,
                     "SL Hit": int((mine["Status"] == "SL HIT").sum()) if len(mine) else 0,
                     "Net P&L (₹)": float(mine["P&L (₹)"].sum()) if len(mine) else 0.0})
    st.markdown(f'<div class="lq-section-header"><span class="lq-section-title">🎯 Strikes that traded in ₹{price_min}-{price_max} (CE + PE)</span></div>', unsafe_allow_html=True)
    if rows:
        render_strike_table_html(pd.DataFrame(rows).sort_values("Strike"))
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

from concurrent.futures import ThreadPoolExecutor, as_completed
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
# 0. DARK-NAVY TERMINAL THEME (NO FLASHING)
# =============================================================================
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&display=swap');
    :root { --bg-primary: #060B16; --border-subtle: rgba(148, 163, 184, 0.14); --text-primary: #F1F5F9; }
    html, body, [class*="css"] { font-family: 'Inter', sans-serif; background-color: var(--bg-primary); color: var(--text-primary); }
    .stApp { background: linear-gradient(180deg, #060B16 0%, #09101E 100%); }
    #MainMenu, footer, .stDeployButton, [data-testid="stDeployButton"], [data-testid="stAppDeployButton"], [data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stDecoration"] { visibility: hidden !important; display: none !important; }
    header[data-testid="stHeader"] { background: transparent !important; border-bottom: none !important; height: 1.8rem !important; }
    .block-container { padding-top: 0.9rem; padding-bottom: 2rem; max-width: 100%; }
    section[data-testid="stSidebar"] { background: #070C17; border-right: 1px solid var(--border-subtle); }
    .sidebar-brand { padding: 12px 14px; border-radius: 12px; text-align: center; margin-bottom: 14px; background: #0F1A30; border: 1px solid rgba(56, 189, 248, 0.25); }
    .sidebar-brand-title { font-size: 1.15rem; font-weight: 800; letter-spacing: 0.08em; color: #F8FAFC; }
    .sidebar-brand-sub { font-size: 0.68rem; color: #38BDF8; letter-spacing: 0.14em; text-transform: uppercase; font-weight: 600; }
    .lq-header { background: linear-gradient(135deg, #0D162B 0%, #111D38 60%, #161436 100%); border: 1px solid rgba(56, 189, 248, 0.22); border-radius: 14px; padding: 14px 20px; margin-bottom: 12px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; }
    .lq-title { font-size: 1.6rem; font-weight: 800; color: #F8FAFC; margin: 0; }
    .lq-subtitle { font-size: 0.7rem; font-weight: 600; letter-spacing: 0.16em; color: #38BDF8; text-transform: uppercase; margin: 0; }
    .lq-pill { display: inline-flex; align-items: center; gap: 6px; padding: 5px 11px; border-radius: 999px; font-size: 0.72rem; font-weight: 600; font-family: 'JetBrains Mono', monospace; background: rgba(6, 11, 22, 0.75); border: 1px solid rgba(148, 163, 184, 0.2); color: #E2E8F0; margin-left: 6px; }
    .lq-pill.green { border-color: rgba(16, 185, 129, 0.45); color: #34D399; background: rgba(16, 185, 129, 0.1); }
    .lq-pill.red   { border-color: rgba(239, 68, 68, 0.45); color: #F87171; background: rgba(239, 68, 68, 0.1); }
    .lq-pill.blue  { border-color: rgba(56, 189, 248, 0.45); color: #38BDF8; background: rgba(56, 189, 248, 0.1); }
    .lq-pill.yellow{ border-color: rgba(245, 158, 11, 0.45); color: #FBBF24; background: rgba(245, 158, 11, 0.1); }
    .mode-card { border-radius: 12px; padding: 12px 16px; border: 1px solid var(--border-subtle); background: rgba(16, 26, 48, 0.7); margin-bottom: 6px; }
    .mode-card.paper-active { border-color: rgba(56, 189, 248, 0.75); background: rgba(2, 132, 199, 0.18); }
    .mode-card.real-active  { border-color: rgba(16, 185, 129, 0.75); background: rgba(5, 150, 105, 0.2); }
    .cap-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin: 10px 0 14px 0; }
    .cap-card { border-radius: 12px; padding: 11px 15px; background: #0D1B33; border: 1px solid rgba(56, 189, 248, 0.22); }
    .cap-label { font-size: 0.66rem; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: #94A3B8; }
    .cap-value { font-size: 1.35rem; font-weight: 800; font-family: 'JetBrains Mono', monospace; color: #34D399; margin-top: 3px; }
    .kpi-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; margin-bottom: 14px; }
    @media (max-width: 1100px) { .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
    .kpi-card { border-radius: 12px; padding: 12px 14px; border: 1px solid var(--border-subtle); background: #0D1B33; }
    .kpi-label { font-size: 0.66rem; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: #94A3B8; margin-bottom: 5px; }
    .kpi-value { font-size: 1.35rem; font-weight: 800; font-family: 'JetBrains Mono', monospace; }
    .val-green { color: #34D399; } .val-red { color: #F87171; } .val-blue { color: #38BDF8; } .val-yellow { color: #FBBF24; } .val-purple { color: #C084FC; }
    .lq-section-header { display: flex; align-items: center; gap: 10px; margin: 16px 0 8px 0; padding-bottom: 6px; border-bottom: 1px solid var(--border-subtle); }
    .lq-section-title { font-size: 0.96rem; font-weight: 700; letter-spacing: 0.04em; color: #F1F5F9; text-transform: uppercase; }
    .lq-section-badge { font-size: 0.65rem; font-weight: 700; padding: 2px 8px; border-radius: 999px; letter-spacing: 0.08em; text-transform: uppercase; }
    .badge-blue { background: rgba(56, 189, 248, 0.14); color: #38BDF8; border: 1px solid rgba(56, 189, 248, 0.35); }
    .badge-green { background: rgba(16, 185, 129, 0.14); color: #34D399; border: 1px solid rgba(16, 185, 129, 0.35); }
    .badge-purple { background: rgba(168, 85, 247, 0.14); color: #C084FC; border: 1px solid rgba(168, 85, 247, 0.35); }
    .lq-table-wrap { overflow-x: auto; border-radius: 10px; border: 1px solid var(--border-subtle); background: #0B1222; margin-bottom: 12px; }
    table.lq-table { width: 100%; border-collapse: collapse; font-size: 0.79rem; font-family: 'JetBrains Mono', monospace; }
    table.lq-table thead tr { background: #131F3A; border-bottom: 1px solid rgba(56, 189, 248, 0.25); }
    table.lq-table th { padding: 9px 10px; text-align: left; color: #94A3B8; font-family: 'Inter', sans-serif; font-size: 0.68rem; font-weight: 700; text-transform: uppercase; }
    table.lq-table td { padding: 8px 10px; border-bottom: 1px solid rgba(148, 163, 184, 0.08); color: #E2E8F0; white-space: nowrap; }
    table.lq-table tbody tr.row-target { background: rgba(16, 185, 129, 0.08); }
    table.lq-table tbody tr.row-sl { background: rgba(239, 68, 68, 0.08); }
    table.lq-table tbody tr.row-open { background: rgba(245, 158, 11, 0.07); }
    .chip { display: inline-block; padding: 2px 7px; border-radius: 6px; font-size: 0.66rem; font-weight: 700; }
    .chip-ce { background: rgba(16, 185, 129, 0.16); color: #34D399; border: 1px solid rgba(16, 185, 129, 0.38); }
    .chip-pe { background: rgba(239, 68, 68, 0.16); color: #F87171; border: 1px solid rgba(239, 68, 68, 0.38); }
    .chip-atm { background: rgba(56, 189, 248, 0.18); color: #38BDF8; border: 1px solid rgba(56, 189, 248, 0.4); }
    .chip-itm { background: rgba(168, 85, 247, 0.18); color: #C084FC; border: 1px solid rgba(168, 85, 247, 0.4); }
    .chip-otm { background: rgba(148, 163, 184, 0.15); color: #CBD5E1; border: 1px solid rgba(148, 163, 184, 0.3); }
    .chip-target { background: rgba(16, 185, 129, 0.22); color: #34D399; border: 1px solid rgba(16, 185, 129, 0.45); }
    .chip-sl { background: rgba(239, 68, 68, 0.22); color: #F87171; border: 1px solid rgba(239, 68, 68, 0.45); }
    .chip-open { background: rgba(245, 158, 11, 0.22); color: #FBBF24; border: 1px solid rgba(245, 158, 11, 0.45); }
    .pnl-pos { color: #34D399; font-weight: 700; } .pnl-neg { color: #F87171; font-weight: 700; } .pnl-neu { color: #94A3B8; }
    </style>
    """,
    unsafe_allow_html=True,
)

# =============================================================================
# 1. MARKET HOURS CHECK (IST) + MUTUALLY EXCLUSIVE MODE STATE
# =============================================================================
def is_nse_market_open() -> bool:
    now_ist = datetime.utcnow() + timedelta(hours=5, minutes=30)
    if now_ist.weekday() >= 5:
        return False
    mins = now_ist.hour * 60 + now_ist.minute
    return (9 * 60 + 15) <= mins <= (15 * 60 + 30)

def get_market_badge() -> tuple[str, str]:
    now_ist = datetime.utcnow() + timedelta(hours=5, minutes=30)
    if now_ist.weekday() < 5:
        mins = now_ist.hour * 60 + now_ist.minute
        if (9 * 60 + 15) <= mins <= (15 * 60 + 30):
            return "NSE LIVE", "green"
        if (9 * 60) <= mins < (9 * 60 + 15):
            return "PRE-OPEN", "yellow"
    return "MARKET CLOSED", "red"

if "paper_trade_on" not in st.session_state:
    st.session_state["paper_trade_on"] = True
if "real_trade_on" not in st.session_state:
    st.session_state["real_trade_on"] = False

def on_paper_toggle():
    if st.session_state["paper_trade_on"]:
        st.session_state["real_trade_on"] = False

def on_real_toggle():
    if st.session_state["real_trade_on"]:
        st.session_state["paper_trade_on"] = False

# =============================================================================
# 2. LEO QUANTA STRATEGY ENGINE
# =============================================================================
def compute_pivots(ph, pl, pc):
    p = (ph + pl + pc) / 3.0
    return [p, 2*p - pl, p + (ph - pl), 2*p - ph, p - (ph - pl), pl - 2*(ph - p), pc, pc / 2.0]

def find_swept_pivot_above_low(low_val, pivots, max_sweep_depth):
    found, best_dist = None, max_sweep_depth + 1.0
    for lvl in pivots:
        if lvl is not None and low_val < lvl:
            dist = lvl - low_val
            if dist <= max_sweep_depth and dist < best_dist:
                best_dist, found = dist, lvl
    return found

def has_clean_clearance_above_pivot(low_val, pivots, min_buffer):
    nearest_below = None
    for lvl in pivots:
        if lvl is not None and lvl <= low_val:
            nearest_below = lvl if nearest_below is None else max(nearest_below, lvl)
    return nearest_below is None or (low_val - nearest_below) >= min_buffer

def run_leo_quanta_on_strike(
    df, strike_label, prev_high, prev_low, prev_close,
    lot_size=65, risk_per_trade=2500.0, target_amount=10000.0, max_sl_pct=10.0,
    max_sweep_depth=15.0, pivot_reclaim_window=8, min_buffer_above_pivot=5.0,
    max_wait_candles=4, cooldown_period=5, sl_cooldown_pct=5.0,
    enforce_cooldown_move_pct=1.0, auto_hide_weak=True, require_green=True,
):
    pivots = compute_pivots(prev_high, prev_low, prev_close)
    day_low = low_bar_high = low_bar = swept_pivot = None
    confirmed = trade_active = False
    entry_count = cooldown_counter = calc_lots = calc_qty = 0
    sl_cooldown_level = entry_level = effective_sl = target_price = max_active_high = entry_time = None
    exact_risk = potential_profit = 0.0
    entry_mode = ""
    trades = []

    for i, row in df.reset_index(drop=True).iterrows():
        o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        ts = row["timestamp"]
        if entry_count > 0 and cooldown_counter > 0:
            cooldown_counter -= 1
        elif entry_count == 0:
            cooldown_counter = 0
            sl_cooldown_level = None

        if trade_active:
            max_active_high = max(max_active_high, h)
            if h >= target_price:
                trades.append({
                    "Strike": strike_label, "Mode": entry_mode, "Entry Time": entry_time, "Exit Time": ts,
                    "Entry": round(entry_level, 2), "SL": round(effective_sl, 2), "Target": round(target_price, 2),
                    "Lots": calc_lots, "Qty": calc_qty, "Status": "TARGET HIT", "P&L (₹)": round(potential_profit, 0),
                })
                trade_active = False
                cooldown_counter = cooldown_period
                max_active_high = None
            elif l < effective_sl:
                trade_active = False
                highest_move_pct = ((max_active_high - entry_level) / entry_level) * 100.0
                is_weak_hidden = auto_hide_weak and highest_move_pct < enforce_cooldown_move_pct
                sl_cooldown_level = effective_sl * (1.0 - sl_cooldown_pct / 100.0) if highest_move_pct >= enforce_cooldown_move_pct else None
                cooldown_counter = 0
                if is_weak_hidden:
                    entry_count = max(0, entry_count - 1)
                else:
                    trades.append({
                        "Strike": strike_label, "Mode": entry_mode, "Entry Time": entry_time, "Exit Time": ts,
                        "Entry": round(entry_level, 2), "SL": round(effective_sl, 2), "Target": round(target_price, 2),
                        "Lots": calc_lots, "Qty": calc_qty, "Status": "SL HIT", "P&L (₹)": -round(exact_risk, 0),
                    })
                if day_low is None or l < day_low:
                    day_low, low_bar_high, low_bar, confirmed = l, h, i, False
                    swept_pivot = find_swept_pivot_above_low(l, pivots, max_sweep_depth)
                else:
                    confirmed, low_bar_high = True, None
                entry_level = effective_sl = target_price = max_active_high = None

        if entry_count > 0 and sl_cooldown_level is not None and l <= sl_cooldown_level:
            sl_cooldown_level = None

        if not trade_active and (day_low is None or l < day_low):
            day_low, low_bar_high, low_bar, confirmed = l, h, i, False
            swept_pivot = find_swept_pivot_above_low(l, pivots, max_sweep_depth)

        bars_since_low = (i - low_bar) if low_bar is not None else 0
        is_sweep = swept_pivot is not None
        active_wait_max = pivot_reclaim_window if is_sweep else max_wait_candles
        candle_color_ok = (not require_green) or (c > o)
        no_cooldown = (entry_count == 0) or (cooldown_counter == 0 and sl_cooldown_level is None)

        mode_a = is_sweep and (c > swept_pivot) and (h > swept_pivot)
        mode_b = (not is_sweep) and has_clean_clearance_above_pivot(day_low, pivots, min_buffer_above_pivot) and (h > low_bar_high) if (day_low is not None and low_bar_high is not None) else False

        if (
            not trade_active and not confirmed and day_low is not None and low_bar_high is not None
            and 1 <= bars_since_low <= active_wait_max and no_cooldown and l >= day_low
            and (mode_a or mode_b) and candle_color_ok
        ):
            confirmed, trade_active = True, True
            entry_count += 1
            max_active_high = entry_level = h
            entry_time = ts
            entry_mode = "Pivot Sweep (A)" if mode_a else "Direct Breakout (B)"
            pot_sl_pct = ((entry_level - day_low) / entry_level) * 100.0
            effective_sl = entry_level * (1.0 - max_sl_pct / 100.0) if pot_sl_pct > max_sl_pct else day_low
            risk_pts = entry_level - effective_sl
            if risk_pts > 0:
                calc_lots = max(1, int(round((risk_per_trade / risk_pts) / lot_size)))
                calc_qty = calc_lots * lot_size
                exact_risk = risk_pts * calc_qty
                target_price = entry_level + (target_amount / calc_qty)
                potential_profit = (target_price - entry_level) * calc_qty

        if not trade_active and not confirmed and day_low is not None and bars_since_low >= active_wait_max:
            confirmed, low_bar_high = True, None
            if entry_count == 0:
                cooldown_counter, sl_cooldown_level = 0, None

    if trade_active:
        trades.append({
            "Strike": strike_label, "Mode": entry_mode, "Entry Time": entry_time, "Exit Time": "EOD Open",
            "Entry": round(entry_level, 2), "SL": round(effective_sl, 2), "Target": round(target_price, 2),
            "Lots": calc_lots, "Qty": calc_qty, "Status": "OPEN AT EOD", "P&L (₹)": 0.0,
        })
    return trades


# =============================================================================
# 3. RATE-LIMIT-SAFE DHANHQ DATA & ORDER HELPERS (STRICT DATE FILTERING)
# =============================================================================
@st.cache_data(ttl=3600)
def load_dhan_scrip_master() -> pd.DataFrame:
    return pd.read_csv("https://images.dhan.co/api-data/api-scrip-master.csv", low_memory=False)

def get_option_chain_instruments(scrip_df: pd.DataFrame, index_choice: str, scan_date):
    exch_id = "NSE" if index_choice == "NIFTY" else "BSE"
    exch_seg = "NSE_FNO" if index_choice == "NIFTY" else "BSE_FNO"
    sub = scrip_df[
        (scrip_df["SEM_EXM_EXCH_ID"] == exch_id)
        & (scrip_df["SEM_INSTRUMENT_NAME"] == "OPTIDX")
        & (scrip_df["SEM_TRADING_SYMBOL"].str.startswith(f"{index_choice}-"))
    ].copy()
    sub["EXPIRY_DT"] = pd.to_datetime(sub["SEM_EXPIRY_DATE"], errors="coerce").dt.date
    sub = sub[sub["EXPIRY_DT"] >= scan_date]
    nearest_expiry = sub["EXPIRY_DT"].min()
    sub = sub[sub["EXPIRY_DT"] == nearest_expiry].copy()
    sub["STRIKE"] = pd.to_numeric(sub["SEM_STRIKE_PRICE"], errors="coerce")
    return sub, nearest_expiry, exch_seg

@st.cache_data(ttl=3600)
def cached_prev_day_ohlc(client_id: str, access_token: str, security_id: str, exch_seg: str, scan_date_str: str):
    d = dhanhq(DhanContext(client_id, access_token))
    sd = datetime.strptime(scan_date_str, "%Y-%m-%d").date()
    res = d.historical_daily_data(
        security_id=str(security_id), exchange_segment=exch_seg, instrument_type="OPTIDX",
        from_date=(sd - timedelta(days=7)).strftime("%Y-%m-%d"),
        to_date=(sd - timedelta(days=1)).strftime("%Y-%m-%d"),
    )
    if not res or res.get("status") != "success" or not res.get("data", {}).get("close"):
        return None
    data = res["data"]
    return float(data["high"][-1]), float(data["low"][-1]), float(data["close"][-1])

def fetch_single_strike(args):
    client_id, access_token, sec_id, exch_seg, label, s, opt_type, date_str, next_day = args
    d = dhanhq(DhanContext(client_id, access_token))
    res = d.intraday_minute_data(
        security_id=str(sec_id), exchange_segment=exch_seg, instrument_type="OPTIDX",
        from_date=date_str, to_date=next_day,
    )
    if not res or res.get("status") != "success" or not res.get("data", {}).get("open"):
        return None
    data = res["data"]
    df = pd.DataFrame({
        "epoch": data["timestamp"], "open": data["open"], "high": data["high"],
        "low": data["low"], "close": data["close"],
    })
    dt_ist = pd.to_datetime(df["epoch"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
    df["trade_date"] = dt_ist.dt.strftime("%Y-%m-%d")
    # STRICT FIX: Keep ONLY candles that actually belong to scan_date (never bleed into Monday!)
    df = df[df["trade_date"] == date_str].copy()
    if df.empty:
        return None
    df["timestamp"] = dt_ist.loc[df.index].dt.strftime("%H:%M")
    return sec_id, label, s, opt_type, df[["timestamp", "open", "high", "low", "close"]]

def execute_entries_auto(trades_df: pd.DataFrame, mode: str, dhan: dhanhq, date_str: str, auto_sl_live: bool):
    if "paper_orders" not in st.session_state:
        st.session_state["paper_orders"] = []
    if "real_orders" not in st.session_state:
        st.session_state["real_orders"] = []
    if "executed_keys" not in st.session_state:
        st.session_state["executed_keys"] = set()

    for _, row in trades_df.iterrows():
        key = f"{mode}|{date_str}|{row['Strike']}|{row['Entry Time']}"
        if key in st.session_state["executed_keys"]:
            continue
        now_t = datetime.now().strftime("%H:%M:%S")
        if mode == "PAPER":
            st.session_state["paper_orders"].append({
                "Order ID": f"PPR-{len(st.session_state['paper_orders']) + 1:03d}",
                "Order Time": now_t, "Strike": row["Strike"], "Type": row["Type"],
                "Entry Time": row["Entry Time"], "Qty": int(row["Qty"]),
                "Entry": float(row["Entry"]), "SL": float(row["SL"]), "Target": float(row["Target"]),
                "Status": row["Status"], "P&L (₹)": float(row["P&L (₹)"]),
            })
            st.session_state["executed_keys"].add(key)
        elif mode == "REAL" and is_nse_market_open():
            sec_id = str(row.get("Security ID", ""))
            exch_seg = str(row.get("Exchange Segment", "NSE_FNO"))
            qty = int(row["Qty"])
            corr_id = f"lq_{date_str.replace('-', '')}_{sec_id}_{row['Entry Time'].replace(':', '')}"[-30:]
            try:
                buy_resp = dhan.place_order(
                    security_id=sec_id, exchange_segment=exch_seg, transaction_type="BUY",
                    quantity=qty, order_type="MARKET", product_type="INTRADAY",
                    validity="DAY", correlation_id=corr_id,
                )
                ok = isinstance(buy_resp, dict) and buy_resp.get("status") == "success"
                oid = (buy_resp.get("data") or {}).get("orderId", "-") if isinstance(buy_resp, dict) else "-"
                sl_oid = "-"
                if ok and auto_sl_live and oid != "-":
                    sl_trig = round(float(row["SL"]), 1)
                    sl_lim = round(max(0.05, sl_trig - 1.0), 1)
                    sl_resp = dhan.place_order(
                        security_id=sec_id, exchange_segment=exch_seg, transaction_type="SELL",
                        quantity=qty, order_type="STOP_LOSS", product_type="INTRADAY",
                        validity="DAY", price=sl_lim, trigger_price=sl_trig, correlation_id=f"{corr_id[:26]}_sl",
                    )
                    if isinstance(sl_resp, dict) and sl_resp.get("status") == "success":
                        sl_oid = (sl_resp.get("data") or {}).get("orderId", "-")
                st.session_state["real_orders"].append({
                    "Order ID": oid, "SL Order ID": sl_oid, "Order Time": now_t,
                    "Strike": row["Strike"], "Type": row["Type"], "Qty": qty,
                    "Entry": float(row["Entry"]), "SL": float(row["SL"]), "Target": float(row["Target"]),
                    "Broker Status": "PLACED" if ok else f"REJECTED ({buy_resp})",
                    "Signal Status": row["Status"], "P&L (₹)": float(row["P&L (₹)"]),
                })
                if ok:
                    st.session_state["executed_keys"].add(key)
            except Exception as e:
                st.session_state["real_orders"].append({
                    "Order ID": "-", "SL Order ID": "-", "Order Time": now_t,
                    "Strike": row["Strike"], "Type": row["Type"], "Qty": qty,
                    "Entry": float(row["Entry"]), "SL": float(row["SL"]), "Target": float(row["Target"]),
                    "Broker Status": f"ERROR ({e})", "Signal Status": row["Status"], "P&L (₹)": float(row["P&L (₹)"]),
                })

def render_strike_table_html(df: pd.DataFrame, price_min, price_max):
    range_col = f"In ₹{price_min}-{price_max}?"
    rows = []
    for _, r in df.iterrows():
        tag, opt_type = str(r.get("Tag", "")), str(r.get("Type", ""))
        pnl = float(r.get("Net P&L (₹)", 0))
        tag_cls = "chip-atm" if tag == "ATM" else ("chip-itm" if tag.startswith("ITM") else "chip-otm")
        type_cls = "chip-ce" if opt_type == "CE" else "chip-pe"
        pnl_cls = "pnl-pos" if pnl > 0 else ("pnl-neg" if pnl < 0 else "pnl-neu")
        pnl_str = f"+₹{pnl:,.0f}" if pnl > 0 else (f"-₹{abs(pnl):,.0f}" if pnl < 0 else "₹0")
        rows.append(
            f"<tr><td><b>{r.get('Strike','')}</b></td><td><span class='chip {type_cls}'>{opt_type}</span></td>"
            f"<td><span class='chip {tag_cls}'>{tag}</span></td><td>₹{float(r.get('9:15 Price (₹)',0)):,.2f}</td>"
            f"<td>{r.get(range_col,'—')}</td><td>{int(r.get('Entries',0))}</td>"
            f"<td class='val-green'><b>{int(r.get('Target Hit',0))}</b></td>"
            f"<td class='val-red'><b>{int(r.get('SL Hit',0))}</b></td>"
            f"<td class='{pnl_cls}'>{pnl_str}</td></tr>"
        )
    st.markdown(
        f"<div class='lq-table-wrap'><table class='lq-table'><thead><tr>"
        f"<th>Strike</th><th>Type</th><th>Tag</th><th>9:15 Price</th><th>{range_col}</th>"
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
# 4. SIDEBAR CONTROLS
# =============================================================================
with st.sidebar:
    st.markdown('<div class="sidebar-brand"><div class="sidebar-brand-title">LEO QUANTA ⚡</div><div class="sidebar-brand-sub">Auto-Trading Bot</div></div>', unsafe_allow_html=True)
    dhan_client_id = st.session_state["dhan_client_id"]
    dhan_access_token = st.session_state["dhan_access_token"]
    with st.expander("👤 Account", expanded=True):
        st.caption(f"User: **{st.session_state['lq_user']}**  •  Dhan: ••••{dhan_client_id[-4:]}")
        st.button("Change Dhan credentials", on_click=disconnect_dhan, width="stretch")
        st.button("Logout", on_click=logout, width="stretch")
    with st.expander("⚙️ Scanner & ATM Settings", expanded=True):
        index_choice = st.selectbox("Index", ["NIFTY", "SENSEX"])
        lot_size = 65 if index_choice == "NIFTY" else 20
        strike_step = 50 if index_choice == "NIFTY" else 100
        scan_date = st.date_input("Scan Date", value=datetime.today().date())
        atm_mode = st.radio("ATM Strike Selection", ["Auto (Previous Day Closing)", "Auto (9:15 AM Spot Open)", "Manual"], index=0)
        manual_atm = st.number_input("Manual ATM Strike", value=25700 if index_choice == "NIFTY" else 84500, step=strike_step)
    with st.expander("🎯 9:15 AM Strike Price Filter", expanded=True):
        price_min = st.number_input("Min 9:15 Price (₹)", value=100, step=10)
        price_max = st.number_input("Max 9:15 Price (₹)", value=200, step=10)
        filter_only_range = st.checkbox(f"Show ONLY ₹{price_min}–₹{price_max} Strikes", value=True)
        num_otm_itm = st.slider("Strikes Each Side (ATM ± N)", 1, 10, 5)
    with st.expander("📐 LEO Quanta Rules", expanded=False):
        risk_per_trade = st.number_input("Risk Per Trade (₹)", value=2500, step=500)
        target_amount = st.number_input("Target Profit (₹)", value=10000, step=500)
        max_sweep_depth = st.number_input("Max Sweep Depth (pts)", value=15.0, step=1.0)
        min_buffer = st.number_input("Min Buffer Above Pivot (pts)", value=5.0, step=0.5)
        auto_hide_weak = st.checkbox("Auto-hide weak entries (<1% move)", value=True)
        enable_same_min_cap = st.checkbox("Only 1 entry per minute (no duplicate minute entries)", value=True)
        max_entries_per_min = st.number_input("Max Entries Per Minute", min_value=1, max_value=20, value=1, step=1)
    with st.expander("⚡ Safety", expanded=True):
        auto_sl_live = st.checkbox("Auto-place SL order on Real Trade", value=True)

# =============================================================================
# 5. STATIC SHELL (HEADER + DUAL MUTUALLY EXCLUSIVE TOGGLES)
# =============================================================================
creds_ok = bool(dhan_client_id and dhan_access_token)
active_mode = "REAL" if st.session_state["real_trade_on"] else ("PAPER" if st.session_state["paper_trade_on"] else "OFF")
mode_label = "REAL TRADE ON" if active_mode == "REAL" else ("PAPER TRADE ON" if active_mode == "PAPER" else "BOT PAUSED")
mkt_label, mkt_color = get_market_badge()
mode_color = "green" if active_mode == "REAL" else ("blue" if active_mode == "PAPER" else "yellow")

st.markdown(
    f"""
    <div class="lq-header">
        <div>
            <p class="lq-title">LEO QUANTA ⚡</p>
            <p class="lq-subtitle">LIVE DHANHQ / NSE AUTO-TRADING BOT</p>
        </div>
        <div>
            <span class="lq-pill {mode_color}">{mode_label}</span>
            <span class="lq-pill {'green' if creds_ok else 'yellow'}">{'DHAN CONNECTED' if creds_ok else 'ENTER CREDENTIALS'}</span>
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

# =============================================================================
# 6. SILENT BACKGROUND FRAGMENT (ONLY AUTO-SYNCS DURING LIVE NSE MARKET HOURS)
# =============================================================================
market_is_live = is_nse_market_open()
bg_interval = "2s" if (creds_ok and market_is_live) else None

@st.fragment(run_every=bg_interval)
def live_market_panel():
    if not creds_ok:
        st.info("Enter your **Dhan Client ID** and **Dhan Access Token** in the left sidebar to load live **Available Capital** and NSE option data.")
        return

    dhan = dhanhq(DhanContext(dhan_client_id.strip(), dhan_access_token.strip()))

    # 1) Available Broker Capital
    avail_bal = utilized_amt = sod_limit = 0.0
    try:
        funds = dhan.get_fund_limits()
        f_data = funds.get("data", funds) if isinstance(funds, dict) else {}
        avail_bal = float(f_data.get("availabelBalance", 0.0) or 0.0)
        utilized_amt = float(f_data.get("utilizedAmount", 0.0) or 0.0)
        sod_limit = float(f_data.get("sodLimit", 0.0) or 0.0)
    except Exception:
        pass

    st.markdown(
        f"""
        <div class="cap-grid">
            <div class="cap-card"><div class="cap-label">Available Capital (Dhan)</div><div class="cap-value">₹{avail_bal:,.2f}</div></div>
            <div class="cap-card"><div class="cap-label">Margin Utilized</div><div class="cap-value" style="color:#FBBF24;">₹{utilized_amt:,.2f}</div></div>
            <div class="cap-card"><div class="cap-label">Start-of-Day Limit</div><div class="cap-value" style="color:#38BDF8;">₹{sod_limit:,.2f}</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # STRICT WEEKEND BLOCK: Never scan or show entries/profits on Saturday or Sunday
    if scan_date.weekday() >= 5:
        day_name = scan_date.strftime("%A")
        st.warning(f"NSE is CLOSED on **{scan_date.strftime('%d %b %Y')} ({day_name})**. Select a trading day (Monday–Friday) to view real market data.")
        return

    date_str = scan_date.strftime("%Y-%m-%d")
    next_day = (scan_date + timedelta(days=1)).strftime("%Y-%m-%d")
    scrip_df = load_dhan_scrip_master()
    opt_df, nearest_expiry, exch_seg = get_option_chain_instruments(scrip_df, index_choice, scan_date)

    spot_id = "13" if index_choice == "NIFTY" else "51"
    if atm_mode == "Auto (Previous Day Closing)":
        prev_res = dhan.historical_daily_data(
            security_id=spot_id, exchange_segment="IDX_I", instrument_type="INDEX",
            from_date=(scan_date - timedelta(days=10)).strftime("%Y-%m-%d"),
            to_date=(scan_date - timedelta(days=1)).strftime("%Y-%m-%d"),
        )
        atm_strike = int(round(float(prev_res["data"]["close"][-1]) / strike_step) * strike_step) if (prev_res.get("status") == "success" and prev_res.get("data", {}).get("close")) else int(manual_atm)
    elif atm_mode == "Auto (9:15 AM Spot Open)":
        s_res = dhan.intraday_minute_data(
            security_id=spot_id, exchange_segment="IDX_I", instrument_type="INDEX",
            from_date=date_str, to_date=next_day,
        )
        atm_strike = int(round(float(s_res["data"]["open"][0]) / strike_step) * strike_step) if (s_res.get("status") == "success" and s_res.get("data", {}).get("open")) else int(manual_atm)
    else:
        atm_strike = int(manual_atm)

    strikes = [atm_strike + i * strike_step for i in range(-num_otm_itm, num_otm_itm + 1)]
    tasks = []
    for s in strikes:
        for opt_type in ["CE", "PE"]:
            m = opt_df[(opt_df["STRIKE"] == float(s)) & (opt_df["SEM_OPTION_TYPE"] == opt_type)]
            if not m.empty:
                sec_id = str(m.iloc[0]["SEM_SMST_SECURITY_ID"])
                tasks.append((dhan_client_id.strip(), dhan_access_token.strip(), sec_id, exch_seg, f"{index_choice} {s} {opt_type}", s, opt_type, date_str, next_day))

    all_trades, strike_summary = [], []
    with ThreadPoolExecutor(max_workers=4) as ex:
        futures = [ex.submit(fetch_single_strike, t) for t in tasks]
        for fut in as_completed(futures):
            res = fut.result()
            if res is None:
                continue
            sec_id, label, s, opt_type, df_intraday = res
            open_915 = float(df_intraday.iloc[0]["open"])
            in_range = price_min <= open_915 <= price_max
            if filter_only_range and not in_range:
                continue
            prev_ohlc = cached_prev_day_ohlc(dhan_client_id.strip(), dhan_access_token.strip(), sec_id, exch_seg, date_str)
            p_high, p_low, p_close = prev_ohlc if prev_ohlc else (float(df_intraday.iloc[0]["high"]), float(df_intraday.iloc[0]["low"]), open_915)
            trades = run_leo_quanta_on_strike(
                df_intraday, label, p_high, p_low, p_close, lot_size, risk_per_trade, target_amount,
                max_sweep_depth=max_sweep_depth, min_buffer_above_pivot=min_buffer, auto_hide_weak=auto_hide_weak,
            )
            t_hits = sum(1 for tr in trades if tr["Status"] == "TARGET HIT")
            sl_hits = sum(1 for tr in trades if tr["Status"] == "SL HIT")
            strike_pnl = sum(tr["P&L (₹)"] for tr in trades)
            moneyness = (s - atm_strike) if opt_type == "CE" else (atm_strike - s)
            tag = "ATM" if s == atm_strike else (f"ITM {abs(s-atm_strike)//strike_step}" if moneyness < 0 else f"OTM {abs(s-atm_strike)//strike_step}")
            strike_summary.append({
                "Strike": label, "Type": opt_type, "Tag": tag, "9:15 Price (₹)": round(open_915, 2),
                f"In ₹{price_min}-{price_max}?": "✅ YES" if in_range else "—",
                "Entries": len(trades), "Target Hit": t_hits, "SL Hit": sl_hits, "Net P&L (₹)": strike_pnl,
            })
            for tr in trades:
                tr.update({"Type": opt_type, "Tag": tag, "Security ID": sec_id, "Exchange Segment": exch_seg})
                all_trades.append(tr)

    if not strike_summary:
        st.info("No real NSE intraday data returned for the selected date/range.")
        return

    df_sum = pd.DataFrame(strike_summary).sort_values("Strike").reset_index(drop=True)
    df_trades = pd.DataFrame(all_trades)
    if not df_trades.empty:
        df_trades = df_trades.sort_values(by=["Entry Time", "Strike"]).reset_index(drop=True)
        if enable_same_min_cap:
            df_trades = df_trades.groupby("Entry Time", sort=False).head(int(max_entries_per_min)).reset_index(drop=True)
        if active_mode in ("PAPER", "REAL"):
            execute_entries_auto(df_trades, active_mode, dhan, date_str, auto_sl_live)

    t_cnt = int((df_trades["Status"] == "TARGET HIT").sum()) if not df_trades.empty else 0
    s_cnt = int((df_trades["Status"] == "SL HIT").sum()) if not df_trades.empty else 0
    o_cnt = int((df_trades["Status"] == "OPEN AT EOD").sum()) if not df_trades.empty else 0
    net_pnl = float(df_trades["P&L (₹)"].sum()) if not df_trades.empty else 0.0
    wr = (t_cnt / (t_cnt + s_cnt) * 100.0) if (t_cnt + s_cnt) > 0 else 0.0
    pnl_val_cls = "val-green" if net_pnl >= 0 else "val-red"
    pnl_sign = "+" if net_pnl > 0 else ""

    st.markdown(
        f"""
        <div class="kpi-grid">
            <div class="kpi-card"><div class="kpi-label">Total Entries</div><div class="kpi-value val-blue">{len(df_trades)}</div></div>
            <div class="kpi-card"><div class="kpi-label">Target Hits</div><div class="kpi-value val-green">{t_cnt}</div></div>
            <div class="kpi-card"><div class="kpi-label">Stop Loss Hits</div><div class="kpi-value val-red">{s_cnt}</div></div>
            <div class="kpi-card"><div class="kpi-label">Active / Open</div><div class="kpi-value val-yellow">{o_cnt}</div></div>
            <div class="kpi-card"><div class="kpi-label">Net P&amp;L</div><div class="kpi-value {pnl_val_cls}">{pnl_sign}₹{net_pnl:,.0f}</div></div>
            <div class="kpi-card"><div class="kpi-label">Win Rate</div><div class="kpi-value val-purple">{wr:.1f}%</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if active_mode == "PAPER":
        st.markdown('<div class="lq-section-header"><span class="lq-section-title">📝 Paper Order Book</span><span class="lq-section-badge badge-blue">PAPER MODE ONLY</span></div>', unsafe_allow_html=True)
        p_orders = st.session_state.get("paper_orders", [])
        if p_orders:
            p_df = pd.DataFrame(p_orders)
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Paper Orders", len(p_df))
            m2.metric("Target Hits", int((p_df["Status"] == "TARGET HIT").sum()))
            m3.metric("SL Hits", int((p_df["Status"] == "SL HIT").sum()))
            m4.metric("Paper Day P&L", f"₹{float(p_df['P&L (₹)'].sum()):,.0f}")
            st.dataframe(p_df, use_container_width=True, hide_index=True)
        else:
            st.info("Paper Trade ON — waiting for valid NSE scanner entries.")
    elif active_mode == "REAL":
        st.markdown('<div class="lq-section-header"><span class="lq-section-title">💸 Real Order Book (Live DhanHQ)</span><span class="lq-section-badge badge-green">REAL MODE ONLY</span></div>', unsafe_allow_html=True)
        t1, t2 = st.tabs(["📘 Live DhanHQ Order Book", "🧾 Bot Real Execution Log"])
        with t1:
            try:
                live_ob = dhan.get_order_list()
                if isinstance(live_ob, dict) and live_ob.get("status") == "success" and live_ob.get("data"):
                    st.dataframe(pd.DataFrame(live_ob["data"]), use_container_width=True, hide_index=True)
                else:
                    st.info("No live orders in DhanHQ Order Book for today.")
            except Exception as e:
                st.warning(f"Order book error: {e}")
        with t2:
            r_orders = st.session_state.get("real_orders", [])
            if r_orders:
                r_df = pd.DataFrame(r_orders)
                st.metric("Real Signal Day P&L", f"₹{float(r_df['P&L (₹)'].sum()):,.0f}")
                st.dataframe(r_df, use_container_width=True, hide_index=True)
            else:
                st.info("Real Trade ON — waiting for live NSE entries.")

    st.markdown('<div class="lq-section-header"><span class="lq-section-title">🎯 Strike Scanner (Real NSE Data)</span><span class="lq-section-badge badge-blue">NO FLASH</span></div>', unsafe_allow_html=True)
    render_strike_table_html(df_sum, price_min, price_max)

    if not df_trades.empty:
        st.markdown('<div class="lq-section-header"><span class="lq-section-title">📜 Trade Log</span><span class="lq-section-badge badge-purple">1 ENTRY PER MIN</span></div>', unsafe_allow_html=True)
        render_trade_log_html(df_trades)

live_market_panel()

import hashlib
import hmac
import html
import os
import re
import sqlite3
import time
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# ── Page Config ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="VoltSage ",
    page_icon="favicon.png",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Admin & Security Config ────────────────────────────────────────────────────
# Only emails in ADMIN_EMAILS can see the "Access Log" tab in the sidebar.
ADMIN_EMAILS = {
    "monicapr2508@gmail.com",
}

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 300  # 5 minutes

DATA_DIR = Path("dashboard/data")
DB_PATH = Path("dashboard/users.db")


def init_auth_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                email TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS login_attempts (
                email TEXT PRIMARY KEY,
                failed_count INTEGER DEFAULT 0,
                locked_until REAL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS access_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                event TEXT NOT NULL,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    if salt is None:
        salt = os.urandom(16)
    pwd_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return pwd_hash.hex(), salt.hex()


def validate_password_strength(password: str) -> tuple[bool, str]:
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Z]", password):
        return False, "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return False, "Password must include at least one lowercase letter."
    if not re.search(r"\d", password):
        return False, "Password must include at least one number."
    return True, "Strong password."


def check_lockout(email_clean: str) -> tuple[bool, int]:
    """Returns (is_locked, remaining_seconds)."""
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT locked_until FROM login_attempts WHERE email = ?", (email_clean,)
        ).fetchone()
    if row and row[0] > time.time():
        return True, int(row[0] - time.time())
    return False, 0


def record_failed_attempt(email_clean: str) -> int:
    """Increments failed count and locks account after MAX_FAILED_ATTEMPTS."""
    now = time.time()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT failed_count, locked_until FROM login_attempts WHERE email = ?",
            (email_clean,),
        ).fetchone()
        count = 1
        if row:
            prev_count, prev_lock = row
            count = 1 if (prev_lock > 0 and prev_lock <= now) else prev_count + 1
        locked_until = now + LOCKOUT_SECONDS if count >= MAX_FAILED_ATTEMPTS else 0
        conn.execute(
            """
            INSERT INTO login_attempts (email, failed_count, locked_until)
            VALUES (?, ?, ?)
            ON CONFLICT(email) DO UPDATE SET
                failed_count = excluded.failed_count,
                locked_until = excluded.locked_until
            """,
            (email_clean, count, locked_until),
        )
        conn.commit()
    return count


def clear_failed_attempts(email_clean: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM login_attempts WHERE email = ?", (email_clean,))
        conn.commit()


def log_access(email_clean: str, event: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO access_logs (email, event) VALUES (?, ?)",
            (email_clean, event),
        )
        conn.commit()


def register_user(email: str, password: str) -> tuple[bool, str]:
    email_clean = email.strip().lower()
    ok_pwd, pwd_msg = validate_password_strength(password)
    if not ok_pwd:
        return False, pwd_msg
    pwd_hash, salt_hex = hash_password(password)
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "INSERT INTO users (email, password_hash, salt) VALUES (?, ?, ?)",
                (email_clean, pwd_hash, salt_hex),
            )
            conn.commit()
        log_access(email_clean, "ACCOUNT_CREATED")
        return True, "Account created! You can now switch to Sign In."
    except sqlite3.IntegrityError:
        return False, "An account with this email already exists. Please use Sign In."


def verify_user(email: str, password: str) -> tuple[bool, str]:
    email_clean = email.strip().lower()
    is_locked, remaining = check_lockout(email_clean)
    if is_locked:
        mins, secs = divmod(remaining, 60)
        return (
            False,
            f"Account temporarily locked due to too many failed attempts. Try again in {mins}m {secs}s.",
        )

    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT password_hash, salt FROM users WHERE email = ?", (email_clean,)
        ).fetchone()
    if not row:
        record_failed_attempt(email_clean)
        return False, "No saved account found for this email. Switch to Create Account first."

    stored_hash, salt_hex = row
    calc_hash, _ = hash_password(password, bytes.fromhex(salt_hex))

    # Constant-time comparison prevents timing attacks
    if hmac.compare_digest(calc_hash, stored_hash):
        clear_failed_attempts(email_clean)
        log_access(email_clean, "LOGIN_SUCCESS")
        return True, "Login successful."

    attempts = record_failed_attempt(email_clean)
    log_access(email_clean, "LOGIN_FAILED")
    left = MAX_FAILED_ATTEMPTS - attempts
    if left <= 0:
        return (
            False,
            f"Too many failed attempts. Account locked for {LOCKOUT_SECONDS // 60} minutes.",
        )
    return False, f"Incorrect password. {left} attempt(s) remaining before lockout."


def show_alert(msg: str, kind: str = "error"):
    """Volt Electric styled alert pop-up matching obsidian/lime/amber theme."""
    safe_msg = html.escape(msg)
    if kind == "success":
        border, bg, color, icon = "#A3E635", "rgba(163, 230, 53, 0.10)", "#A3E635", "✓"
    else:
        border, bg, color, icon = "#F59E0B", "rgba(245, 158, 11, 0.12)", "#FCD34D", "!"
    st.markdown(
        f"""
        <div style="
            background: {bg};
            border: 1px solid {border};
            border-left: 4px solid {border};
            border-radius: 10px;
            padding: 12px 14px;
            margin-top: 12px;
            color: {color};
            font-size: 0.85rem;
            font-weight: 500;
            display: flex;
            align-items: center;
            gap: 10px;
        ">
            <span style="
                display:inline-flex; align-items:center; justify-content:center;
                width:20px; height:20px; border-radius:999px;
                border:1px solid {border}; font-weight:800; font-size:0.75rem;
                flex-shrink:0;
            ">{icon}</span>
            <span>{safe_msg}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


init_auth_db()

# ── Custom Volt Electric Theme CSS + Pop-Up Hover Effects ──────────────────────
st.markdown(
    """
    <style>
    /* Keep Streamlit header transparent so the sidebar toggle (>>) stays clickable */
    header[data-testid="stHeader"] {
        background: transparent !important;
    }
    div[data-testid="stToolbar"] { display: none !important; }
    div[data-testid="stDecoration"] { display: none !important; }
    #MainMenu { display: none !important; }
    footer { display: none !important; }

    /* Dark obsidian background */
    .stApp { background-color: #0B0F0E; }
    .block-container { padding-top: 1.2rem !important; padding-bottom: 2rem; }
    h1, h2, h3 { color: #F4F7F5 !important; font-weight: 700; }
    .subtitle { color: #8C9A94; font-size: 0.95rem; margin-top: -10px; margin-bottom: 1.5rem; }

    /* Volt Electric KPI Cards with Pop-Up Hover */
    div[data-testid="stMetric"] {
        background-color: #131A17;
        border: 1px solid #1F2E28;
        border-top: 3px solid #A3E635;
        border-radius: 10px;
        padding: 18px 20px;
        box-shadow: 0 4px 14px rgba(0, 0, 0, 0.4);
        transition: transform 0.22s cubic-bezier(0.22, 1, 0.36, 1),
                    box-shadow 0.22s ease,
                    border-color 0.22s ease;
        cursor: default;
    }
    div[data-testid="stMetric"]:hover {
        transform: translateY(-6px) scale(1.02);
        border-color: #A3E635;
        box-shadow: 0 12px 28px rgba(163, 230, 53, 0.18), 0 4px 12px rgba(0, 0, 0, 0.6);
    }
    div[data-testid="stMetricLabel"] {
        color: #8C9A94 !important;
        font-size: 0.8rem !important;
        text-transform: uppercase;
        letter-spacing: 0.07em;
        font-weight: 500;
    }
    div[data-testid="stMetricValue"] {
        color: #F4F7F5 !important;
        font-size: 1.9rem !important;
        font-weight: 700 !important;
    }

    /* Sidebar Styling */
    section[data-testid="stSidebar"] {
        background-color: #131A17;
        border-right: 1px solid #1F2E28;
    }

    /* Custom Sidebar Brand Box */
    .brand-box {
        background: linear-gradient(135deg, #16221D 0%, #0F1714 100%);
        border: 1px solid #243830;
        border-radius: 12px;
        padding: 16px;
        margin-bottom: 16px;
        transition: transform 0.22s ease, border-color 0.22s ease, box-shadow 0.22s ease;
    }
    .brand-box:hover {
        transform: translateY(-2px);
        border-color: rgba(163, 230, 53, 0.45);
        box-shadow: 0 8px 20px rgba(0, 0, 0, 0.45);
    }
    .brand-title {
        font-size: 1.5rem;
        font-weight: 800;
        color: #F4F7F5;
        letter-spacing: -0.02em;
        margin: 0;
    }
    .brand-sub {
        font-size: 0.78rem;
        color: #8C9A94;
        margin-top: 2px;
        margin-bottom: 10px;
    }
    .live-pill {
        display: inline-block;
        background: rgba(163, 230, 53, 0.12);
        color: #A3E635;
        border: 1px solid rgba(163, 230, 53, 0.35);
        border-radius: 999px;
        padding: 3px 10px;
        font-size: 0.7rem;
        font-weight: 600;
        letter-spacing: 0.06em;
    }

    /* Sidebar Navigation Items with Pop-Out Hover */
    div[data-testid="stSidebar"] div[role="radiogroup"] > label {
        background-color: #131A17;
        border: 1px solid #1F2E28;
        border-radius: 10px;
        padding: 10px 14px;
        margin-bottom: 8px;
        cursor: pointer;
        transition: transform 0.18s cubic-bezier(0.22, 1, 0.36, 1),
                    background-color 0.18s ease,
                    border-color 0.18s ease,
                    box-shadow 0.18s ease;
    }
    div[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
        transform: translateX(6px) scale(1.02);
        border-color: #A3E635;
        background-color: #1A2420;
        box-shadow: 0 6px 16px rgba(163, 230, 53, 0.16);
    }
    div[data-testid="stSidebar"] div[role="radiogroup"] > label[data-checked="true"] {
        border-color: #A3E635;
        background: rgba(163, 230, 53, 0.10);
    }

    /* Mini Fleet Health & Snapshot Cards */
    .health-card {
        background-color: #0E1412;
        border: 1px solid #1F2E28;
        border-radius: 10px;
        padding: 12px 14px;
        margin-top: 10px;
        margin-bottom: 12px;
        transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;
    }
    .health-card:hover {
        transform: translateY(-3px) scale(1.015);
        border-color: rgba(163, 230, 53, 0.5);
        box-shadow: 0 8px 20px rgba(0, 0, 0, 0.5);
    }
    .health-label {
        font-size: 0.7rem;
        color: #8C9A94;
        text-transform: uppercase;
        letter-spacing: 0.06em;
    }
    .health-value {
        font-size: 1.25rem;
        font-weight: 700;
        color: #A3E635;
        margin: 2px 0 8px 0;
    }
    .progress-track {
        background-color: #1F2E28;
        border-radius: 999px;
        height: 6px;
        width: 100%;
        overflow: hidden;
    }
    .progress-fill {
        background: linear-gradient(90deg, #10B981, #A3E635);
        height: 100%;
        border-radius: 999px;
    }

    /* Sidebar User Profile Card */
    .user-card {
        background-color: #0E1412;
        border: 1px solid #1F2E28;
        border-radius: 10px;
        padding: 10px 12px;
        margin-top: 4px;
        margin-bottom: 10px;
        display: flex;
        align-items: center;
        gap: 10px;
        transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;
    }
    .user-card:hover {
        transform: translateY(-2px);
        border-color: rgba(163, 230, 53, 0.45);
        box-shadow: 0 6px 16px rgba(0, 0, 0, 0.45);
    }
    .user-avatar {
        width: 34px;
        height: 34px;
        border-radius: 999px;
        background: linear-gradient(135deg, #A3E635, #10B981);
        color: #0B0F0E;
        font-weight: 800;
        font-size: 0.9rem;
        display: flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
    }
    .user-meta {
        min-width: 0;
        flex: 1;
    }
    .user-email {
        color: #F4F7F5;
        font-size: 0.8rem;
        font-weight: 600;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .user-role {
        color: #10B981;
        font-size: 0.68rem;
        font-weight: 600;
        letter-spacing: 0.04em;
        margin-top: 1px;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button {
        background-color: #0E1412 !important;
        color: #CBD5E1 !important;
        border: 1px solid #243830 !important;
        border-radius: 8px !important;
        font-size: 0.8rem !important;
        font-weight: 600 !important;
        padding: 0.42rem 0.75rem !important;
        transition: transform 0.18s ease, border-color 0.18s ease, color 0.18s ease, background-color 0.18s ease !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button:hover {
        transform: translateY(-2px) !important;
        border-color: #A3E635 !important;
        color: #A3E635 !important;
        background-color: rgba(163, 230, 53, 0.08) !important;
    }

    /* Custom Insight Callout Card */
    .insight-box {
        background-color: #131A17;
        border: 1px solid #1F2E28;
        border-left: 4px solid #F59E0B;
        border-radius: 8px;
        padding: 14px 18px;
        margin-bottom: 1.2rem;
        color: #D1DBD6;
        font-size: 0.92rem;
        transition: transform 0.2s ease, box-shadow 0.2s ease;
    }
    .insight-box:hover {
        transform: translateY(-3px);
        box-shadow: 0 8px 22px rgba(245, 158, 11, 0.12);
    }

    /* Risk Quartile Cards (Q1-Q4) */
    .quartile-card {
        background-color: #131A17;
        border: 1px solid #1F2E28;
        border-radius: 10px;
        padding: 14px 16px;
        text-align: left;
        cursor: default;
        transition: transform 0.22s cubic-bezier(0.22, 1, 0.36, 1),
                    box-shadow 0.22s ease,
                    border-color 0.22s ease;
    }
    .quartile-card:hover {
        transform: translateY(-6px) scale(1.03);
        border-color: rgba(163, 230, 53, 0.55);
        box-shadow: 0 14px 28px rgba(0, 0, 0, 0.55);
    }

    /* DataFrames / Tables */
    div[data-testid="stDataFrame"] {
        background-color: #131A17;
        border: 1px solid #1F2E28;
        border-radius: 12px;
        padding: 6px;
        box-shadow: 0 4px 14px rgba(0, 0, 0, 0.35);
        transition: transform 0.22s ease, border-color 0.22s ease, box-shadow 0.22s ease;
    }
    div[data-testid="stDataFrame"]:hover {
        transform: translateY(-3px);
        border-color: rgba(163, 230, 53, 0.45);
        box-shadow: 0 10px 24px rgba(0, 0, 0, 0.5);
    }

    /* Expanders */
    div[data-testid="stExpander"] {
        background-color: #131A17 !important;
        border: 1px solid #1F2E28 !important;
        border-radius: 12px !important;
        overflow: hidden;
        transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;
    }
    div[data-testid="stExpander"]:hover {
        border-color: rgba(163, 230, 53, 0.5) !important;
        box-shadow: 0 8px 20px rgba(0, 0, 0, 0.45);
    }
    div[data-testid="stExpander"] summary {
        background-color: #131A17 !important;
        color: #F4F7F5 !important;
        font-weight: 600 !important;
        padding: 12px 16px !important;
    }
    div[data-testid="stExpander"] summary:hover {
        color: #A3E635 !important;
    }

    /* Selectboxes / Dropdowns & Text Inputs */
    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div {
        background-color: #131A17 !important;
        border: 1px solid #243830 !important;
        border-radius: 10px !important;
        color: #F4F7F5 !important;
        transition: border-color 0.2s ease, box-shadow 0.2s ease;
    }
    div[data-baseweb="select"] > div:hover,
    div[data-baseweb="input"] > div:hover,
    div[data-baseweb="select"] > div:focus-within,
    div[data-baseweb="input"] > div:focus-within {
        border-color: #A3E635 !important;
        box-shadow: 0 0 0 1px rgba(163, 230, 53, 0.35) !important;
    }

    /* Slider */
    div[data-testid="stSlider"] [data-baseweb="slider"] > div > div > div {
        background-color: #A3E635 !important;
    }
    div[data-testid="stSlider"] [role="slider"] {
        background-color: #A3E635 !important;
        border: 2px solid #0B0F0E !important;
        box-shadow: 0 0 10px rgba(163, 230, 53, 0.6) !important;
    }

    /* Tabs */
    button[data-baseweb="tab"] {
        color: #8C9A94 !important;
        font-weight: 600 !important;
        transition: color 0.18s ease !important;
    }
    button[data-baseweb="tab"]:hover {
        color: #F4F7F5 !important;
    }
    button[data-baseweb="tab"][aria-selected="true"] {
        color: #A3E635 !important;
    }
    div[data-baseweb="tab-highlight"] {
        background-color: #A3E635 !important;
    }

    /* Plotly Charts */
    div[data-testid="stPlotlyChart"] {
        border: 1px solid #1F2E28;
        border-radius: 12px;
        overflow: hidden;
        transition: transform 0.22s ease, border-color 0.22s ease, box-shadow 0.22s ease;
    }
    div[data-testid="stPlotlyChart"]:hover {
        transform: translateY(-4px);
        border-color: rgba(163, 230, 53, 0.45);
        box-shadow: 0 12px 26px rgba(0, 0, 0, 0.5);
    }

    /* Download Button */
    div[data-testid="stDownloadButton"] button {
        background: linear-gradient(90deg, #A3E635, #10B981) !important;
        color: #0B0F0E !important;
        font-weight: 700 !important;
        border: none !important;
        border-radius: 10px !important;
        transition: transform 0.18s ease, opacity 0.18s ease !important;
    }
    div[data-testid="stDownloadButton"] button:hover {
        transform: translateY(-2px) !important;
        opacity: 0.92 !important;
    }
    </style>
""",
    unsafe_allow_html=True,
)

# ── Email + Password Login Gate ────────────────────────────────────────────────
if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
    st.session_state.user_email = None

if not st.session_state.authenticated:
    st.markdown(
        """
        <style>
        /* Hide sidebar on login screen */
        section[data-testid="stSidebar"] { display: none !important; }

        /* Full-screen ambient radial glow */
        .stApp {
            background:
                radial-gradient(circle at 18% 22%, rgba(163, 230, 53, 0.13), transparent 44%),
                radial-gradient(circle at 82% 78%, rgba(16, 185, 129, 0.11), transparent 42%),
                #0B0F0E !important;
        }
        .block-container {
            padding-top: 9vh !important;
            padding-bottom: 4vh !important;
            max-width: 1120px !important;
        }
        .hero-badge {
            display: inline-block;
            background: rgba(163, 230, 53, 0.12);
            color: #A3E635;
            border: 1px solid rgba(163, 230, 53, 0.35);
            border-radius: 999px;
            padding: 5px 14px;
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.1em;
            margin-bottom: 20px;
        }
        .hero-title {
            font-size: 3.3rem;
            font-weight: 800;
            color: #F4F7F5;
            line-height: 1.08;
            letter-spacing: -0.03em;
            margin-bottom: 16px;
        }
        .hero-desc {
            font-size: 1.02rem;
            color: #8C9A94;
            line-height: 1.65;
            margin-bottom: 28px;
            max-width: 450px;
        }
        .hero-stats {
            display: flex;
            gap: 32px;
            margin-top: 28px;
            padding-top: 24px;
            border-top: 1px solid #1F2E28;
        }
        .stat-num {
            font-size: 1.7rem;
            font-weight: 800;
            color: #A3E635;
            line-height: 1.1;
        }
        .stat-lbl {
            font-size: 0.75rem;
            color: #8C9A94;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            margin-top: 4px;
        }
        .auth-card {
            background: rgba(19, 26, 23, 0.90);
            border: 1px solid #243830;
            border-top: 3px solid #A3E635;
            border-radius: 16px;
            padding: 24px 24px 20px 24px;
            box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55);
            margin-bottom: 10px;
        }
        div[data-testid="stButton"] button,
        div[data-testid="stFormSubmitButton"] button {
            background: linear-gradient(90deg, #A3E635, #10B981) !important;
            color: #0B0F0E !important;
            font-weight: 800 !important;
            font-size: 0.95rem !important;
            border: none !important;
            border-radius: 10px !important;
            padding: 0.72rem 1rem !important;
            margin-top: 8px !important;
            transition: transform 0.15s ease, opacity 0.15s ease !important;
        }
        div[data-testid="stButton"] button:hover,
        div[data-testid="stFormSubmitButton"] button:hover {
            opacity: 0.92 !important;
            transform: translateY(-2px) !important;
        }
        .match-pill {
            display: inline-block;
            font-size: 0.76rem;
            font-weight: 600;
            margin-top: -6px;
            margin-bottom: 10px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    left_col, spacer, right_col = st.columns([1.3, 0.15, 1.0])

    with left_col:
        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown(
            """
            <div class="hero-badge">● SIGN IN TO VIEW CONSOLE</div>
            <div class="hero-title">Volt<span style="color:#A3E635;">Sage</span></div>
            <div class="hero-desc">
                Real-time EV fleet diagnostics, battery State of Health forecasting,
                thermal stress analysis, and predictive warranty risk monitoring—all
                in one dark-mode command console.
            </div>
            <div class="hero-stats">
                <div>
                    <div class="stat-num">100</div>
                    <div class="stat-lbl">Battery Packs</div>
                </div>
                <div>
                    <div class="stat-num">4</div>
                    <div class="stat-lbl">Climate Zones</div>
                </div>
                <div>
                    <div class="stat-num">15</div>
                    <div class="stat-lbl">Live Datasets</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with right_col:
        tab_signin, tab_register = st.tabs(["Sign In", "Create Account"])

        with tab_signin:
            st.markdown(
                """
                <div class="auth-card" style="padding-bottom:14px;">
                    <div style="font-size:1.25rem; font-weight:700; color:#F4F7F5;">Welcome back</div>
                    <div style="font-size:0.82rem; color:#8C9A94; margin-top:2px;">Sign in with your email and password</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            login_email = st.text_input(
                "Email Address", placeholder="you@company.com", key="login_email"
            )
            login_password = st.text_input(
                "Password",
                type="password",
                placeholder="Enter your password",
                key="login_pwd",
            )
            if st.button("Sign In to Console →", use_container_width=True, key="btn_login"):
                if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+\$", login_email.strip()):
                    show_alert("Please enter a valid email address.", "error")
                else:
                    ok, msg = verify_user(login_email, login_password)
                    if ok:
                        show_alert(msg, "success")
                        st.session_state.authenticated = True
                        st.session_state.user_email = login_email.strip().lower()
                        st.rerun()
                    else:
                        show_alert(msg, "error")

        with tab_register:
            st.markdown(
                """
                <div class="auth-card" style="padding-bottom:14px;">
                    <div style="font-size:1.25rem; font-weight:700; color:#F4F7F5;">Create Account</div>
                    <div style="font-size:0.82rem; color:#8C9A94; margin-top:2px;">Create your account to access the VoltSage console</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            reg_email = st.text_input(
                "Email Address", placeholder="you@company.com", key="reg_email"
            )
            reg_password = st.text_input(
                "Create Password",
                type="password",
                placeholder="Min. 8 chars, A-Z, a-z, 0-9",
                key="reg_pwd",
            )
            reg_confirm = st.text_input(
                "Confirm Password",
                type="password",
                placeholder="Re-enter password",
                key="reg_confirm",
            )

            # Live password strength & match indicator
            if reg_confirm:
                pwd_ok, pwd_msg = validate_password_strength(reg_password)
                if reg_password == reg_confirm and pwd_ok:
                    st.markdown(
                        '<div class="match-pill" style="color:#A3E635;">✓ Strong password & matches</div>',
                        unsafe_allow_html=True,
                    )
                elif reg_password == reg_confirm and not pwd_ok:
                    st.markdown(
                        f'<div class="match-pill" style="color:#F59E0B;">! {html.escape(pwd_msg)}</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        '<div class="match-pill" style="color:#F59E0B;">✕ Passwords do not match</div>',
                        unsafe_allow_html=True,
                    )

            if st.button("Save & Create Account", use_container_width=True, key="btn_reg"):
                if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+\$", reg_email.strip()):
                    show_alert("Please enter a valid email address.", "error")
                elif reg_password != reg_confirm:
                    show_alert("Passwords do not match.", "error")
                else:
                    ok, msg = register_user(reg_email, reg_password)
                    show_alert(msg, "success" if ok else "error")

        st.markdown(
            "<div style='text-align:center; font-size:0.74rem; color:#6B7C75; margin-top:14px;'>"
            "PBKDF2-SHA256 salted hashing · Brute-force lockout active"
            "</div>",
            unsafe_allow_html=True,
        )
    st.stop()


# ── Data Loader (auto-refreshes every 1 hour) ──────────────────────────────────
@st.cache_data(ttl=3600)
def load_csv(filename: str) -> pd.DataFrame:
    path = DATA_DIR / filename
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def style_fig(fig, title: str, height: int = 360):
    fig.update_layout(
        title=dict(text=title, font=dict(color="#F4F7F5", size=15, weight="bold")),
        paper_bgcolor="#131A17",
        plot_bgcolor="#131A17",
        font=dict(color="#8C9A94", size=11),
        height=height,
        margin=dict(l=25, r=25, t=55, b=25),
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            font=dict(color="#F4F7F5"),
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
        ),
    )
    fig.update_xaxes(
        gridcolor="#1F2E28", zerolinecolor="#1F2E28", tickfont=dict(color="#8C9A94")
    )
    fig.update_yaxes(
        gridcolor="#1F2E28", zerolinecolor="#1F2E28", tickfont=dict(color="#8C9A94")
    )
    return fig


# ── Sidebar Navigation ─────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown(
        """
        <div class="brand-box">
            <div class="brand-title">Volt<span style="color:#A3E635;">Sage</span></div>
            <div class="brand-sub">EV Fleet & Battery Intelligence</div>
            <span class="live-pill">● AUTO-REFRESH 1H</span>
        </div>
    """,
        unsafe_allow_html=True,
    )

    st.caption("NAVIGATION")
    nav_options = [
        "Executive Overview",
        "Charging & Energy",
        "Thermal & Climate Impact",
        "Warranty & Risk",
        "Data Explorer",
    ]
    if st.session_state.user_email in ADMIN_EMAILS:
        nav_options.append("Access Log")

    page = st.radio(
        "Dashboard View",
        nav_options,
        index=0,
        label_visibility="collapsed",
    )

    if st.button("↻ Refresh Data", use_container_width=True, key="sb_refresh"):
        st.cache_data.clear()
        st.rerun()

    _kpi_sb = load_csv("executive_kpis.csv")
    _risk_sb = load_csv("risk_quartiles.csv")
    _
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
    /* Keep header and sidebar toggle button (>>) visible & clickable */
    header[data-testid="stHeader"] {
        background: transparent !important;
        pointer-events: auto !important;
    }
    [data-testid="collapsedControl"] {
        display: flex !important;
        visibility: visible !important;
        opacity: 1 !important;
        color: #A3E635 !important;
    }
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
                email_clean = (login_email or "").strip().lower()
                if "@" not in email_clean or "." not in email_clean.split("@")[-1]:
                    show_alert("Please enter a valid email address.", "error")
                else:
                    ok, msg = verify_user(email_clean, login_password)
                    if ok:
                        show_alert(msg, "success")
                        st.session_state.authenticated = True
                        st.session_state.user_email = email_clean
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
                email_clean = (reg_email or "").strip().lower()
                if "@" not in email_clean or "." not in email_clean.split("@")[-1]:
                    show_alert("Please enter a valid email address.", "error")
                elif reg_password != reg_confirm:
                    show_alert("Passwords do not match.", "error")
                else:
                    ok, msg = register_user(email_clean, reg_password)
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
    _csv_count = len(list(DATA_DIR.glob("*.csv"))) if DATA_DIR.exists() else 0

    if not _kpi_sb.empty:
        _soh = float(_kpi_sb.iloc[0]["fleet_avg_soh_pct"])
        _packs = int(_kpi_sb.iloc[0]["total_battery_packs"])
        _kwh = float(_kpi_sb.iloc[0]["total_energy_delivered_kwh"])
        _q1 = (
            int(_risk_sb[_risk_sb["risk_quartile"] == 1]["pack_count"].iloc[0])
            if not _risk_sb.empty
            else 0
        )

        st.markdown(
            f"""
            <div class="health-card">
                <div class="health-label">Fleet Avg SoH · {_packs} Packs</div>
                <div class="health-value">{_soh:.1f}% <span style="font-size:0.75rem; color:#8C9A94; font-weight:400;">Optimal</span></div>
                <div class="progress-track">
                    <div class="progress-fill" style="width:{min(_soh, 100)}%;"></div>
                </div>
            </div>
        """,
            unsafe_allow_html=True,
        )

        st.caption("FLEET SNAPSHOT")
        st.markdown(
            f"""
            <div class="health-card" style="margin-top:4px;">
                <div style="display:flex; justify-content:space-between; margin-bottom:8px;">
                    <span style="color:#8C9A94; font-size:0.78rem;">Energy Delivered</span>
                    <span style="color:#F4F7F5; font-size:0.8rem; font-weight:700;">{_kwh/1000:.1f} MWh</span>
                </div>
                <div style="display:flex; justify-content:space-between; margin-bottom:8px;">
                    <span style="color:#8C9A94; font-size:0.78rem;">Q1 Critical Packs</span>
                    <span style="color:#F59E0B; font-size:0.8rem; font-weight:700;">{_q1}</span>
                </div>
                <div style="display:flex; justify-content:space-between;">
                    <span style="color:#8C9A94; font-size:0.78rem;">Active Datasets</span>
                    <span style="color:#A3E635; font-size:0.8rem; font-weight:700;">{_csv_count} CSVs</span>
                </div>
            </div>
        """,
            unsafe_allow_html=True,
        )

    # Sidebar User Profile Card (escaped)
    _email_raw = st.session_state.user_email or "user@voltsage.io"
    _email_safe = html.escape(_email_raw)
    _initial = html.escape(_email_raw[0].upper())
    _role_label = "● Admin Access" if _email_raw in ADMIN_EMAILS else "● Member Access"
    st.caption("ACCOUNT")
    st.markdown(
        f"""
        <div class="user-card">
            <div class="user-avatar">{_initial}</div>
            <div class="user-meta">
                <div class="user-email" title="{_email_safe}">{_email_safe}</div>
                <div class="user-role">{_role_label}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Sign Out", use_container_width=True, key="sb_signout"):
        st.session_state.authenticated = False
        st.session_state.user_email = None
        st.rerun()

    st.divider()
    st.markdown(
        '<div style="color:#6B7C75; font-size:0.72rem; line-height:1.5;">'
        "<strong>VoltSage Console v1.0</strong><br>"
        "Source: Local Telemetry Store<br>"
        "Status: Connected"
        "</div>",
        unsafe_allow_html=True,
    )

# ── Page 1: Executive Overview ─────────────────────────────────────────────────
if page == "Executive Overview":
    st.title("VoltSage — Executive Overview")
    st.markdown(
        '<p class="subtitle">Fleet composition, State of Health (SoH) trends, and manufacturing plant quality</p>',
        unsafe_allow_html=True,
    )

    kpis = load_csv("executive_kpis.csv")
    if not kpis.empty:
        row = kpis.iloc[0]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Battery Packs", f"{int(row['total_battery_packs']):,}")
        c2.metric("Total Vehicles", f"{int(row['total_vehicles']):,}")
        c3.metric("Avg SoH", f"{row['fleet_avg_soh_pct']:.2f}%")
        c4.metric("Energy Delivered", f"{row['total_energy_delivered_kwh']:,.0f} kWh")
    else:
        st.error("Could not find `dashboard/data/executive_kpis.csv`.")

    st.markdown("<br>", unsafe_allow_html=True)

    col1, col2 = st.columns(2)
    with col1:
        df_chem = load_csv("soh_by_chemistry.csv")
        if not df_chem.empty:
            df_chem = df_chem.sort_values(by="avg_soh_pct", ascending=False)
            fig = px.bar(
                df_chem,
                x="chemistry",
                y="avg_soh_pct",
                text="avg_soh_pct",
                labels={
                    "chemistry": "Battery Chemistry",
                    "avg_soh_pct": "Avg SoH (%)",
                },
                color_discrete_sequence=["#A3E635"],
            )
            fig.update_traces(
                texttemplate="%{text:.1f}%",
                textposition="outside",
                marker_line_color="#131A17",
                marker_line_width=1.5,
            )
            fig.update_yaxes(range=[0, 105])
            st.plotly_chart(
                style_fig(fig, "Avg State of Health (SoH) by Chemistry"),
                use_container_width=True,
            )

    with col2:
        df_cycles = load_csv("soh_by_cycle_bucket.csv")
        if not df_cycles.empty:
            fig = px.line(
                df_cycles,
                x="cycle_bucket",
                y="avg_soh_pct",
                markers=True,
                labels={"cycle_bucket": "Cycle Range", "avg_soh_pct": "Avg SoH (%)"},
                color_discrete_sequence=["#F59E0B"],
            )
            fig.update_traces(line_width=3, marker_size=8)
            fig.update_yaxes(range=[60, 100])
            st.plotly_chart(
                style_fig(fig, "SoH Degradation by Cycle Bucket"),
                use_container_width=True,
            )

    col3, col4 = st.columns(2)
    with col3:
        df_fleet = load_csv("fleet_overview.csv")
        if not df_fleet.empty:
            fig = px.pie(
                df_fleet,
                names="model_name",
                values="total_vehicles",
                hole=0.55,
                color_discrete_sequence=[
                    "#A3E635",
                    "#F59E0B",
                    "#10B981",
                    "#14B8A6",
                    "#84CC16",
                ],
            )
            fig.update_traces(textposition="inside", textinfo="percent+label")
            st.plotly_chart(
                style_fig(fig, "Fleet Vehicle Composition"), use_container_width=True
            )

    with col4:
        df_plant = load_csv("plant_quality.csv")
        if not df_plant.empty:
            df_plant = df_plant.sort_values(by="avg_soh_pct", ascending=False)
            fig = px.bar(
                df_plant,
                x="manufacturing_plant",
                y="avg_soh_pct",
                text="avg_soh_pct",
                labels={
                    "manufacturing_plant": "Manufacturing Plant",
                    "avg_soh_pct": "Avg SoH (%)",
                },
                color_discrete_sequence=["#10B981"],
            )
            fig.update_traces(
                texttemplate="%{text:.1f}%",
                textposition="outside",
                marker_line_color="#131A17",
                marker_line_width=1.5,
            )
            fig.update_yaxes(range=[0, 105])
            st.plotly_chart(
                style_fig(fig, "Manufacturing Plant Quality (Avg SoH)"),
                use_container_width=True,
            )

# ── Page 2: Charging & Energy ──────────────────────────────────────────────────
elif page == "Charging & Energy":
    st.title("Charging & Energy Analytics")
    st.markdown(
        '<p class="subtitle">Tradeoff between charging power, session duration, and peak battery temperature</p>',
        unsafe_allow_html=True,
    )

    df_chg = load_csv("charging_by_type.csv")
    if not df_chg.empty:
        st.markdown(
            '<div class="insight-box"><strong>Key Insight:</strong> DC Fast Charging accounts for <strong>30%</strong> of sessions at <strong>120 kW</strong> avg power, pushing peak battery temperature to <strong>42.5°C</strong>—roughly <strong>14.5°C hotter</strong> than AC Level 2 charging.</div>',
            unsafe_allow_html=True,
        )

        fig_bubble = px.scatter(
            df_chg,
            x="avg_power_kw",
            y="avg_max_battery_temp_c",
            size="total_sessions",
            color="charger_type",
            text="charger_type",
            size_max=70,
            labels={
                "avg_power_kw": "Average Power (kW)",
                "avg_max_battery_temp_c": "Avg Max Battery Temp (°C)",
                "charger_type": "Charger Type",
                "total_sessions": "Sessions",
            },
            color_discrete_sequence=["#A3E635", "#F59E0B", "#10B981"],
        )
        fig_bubble.update_traces(
            textposition="top center", textfont=dict(color="#F4F7F5", size=12)
        )
        fig_bubble.update_yaxes(range=[20, 50])
        fig_bubble.update_xaxes(range=[0, 145])
        st.plotly_chart(
            style_fig(
                fig_bubble,
                "Thermal Tradeoff: Charging Power vs. Peak Battery Temperature (Bubble Size = Sessions)",
                height=390,
            ),
            use_container_width=True,
        )

        left, right = st.columns([1, 2])
        with left:
            fig_pie = px.pie(
                df_chg,
                names="charger_type",
                values="share_pct",
                hole=0.62,
                color_discrete_sequence=["#A3E635", "#F59E0B", "#10B981"],
            )
            fig_pie.update_traces(textposition="inside", textinfo="percent+label")
            st.plotly_chart(
                style_fig(fig_pie, "Session Share", height=320),
                use_container_width=True,
            )

        with right:
            df_dur = df_chg.sort_values(by="avg_duration_mins", ascending=True)
            fig_h = px.bar(
                df_dur,
                y="charger_type",
                x="avg_duration_mins",
                orientation="h",
                text="avg_duration_mins",
                color="charger_type",
                labels={
                    "charger_type": "",
                    "avg_duration_mins": "Average Session Duration (Minutes)",
                },
                color_discrete_sequence=["#F59E0B", "#10B981", "#A3E635"],
            )
            fig_h.update_traces(texttemplate="%{text:.0f} mins", textposition="outside")
            fig_h.update_xaxes(range=[0, 185])
            fig_h.update_layout(showlegend=False)
            st.plotly_chart(
                style_fig(
                    fig_h, "Session Duration Comparison by Charger Type", height=320
                ),
                use_container_width=True,
            )

        with st.expander("View Underlying Charging Data"):
            st.dataframe(df_chg, use_container_width=True)
    else:
        st.warning("Could not find `dashboard/data/charging_by_type.csv`.")

# ── Page 3: Thermal & Climate Impact ───────────────────────────────────────────
elif page == "Thermal & Climate Impact":
    st.title("Thermal & Climate Impact")
    st.markdown(
        '<p class="subtitle">Regional ambient heat exposure, thermal rise during sessions, and battery health degradation</p>',
        unsafe_allow_html=True,
    )

    df_soh_c = load_csv("soh_by_climate.csv")
    df_thm_c = load_csv("thermal_by_climate.csv")

    if not df_thm_c.empty:
        fig_grp = go.Figure()
        fig_grp.add_trace(
            go.Bar(
                name="Avg Ambient Temp (°C)",
                x=df_thm_c["climate_zone"],
                y=df_thm_c["avg_ambient_temp_c"],
                marker_color="#10B981",
                text=df_thm_c["avg_ambient_temp_c"].round(1),
                textposition="outside",
            )
        )
        fig_grp.add_trace(
            go.Bar(
                name="Avg Max Battery Temp (°C)",
                x=df_thm_c["climate_zone"],
                y=df_thm_c["avg_max_battery_temp_c"],
                marker_color="#A3E635",
                text=df_thm_c["avg_max_battery_temp_c"].round(1),
                textposition="outside",
            )
        )
        fig_grp.add_trace(
            go.Bar(
                name="Peak Battery Temp (°C)",
                x=df_thm_c["climate_zone"],
                y=df_thm_c["peak_battery_temp_c"],
                marker_color="#F59E0B",
                text=df_thm_c["peak_battery_temp_c"].round(1),
                textposition="outside",
            )
        )
        fig_grp.update_layout(barmode="group")
        fig_grp.update_yaxes(range=[0, 52], title="Temperature (°C)")
        st.plotly_chart(
            style_fig(
                fig_grp, "Temperature Profile Across Climate Zones", height=380
            ),
            use_container_width=True,
        )

    if not df_soh_c.empty:
        col_l, col_r = st.columns([1.2, 1])
        with col_l:
            fig_sc = px.scatter(
                df_soh_c,
                x="avg_resistance_mohm",
                y="avg_cell_delta_mv",
                size="vehicles_in_zone",
                color="avg_soh_pct",
                text="climate_zone",
                color_continuous_scale=["#F59E0B", "#A3E635", "#10B981"],
                labels={
                    "avg_resistance_mohm": "Avg Resistance (mΩ)",
                    "avg_cell_delta_mv": "Avg Cell Delta (mV)",
                    "avg_soh_pct": "Avg SoH (%)",
                },
            )
            fig_sc.update_traces(
                textposition="top center", textfont=dict(color="#F4F7F5")
            )
            st.plotly_chart(
                style_fig(
                    fig_sc,
                    "Cell Imbalance vs. Internal Resistance by Zone",
                    height=340,
                ),
                use_container_width=True,
            )

        with col_r:
            st.subheader("Climate Zone Health Summary")
            st.dataframe(
                df_soh_c[
                    [
                        "climate_zone",
                        "vehicles_in_zone",
                        "avg_soh_pct",
                        "avg_resistance_mohm",
                        "avg_cell_delta_mv",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )

# ── Page 4: Warranty & Risk ────────────────────────────────────────────────────
elif page == "Warranty & Risk":
    st.title("Warranty & Risk Monitoring")
    st.markdown(
        '<p class="subtitle">Triage console for at-risk battery packs, composite risk scores, and warranty claims</p>',
        unsafe_allow_html=True,
    )

    df_q = load_csv("risk_quartiles.csv")
    df_top = load_csv("top_risk_vehicles.csv")

    if not df_q.empty:
        st.caption("FLEET RISK QUARTILE BREAKDOWN")
        q_cols = st.columns(4)
        q_colors = ["#EF4444", "#F59E0B", "#A3E635", "#10B981"]
        q_labels = ["Q1 · CRITICAL", "Q2 · ELEVATED", "Q3 · MODERATE", "Q4 · HEALTHY"]
        for i, (_, r) in enumerate(df_q.sort_values("risk_quartile").iterrows()):
            if i < 4:
                with q_cols[i]:
                    st.markdown(
                        f"""
                        <div class="quartile-card" style="border-top: 3px solid {q_colors[i]};">
                            <div style="font-size:0.72rem; color:{q_colors[i]}; font-weight:700; letter-spacing:0.06em;">{q_labels[i]}</div>
                            <div style="font-size:1.7rem; font-weight:800; color:#F4F7F5; margin:4px 0;">{int(r['pack_count'])} <span style="font-size:0.85rem; color:#8C9A94; font-weight:400;">packs</span></div>
                            <div style="font-size:0.8rem; color:#CBD5E1;">Avg SoH: <strong>{r['avg_soh_pct']:.1f}%</strong> · {r['avg_resistance_mohm']:.1f} mΩ</div>
                        </div>
                    """,
                        unsafe_allow_html=True,
                    )

    st.markdown("<br>", unsafe_allow_html=True)

    if not df_top.empty:
        f1, f2 = st.columns([1, 2])
        with f1:
            zones = ["All Zones"] + sorted(df_top["climate_zone"].unique().tolist())
            sel_zone = st.selectbox("Filter Watchlist by Climate Zone", zones)
        with f2:
            min_score = st.slider(
                "Minimum Composite Risk Score",
                int(df_top["composite_risk_score"].min()),
                int(df_top["composite_risk_score"].max()),
                int(df_top["composite_risk_score"].min()),
            )

        filtered = df_top[df_top["composite_risk_score"] >= min_score]
        if sel_zone != "All Zones":
            filtered = filtered[filtered["climate_zone"] == sel_zone]

        r_left, r_right = st.columns([1, 1.6])
        with r_left:
            df_bar = filtered.sort_values(by="composite_risk_score", ascending=True)
            fig_r = px.bar(
                df_bar,
                y="serial_number",
                x="composite_risk_score",
                orientation="h",
                color="composite_risk_score",
                color_continuous_scale=["#F59E0B", "#EF4444"],
                text="composite_risk_score",
                labels={
                    "serial_number": "Pack Serial",
                    "composite_risk_score": "Risk Score",
                },
            )
            fig_r.update_traces(textposition="outside")
            fig_r.update_layout(coloraxis_showscale=False)
            fig_r.update_xaxes(range=[0, 100])
            st.plotly_chart(
                style_fig(fig_r, "Top Risk Packs by Composite Score", height=400),
                use_container_width=True,
            )

        with r_right:
            st.subheader(f"Active Watchlist ({len(filtered)} Vehicles)")
            st.dataframe(
                filtered[
                    [
                        "serial_number",
                        "model_code",
                        "climate_zone",
                        "soh_pct",
                        "dc_fast_pct",
                        "warranty_claims",
                        "composite_risk_score",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
                height=360,
            )

# ── Page 5: Data Explorer ──────────────────────────────────────────────────────
elif page == "Data Explorer":
    st.title("Data Explorer")
    st.markdown(
        '<p class="subtitle">Interactive workspace to filter, profile, visualize, and export VoltSage datasets</p>',
        unsafe_allow_html=True,
    )

    csv_files = (
        sorted([f.name for f in DATA_DIR.glob("*.csv")]) if DATA_DIR.exists() else []
    )
    if csv_files:
        top_l, top_r = st.columns([2, 1.5])
        with top_l:
            selected = st.selectbox("Select Dataset", csv_files)
        df_sel = load_csv(selected)
        with top_r:
            search_query = st.text_input(
                "Search across rows",
                placeholder="Type a keyword, zone, model, or VIN...",
            )

        df_view = df_sel.copy()
        if search_query.strip():
            mask = (
                df_view.astype(str)
                .apply(
                    lambda col: col.str.contains(
                        search_query.strip(), case=False, na=False
                    )
                )
                .any(axis=1)
            )
            df_view = df_view[mask]

        num_cols = df_sel.select_dtypes(include="number").columns.tolist()
        missing_count = int(df_sel.isna().sum().sum())
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Rows Shown", f"{len(df_view):,}")
        c2.metric("Columns", f"{len(df_sel.columns):,}")
        c3.metric("Numeric Fields", f"{len(num_cols):,}")
        c4.metric("Missing Values", f"{missing_count:,}")

        st.markdown("<br>", unsafe_allow_html=True)

        tab_data, tab_viz, tab_schema = st.tabs(
            ["Data Grid", "Quick Visual", "Schema & Summary"]
        )

        with tab_data:
            cols_to_show = st.multiselect(
                "Visible Columns",
                options=df_sel.columns.tolist(),
                default=df_sel.columns.tolist(),
            )
            st.dataframe(
                df_view[cols_to_show] if cols_to_show else df_view,
                use_container_width=True,
                height=380,
            )

            d_l, d_r = st.columns([1, 4])
            with d_l:
                st.download_button(
                    label="Export Filtered CSV",
                    data=(df_view[cols_to_show] if cols_to_show else df_view)
                    .to_csv(index=False)
                    .encode("utf-8"),
                    file_name=f"filtered_{selected}",
                    mime="text/csv",
                )
            with d_r:
                st.caption(
                    f"Showing {len(df_view):,} of {len(df_sel):,} total rows from `{selected}`"
                )

        with tab_viz:
            if len(num_cols) >= 1 and len(df_view) >= 1:
                v1, v2, v3 = st.columns(3)
                with v1:
                    x_axis = st.selectbox(
                        "X-Axis", df_view.columns.tolist(), index=0
                    )
                with v2:
                    y_axis = st.selectbox("Y-Axis (Numeric)", num_cols, index=0)
                with v3:
                    chart_type = st.selectbox("Chart Type", ["Bar", "Line", "Scatter"])

                if chart_type == "Bar":
                    fig_q = px.bar(
                        df_view, x=x_axis, y=y_axis, color_discrete_sequence=["#A3E635"]
                    )
                elif chart_type == "Line":
                    fig_q = px.line(
                        df_view,
                        x=x_axis,
                        y=y_axis,
                        markers=True,
                        color_discrete_sequence=["#F59E0B"],
                    )
                else:
                    fig_q = px.scatter(
                        df_view, x=x_axis, y=y_axis, color_discrete_sequence=["#10B981"]
                    )

                st.plotly_chart(
                    style_fig(fig_q, f"{y_axis} vs. {x_axis}", height=380),
                    use_container_width=True,
                )
            else:
                st.info("No numeric columns available to plot in this dataset.")

        with tab_schema:
            s_left, s_right = st.columns([1, 1.5])
            with s_left:
                st.subheader("Column Schema")
                schema_df = pd.DataFrame(
                    {
                        "Column": df_sel.columns,
                        "Type": df_sel.dtypes.astype(str).values,
                        "Non-Null": df_sel.notna().sum().values,
                        "Nulls": df_sel.isna().sum().values,
                    }
                )
                st.dataframe(schema_df, use_container_width=True, hide_index=True)
            with s_right:
                st.subheader("Statistical Summary")
                if num_cols:
                    st.dataframe(
                        df_sel[num_cols].describe().round(2), use_container_width=True
                    )
                else:
                    st.info("No numeric columns found for summary statistics.")
    else:
        st.warning("No CSV files found in `dashboard/data/`.")

# ── Page 6: Admin-Only Access Log ──────────────────────────────────────────────
elif page == "Access Log" and st.session_state.user_email in ADMIN_EMAILS:
    st.title("Visitor & Access Log")
    st.markdown(
        '<p class="subtitle">Registered users and recent login activity (visible to admin only)</p>',
        unsafe_allow_html=True,
    )
    with sqlite3.connect(DB_PATH) as conn:
        df_users = pd.read_sql_query(
            "SELECT email, created_at FROM users ORDER BY created_at DESC", conn
        )
        df_logs = pd.read_sql_query(
            "SELECT timestamp, email, event FROM access_logs ORDER BY id DESC LIMIT 100",
            conn,
        )

    c1, c2 = st.columns(2)
    c1.metric("Registered Users", f"{len(df_users):,}")
    c2.metric("Recent Events", f"{len(df_logs):,}")

    st.subheader("Registered Accounts")
    st.dataframe(df_users, use_container_width=True, hide_index=True)

    st.subheader("Login & Signup Activity")
    st.dataframe(df_logs, use_container_width=True, hide_index=True)
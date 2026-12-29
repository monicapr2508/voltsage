import streamlit as st
import pandas as pd
import plotly.express as px
from pathlib import Path

st.set_page_config(
    page_title="VoltSage — EV Fleet & Battery Health",
    page_icon="⚡",
    layout="wide",
)

st.markdown("""
    <style>
    .stApp { background-color: #0F172A; }
    div[data-testid="stMetric"] {
        background-color: #1E293B;
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 16px;
    }
    div[data-testid="stMetricValue"] { color: #38BDF8; }
    div[data-testid="stMetricLabel"] { color: #94A3B8; }
    </style>
""", unsafe_allow_html=True)

DATA_DIR = Path("dashboard/data")

@st.cache_data
def load_csv(filename: str) -> pd.DataFrame:
    return pd.read_csv(DATA_DIR / filename)

st.title("⚡ VoltSage — EV Fleet & Battery Health Analytics")
st.caption("Executive overview of fleet composition, State of Health (SoH), and manufacturing quality")

try:
    kpis = load_csv("executive_kpis.csv")
    row = kpis.iloc[0]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Battery Packs", f"{int(row['total_battery_packs']):,}")
    c2.metric("Total Vehicles", f"{int(row['total_vehicles']):,}")
    c3.metric("Avg SoH (%)", f"{row['fleet_avg_soh_pct']:.2f}%")
    c4.metric("Energy Delivered (kWh)", f"{row['total_energy_delivered_kwh']:,.0f}")

except Exception as e:
    st.error(f"Could not load executive_kpis.csv: {e}")
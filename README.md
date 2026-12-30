# VoltSage

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Streamlit-A3E635?style=for-the-badge&logo=streamlit&logoColor=0B0F0E)](https://voltsage-ev.streamlit.app/)

I built **VoltSage** to track how EV batteries hold up in the real world—specifically looking at State of Health (SoH), charging stress, climate wear, and warranty risk. Under the hood, it pairs a PostgreSQL database and Python scripts with a dark-mode Streamlit dashboard secured by custom SQLite authentication.

You can try the live app here: **[voltsage-ev.streamlit.app](https://voltsage-ev.streamlit.app/)**

## What's Inside

The dashboard covers **100 EV battery packs** across **4 climate zones** (`cold`, `temperate`, `arid_hot`, and `tropical_hot`), powered by **15 telemetry CSV datasets**.

- **Executive Overview** – High-level fleet health, average SoH, energy delivered, chemistry breakdowns, cycle buckets, and manufacturing plant comparisons.
- **Charging & Energy** – How charging power affects peak battery temperature, plus session shares and duration across charger types.
- **Thermal & Climate Impact** – Ambient vs. peak battery temperatures by zone, cell imbalance vs. internal resistance, and zone-level health summaries.
- **Warranty & Risk** – Quartile triage (`Q1 Critical` to `Q4 Healthy`) and a filterable watchlist ranked by composite risk score.
- **Data Explorer** – A quick way to search, filter, chart, and download any of the 15 datasets directly in the browser.
- **Access Log (Admin)** – An audit trail of login activity stored in SQLite, only visible to admin accounts.

## Security Notes

Instead of leaving the dashboard wide open or using a hardcoded password, I wired up a lightweight auth system in SQLite:
- Per-user salted password hashing with `PBKDF2-HMAC-SHA256`
- Constant-time hash checks via `hmac.compare_digest`
- Brute-force lockout after repeated failed login attempts
- Admin-only access control for the Access Log tab

*Note: On Streamlit Community Cloud, local SQLite storage resets whenever the app sleeps or restarts, so accounts created on the live demo only persist while the container is active.*

## Project Structure

```text
voltsage/
├── .streamlit/             # Theme and app config
├── dashboard/data/         # 15 processed telemetry CSVs
├── database/               # PostgreSQL schema, constraints, and seed scripts
├── python/                 # Data generation & helper scripts
├── queries/                # Analytical SQL queries
├── app.py                  # Main Streamlit app, charts, and auth
├── favicon.png             # Custom VoltSage icon
└── requirements.txt        # Python dependencies

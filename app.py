"""
Startup India Scraper — Streamlit Dashboard
============================================
Run with:  streamlit run app.py
"""

import json
import os
import threading

import streamlit as st

from scraper import StartupIndiaScraper
from data_manager import load_data, filter_data, unique_values

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Startup India Scraper",
    page_icon="🚀",
    layout="wide",
)

# ── Custom CSS for a premium dark look ────────────────────────────────────────
st.markdown(
    """
    <style>
    /* ---------- global ---------- */
    .block-container { padding-top: 1.5rem; }

    /* ---------- metric cards ---------- */
    div[data-testid="stMetric"] {
        background: linear-gradient(135deg, #1e1e2f 0%, #2d2d44 100%);
        border: 1px solid rgba(255,255,255,.08);
        border-radius: 12px;
        padding: 16px 20px;
        box-shadow: 0 4px 14px rgba(0,0,0,.35);
    }
    div[data-testid="stMetric"] label {
        color: #a0a0c0 !important;
        font-size: .85rem !important;
        text-transform: uppercase;
        letter-spacing: .06em;
    }
    div[data-testid="stMetric"] [data-testid="stMetricValue"] {
        color: #e0e0ff !important;
        font-weight: 700 !important;
    }

    /* ---------- sidebar ---------- */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #15152a 0%, #1a1a35 100%);
    }
    section[data-testid="stSidebar"] .stMarkdown h1,
    section[data-testid="stSidebar"] .stMarkdown h2,
    section[data-testid="stSidebar"] .stMarkdown h3 {
        color: #c0c0ff;
    }

    /* ---------- buttons ---------- */
    .stButton > button {
        border-radius: 8px;
        font-weight: 600;
        transition: transform .15s, box-shadow .15s;
    }
    .stButton > button:hover {
        transform: translateY(-1px);
        box-shadow: 0 6px 20px rgba(100,100,255,.25);
    }

    /* ---------- dataframe ---------- */
    .stDataFrame { border-radius: 10px; overflow: hidden; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ── Session-state defaults ────────────────────────────────────────────────────
_DEFAULTS = {
    "running": False,
    "stop_event": threading.Event(),
    "page_counter": [0],
    "total_counter": [0],
    "cooldown_ref": [3.0],
    "status_ref": ["Idle"],
    "thread": None,
}
for key, val in _DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = val


# ── Load cookie defaults from config.json ────────────────────────────────────
def _load_cookie_defaults() -> dict:
    if os.path.exists("config.json"):
        try:
            with open("config.json", "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"JSESSIONID": "", "_abck": "", "bm_sz": ""}


cookie_defaults = _load_cookie_defaults()

# ╔═══════════════════════════════════════════════════════════════════════════╗
# ║  SIDEBAR — Control Center                                               ║
# ╚═══════════════════════════════════════════════════════════════════════════╝
with st.sidebar:
    st.markdown("# 🚀 Control Center")
    st.divider()

    # ── Optional cookie inputs (collapsed by default) ─────────────────────
    with st.expander("🍪 Session Cookies (optional)"):
        st.caption("The API no longer requires cookies, but you can provide them if needed.")
        jsessionid = st.text_input(
            "JSESSIONID",
            value=cookie_defaults.get("JSESSIONID", ""),
            type="password",
        )
        abck = st.text_input(
            "_abck",
            value=cookie_defaults.get("_abck", ""),
            type="password",
        )
        bm_sz = st.text_input(
            "bm_sz",
            value=cookie_defaults.get("bm_sz", ""),
            type="password",
        )

    st.divider()

    # ── Cooldown slider ───────────────────────────────────────────────────────
    st.markdown("### ⏱️ Cooldown")
    cooldown = st.slider(
        "Seconds between pages",
        min_value=1.0,
        max_value=30.0,
        value=3.0,
        step=0.5,
    )
    # Propagate to the shared reference so the running thread picks it up
    st.session_state.cooldown_ref[0] = cooldown

    st.divider()

    # ── Start page ────────────────────────────────────────────────────────────
    start_page = st.number_input(
        "Start from page",
        min_value=0,
        value=0,
        step=1,
        help="0-indexed page number to start scraping from.",
    )

    st.divider()

    # ── Run / Stop ────────────────────────────────────────────────────────────
    st.markdown("### ▶️ Scraper Controls")
    col_start, col_stop = st.columns(2)

    with col_start:
        start_clicked = st.button(
            "▶ Start",
            disabled=st.session_state.running,
            use_container_width=True,
        )

    with col_stop:
        stop_clicked = st.button(
            "⏹ Stop",
            disabled=not st.session_state.running,
            use_container_width=True,
        )

    # ── Handle Start ──────────────────────────────────────────────────────────
    if start_clicked:
        # Build optional cookies dict (only include non-empty values)
        cookies = {}
        if jsessionid.strip():
            cookies["JSESSIONID"] = jsessionid
        if abck.strip():
            cookies["_abck"] = abck
        if bm_sz.strip():
            cookies["bm_sz"] = bm_sz

        # Reset shared state
        st.session_state.stop_event = threading.Event()
        st.session_state.page_counter = [int(start_page)]
        st.session_state.total_counter = [0]
        st.session_state.status_ref = ["Starting…"]
        st.session_state.running = True

        scraper = StartupIndiaScraper(
            cooldown_seconds=cooldown,
            cookies=cookies if cookies else None,
        )
        t = threading.Thread(
            target=scraper.run,
            kwargs={
                "start_page": int(start_page),
                "stop_event": st.session_state.stop_event,
                "cooldown_ref": st.session_state.cooldown_ref,
                "page_counter": st.session_state.page_counter,
                "total_counter": st.session_state.total_counter,
                "status_ref": st.session_state.status_ref,
            },
            daemon=True,
        )
        t.start()
        st.session_state.thread = t
        st.rerun()

    # ── Handle Stop ───────────────────────────────────────────────────────────
    if stop_clicked:
        st.session_state.stop_event.set()
        st.session_state.running = False
        st.rerun()

    # Check if thread finished naturally
    if st.session_state.running and st.session_state.thread is not None:
        if not st.session_state.thread.is_alive():
            st.session_state.running = False

    # ── Status badge ──────────────────────────────────────────────────────────
    st.divider()
    status_text = st.session_state.status_ref[0]
    if st.session_state.running:
        st.info(f"🔄 {status_text}")
    else:
        st.success(f"💤 {status_text}")


# ╔═══════════════════════════════════════════════════════════════════════════╗
# ║  MAIN PANEL — Data View                                                  ║
# ╚═══════════════════════════════════════════════════════════════════════════╝
st.markdown("# 🚀 Startup India Scraper Dashboard")
st.caption("Real-time scraping control · Data filtering · CSV export")

# ── Live metrics ──────────────────────────────────────────────────────────────
m1, m2, m3 = st.columns(3)
m1.metric("📄 Current Page", st.session_state.page_counter[0])
m2.metric("📊 Total Scraped", st.session_state.total_counter[0])
m3.metric(
    "⏱️ Cooldown",
    f"{st.session_state.cooldown_ref[0]:.1f}s",
)

# Auto-refresh while running
if st.session_state.running:
    import time
    time.sleep(2)
    st.rerun()

# ── Load data for filtering & display ─────────────────────────────────────────
st.divider()
st.markdown("## 🔍 Filter & Explore")

df = load_data()

if df.empty:
    st.info("No data yet. Start the scraper to begin collecting startup records.")
    st.stop()

# ── Filter controls ──────────────────────────────────────────────────────────
f1, f2, f3 = st.columns(3)
with f1:
    sel_sectors = st.multiselect("Sector", unique_values(df, "sector"))
    sel_industries = st.multiselect("Industry", unique_values(df, "industry"))
with f2:
    sel_states = st.multiselect("State", unique_values(df, "state"))
    sel_cities = st.multiselect("City", unique_values(df, "city"))
with f3:
    sel_stages = st.multiselect("Stage", unique_values(df, "stage"))
    sel_service_areas = st.multiselect("Service Area", unique_values(df, "service_area"))

min_years = st.number_input(
    "Minimum Years Active",
    min_value=0,
    max_value=50,
    value=0,
    step=1,
)

# ── Apply filters ─────────────────────────────────────────────────────────────
filtered = filter_data(
    df,
    sectors=sel_sectors or None,
    states=sel_states or None,
    stages=sel_stages or None,
    industries=sel_industries or None,
    cities=sel_cities or None,
    service_areas=sel_service_areas or None,
    min_years_active=min_years,
)

st.markdown(f"**Showing {len(filtered):,}** of **{len(df):,}** records")

# ── Data table ────────────────────────────────────────────────────────────────
display_cols = [
    "name", "industry", "sector", "city", "state",
    "stage", "service_area", "years_active",
]
st.dataframe(
    filtered[display_cols],
    use_container_width=True,
    height=500,
)

# ── Download button ───────────────────────────────────────────────────────────
csv_data = filtered.to_csv(index=False).encode("utf-8")
st.download_button(
    label="⬇️  Download Filtered CSV",
    data=csv_data,
    file_name="startup_india_filtered.csv",
    mime="text/csv",
    use_container_width=True,
)

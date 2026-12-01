"""
Air Quality Exposure Pattern Explorer
Industry-Grade Environmental Intelligence & Analytics Dashboard
Designed for TY B.Tech CSE (AI & Analytics) Capstone / Practical Project
Technologies: Python, PostgreSQL, MongoDB, PySpark, Streamlit, Plotly
Aesthetic: Modern Ultra-Dark Environmental Intelligence (CropLens DVL Design System)
"""

import sys
import os
import hmac
from pathlib import Path
from datetime import datetime, date, timezone
from typing import Dict, Any
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from src.utils import get_logger
from src.db import db_manager
from src.analytics import EnvironmentalAnalytics
from src.pipeline import PipelineOrchestrator
from src import dashboard_data

logger = get_logger("app")

# ==============================================================================
# STREAMLIT PAGE CONFIGURATION & THEME
# ==============================================================================
st.set_page_config(
    page_title="AirLens DVL — Air Quality Analytics",
    page_icon="🍃",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Ultra-Dark Environmental Intelligence Theme (CropLens DVL Design System)
st.markdown("""
<style>
    /* Global Base & Canvas */
    .stApp {
        background-color: #0C0E0D !important;
        color: #F3F4F6 !important;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    }
    
    /* Sidebar Styling */
    [data-testid="stSidebar"] {
        background-color: #090B0A !important;
        border-right: 1px solid rgba(255, 255, 255, 0.06) !important;
    }
    [data-testid="stSidebar"] > div:first-child {
        padding-top: 1.2rem;
    }
    
    /* Custom Brand Header in Sidebar */
    .brand-container {
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 4px 6px 14px 6px;
        margin-bottom: 8px;
        border-bottom: 1px solid rgba(255, 255, 255, 0.06);
    }
    .brand-icon {
        width: 38px;
        height: 38px;
        background: linear-gradient(135deg, #10B981 0%, #059669 100%);
        border-radius: 9px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 20px;
        color: #FFFFFF;
        box-shadow: 0 0 16px rgba(16, 185, 129, 0.3);
    }
    .brand-title {
        font-size: 15px;
        font-weight: 700;
        color: #F9FAFB;
        letter-spacing: -0.2px;
        line-height: 1.2;
    }
    .brand-subtitle {
        font-size: 11.5px;
        color: #9CA3AF;
        margin-top: 2px;
    }
    
    /* Top Header Bar (CropLens Aesthetic) */
    .top-header {
        margin-bottom: 20px;
    }
    .top-header-title {
        font-size: 24px;
        font-weight: 700;
        color: #F9FAFB;
        letter-spacing: -0.4px;
        margin: 0;
    }
    .top-header-subtitle {
        font-size: 13px;
        color: #9CA3AF;
        margin-top: 4px;
        line-height: 1.4;
    }
    
    /* Quick Pill Switchers */
    .pill-nav-container {
        display: flex;
        gap: 8px;
        flex-wrap: wrap;
        margin: 16px 0 20px 0;
    }
    .pill-tab-active {
        background-color: #1A1F1B;
        color: #F9FAFB;
        border: 1px solid rgba(255, 255, 255, 0.12);
        padding: 6px 14px;
        border-radius: 6px;
        font-size: 12.5px;
        font-weight: 600;
        display: inline-block;
    }
    .pill-tab-inactive {
        background-color: transparent;
        color: #8E968E;
        border: 1px solid rgba(255, 255, 255, 0.05);
        padding: 6px 14px;
        border-radius: 6px;
        font-size: 12.5px;
        font-weight: 500;
        display: inline-block;
    }
    
    /* 5 KPI Metric Cards (CropLens Elevation) */
    .kpi-grid-card {
        background: #141715;
        border: 1px solid rgba(255, 255, 255, 0.07);
        border-radius: 12px;
        padding: 18px 20px;
        transition: transform 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
        height: 100%;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }
    .kpi-grid-card:hover {
        border-color: rgba(34, 197, 94, 0.35);
        box-shadow: 0 4px 20px rgba(0, 0, 0, 0.4);
    }
    .kpi-label {
        font-size: 12px;
        font-weight: 600;
        color: #9CA3AF;
        letter-spacing: 0.2px;
    }
    .kpi-value-row {
        margin: 8px 0 6px 0;
    }
    .kpi-value {
        font-size: 28px;
        font-weight: 700;
        color: #F9FAFB;
        line-height: 1.1;
        letter-spacing: -0.5px;
    }
    .kpi-bar-bg {
        width: 100%;
        height: 4px;
        background: rgba(255, 255, 255, 0.07);
        border-radius: 2px;
        margin: 8px 0;
        overflow: hidden;
    }
    .kpi-bar-fill-green {
        height: 100%;
        background: #22C55E;
        border-radius: 2px;
    }
    .kpi-bar-fill-warn {
        height: 100%;
        background: #EF4444;
        border-radius: 2px;
    }
    .kpi-caption {
        font-size: 11.5px;
        color: #717A73;
        font-weight: 500;
    }
    
    /* Split Content Container (Donut & Recent Readings) */
    .content-box {
        background: #141715;
        border: 1px solid rgba(255, 255, 255, 0.07);
        border-radius: 12px;
        padding: 20px 22px;
        height: 100%;
    }
    .content-box-title {
        font-size: 15px;
        font-weight: 700;
        color: #F9FAFB;
        letter-spacing: -0.2px;
        margin: 0;
    }
    .content-box-subtitle {
        font-size: 12px;
        color: #8E968E;
        margin-top: 3px;
    }
    
    /* Recent Reading Items List */
    .recent-item {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 11px 0;
        border-bottom: 1px solid rgba(255, 255, 255, 0.05);
    }
    .recent-item:last-child {
        border-bottom: none;
        padding-bottom: 0;
    }
    .recent-station {
        font-size: 13px;
        font-weight: 600;
        color: #F3F4F6;
    }
    .recent-meta {
        font-size: 11px;
        color: #6B7280;
        margin-top: 2px;
    }
    
    /* Status Badges & Pills */
    .badge-valid {
        display: inline-block;
        padding: 2px 9px;
        background-color: rgba(34, 197, 94, 0.12);
        color: #4ADE80;
        border: 1px solid rgba(34, 197, 94, 0.28);
        border-radius: 9999px;
        font-size: 11px;
        font-weight: 600;
    }
    .badge-out-range {
        display: inline-block;
        padding: 2px 9px;
        background-color: rgba(239, 68, 68, 0.12);
        color: #F87171;
        border: 1px solid rgba(239, 68, 68, 0.28);
        border-radius: 9999px;
        font-size: 11px;
        font-weight: 600;
    }
    .badge-negative {
        display: inline-block;
        padding: 2px 9px;
        background-color: rgba(245, 158, 11, 0.12);
        color: #FBBF24;
        border: 1px solid rgba(245, 158, 11, 0.28);
        border-radius: 9999px;
        font-size: 11px;
        font-weight: 600;
    }
    .capsule-pill {
        display: inline-block;
        padding: 2px 8px;
        background-color: rgba(255, 255, 255, 0.06);
        color: #D1D5DB;
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 9999px;
        font-size: 11px;
        font-weight: 500;
    }
    .capsule-station {
        display: inline-block;
        padding: 2px 8px;
        background-color: rgba(14, 165, 233, 0.1);
        color: #38BDF8;
        border: 1px solid rgba(14, 165, 233, 0.25);
        border-radius: 9999px;
        font-size: 11px;
        font-weight: 500;
    }
    
    /* User Profile Pill in Sidebar */
    .profile-card {
        background: #141715;
        border: 1px solid rgba(255, 255, 255, 0.07);
        border-radius: 10px;
        padding: 10px 12px;
        display: flex;
        align-items: center;
        gap: 10px;
        margin-top: 14px;
    }
    .profile-avatar {
        width: 30px;
        height: 30px;
        background: #1F2420;
        border: 1px solid #22C55E;
        color: #22C55E;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-weight: 700;
        font-size: 13px;
    }
    .profile-name {
        font-size: 12px;
        font-weight: 600;
        color: #F3F4F6;
    }
    .profile-roll {
        font-size: 10.5px;
        color: #9CA3AF;
    }
    
    /* Infrastructure Status Badges */
    .infra-badge {
        display: flex;
        align-items: center;
        gap: 6px;
        font-size: 11.5px;
        font-weight: 500;
        padding: 4px 0;
    }
    .dot-green {
        width: 7px;
        height: 7px;
        background-color: #22C55E;
        border-radius: 50%;
        box-shadow: 0 0 6px rgba(34, 197, 94, 0.6);
    }
    .dot-red {
        width: 7px;
        height: 7px;
        background-color: #EF4444;
        border-radius: 50%;
    }

    /* Buttons */
    .stButton > button {
        background-color: #201e1b !important;
        color: #f3f1ef !important;
        font-weight: 600 !important;
        border: 1px solid #3b3733 !important;
        border-radius: 8px !important;
        padding: 6px 16px !important;
        transition: all 0.15s ease !important;
    }
    .stButton > button:hover {
        border-color: #8d96ff !important;
        background-color: #2a2825 !important;
        color: #ffffff !important;
    }
    .stButton > button[kind="primary"] {
        background-color: #8d96ff !important;
        border-color: #8d96ff !important;
        color: #16151d !important;
    }
    .stButton > button[kind="primary"]:hover {
        background-color: #a7afff !important;
        border-color: #a7afff !important;
        color: #16151d !important;
        box-shadow: 0 0 12px rgba(141, 150, 255, 0.28) !important;
    }
    
    /* Empty State Container */
    .empty-state-box {
        background: #141715;
        border: 1px dashed rgba(255, 255, 255, 0.12);
        border-radius: 12px;
        padding: 38px 24px;
        text-align: center;
        color: #9CA3AF;
        margin: 16px 0;
    }
    .empty-state-box h3 {
        color: #F9FAFB;
        font-size: 17px;
        margin-bottom: 6px;
    }

    /* Reference-inspired dashboard shell */
    [data-testid="stAppViewContainer"] { background: #100e0c !important; }
    [data-testid="stMainBlockContainer"] { max-width: none !important; width: 100% !important; padding: 1.75rem 2.25rem 2.75rem !important; }
    [data-testid="stSidebar"] { min-width: 300px !important; }
    [data-testid="stSidebar"] > div:first-child { padding: 1.25rem 1rem 1rem !important; }
    [data-testid="stSidebar"] .stButton { margin: 0 0 .25rem; }
    [data-testid="stSidebar"] .stButton > button { justify-content: flex-start !important; min-height: 2.55rem; padding: .55rem .75rem !important; text-align: left !important; }
    [data-testid="stSidebar"] .stButton > button[kind="primary"] { box-shadow: none !important; }
    .nav-section { color: #aaa5a1; font-size: .78rem; font-weight: 700; margin: 1.2rem .15rem .45rem; }
    .sidebar-divider { border-top: 1px solid rgba(255,255,255,.08); margin: 1.2rem 0 .55rem; }
    .brand-container { border-bottom: 0; padding: 0 0 .9rem; margin-bottom: .2rem; }
    .brand-icon { background: #8d96ff; box-shadow: none; color: #17151d; }
    .brand-title { font-size: 1.04rem; }
    .brand-subtitle { font-size: .86rem; color: #aaa5a1; }
    .top-header { margin-bottom: .85rem; }
    .top-header-title { font-size: 2rem; line-height: 1.16; letter-spacing: -.65px; }
    .top-header-subtitle { color: #b6aaa0; font-size: 1.03rem; max-width: 950px; }
    .dashboard-toolbar { margin: .95rem 0 2.1rem; }
    [data-testid="stSelectbox"] label { color: #c0b6ae !important; font-size: .85rem !important; }
    [data-testid="stSelectbox"] > div > div { background: #201e1b !important; border-color: #3b3733 !important; }
    .st-key-dashboard_mode button { border: 1px solid #3b3733 !important; background: #201e1b !important; color: #f3f1ef !important; border-radius: 7px !important; padding: .5rem .8rem !important; }
    .st-key-dashboard_mode button[kind="primary"] { background: #8d96ff !important; color: #16151d !important; border-color: #8d96ff !important; }
    .kpi-grid-card, .content-box { background: #1b1917; border-color: #34312d; border-radius: 14px; box-shadow: none; }
    .kpi-grid-card { padding: 1.2rem 1rem; min-height: 168px; }
    .kpi-label, .content-box-title { color: #d0bfae; font-size: 1rem; }
    .kpi-value { font-size: 2.3rem; }
    .kpi-caption, .content-box-subtitle { color: #b6aaa0; font-size: .9rem; }
    .kpi-bar-fill-green { background: #8d96ff; }
    .pill-nav-container { margin: 0; }
    .profile-card { background: transparent; border: 0; border-radius: 0; padding: .75rem .6rem 0; }
    .profile-avatar { background: #3a3733; color: #d8d1ca; border: 0; }
    @media (max-width: 850px) { [data-testid="stMainBlockContainer"] { padding: 1.25rem 1rem 2rem !important; } [data-testid="stSidebar"] { min-width: auto !important; } }
</style>
""", unsafe_allow_html=True)


# ==============================================================================
# DATABASE DATA ACCESSORS (PURE POSTGRESQL + MONGODB)
# ==============================================================================
@st.cache_data(ttl=300)
def load_station_metadata():
    """Queries actual stations table from PostgreSQL."""
    return dashboard_data.station_metadata(db_manager)


@st.cache_data(ttl=60)
def load_kpi_summary(start_date=None, end_date=None, pollutant=None):
    """Queries precomputed data from validated_readings and from stations via dashboard_data."""
    return dashboard_data.kpi_summary(db_manager, start_date, end_date, pollutant)


@st.cache_data(ttl=60)
def load_pollutant_summary(pollutant, start_date=None, end_date=None):
    """Returns KPI values for the Dashboard pollutant selector."""
    return dashboard_data.pollutant_summary(db_manager, pollutant, start_date, end_date)


@st.cache_data(ttl=120)
def load_quality_breakdown(start_date=None, end_date=None):
    """Queries distribution of quality flags for the donut chart."""
    return dashboard_data.quality_breakdown(db_manager, start_date, end_date)


@st.cache_data(ttl=60)
def load_newest_readings(limit=5, start_date=None, end_date=None):
    """Fetches the latest real observations recorded across stations."""
    return dashboard_data.newest_readings(db_manager, limit, start_date, end_date)


@st.cache_data(ttl=120)
def load_hourly_data(selected_stations=None, start_date=None, end_date=None):
    """Fetches hourly summaries; selected stations use the backend's station_id IN filter."""
    if selected_stations:
        selected_stations = tuple(selected_stations)
    return dashboard_data.hourly_data(db_manager, selected_stations, start_date, end_date)


@st.cache_data(ttl=120)
def load_daily_data(selected_stations=None, start_date=None, end_date=None):
    """Fetches real daily summaries from PostgreSQL."""
    return dashboard_data.daily_data(db_manager, selected_stations, start_date, end_date)


@st.cache_data(ttl=120)
def load_exceedance_data(selected_stations=None, pollutant=None):
    """Fetches real exceedance records from PostgreSQL."""
    return dashboard_data.exceedance_data(db_manager, selected_stations, pollutant)


@st.cache_data(ttl=120)
def load_data_quality_report():
    """Fetches real data quality audit report and unmatched records from PostgreSQL."""
    return dashboard_data.quality_report(db_manager)


@st.cache_data(ttl=60)
def get_last_ingestion_info():
    """Queries actual last ingestion timestamp and status from PostgreSQL."""
    return dashboard_data.last_ingestion(db_manager)


# ==============================================================================
# SIDEBAR NAVIGATION (CROPLENS DVL ELEVATION)
# ==============================================================================
with st.sidebar:
    # Sleek Brand Header
    st.markdown("""
    <div class="brand-container">
        <div class="brand-icon">≋</div>
        <div>
            <div class="brand-title">Air Quality Exposure<br>Explorer</div>
            <div class="brand-subtitle">Air quality monitoring</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    admin_access_code = os.getenv("ADMIN_ACCESS_CODE", "")
    if "admin_tools_unlocked" not in st.session_state:
        st.session_state.admin_tools_unlocked = False

    if admin_access_code and not st.session_state.admin_tools_unlocked:
        with st.expander("Administrator access"):
            entered_code = st.text_input("Access code", type="password", key="admin_access_code_input")
            if entered_code:
                if hmac.compare_digest(entered_code, admin_access_code):
                    st.session_state.admin_tools_unlocked = True
                    st.rerun()
                else:
                    st.caption("Invalid access code.")
    elif st.session_state.admin_tools_unlocked:
        if st.button("Lock administrator tools", width="stretch"):
            st.session_state.admin_tools_unlocked = False
            st.rerun()

    navigation_items = [
        ("Dashboard", ":material/dashboard:"),
        ("Stations", ":material/location_on:"),
        ("Time-Series", ":material/show_chart:"),
        ("Exceedances", ":material/warning_amber:"),
    ]
    if st.session_state.admin_tools_unlocked:
        navigation_items.extend([
            ("Data Explorer", ":material/travel_explore:"),
            ("Pipeline", ":material/account_tree:"),
        ])
    if "current_page" not in st.session_state:
        st.session_state.current_page = "Dashboard"
    elif st.session_state.current_page in {"Data Quality", "Data Explorer", "Pipeline"} and not st.session_state.admin_tools_unlocked:
        st.session_state.current_page = "Dashboard"

    for label, icon in navigation_items:
        if st.button(
            label,
            icon=icon,
            key=f"nav_{label.lower().replace('-', '_').replace(' ', '_')}",
            type="primary" if st.session_state.current_page == label else "secondary",
            width="stretch",
        ):
            st.session_state.current_page = label
            st.rerun()

    page = st.session_state.current_page
    st.markdown("<div class='sidebar-divider'></div><div class='nav-section'>Filters</div>", unsafe_allow_html=True)

    # Station Filter
    stations_df = load_station_metadata()
    if not stations_df.empty:
        all_station_ids = stations_df["station_id"].tolist()
        station_names = dict(zip(stations_df["station_id"], stations_df["station_name"]))
        selected_stations = st.multiselect(
            "Stations",
            options=all_station_ids,
            default=all_station_ids,
            format_func=lambda sid: f"{sid} · {station_names.get(sid, sid).split(' Station')[0]}"
        )
        selected_stations = tuple(selected_stations) if selected_stations else ()
    else:
        selected_stations = ()

    # The Dashboard has its own pollutant selector and the Exceedances page
    # deliberately shows every pollutant. Keep this selector only where it
    # changes the station and time-series analysis.
    selected_pollutant = "pm25"
    if page in {"Stations", "Time-Series"}:
        selected_pollutant = st.selectbox(
            "Analysis pollutant",
            options=["pm25", "pm10", "no2", "so2", "co", "o3"],
            index=0,
            format_func=lambda x: {
                "pm25": "PM2.5 (Fine Particulates)",
                "pm10": "PM10 (Coarse Particulates)",
                "no2": "NO2 (Nitrogen Dioxide)",
                "so2": "SO2 (Sulfur Dioxide)",
                "co": "CO (Carbon Monoxide)",
                "o3": "O3 (Ground Ozone)"
            }.get(x, x.upper())
        )

    # Date Range Filter
    date_col1, date_col2 = st.columns(2)
    with date_col1:
        start_date = st.date_input("From", value=date(2025, 1, 1))
    with date_col2:
        end_date = st.date_input("To", value=datetime.now(timezone.utc).date())

    st.markdown("<div class='sidebar-divider'></div><div class='nav-section'>Quality</div>", unsafe_allow_html=True)
    st.caption(":material/warning_amber:  Exceedances")
    st.caption(":material/link_off:  Data gaps")
    st.caption(":material/menu_book:  Sources & limitations")
    if st.session_state.admin_tools_unlocked:
        st.markdown("<div class='sidebar-divider'></div><div class='nav-section'>Infrastructure</div>", unsafe_allow_html=True)
        pg_status = "Online" if db_manager.is_postgres_connected else "Offline"
        mongo_status = "Online" if db_manager.is_mongo_connected else "Offline"
        st.caption(f"PostgreSQL: {pg_status} · MongoDB: {mongo_status}")

    # Student Profile (Matching CropLens User Badge in Bottom Left)
    st.markdown("""
    <div class="profile-card">
            <div class="profile-avatar">AP</div>
        <div>
            <div class="profile-name">Akhil Patel</div>
            <div class="profile-roll">akhilmaheshpatel@gmail.com</div>
        </div>
    </div>
    """, unsafe_allow_html=True)


# ==============================================================================
# TOP HEADER BAR
# ==============================================================================
st.markdown(f"""
<div class="top-header">
    <h1 class="top-header-title">Air quality, validated readings</h1>
    <div class="top-header-subtitle">
        {datetime.now().strftime('%A, %B %d, %Y')} · How pollutant levels, exceedances and data coverage compare across stations, seasons and hours.
    </div>
</div>
""", unsafe_allow_html=True)

# Keep public-facing failures concise; connection diagnostics remain available
# only through the password-protected administrator tools.
if not db_manager.is_postgres_connected:
    st.info("Data is temporarily unavailable. Please check back after the next refresh.")


# ==============================================================================
# PAGE 1: DASHBOARD (EXECUTIVE OVERVIEW - CROPLENS DVL LAYOUT)
# ==============================================================================
if page == "Dashboard":
    tool_col, mode_col, _ = st.columns([1.15, 2.5, 5.35], vertical_alignment="bottom")
    with tool_col:
        dashboard_pollutant_label = st.selectbox(
            "Pollutant", ["PM2.5", "PM10", "NO₂", "SO₂", "CO", "O₃"], key="dashboard_pollutant"
        )
    dashboard_pollutant = {
        "PM2.5": "pm25", "PM10": "pm10", "NO₂": "no2",
        "SO₂": "so2", "CO": "co", "O₃": "o3",
    }[dashboard_pollutant_label]
    with mode_col:
        st.segmented_control(
            "Dashboard view", ["Flagged readings", "Latest exceedances"],
            default="Flagged readings", key="dashboard_mode", label_visibility="collapsed"
        )

    kpis = load_kpi_summary(start_date, end_date, dashboard_pollutant)
    dashboard_stats = load_pollutant_summary(dashboard_pollutant, start_date, end_date)
    last_ingestion = get_last_ingestion_info()
    if last_ingestion and last_ingestion.get("status") == "SUCCESS":
        refreshed_at = pd.to_datetime(last_ingestion.get("end_time") or last_ingestion.get("start_time"), errors="coerce")
        refreshed_text = refreshed_at.strftime("%d %b %Y, %I:%M %p") if pd.notna(refreshed_at) else "recently"
        st.caption(
            f"Data source: OpenAQ · Last refreshed: {refreshed_text} · "
            f"Stations with {dashboard_pollutant_label} readings: {dashboard_stats['stations_count']}"
        )
    else:
        st.caption("Data source: OpenAQ · Data will appear after the next refresh.")

    # EXACTLY 5 KPI CARDS IN A SINGLE ROW (CROPLENS AESTHETIC)
    k1, k2, k3, k4, k5 = st.columns(5)

    with k1:
        selected_avg = dashboard_stats["average_value"]
        selected_unit = "mg/m³" if dashboard_pollutant == "co" else "µg/m³"
        selected_avg_text = f"{selected_avg}" if selected_avg is not None else "N/A"
        st.markdown(f"""
        <div class="kpi-grid-card">
            <div class="kpi-label">Average {dashboard_pollutant_label}</div>
            <div class="kpi-value-row">
                <div class="kpi-value">{selected_avg_text}</div>
            </div>
            <div class="kpi-bar-bg">
                <div class="kpi-bar-fill-green" style="width: 100%;"></div>
            </div>
            <div class="kpi-caption">{selected_unit}, valid readings</div>
        </div>
        """, unsafe_allow_html=True)

    with k2:
        st.markdown(f"""
        <div class="kpi-grid-card">
            <div class="kpi-label">{dashboard_pollutant_label} Readings</div>
            <div class="kpi-value-row">
                <div class="kpi-value">{dashboard_stats['readings_count']:,}</div>
            </div>
            <div class="kpi-bar-bg">
                <div class="kpi-bar-fill-green" style="width: 100%;"></div>
            </div>
            <div class="kpi-caption">Valid observations in the warehouse</div>
        </div>
        """, unsafe_allow_html=True)

    with k3:
        st.markdown(f"""
        <div class="kpi-grid-card">
            <div class="kpi-label">Active Stations</div>
            <div class="kpi-value-row">
                <div class="kpi-value">{kpis['stations_cnt']}</div>
            </div>
            <div class="kpi-bar-bg">
                <div class="kpi-bar-fill-green" style="width: 100%;"></div>
            </div>
            <div class="kpi-caption">Reporting in Pune & PCMC network</div>
        </div>
        """, unsafe_allow_html=True)

    with k4:
        st.markdown(f"""
        <div class="kpi-grid-card">
            <div class="kpi-label">Total Observations</div>
            <div class="kpi-value-row">
                <div class="kpi-value">{kpis['readings_cnt']:,}</div>
            </div>
            <div class="kpi-bar-bg">
                <div class="kpi-bar-fill-green" style="width: 100%;"></div>
            </div>
            <div class="kpi-caption">Validated CAAQMS records</div>
        </div>
        """, unsafe_allow_html=True)

    with k5:
        exceed_val = kpis['exceed_cnt']
        is_exceed = exceed_val > 0
        st.markdown(f"""
        <div class="kpi-grid-card">
            <div class="kpi-label">{dashboard_pollutant_label} NAAQS Exceedances</div>
            <div class="kpi-value-row">
                <div class="kpi-value" style="color: {'#F87171' if is_exceed else '#4ADE80'};">{exceed_val}</div>
            </div>
            <div class="kpi-bar-bg">
                <div class="{'kpi-bar-fill-warn' if is_exceed else 'kpi-bar-fill-green'}" style="width: {min(100, exceed_val * 5)}%;"></div>
            </div>
            <div class="kpi-caption">Selected dates · requires 18 valid hours/day</div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)

    # ==========================================================================
    # SPLIT SECTION: READINGS BY VALIDATION STATUS (DONUT) & NEWEST READINGS (LIST)
    # (Exact Structure of CropLens Image 1)
    # ==========================================================================
    split_col1, split_col2 = st.columns([5.5, 4.5])

    with split_col1:
        st.markdown("""
        <div style="margin-bottom: 8px;">
            <div class="content-box-title">Readings by validation status</div>
            <div class="content-box-subtitle">Every measurement, by its validation result</div>
        </div>
        """, unsafe_allow_html=True)

        q_breakdown = load_quality_breakdown(start_date, end_date)
        if not q_breakdown.empty:
            total_recs = int(q_breakdown["count"].sum())
            
            # Palette matching CropLens
            color_map = {
                "VALID": "#22C55E",
                "OUT_OF_RANGE": "#EF4444",
                "NEGATIVE": "#F59E0B",
                "STUCK_SENSOR": "#A855F7",
                "MISSING": "#6B7280"
            }
            colors = [color_map.get(flag, "#3B82F6") for flag in q_breakdown["quality_flag"]]

            fig_donut = go.Figure(data=[go.Pie(
                labels=q_breakdown["quality_flag"],
                values=q_breakdown["count"],
                hole=0.68,
                marker=dict(colors=colors, line=dict(color="#141715", width=2)),
                textinfo="none",
                hoverinfo="label+value+percent"
            )])

            # Central text with total count
            fig_donut.add_annotation(
                text=f"<b>{total_recs:,}</b>",
                x=0.5, y=0.5,
                font=dict(size=24, color="#F9FAFB", family="Inter"),
                showarrow=False
            )

            fig_donut.update_layout(
                template="plotly_dark",
                paper_bgcolor="#141715",
                plot_bgcolor="#141715",
                height=260,
                margin=dict(l=10, r=10, t=10, b=10),
                legend=dict(
                    orientation="v",
                    x=1.0, y=0.5,
                    font=dict(size=12, color="#D1D5DB"),
                    itemwidth=40
                )
            )
            st.plotly_chart(fig_donut, width="stretch")
        else:
            st.markdown("""
            <div class="empty-state-box">
                <h3>No Validation Telemetry Available</h3>
                <p>Telemetry records will appear here once the ingestion pipeline has processed observations.</p>
            </div>
            """, unsafe_allow_html=True)

    with split_col2:
        st.markdown("""
        <div style="display: flex; justify-content: space-between; align-items: flex-end; margin-bottom: 8px;">
            <div>
                <div class="content-box-title">Newest readings</div>
                <div class="content-box-subtitle">The latest ambient air quality observations recorded</div>
            </div>
            <span style="font-size: 12px; color: #9CA3AF; cursor: pointer;">See all →</span>
        </div>
        """, unsafe_allow_html=True)

        recent_df = load_newest_readings(limit=5, start_date=start_date, end_date=end_date)
        if not recent_df.empty:
            recent_view = recent_df.copy()
            recent_view["Station"] = recent_view["station_name"].fillna(recent_view["station_id"])
            recent_view["Observed"] = pd.to_datetime(recent_view["timestamp_local"], errors="coerce")
            recent_view["Pollutant"] = recent_view["pollutant"].astype(str).str.upper()
            recent_view["Reading"] = pd.to_numeric(recent_view["standardized_value"], errors="coerce")
            recent_view["Unit"] = recent_view["standardized_unit"].fillna("—")
            recent_view["Status"] = recent_view["quality_flag"].fillna("UNKNOWN")
            st.dataframe(
                recent_view[["Station", "Observed", "Pollutant", "Reading", "Unit", "Status"]],
                column_config={
                    "Station": st.column_config.TextColumn("Station", pinned=True, width="large"),
                    "Observed": st.column_config.DatetimeColumn("Observed", format="D MMM, h:mm a", width="medium"),
                    "Pollutant": st.column_config.TextColumn("Pollutant", width="small"),
                    "Reading": st.column_config.NumberColumn("Reading", format="%.1f", width="small"),
                    "Unit": st.column_config.TextColumn("Unit", width="small"),
                    "Status": st.column_config.TextColumn("Status", width="small"),
                },
                hide_index=True,
                height=230,
                key="recent_readings_table",
                alt="Five newest validated air-quality readings",
            )
        else:
            st.markdown("""
            <div class="empty-state-box">
                <h3>No Recent Observations</h3>
                <p>Observations will appear after the next data refresh.</p>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)

    # Trends and Station Ranking Charts
    daily_df = load_daily_data(tuple(selected_stations) if selected_stations else (), start_date, end_date)
    hourly_df = load_hourly_data(tuple(selected_stations) if selected_stations else (), start_date, end_date)

    if not daily_df.empty:
        col_c1, col_c2 = st.columns([6.5, 3.5])
        with col_c1:
            st.markdown("<div class='content-box-title'>Daily Pollution Trends (NAAQS vs WHO Reference)</div>", unsafe_allow_html=True)
            pol_col = f"{dashboard_pollutant}_mean"
            fig_trend = px.line(
                daily_df,
                x="date_local",
                y=pol_col,
                color="station_id",
                title="",
                labels={"date_local": "Date", pol_col: f"{dashboard_pollutant.upper()} Concentration (µg/m³)"},
                color_discrete_sequence=px.colors.qualitative.Set2
            )
            if dashboard_pollutant == "pm25":
                fig_trend.add_hline(y=60.0, line_dash="dash", line_color="#EF4444", annotation_text="NAAQS 24h Limit (60 µg/m³)")
                fig_trend.add_hline(y=15.0, line_dash="dot", line_color="#38BDF8", annotation_text="WHO 2021 Target (15 µg/m³)")
            elif dashboard_pollutant == "pm10":
                fig_trend.add_hline(y=100.0, line_dash="dash", line_color="#EF4444", annotation_text="NAAQS 24h Limit (100 µg/m³)")
                fig_trend.add_hline(y=45.0, line_dash="dot", line_color="#38BDF8", annotation_text="WHO 2021 Target (45 µg/m³)")

            fig_trend.update_layout(
                template="plotly_dark",
                paper_bgcolor="#141715",
                plot_bgcolor="#141715",
                height=360,
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                margin=dict(l=40, r=20, t=20, b=40)
            )
            st.plotly_chart(fig_trend, width="stretch")

        with col_c2:
            st.markdown("<div class='content-box-title'>Station Exposure Ranking</div>", unsafe_allow_html=True)
            if not hourly_df.empty:
                col_name = f"{dashboard_pollutant}_mean"
                st_avg = hourly_df.groupby("station_id")[col_name].mean().reset_index()
                st_avg = st_avg.sort_values(by=col_name, ascending=False)
                fig_bar = px.bar(
                    st_avg,
                    x=col_name,
                    y="station_id",
                    orientation="h",
                    title="",
                    labels={col_name: f"Mean {dashboard_pollutant.upper()} (µg/m³)", "station_id": "Station"},
                    color=col_name,
                    color_continuous_scale="Mint"
                )
                fig_bar.update_layout(
                    template="plotly_dark",
                    paper_bgcolor="#141715",
                    plot_bgcolor="#141715",
                    height=360,
                    margin=dict(l=40, r=20, t=20, b=40),
                    yaxis={'categoryorder': 'total ascending'},
                    coloraxis_showscale=False
                )
                st.plotly_chart(fig_bar, width="stretch")

    # Geographical Network Map
    if not stations_df.empty:
        st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)
        st.markdown("<div class='content-box-title'>Monitoring Network Coordinates & Land-Use Classifications</div>", unsafe_allow_html=True)
        map_df = stations_df.copy()
        map_df["latitude"] = pd.to_numeric(map_df["latitude"], errors="coerce")
        map_df["longitude"] = pd.to_numeric(map_df["longitude"], errors="coerce")
        map_df = map_df.dropna(subset=["latitude", "longitude"])
        if hasattr(px, "scatter_map") and not map_df.empty:
            map_df["marker_size"] = 12
            fig_map = px.scatter_map(
                map_df,
                lat="latitude",
                lon="longitude",
                hover_name="station_name",
                hover_data=["location_type", "dominant_sources", "elevation_m"],
                zoom=10,
                color="location_type",
                size="marker_size",
                size_max=16,
                center={"lat": map_df["latitude"].mean(), "lon": map_df["longitude"].mean()},
                title=""
            )
            fig_map.update_layout(
                template="plotly_dark",
                map_style="carto-darkmatter",
                paper_bgcolor="#141715",
                height=360,
                margin=dict(l=0, r=0, t=10, b=0)
            )
            st.plotly_chart(fig_map, width="stretch")


# ==============================================================================
# PAGE 2: STATIONS (STATION COMPARISON)
# ==============================================================================
elif page == "Stations":
    st.markdown("## 🏢 Monitoring Stations & Exposure Profiles")
    st.caption("Comparing every station with observations for the selected pollutant and date range.")

    st.markdown("### Available OpenAQ Stations")
    openaq_stations = stations_df[
        stations_df["station_id"].astype(str).str.upper().str.startswith("OPENAQ-")
    ].copy() if "station_id" in stations_df.columns else pd.DataFrame()
    if openaq_stations.empty:
        st.info("No OpenAQ stations have been loaded yet. Run the pipeline to discover stations.")
    else:
        station_columns = [
            column for column in ["station_id", "station_name", "city", "state", "country", "location_type"]
            if column in openaq_stations.columns
        ]
        station_directory = openaq_stations[station_columns].rename(columns={
            "station_id": "OpenAQ ID",
            "station_name": "Station name",
            "city": "City",
            "state": "State",
            "country": "Country",
            "location_type": "Type",
        })
        st.caption(f"{len(station_directory)} station(s) currently available from OpenAQ.")
        st.dataframe(station_directory, hide_index=True, width="stretch")
    
    # This page is a network-wide comparison, so it intentionally ignores the
    # sidebar station picker and includes every available station.
    hourly_df = load_hourly_data(None, start_date, end_date)
    if hourly_df.empty:
        st.markdown("""
        <div class="empty-state-box">
            <h3>No Observations Available for Station Comparison</h3>
            <p>Observations will appear after the next data refresh.</p>
        </div>
        """, unsafe_allow_html=True)
    else:
        tab1, tab2, tab3 = st.tabs(["24-Hour Diurnal Cycles", "Weekday vs Weekend Patterns", "Dispersion Box Plots"])
        
        with tab1:
            st.markdown("#### 24-Hour Diurnal Profiles Across Stations")
            diurnal = EnvironmentalAnalytics.calculate_diurnal_profile(hourly_df, selected_pollutant)
            if not diurnal.empty:
                fig_diurnal = px.line(
                    diurnal,
                    x="hour_of_day",
                    y="mean",
                    color="station_id",
                    title=f"24-Hour Diurnal Cycle for {selected_pollutant.upper()} by Station",
                    labels={"hour_of_day": "Hour of Day (Local IST)", "mean": f"Mean {selected_pollutant.upper()} (µg/m³)"},
                    markers=True,
                    color_discrete_sequence=px.colors.qualitative.Dark24
                )
                fig_diurnal.update_layout(template="plotly_dark", paper_bgcolor="#141715", plot_bgcolor="#141715", height=420)
                st.plotly_chart(fig_diurnal, width="stretch")

        with tab2:
            st.markdown("#### Weekday vs Weekend Traffic/Commute Variances")
            wk_comp = EnvironmentalAnalytics.calculate_weekday_vs_weekend(hourly_df, selected_pollutant)
            if not wk_comp.empty:
                fig_wk = px.bar(
                    wk_comp,
                    x="station_id",
                    y="mean",
                    color="type",
                    barmode="group",
                    title=f"Weekday vs Weekend Mean {selected_pollutant.upper()} Levels",
                    labels={"mean": f"Mean {selected_pollutant.upper()} (µg/m³)", "station_id": "Station", "type": "Period"},
                    color_discrete_map={"Weekday": "#22C55E", "Weekend": "#F59E0B"}
                )
                fig_wk.update_layout(template="plotly_dark", paper_bgcolor="#141715", plot_bgcolor="#141715", height=420)
                st.plotly_chart(fig_wk, width="stretch")

        with tab3:
            st.markdown("#### Pollutant Dispersion & Outliers")
            col_name = f"{selected_pollutant}_mean"
            valid_vals = hourly_df.dropna(subset=[col_name])
            if not valid_vals.empty:
                fig_box = px.box(
                    valid_vals,
                    x="station_id",
                    y=col_name,
                    color="station_id",
                    points="outliers",
                    title=f"Dispersion for {selected_pollutant.upper()} (µg/m³)",
                    labels={col_name: f"{selected_pollutant.upper()} (µg/m³)", "station_id": "Station"}
                )
                fig_box.update_layout(template="plotly_dark", paper_bgcolor="#141715", plot_bgcolor="#141715", height=420)
                st.plotly_chart(fig_box, width="stretch")


# ==============================================================================
# PAGE 3: TIME-SERIES (TIME-SERIES EXPLORER)
# ==============================================================================
elif page == "Time-Series":
    st.markdown("## 📈 Interactive Time-Series & Weather Overlay")
    
    hourly_df = load_hourly_data(tuple(selected_stations) if selected_stations else (), start_date, end_date)
    if hourly_df.empty:
        st.markdown("""
        <div class="empty-state-box">
            <h3>No Time-Series Telemetry Available</h3>
            <p>No observations found in the database. Run the pipeline to ingest telemetry.</p>
        </div>
        """, unsafe_allow_html=True)
    else:
        pol_col = f"{selected_pollutant}_mean"
        available_stations = (
            hourly_df.dropna(subset=[pol_col])["station_id"].drop_duplicates().sort_values().tolist()
        )
        if not available_stations:
            st.info(f"No {selected_pollutant.upper()} observations are available for the current filters.")
            st.stop()

        st_select = st.selectbox(
            "Select Station to Analyze",
            options=available_stations,
            key="time_series_station",
        )
        st_df = hourly_df[hourly_df["station_id"] == st_select].dropna(subset=[pol_col]).copy()
        
        weather_var = st.selectbox(
            "Overlay Weather Telemetry (Secondary Y-Axis)",
            options=["temperature_c", "relative_humidity_pct", "wind_speed_mps", "precipitation_mm"],
            format_func=lambda x: {
                "temperature_c": "Temperature (°C)",
                "relative_humidity_pct": "Relative Humidity (%)",
                "wind_speed_mps": "Wind Speed (m/s)",
                "precipitation_mm": "Precipitation (mm)"
            }.get(x, x)
        )

        fig_dual = make_subplots(specs=[[{"secondary_y": True}]])
        
        fig_dual.add_trace(
            go.Scatter(
                x=st_df["timestamp_local"],
                y=st_df[pol_col],
                name=f"{selected_pollutant.upper()} Concentration",
                line=dict(color="#22C55E", width=2)
            ),
            secondary_y=False
        )

        weather_rows = st_df.dropna(subset=[weather_var])
        if not weather_rows.empty:
            fig_dual.add_trace(
                go.Scatter(
                    x=weather_rows["timestamp_local"],
                    y=weather_rows[weather_var],
                    name=weather_var.replace("_", " ").title(),
                    line=dict(color="#38BDF8", width=1.5, dash="dot")
                ),
                secondary_y=True
            )
        else:
            st.info("Weather data is not available for the selected time range, so only pollutant readings are shown.")

        fig_dual.update_layout(
            title=f"{selected_pollutant.upper()} vs {weather_var.replace('_', ' ').title()} — {st_select}",
            template="plotly_dark",
            paper_bgcolor="#141715",
            plot_bgcolor="#141715",
            height=460,
            hovermode="x unified",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        fig_dual.update_yaxes(title_text=f"{selected_pollutant.upper()} (µg/m³)", secondary_y=False)
        fig_dual.update_yaxes(title_text=weather_var.replace("_", " ").title(), secondary_y=True)

        st.plotly_chart(fig_dual, width="stretch")

        st.markdown("#### Hourly Observation Telemetry Table")
        st.dataframe(
            st_df[["timestamp_local", pol_col, weather_var, "season", "day_of_week", "hourly_completeness_pct"]].tail(50),
            width="stretch"
        )


# ==============================================================================
# PAGE 4: EXCEEDANCES (EXCEEDANCE MONITORING)
# ==============================================================================
elif page == "Exceedances":
    st.markdown("## 🚨 All Pollutant Threshold Exceedances (NAAQS vs WHO)")
    
    st.markdown("""
    <div style='background-color:#141715; border-left:4px solid #38BDF8; padding:12px 16px; border-radius:0 8px 8px 0; margin-bottom:16px;'>
        <strong>Regulatory Limits vs Public Health Targets:</strong><br>
        • <strong>Indian NAAQS (CPCB 2009):</strong> Mandatory statutory compliance 24h limits (PM2.5: 60 µg/m³, PM10: 100 µg/m³).<br>
        • <strong>WHO 2021 Global Guidelines:</strong> Evidence-based health benchmarks (PM2.5: 15 µg/m³, PM10: 45 µg/m³).
    </div>
    """, unsafe_allow_html=True)

    # This page is an overall audit: it deliberately includes every station
    # and pollutant. The Dashboard card remains filtered to its selector.
    exceed_df = load_exceedance_data()
    
    if exceed_df.empty:
        st.markdown("""
        <div class="empty-state-box">
            <h3>No Exceedance Incidents Found</h3>
            <p>No threshold exceedances have been recorded yet.</p>
        </div>
        """, unsafe_allow_html=True)
    else:
        exc_col1, exc_col2 = st.columns(2)
        with exc_col1:
            st.markdown("#### Exceedances by Standard Benchmark")
            freq = exceed_df.groupby(["standard_name", "standard_type"]).size().reset_index(name="count")
            fig_pie = px.pie(
                freq,
                names="standard_name",
                values="count",
                color="standard_name",
                color_discrete_map={"NAAQS_24H": "#EF4444", "WHO_2021_24H": "#38BDF8"},
                hole=0.4
            )
            fig_pie.update_layout(template="plotly_dark", paper_bgcolor="#141715", height=340)
            st.plotly_chart(fig_pie, width="stretch")

        with exc_col2:
            st.markdown("#### Station Exceedance Frequency")
            st_counts = exceed_df.groupby("station_id").size().reset_index(name="exceedances")
            fig_st = px.bar(
                st_counts,
                x="station_id",
                y="exceedances",
                title="",
                labels={"station_id": "Station", "exceedances": "Exceedance Count"},
                color="exceedances",
                color_continuous_scale="Reds"
            )
            fig_st.update_layout(template="plotly_dark", paper_bgcolor="#141715", height=340, coloraxis_showscale=False)
            st.plotly_chart(fig_st, width="stretch")

        st.markdown("#### Statutory Exceedance Event Logs")
        st.dataframe(
            exceed_df[["date_local", "station_id", "pollutant", "observed_mean", "threshold_value", "standard_name", "severity_level"]].head(100),
            width="stretch"
        )


# ==============================================================================
# PAGE 5: DATA QUALITY (DATA QUALITY & AUDIT)
# ==============================================================================
elif page == "Data Quality":
    st.markdown("## 🛡️ Telemetry Hygiene & Data Quality Audit")
    
    dq_report, _unmatched_df = load_data_quality_report()
    
    if dq_report.empty:
        st.markdown("""
        <div class="empty-state-box">
            <h3>No Audit Report Generated Yet</h3>
            <p>Run the data engineering pipeline to execute validation checks and produce audit metrics.</p>
        </div>
        """, unsafe_allow_html=True)
    else:
        r = dq_report.iloc[0]
        
        q1, q2, q3, q4, q5 = st.columns(5)
        with q1:
            st.metric("Total Records Audited", f"{int(r['total_records']):,}")
        with q2:
            st.metric("Valid Observations", f"{int(r['valid_records']):,}", f"{r['valid_pct']}% Rate")
        with q3:
            st.metric("Out-of-Range Flags", f"{int(r['out_of_range_count'])}")
        with q4:
            st.metric("Missing Values", f"{int(r['missing_value_count'])}")
        with q5:
            st.metric("Weather Match Rate", f"{r['weather_match_rate_pct']}%")

        st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)
        
        audit_breakdown = pd.DataFrame([
            {"Issue Category": "Valid Records", "Count": int(r["valid_records"])},
            {"Issue Category": "Out-of-Range", "Count": int(r["out_of_range_count"])},
            {"Issue Category": "Missing Values", "Count": int(r["missing_value_count"])},
            {"Issue Category": "Stuck Sensor / Flatlines", "Count": int(r["stuck_sensor_count"])},
            {"Issue Category": "Missing Intervals", "Count": int(r["missing_interval_count"])},
            {"Issue Category": "Duplicate Observations", "Count": int(r["duplicate_count"])},
        ])

        st.markdown("#### Quality Flag Distribution")
        fig_flags = px.bar(
            audit_breakdown,
            x="Issue Category",
            y="Count",
            log_y=True,
            title="",
            color="Issue Category",
            color_discrete_sequence=px.colors.qualitative.Prism
        )
        fig_flags.update_layout(template="plotly_dark", paper_bgcolor="#141715", plot_bgcolor="#141715", height=360, showlegend=False)
        st.plotly_chart(fig_flags, width="stretch")


# ==============================================================================
# PAGE 6: DATA EXPLORER (CROPLENS DVL MULTI-TAB TABLES - IMAGES 2, 3, 4, 5)
# ==============================================================================
elif page == "Data Explorer":
    st.markdown("## 🔍 Relational Warehouse & Raw Lake Explorer")

    explorer_view = st.segmented_control(
        "Dataset",
        ["Observations", "Stations", "Weather", "Exceedances", "Raw lake"],
        default="Observations",
        required=True,
        key="data_explorer_view",
        width="stretch",
        wrap=True,
    )

    # Only the selected dataset is queried; hidden panels never run database calls.
    if explorer_view == "Observations":
        st.markdown("### Validated Air Quality Telemetry")
        
        search_obs = st.text_input(
            "🔍 Search observations (station ID, pollutant, quality flag)",
            placeholder="e.g. OPENAQ-123 or pm25 or VALID",
            key="search_obs_input"
        )
        
        query_obs_base = (
            "SELECT reading_id, station_id, timestamp_local, pollutant, "
            "standardized_value, standardized_unit, quality_flag "
            "FROM validated_readings WHERE quality_flag != 'MISSING_INTERVAL'"
        )
        params_obs: Dict[str, Any] = {}
        if search_obs and search_obs.strip():
            query_obs_base += " AND (station_id ILIKE :search OR pollutant ILIKE :search OR quality_flag ILIKE :search)"
            params_obs["search"] = f"%{search_obs.strip()}%"
        query_obs_base += " ORDER BY timestamp_local DESC"

        col_ctrl1, col_ctrl2, col_ctrl3 = st.columns([2, 2, 4])
        with col_ctrl1:
            page_size_obs = st.selectbox(
                "Rows per page",
                [25, 50, 100],
                index=0,
                key="obs_page_size"
            )
        with col_ctrl2:
            page_num_obs = st.number_input(
                "Page number",
                min_value=1,
                value=1,
                step=1,
                key="obs_page_num"
            )

        df_obs, total_records_obs, total_pages_obs = db_manager.fetch_paginated(
            query_base=query_obs_base,
            page=page_num_obs,
            page_size=page_size_obs,
            params=params_obs
        )

        effective_page = min(page_num_obs, total_pages_obs) if total_records_obs > 0 else 1

        with col_ctrl3:
            st.markdown(
                f"<div style='padding-top: 28px; font-size: 0.95rem; color: #9CA3AF;'>"
                f"Page <strong>{effective_page}</strong> of <strong>{total_pages_obs}</strong> "
                f"&nbsp;·&nbsp; Total Records: <strong>{total_records_obs:,}</strong>"
                f"</div>",
                unsafe_allow_html=True
            )

        if not df_obs.empty:
            st.dataframe(df_obs, width="stretch")
            csv_obs = df_obs.to_csv(index=False).encode('utf-8')
            st.download_button(
                f"Export Page {effective_page} to CSV ({len(df_obs)} records)",
                csv_obs,
                f"validated_observations_page_{effective_page}.csv",
                "text/csv"
            )
        else:
            st.info("No validated readings found in PostgreSQL database matching your criteria.")

    elif explorer_view == "Stations":
        st.markdown("### CAAQMS Monitoring Network")
        
        search_st = st.text_input("🔍 Search stations", placeholder="e.g. Shivajinagar or MIDC or Urban")
        
        df_st = load_station_metadata()
        if not df_st.empty:
            if search_st:
                mask = df_st.astype(str).apply(lambda row: row.str.contains(search_st, case=False).any(), axis=1)
                df_st = df_st[mask]
                
            st.markdown(f"**Showing {len(df_st)} stations:**")
            st.dataframe(df_st[["station_id", "station_name", "location_type", "city", "latitude", "longitude", "elevation_m", "dominant_sources"]], width="stretch")
        else:
            st.info("No station metadata loaded.")

    elif explorer_view == "Weather":
        st.markdown("### Meteorological Observations (Open-Meteo)")
        
        query_w_base = (
            "SELECT weather_id, weather_station_id, timestamp_utc, temperature_c, "
            "relative_humidity_pct, wind_speed_mps, wind_direction_deg, precipitation_mm "
            "FROM weather_observations ORDER BY timestamp_utc DESC"
        )
        
        col_w1, col_w2, col_w3 = st.columns([2, 2, 4])
        with col_w1:
            page_size_w = st.selectbox(
                "Rows per page",
                [25, 50, 100],
                index=0,
                key="w_page_size"
            )
        with col_w2:
            page_num_w = st.number_input(
                "Page number",
                min_value=1,
                value=1,
                step=1,
                key="w_page_num"
            )

        df_w, total_records_w, total_pages_w = db_manager.fetch_paginated(
            query_base=query_w_base,
            page=page_num_w,
            page_size=page_size_w
        )

        effective_page_w = min(page_num_w, total_pages_w) if total_records_w > 0 else 1

        with col_w3:
            st.markdown(
                f"<div style='padding-top: 28px; font-size: 0.95rem; color: #9CA3AF;'>"
                f"Page <strong>{effective_page_w}</strong> of <strong>{total_pages_w}</strong> "
                f"&nbsp;·&nbsp; Total Records: <strong>{total_records_w:,}</strong>"
                f"</div>",
                unsafe_allow_html=True
            )

        if not df_w.empty:
            st.dataframe(df_w, width="stretch")
            csv_w = df_w.to_csv(index=False).encode('utf-8')
            st.download_button(
                f"Export Page {effective_page_w} to CSV ({len(df_w)} records)",
                csv_w,
                f"weather_observations_page_{effective_page_w}.csv",
                "text/csv"
            )
        else:
            st.info("No weather observations in PostgreSQL.")

    elif explorer_view == "Exceedances":
        st.markdown("### Exceedance Incident Records")
        
        df_exc = load_exceedance_data()
        if not df_exc.empty:
            st.markdown(f"**Showing {len(df_exc)} exceedance records:**")
            st.dataframe(df_exc[["exceedance_id", "station_id", "date_local", "pollutant", "observed_mean", "threshold_value", "standard_name", "severity_level"]], width="stretch")
            csv_exc = df_exc.to_csv(index=False).encode('utf-8')
            st.download_button("Export Exceedance Records to CSV", csv_exc, "exceedances.csv", "text/csv")
        else:
            st.info("No exceedance records logged.")

    elif explorer_view == "Raw lake":
        st.markdown("### MongoDB Raw Telemetry Lake (Port 27017)")
        if not db_manager.is_mongo_connected:
            st.error(f"Cannot connect to MongoDB: {db_manager.mongo_error}. Ensure MongoDB is active on port 27017.")
        else:
            m_client = db_manager.mongo_client
            active_db = db_manager.mongo_db
            
            st.markdown(f"**Active MongoDB Lake Database:** `{active_db.name if active_db is not None else 'N/A'}`")
            
            m1, m2, m3 = st.columns(3)
            with m1:
                cnt_aq = db_manager.get_raw_collection_count("raw_measurements")
                st.metric("Raw Air Quality Payloads", f"{cnt_aq:,}")
            with m2:
                cnt_w = db_manager.get_raw_collection_count("raw_weather")
                st.metric("Raw Weather Payloads", f"{cnt_w:,}")
            with m3:
                cnt_audit = db_manager.get_raw_collection_count("ingestion_audit_logs")
                st.metric("Ingestion Audit Events", f"{cnt_audit:,}")

            st.markdown("---")
            st.markdown("#### Inspect Pristine Unparsed Source JSON Payload")
            col_target = st.selectbox("Select Target Collection", ["raw_measurements", "raw_weather", "ingestion_audit_logs"])
            
            latest_doc = db_manager.get_latest_raw_payload(col_target)
            if latest_doc:
                st.json(latest_doc)
            else:
                st.info(f"Collection `{col_target}` contains 0 unparsed JSON documents.")


# ==============================================================================
# PAGE 7: PIPELINE (PIPELINE MANAGEMENT)
# ==============================================================================
elif page == "Pipeline":
    st.markdown("## ⚙️ Ingestion & PySpark Pipeline Orchestration")
    
    st.markdown("""
    <div style='background-color:#141715; border-left:4px solid #22C55E; padding:14px 18px; border-radius:0 8px 8px 0; margin-bottom:20px;'>
        <strong>Polyglot ETL Architecture:</strong><br>
        1. <strong>OpenAQ & Open-Meteo Ingestion:</strong> Pristine JSON documents persisted directly to MongoDB Raw Lake.<br>
        2. <strong>Distributed PySpark Transformations:</strong> Standardization, stoichiometric unit conversions, Haversine weather joins, and rolling window aggregations.<br>
        3. <strong>PostgreSQL Warehousing:</strong> Processed measurements and summary tables committed with full ACID compliance.
    </div>
    """, unsafe_allow_html=True)

    col_btn, col_stats = st.columns([4, 6])
    
    with col_btn:
        st.markdown("#### Manual Pipeline Trigger")
        use_spark_opt = st.checkbox("Enable PySpark Distributed Engine", value=False, help="Executes PySpark windowing and aggregation transformations")
        
        if st.button("▶ Run Ingestion & Processing Pipeline", width="stretch"):
            with st.spinner("Executing End-to-End Pipeline..."):
                try:
                    orch = PipelineOrchestrator()
                    res = orch.run_pipeline(use_spark=use_spark_opt)
                    records_count = res.get('validated_records', res.get('records_fetched', 0))
                    status = res.get("status", "FAILED")
                    if status == "SUCCESS":
                        st.cache_data.clear()
                        st.success(
                            f"Pipeline completed. Loaded and validated {records_count} records "
                            f"in {res.get('duration_seconds', 0.0)}s, with "
                            f"{res.get('exceedance_records', 0)} recalculated exceedance records. "
                            "Dashboard data has been refreshed."
                        )
                    elif status == "NO_DATA_FETCHED":
                        st.warning(res.get("message", "The source returned no air-quality records for this request."))
                    else:
                        st.error(res.get("error", "The pipeline did not complete. Check the execution log for details."))
                except Exception as run_err:
                    st.error(f"Pipeline execution encountered an error: {run_err}")

    with col_stats:
        st.markdown("#### Last Ingestion Execution Metadata")
        last_log = get_last_ingestion_info()
        if last_log:
            st.markdown(f"""
            - **Run ID:** `{last_log.get('batch_id')}`
            - **Status:** `{last_log.get('status')}`
            - **Start Time:** `{last_log.get('start_time')}`
            - **Records Fetched:** `{last_log.get('records_fetched', 0):,}`
            - **Records Standardized:** `{last_log.get('records_standardized', 0):,}`
            - **Records Validated:** `{last_log.get('records_validated', 0):,}`
            - **Records Loaded:** `{last_log.get('records_persisted', 0):,}`
            - **Execution Duration:** `{last_log.get('execution_duration_sec', 0.0)}s`
            """)
        else:
            st.info("No recorded pipeline executions found in database.")

    st.markdown("---")
    st.markdown("#### Live Execution Log Stream")
    log_file = BASE_DIR / "logs" / "pipeline.log"
    if log_file.exists():
        with open(log_file, "r", encoding="utf-8", errors="ignore") as lf:
            lines = lf.readlines()[-35:]
        st.code("".join(lines), language="log")
    else:
        st.caption("Log file `logs/pipeline.log` not yet initialized.")

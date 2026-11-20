"""
Air Quality Exposure Pattern Explorer
Industry-Grade Environmental Intelligence & Analytics Dashboard
Designed for TY B.Tech CSE (AI & Analytics) Capstone / Practical Project
Technologies: Python, PostgreSQL, MongoDB, PySpark, Streamlit, Plotly
"""

import sys
import os
import json
from pathlib import Path
from datetime import datetime, date, timedelta
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from src.utils import get_logger, load_config
from src.db import db_manager
from src.analytics import EnvironmentalAnalytics
from src.pipeline import PipelineOrchestrator

logger = get_logger("app")

# ==============================================================================
# STREAMLIT PAGE CONFIGURATION & THEME
# ==============================================================================
st.set_page_config(
    page_title="Air Quality Exposure Pattern Explorer",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Dark Professional Environmental Intelligence Theme (CSS)
st.markdown("""
<style>
    /* Dark Theme Base & Canvas */
    .stApp {
        background-color: #0B0F19;
        color: #F8FAFC;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    }
    
    /* Top Header Card */
    .app-header {
        background: linear-gradient(135deg, #064E3B 0%, #065F46 50%, #047857 100%);
        color: #FFFFFF;
        padding: 22px 28px;
        border-radius: 12px;
        margin-bottom: 22px;
        border: 1px solid #059669;
        box-shadow: 0 4px 20px rgba(6, 78, 59, 0.35);
    }
    .app-header h1 {
        font-size: 24px;
        font-weight: 700;
        margin: 0;
        letter-spacing: -0.5px;
        color: #FFFFFF;
    }
    .app-header p {
        font-size: 13px;
        margin: 6px 0 0 0;
        color: #A7F3D0;
    }
    
    /* 5 KPI Metric Cards - Even Distribution & Dark Surface */
    .metric-card {
        background: #1E293B;
        border: 1px solid #334155;
        border-radius: 10px;
        padding: 16px 18px;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.25);
        transition: transform 0.15s ease, border-color 0.15s ease;
        height: 100%;
    }
    .metric-card:hover {
        transform: translateY(-2px);
        border-color: #10B981;
    }
    .metric-title {
        font-size: 11px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.8px;
        color: #94A3B8;
        margin-bottom: 8px;
    }
    .metric-value {
        font-size: 26px;
        font-weight: 700;
        color: #F8FAFC;
        line-height: 1.1;
    }
    .metric-caption {
        font-size: 12px;
        color: #10B981;
        margin-top: 6px;
        font-weight: 500;
    }
    .metric-caption-warn {
        font-size: 12px;
        color: #F87171;
        margin-top: 6px;
        font-weight: 500;
    }

    /* Status Pills */
    .status-pill {
        display: inline-block;
        padding: 3px 9px;
        border-radius: 9999px;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.3px;
        margin: 2px 0;
    }
    .status-online { background-color: rgba(16, 185, 129, 0.18); color: #34D399; border: 1px solid #059669; }
    .status-offline { background-color: rgba(239, 68, 68, 0.18); color: #F87171; border: 1px solid #DC2626; }

    /* Advisory Callout */
    .scientific-advisory {
        background-color: #0F291E;
        border-left: 4px solid #10B981;
        padding: 14px 18px;
        border-radius: 0 8px 8px 0;
        font-size: 13px;
        color: #D1FAE5;
        margin: 18px 0;
        border-top: 1px solid #064E3B;
        border-right: 1px solid #064E3B;
        border-bottom: 1px solid #064E3B;
    }

    /* Empty state card */
    .empty-state-card {
        background: #1E293B;
        border: 1px dashed #475569;
        border-radius: 10px;
        padding: 36px 24px;
        text-align: center;
        color: #94A3B8;
        margin: 20px 0;
    }
    .empty-state-card h3 {
        color: #F1F5F9;
        font-size: 18px;
        margin-bottom: 8px;
    }
</style>
""", unsafe_allow_html=True)


# ==============================================================================
# REAL DATABASE ACCESS FUNCTIONS (NO MOCKS / NO HARDCODING)
# ==============================================================================
def load_station_metadata():
    """Queries actual stations table from PostgreSQL."""
    if not db_manager.is_postgres_connected:
        return pd.DataFrame()
    return db_manager.fetch_dataframe("SELECT * FROM stations ORDER BY station_name;")


def load_kpi_summary():
    """Queries real KPI aggregates from PostgreSQL."""
    if not db_manager.is_postgres_connected:
        return {
            "pm25_avg": None,
            "pm10_avg": None,
            "stations_cnt": 0,
            "readings_cnt": 0,
            "exceed_cnt": 0
        }

    try:
        stations_df = db_manager.fetch_dataframe("SELECT count(*) as cnt FROM stations;")
        stations_cnt = int(stations_df.iloc[0]["cnt"]) if not stations_df.empty else 0

        readings_df = db_manager.fetch_dataframe("SELECT count(*) as cnt FROM validated_readings;")
        readings_cnt = int(readings_df.iloc[0]["cnt"]) if not readings_df.empty else 0

        # Authentic averages from valid readings
        pm25_df = db_manager.fetch_dataframe(
            "SELECT avg(standardized_value) as val FROM validated_readings WHERE pollutant='pm25' AND quality_flag='VALID';"
        )
        pm25_avg = round(float(pm25_df.iloc[0]["val"]), 1) if (not pm25_df.empty and pm25_df.iloc[0]["val"] is not None) else None

        pm10_df = db_manager.fetch_dataframe(
            "SELECT avg(standardized_value) as val FROM validated_readings WHERE pollutant='pm10' AND quality_flag='VALID';"
        )
        pm10_avg = round(float(pm10_df.iloc[0]["val"]), 1) if (not pm10_df.empty and pm10_df.iloc[0]["val"] is not None) else None

        # Real NAAQS 24h Exceedances
        exceed_df = db_manager.fetch_dataframe(
            "SELECT count(*) as cnt FROM exceedances WHERE standard_name='NAAQS_24H';"
        )
        exceed_cnt = int(exceed_df.iloc[0]["cnt"]) if not exceed_df.empty else 0

        return {
            "pm25_avg": pm25_avg,
            "pm10_avg": pm10_avg,
            "stations_cnt": stations_cnt,
            "readings_cnt": readings_cnt,
            "exceed_cnt": exceed_cnt
        }
    except Exception as e:
        logger.error(f"KPI query error: {e}")
        return {"pm25_avg": None, "pm10_avg": None, "stations_cnt": 0, "readings_cnt": 0, "exceed_cnt": 0}


def load_hourly_data(selected_stations, start_date, end_date):
    """Fetches real hourly summaries from PostgreSQL."""
    if not db_manager.is_postgres_connected:
        return pd.DataFrame()
    try:
        where_clauses = ["1=1"]
        if selected_stations:
            station_list_str = "', '".join(selected_stations)
            where_clauses.append(f"station_id IN ('{station_list_str}')")
        if start_date:
            where_clauses.append(f"date_local >= '{start_date}'")
        if end_date:
            where_clauses.append(f"date_local <= '{end_date}'")

        clause_str = " AND ".join(where_clauses)
        query = f"SELECT * FROM hourly_summary WHERE {clause_str} ORDER BY timestamp_utc ASC;"
        df = db_manager.fetch_dataframe(query)
        if not df.empty:
            df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"])
            df["timestamp_local"] = pd.to_datetime(df["timestamp_local"])
        return df
    except Exception as e:
        logger.error(f"Failed to load hourly data: {e}")
        return pd.DataFrame()


def load_daily_data(selected_stations, start_date, end_date):
    """Fetches real daily summaries from PostgreSQL."""
    if not db_manager.is_postgres_connected:
        return pd.DataFrame()
    try:
        where_clauses = ["1=1"]
        if selected_stations:
            station_list_str = "', '".join(selected_stations)
            where_clauses.append(f"station_id IN ('{station_list_str}')")
        if start_date:
            where_clauses.append(f"date_local >= '{start_date}'")
        if end_date:
            where_clauses.append(f"date_local <= '{end_date}'")

        clause_str = " AND ".join(where_clauses)
        query = f"SELECT * FROM daily_summary WHERE {clause_str} ORDER BY date_local ASC;"
        return db_manager.fetch_dataframe(query)
    except Exception as e:
        logger.error(f"Failed to load daily data: {e}")
        return pd.DataFrame()


def load_exceedance_data(selected_stations=None, pollutant=None):
    """Fetches real exceedance records from PostgreSQL."""
    if not db_manager.is_postgres_connected:
        return pd.DataFrame()
    try:
        where_clauses = ["1=1"]
        if selected_stations:
            station_list_str = "', '".join(selected_stations)
            where_clauses.append(f"station_id IN ('{station_list_str}')")
        if pollutant and pollutant != "All":
            where_clauses.append(f"pollutant = '{pollutant.lower()}'")

        clause_str = " AND ".join(where_clauses)
        query = f"SELECT * FROM exceedances WHERE {clause_str} ORDER BY date_local DESC;"
        return db_manager.fetch_dataframe(query)
    except Exception as e:
        logger.error(f"Failed to load exceedance data: {e}")
        return pd.DataFrame()


def load_data_quality_report():
    """Fetches real data quality audit report and unmatched records from PostgreSQL."""
    if not db_manager.is_postgres_connected:
        return pd.DataFrame(), pd.DataFrame()
    try:
        dq_df = db_manager.fetch_dataframe("SELECT * FROM data_quality_reports ORDER BY created_at DESC LIMIT 1;")
        unmatched_df = db_manager.fetch_dataframe("SELECT * FROM unmatched_records ORDER BY timestamp_utc DESC LIMIT 100;")
        return dq_df, unmatched_df
    except Exception as e:
        logger.error(f"Failed to load quality reports: {e}")
        return pd.DataFrame(), pd.DataFrame()


def get_last_ingestion_info():
    """Queries actual last ingestion timestamp and status from PostgreSQL."""
    if not db_manager.is_postgres_connected:
        return None
    try:
        logs_df = db_manager.fetch_dataframe("SELECT * FROM ingestion_logs ORDER BY start_time DESC LIMIT 1;")
        if not logs_df.empty:
            return logs_df.iloc[0].to_dict()
    except Exception:
        pass
    return None


# ==============================================================================
# SIDEBAR NAVIGATION & ACTUAL CONNECTION STATUS
# ==============================================================================
with st.sidebar:
    st.markdown("### 🌿 AQ Exposure Explorer")
    st.markdown("<span style='font-size:12px; color:#94A3B8;'>Air Quality Pattern & Exposure Intelligence</span>", unsafe_allow_html=True)
    st.markdown("---")

    # Actual Database Connection Indicators (No Demo / No SQLite)
    st.markdown("#### 🔌 Database Infrastructure Status")
    
    if db_manager.is_postgres_connected:
        st.markdown("<span class='status-pill status-online'>● PostgreSQL: Connected (Port 5432)</span>", unsafe_allow_html=True)
    else:
        st.markdown("<span class='status-pill status-offline'>● PostgreSQL: Offline / Unreachable</span>", unsafe_allow_html=True)

    if db_manager.is_mongo_connected:
        st.markdown("<span class='status-pill status-online'>● MongoDB: Connected (Port 27017)</span>", unsafe_allow_html=True)
    else:
        st.markdown("<span class='status-pill status-offline'>● MongoDB: Offline / Unreachable</span>", unsafe_allow_html=True)

    last_ingest = get_last_ingestion_info()
    if last_ingest:
        st.caption(f"Last Ingestion: {last_ingest.get('start_time')} ({last_ingest.get('status')})")
    else:
        st.caption("Last Ingestion: No runs recorded")

    st.markdown("---")

    # Seven Navigation Pages
    page = st.radio(
        "Navigation",
        [
            "1. Executive Overview",
            "2. Station Comparison",
            "3. Time-Series Explorer",
            "4. Exceedance Monitoring",
            "5. Data Quality & Audit",
            "6. Data Explorer",
            "7. Pipeline Management"
        ],
        index=0
    )

    st.markdown("---")
    st.markdown("#### 🎯 Filter Controls")

    # Station Filter
    stations_df = load_station_metadata()
    if not stations_df.empty:
        all_station_ids = stations_df["station_id"].tolist()
        station_names = dict(zip(stations_df["station_id"], stations_df["station_name"]))
        selected_stations = st.multiselect(
            "Monitoring Stations",
            options=all_station_ids,
            default=all_station_ids,
            format_func=lambda sid: f"{sid} ({station_names.get(sid, sid)})"
        )
    else:
        selected_stations = []

    # Pollutant Filter
    selected_pollutant = st.selectbox(
        "Primary Pollutant",
        options=["pm25", "pm10", "no2", "so2", "co", "o3"],
        index=0,
        format_func=lambda x: {
            "pm25": "PM2.5 (Fine Particulates)",
            "pm10": "PM10 (Coarse Particulates)",
            "no2": "NO2 (Nitrogen Dioxide)",
            "so2": "SO2 (Sulfur Dioxide)",
            "co": "CO (Carbon Monoxide)",
            "o3": "O3 (Ground-Level Ozone)"
        }.get(x, x.upper())
    )

    # Date Range Filter
    date_col1, date_col2 = st.columns(2)
    with date_col1:
        start_date = st.date_input("Start Date", value=date(2026, 1, 1))
    with date_col2:
        end_date = st.date_input("End Date", value=datetime.utcnow().date())

    st.markdown("---")
    st.markdown("<span style='font-size:11px; color:#64748B;'>TY B.Tech CSE (AI & Analytics) Capstone<br>Standard: SATP (25°C, 101.3 kPa)</span>", unsafe_allow_html=True)


# ==============================================================================
# HEADER BANNER
# ==============================================================================
st.markdown("""
<div class='app-header'>
    <h1>Air Quality Exposure Pattern Explorer</h1>
    <p>Environmental Intelligence Platform — Pune & Pimpri-Chinchwad CAAQMS Network</p>
</div>
""", unsafe_allow_html=True)

# Connection Alerts if database services are offline
if not db_manager.is_postgres_connected:
    st.error(f"⚠️ PostgreSQL Data Warehouse is disconnected: {db_manager.postgres_error}. Ensure PostgreSQL is active on port 5432 and configured in .env.")
if not db_manager.is_mongo_connected:
    st.warning(f"⚠️ MongoDB Raw Lake is disconnected: {db_manager.mongo_error}. Ensure MongoDB daemon is active on port 27017.")


# ==============================================================================
# PAGE 1: EXECUTIVE OVERVIEW (EXACTLY 5 KPI CARDS EVENLY DISTRIBUTED)
# ==============================================================================
if page == "1. Executive Overview":
    st.markdown("## 📊 Executive Overview & Network Status")
    
    kpis = load_kpi_summary()
    
    # EXACTLY FIVE KPI CARDS EVENLY DISTRIBUTED ACROSS THE DASHBOARD
    k1, k2, k3, k4, k5 = st.columns(5)
    
    with k1:
        pm25_val = f"{kpis['pm25_avg']} µg/m³" if kpis['pm25_avg'] is not None else "N/A"
        is_warn = kpis['pm25_avg'] is not None and kpis['pm25_avg'] > 60.0
        st.markdown(f"""
        <div class='metric-card'>
            <div class='metric-title'>Average PM2.5</div>
            <div class='metric-value'>{pm25_val}</div>
            <div class='{"metric-caption-warn" if is_warn else "metric-caption"}'>
                {'Exceeds NAAQS 24h Limit' if is_warn else ('Within 60 µg/m³ Limit' if kpis['pm25_avg'] is not None else 'No Observations')}
            </div>
        </div>
        """, unsafe_allow_html=True)

    with k2:
        pm10_val = f"{kpis['pm10_avg']} µg/m³" if kpis['pm10_avg'] is not None else "N/A"
        is_warn_pm10 = kpis['pm10_avg'] is not None and kpis['pm10_avg'] > 100.0
        st.markdown(f"""
        <div class='metric-card'>
            <div class='metric-title'>Average PM10</div>
            <div class='metric-value'>{pm10_val}</div>
            <div class='{"metric-caption-warn" if is_warn_pm10 else "metric-caption"}'>
                {'Exceeds NAAQS 24h Limit' if is_warn_pm10 else ('Within 100 µg/m³ Limit' if kpis['pm10_avg'] is not None else 'No Observations')}
            </div>
        </div>
        """, unsafe_allow_html=True)

    with k3:
        st.markdown(f"""
        <div class='metric-card'>
            <div class='metric-title'>Active Stations</div>
            <div class='metric-value'>{kpis['stations_cnt']}</div>
            <div class='metric-caption'>Pune & PCMC CAAQMS</div>
        </div>
        """, unsafe_allow_html=True)

    with k4:
        st.markdown(f"""
        <div class='metric-card'>
            <div class='metric-title'>Total Observations</div>
            <div class='metric-value'>{kpis['readings_cnt']:,}</div>
            <div class='metric-caption'>Standardized Readings</div>
        </div>
        """, unsafe_allow_html=True)

    with k5:
        st.markdown(f"""
        <div class='metric-card'>
            <div class='metric-title'>NAAQS Exceedances</div>
            <div class='metric-value' style='color: {"#F87171" if kpis["exceed_cnt"] > 0 else "#34D399"};'>{kpis['exceed_cnt']}</div>
            <div class='metric-caption-warn'>Regulatory Breaches</div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # Automated Summary Callout based strictly on actual query results
    if kpis['readings_cnt'] > 0:
        st.markdown(f"""
        <div class='scientific-advisory'>
            <strong>Environmental Intelligence Diagnostic:</strong> Based on <strong>{kpis['readings_cnt']:,} authentic observations</strong> 
            queried from the PostgreSQL Data Warehouse across <strong>{kpis['stations_cnt']} monitoring stations</strong>:
            the network average concentration for PM2.5 is <strong>{pm25_val}</strong> and PM10 is <strong>{pm10_val}</strong>. 
            A total of <strong>{kpis['exceed_cnt']} station-days</strong> exceeded the Indian National Ambient Air Quality Standards (NAAQS 24-hour statutory limits).
        </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown("""
        <div class='empty-state-card'>
            <h3>No Atmospheric Telemetry Currently in Database</h3>
            <p>The PostgreSQL Data Warehouse currently holds 0 observation records. Navigate to <strong>Page 7 (Pipeline Management)</strong> in the sidebar to execute the live data ingestion pipeline from OpenAQ and Open-Meteo APIs.</p>
        </div>
        """, unsafe_allow_html=True)

    # Trends and Station Comparison Charts
    daily_df = load_daily_data(selected_stations, start_date, end_date)
    hourly_df = load_hourly_data(selected_stations, start_date, end_date)

    if not daily_df.empty:
        col_c1, col_c2 = st.columns([7, 5])
        with col_c1:
            st.markdown("#### 📈 Daily Pollution Trends (NAAQS vs WHO Reference)")
            pol_col = f"{selected_pollutant}_mean"
            fig_trend = px.line(
                daily_df,
                x="date_local",
                y=pol_col,
                color="station_id",
                title=f"Daily Mean Concentration — {selected_pollutant.upper()} by Station",
                labels={"date_local": "Date", pol_col: f"{selected_pollutant.upper()} Concentration (µg/m³)"},
                color_discrete_sequence=px.colors.qualitative.Emerald
            )
            # Standard reference lines
            if selected_pollutant == "pm25":
                fig_trend.add_hline(y=60.0, line_dash="dash", line_color="#EF4444", annotation_text="NAAQS 24h Limit (60 µg/m³)")
                fig_trend.add_hline(y=15.0, line_dash="dot", line_color="#3B82F6", annotation_text="WHO 2021 Target (15 µg/m³)")
            elif selected_pollutant == "pm10":
                fig_trend.add_hline(y=100.0, line_dash="dash", line_color="#EF4444", annotation_text="NAAQS 24h Limit (100 µg/m³)")
                fig_trend.add_hline(y=45.0, line_dash="dot", line_color="#3B82F6", annotation_text="WHO 2021 Target (45 µg/m³)")

            fig_trend.update_layout(
                template="plotly_dark",
                paper_bgcolor="#1E293B",
                plot_bgcolor="#1E293B",
                height=380,
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                margin=dict(l=40, r=20, t=50, b=40)
            )
            st.plotly_chart(fig_trend, use_container_width=True)

        with col_c2:
            st.markdown("#### 📊 Station Exposure Ranking")
            if not hourly_df.empty:
                col_name = f"{selected_pollutant}_mean"
                st_avg = hourly_df.groupby("station_id")[col_name].mean().reset_index()
                st_avg = st_avg.sort_values(by=col_name, ascending=False)
                fig_bar = px.bar(
                    st_avg,
                    x=col_name,
                    y="station_id",
                    orientation="h",
                    title=f"Mean {selected_pollutant.upper()} Exposure Ranking",
                    labels={col_name: f"Mean {selected_pollutant.upper()} (µg/m³)", "station_id": "Station"},
                    color=col_name,
                    color_continuous_scale="Greens"
                )
                fig_bar.update_layout(
                    template="plotly_dark",
                    paper_bgcolor="#1E293B",
                    plot_bgcolor="#1E293B",
                    height=380,
                    margin=dict(l=40, r=20, t=50, b=40),
                    yaxis={'categoryorder': 'total ascending'}
                )
                st.plotly_chart(fig_bar, use_container_width=True)

    # Geospatial Map
    if not stations_df.empty:
        st.markdown("#### 🗺️ Monitoring Network Coordinates & Land-Use Classifications")
        if hasattr(px, "scatter_map"):
            fig_map = px.scatter_map(
                stations_df,
                lat="latitude",
                lon="longitude",
                hover_name="station_name",
                hover_data=["location_type", "dominant_sources", "elevation_m"],
                zoom=10,
                color="location_type",
                size=[14] * len(stations_df),
                title="Pune & PCMC Air Quality Monitoring Network"
            )
            fig_map.update_layout(
                template="plotly_dark",
                map_style="carto-darkmatter",
                height=380,
                margin=dict(l=0, r=0, t=40, b=0)
            )
            st.plotly_chart(fig_map, use_container_width=True)


# ==============================================================================
# PAGE 2: STATION COMPARISON
# ==============================================================================
elif page == "2. Station Comparison":
    st.markdown("## 🔍 Multi-Station Atmospheric Comparison")
    
    hourly_df = load_hourly_data(selected_stations, start_date, end_date)
    if hourly_df.empty:
        st.markdown("""
        <div class='empty-state-card'>
            <h3>No Observations Available for Station Comparison</h3>
            <p>There are currently no observations in the PostgreSQL database matching your station and date criteria. Use <strong>Page 7 (Pipeline Management)</strong> to ingest live data.</p>
        </div>
        """, unsafe_allow_html=True)
    else:
        tab1, tab2, tab3 = st.tabs(["Diurnal Hourly Curves", "Weekday vs Weekend Patterns", "Statistical Dispersion Box Plots"])
        
        with tab1:
            st.markdown("#### Diurnal 24-Hour Profiles Across Stations")
            diurnal = EnvironmentalAnalytics.calculate_diurnal_profile(hourly_df, selected_pollutant)
            if not diurnal.empty:
                fig_diurnal = px.line(
                    diurnal,
                    x="hour_of_day",
                    y="mean",
                    color="station_id",
                    title=f"24-Hour Diurnal Cycle for {selected_pollutant.upper()} by Station",
                    labels={"hour_of_day": "Hour of Day (Local Time)", "mean": f"Mean {selected_pollutant.upper()} (µg/m³)"},
                    markers=True,
                    color_discrete_sequence=px.colors.qualitative.Dark24
                )
                fig_diurnal.update_layout(template="plotly_dark", paper_bgcolor="#1E293B", plot_bgcolor="#1E293B", height=420)
                st.plotly_chart(fig_diurnal, use_container_width=True)

        with tab2:
            st.markdown("#### Weekday vs Weekend Emission Variances")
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
                    color_discrete_map={"Weekday": "#10B981", "Weekend": "#F59E0B"}
                )
                fig_wk.update_layout(template="plotly_dark", paper_bgcolor="#1E293B", plot_bgcolor="#1E293B", height=420)
                st.plotly_chart(fig_wk, use_container_width=True)

        with tab3:
            st.markdown("#### Pollutant Dispersion Box Plots")
            col_name = f"{selected_pollutant}_mean"
            valid_vals = hourly_df.dropna(subset=[col_name])
            if not valid_vals.empty:
                fig_box = px.box(
                    valid_vals,
                    x="station_id",
                    y=col_name,
                    color="station_id",
                    points="outliers",
                    title=f"Dispersion and Outliers for {selected_pollutant.upper()} (µg/m³)",
                    labels={col_name: f"{selected_pollutant.upper()} (µg/m³)", "station_id": "Station"}
                )
                fig_box.update_layout(template="plotly_dark", paper_bgcolor="#1E293B", plot_bgcolor="#1E293B", height=420)
                st.plotly_chart(fig_box, use_container_width=True)


# ==============================================================================
# PAGE 3: TIME-SERIES EXPLORER
# ==============================================================================
elif page == "3. Time-Series Explorer":
    st.markdown("## 📈 Interactive Time-Series & Weather Overlay")
    
    hourly_df = load_hourly_data(selected_stations, start_date, end_date)
    if hourly_df.empty:
        st.markdown("""
        <div class='empty-state-card'>
            <h3>No Time-Series Telemetry Available</h3>
            <p>No observations found in the database. Run the pipeline from <strong>Page 7</strong> to ingest telemetry.</p>
        </div>
        """, unsafe_allow_html=True)
    else:
        st_select = st.selectbox("Select Station to Analyze", options=selected_stations if selected_stations else hourly_df["station_id"].unique())
        st_df = hourly_df[hourly_df["station_id"] == st_select].copy()
        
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

        pol_col = f"{selected_pollutant}_mean"
        fig_dual = make_subplots(specs=[[{"secondary_y": True}]])
        
        fig_dual.add_trace(
            go.Scatter(
                x=st_df["timestamp_local"],
                y=st_df[pol_col],
                name=f"{selected_pollutant.upper()} Concentration",
                line=dict(color="#10B981", width=2)
            ),
            secondary_y=False
        )

        fig_dual.add_trace(
            go.Scatter(
                x=st_df["timestamp_local"],
                y=st_df[weather_var],
                name=weather_var.replace("_", " ").title(),
                line=dict(color="#60A5FA", width=1.5, dash="dot")
            ),
            secondary_y=True
        )

        fig_dual.update_layout(
            title=f"{selected_pollutant.upper()} vs {weather_var.replace('_', ' ').title()} — {st_select}",
            template="plotly_dark",
            paper_bgcolor="#1E293B",
            plot_bgcolor="#1E293B",
            height=460,
            hovermode="x unified",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        fig_dual.update_yaxes(title_text=f"{selected_pollutant.upper()} (µg/m³)", secondary_y=False)
        fig_dual.update_yaxes(title_text=weather_var.replace("_", " ").title(), secondary_y=True)

        st.plotly_chart(fig_dual, use_container_width=True)

        st.markdown("#### 📋 Observation Records Table")
        st.dataframe(
            st_df[["timestamp_local", pol_col, weather_var, "season", "day_of_week", "hourly_completeness_pct"]].tail(50),
            use_container_width=True
        )


# ==============================================================================
# PAGE 4: EXCEEDANCE MONITORING
# ==============================================================================
elif page == "4. Exceedance Monitoring":
    st.markdown("## 🚨 Pollutant Threshold Exceedances (NAAQS vs WHO)")
    
    st.markdown("""
    <div style='background-color:#1E293B; border-left:4px solid #3B82F6; padding:12px 16px; border-radius:0 8px 8px 0; margin-bottom:16px;'>
        <strong>Regulatory Limits vs Public Health Guidelines:</strong><br>
        • <strong>Indian NAAQS (CPCB 2009):</strong> Mandatory statutory compliance 24h limits (PM2.5: 60 µg/m³, PM10: 100 µg/m³).<br>
        • <strong>WHO 2021 Global Guidelines:</strong> Evidence-based health benchmarks (PM2.5: 15 µg/m³, PM10: 45 µg/m³).
    </div>
    """, unsafe_allow_html=True)

    exceed_df = load_exceedance_data(selected_stations, selected_pollutant)
    
    if exceed_df.empty:
        st.markdown("""
        <div class='empty-state-card'>
            <h3>No Exceedance Incidents Found</h3>
            <p>No threshold exceedances recorded for the current filter criteria.</p>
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
                title="Exceedance Share: Regulatory vs Health Targets",
                color="standard_name",
                color_discrete_map={"NAAQS_24H": "#EF4444", "WHO_2021_24H": "#F59E0B"}
            )
            fig_pie.update_layout(template="plotly_dark", paper_bgcolor="#1E293B", height=350)
            st.plotly_chart(fig_pie, use_container_width=True)

        with exc_col2:
            st.markdown("#### Station Exceedance Severity Breakdown")
            sev = exceed_df.groupby(["station_id", "severity_level"]).size().reset_index(name="count")
            fig_sev = px.bar(
                sev,
                x="station_id",
                y="count",
                color="severity_level",
                title="Breaches by Severity Tier",
                color_discrete_map={"MODERATE": "#FDE047", "HIGH": "#FB923C", "SEVERE": "#EF4444", "HAZARDOUS": "#991B1B"}
            )
            fig_sev.update_layout(template="plotly_dark", paper_bgcolor="#1E293B", plot_bgcolor="#1E293B", height=350)
            st.plotly_chart(fig_sev, use_container_width=True)

        st.markdown("#### 📥 Exceedance Incidents Log")
        st.dataframe(exceed_df, use_container_width=True)
        csv_bytes = exceed_df.to_csv(index=False).encode('utf-8')
        st.download_button(
            label="Download Exceedances CSV",
            data=csv_bytes,
            file_name=f"exceedance_records_{selected_pollutant}_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv"
        )


# ==============================================================================
# PAGE 5: DATA QUALITY & AUDIT
# ==============================================================================
elif page == "5. Data Quality & Audit":
    st.markdown("## 🛡️ Data Quality Monitoring & Pipeline Audit")
    
    dq_report, unmatched_df = load_data_quality_report()
    
    if dq_report.empty:
        st.markdown("""
        <div class='empty-state-card'>
            <h3>No Data Quality Reports Available</h3>
            <p>Execute the pipeline from <strong>Page 7</strong> to generate data quality audit metrics.</p>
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

        st.markdown("<br>", unsafe_allow_html=True)
        
        audit_breakdown = pd.DataFrame([
            {"Issue Category": "Valid Records", "Count": int(r["valid_records"])},
            {"Issue Category": "Out-of-Range", "Count": int(r["out_of_range_count"])},
            {"Issue Category": "Missing Values", "Count": int(r["missing_value_count"])},
            {"Issue Category": "Stuck Sensor / Flatlines", "Count": int(r["stuck_sensor_count"])},
            {"Issue Category": "Missing Intervals", "Count": int(r["missing_interval_count"])},
            {"Issue Category": "Duplicate Observations", "Count": int(r["duplicate_count"])},
        ])

        col_dq1, col_dq2 = st.columns(2)
        with col_dq1:
            st.markdown("#### Quality Flag Distribution")
            fig_flags = px.bar(
                audit_breakdown,
                x="Issue Category",
                y="Count",
                log_y=True,
                title="Observation Quality Audit Counts (Log Scale)",
                color="Issue Category",
                color_discrete_sequence=px.colors.qualitative.Prism
            )
            fig_flags.update_layout(template="plotly_dark", paper_bgcolor="#1E293B", plot_bgcolor="#1E293B", height=380, showlegend=False)
            st.plotly_chart(fig_flags, use_container_width=True)

        with col_dq2:
            st.markdown("#### Spatiotemporal Weather Matching Audit")
            st.markdown(f"""
            - **Weather Match Attempts:** {int(r['weather_match_attempted']):,}
            - **Successfully Matched:** {int(r['weather_match_successful']):,}
            - **Match Success Rate:** {r['weather_match_rate_pct']}%
            - **Configured Distance Limit:** 15.0 km (Haversine formula)
            - **Configured Time Tolerance:** ±30 minutes
            """)
            if not unmatched_df.empty:
                st.markdown("**Sample Rejected / Unmatched Telemetry Log:**")
                st.dataframe(unmatched_df[["station_id", "timestamp_utc", "closest_distance_km", "rejection_reason"]].head(8), use_container_width=True)


# ==============================================================================
# PAGE 6: DATA EXPLORER
# ==============================================================================
elif page == "6. Data Explorer":
    st.markdown("## 🔍 PostgreSQL Data Warehouse Explorer")
    
    if not db_manager.is_postgres_connected:
        st.error(f"Cannot query PostgreSQL: {db_manager.postgres_error}. Please ensure PostgreSQL is running.")
    else:
        table_choice = st.selectbox(
            "Select Database Table",
            options=["validated_readings", "hourly_summary", "daily_summary", "weather_observations", "stations", "exceedances", "ingestion_logs"]
        )

        limit_records = st.slider("Max Record Fetch Limit", min_value=10, max_value=500, value=100, step=10)
        query = f"SELECT * FROM {table_choice} LIMIT {limit_records};"
        df_preview = db_manager.fetch_dataframe(query)
        
        if df_preview.empty:
            st.info(f"Table `{table_choice}` is currently empty.")
        else:
            st.markdown(f"**Showing {len(df_preview)} records from `{table_choice}`:**")
            st.dataframe(df_preview, use_container_width=True)
            
            csv_bytes = df_preview.to_csv(index=False).encode('utf-8')
            st.download_button(
                label=f"Export `{table_choice}` as CSV",
                data=csv_bytes,
                file_name=f"{table_choice}_export_{datetime.now().strftime('%Y%m%d%H%M')}.csv",
                mime="text/csv"
            )


# ==============================================================================
# PAGE 7: PIPELINE MANAGEMENT
# ==============================================================================
elif page == "7. Pipeline Management":
    st.markdown("## ⚙️ Data Engineering Pipeline & Live Ingestion")
    
    st.markdown("Trigger live ingestion from OpenAQ REST API and Open-Meteo Meteorology into MongoDB and PostgreSQL.")
    
    col_p1, col_p2 = st.columns(2)
    with col_p1:
        st.markdown("#### 🚀 Pipeline Execution Controls")
        target_city = st.text_input("City Jurisdiction", value="Pune")
        spark_toggle = st.checkbox("Enable PySpark Distributed Transformation Engine", value=True)
        
        if st.button("Execute Live Ingestion Pipeline Batch", type="primary"):
            with st.spinner("Connecting to OpenAQ & Open-Meteo APIs and processing data pipeline..."):
                orchestrator = PipelineOrchestrator()
                result = orchestrator.run_pipeline(
                    city=target_city,
                    use_spark=spark_toggle
                )

                if result.get("status") == "SUCCESS":
                    st.success(f"Pipeline executed successfully in {result.get('duration_seconds')}s! Batch ID: {result.get('batch_id')}")
                    st.rerun()
                elif result.get("status") == "NO_DATA_FETCHED":
                    st.warning(f"Pipeline executed, but no new telemetry was fetched: {result.get('message')}")
                else:
                    st.error(f"Pipeline failed: {result.get('error')}")

    with col_p2:
        st.markdown("#### 📜 Recent Ingestion Execution Audit Trail")
        logs_df = db_manager.fetch_dataframe("SELECT * FROM ingestion_logs ORDER BY start_time DESC LIMIT 8;")
        if not logs_df.empty:
            st.dataframe(logs_df[["batch_id", "status", "records_fetched", "records_persisted", "execution_duration_sec"]], use_container_width=True)
        else:
            st.info("No ingestion audit events recorded in PostgreSQL yet.")

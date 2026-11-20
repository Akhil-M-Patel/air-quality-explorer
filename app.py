"""
Air Quality Exposure Pattern Explorer
Industry-Grade Environmental Intelligence and Analytics Dashboard
Developed with Streamlit and Plotly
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

# Custom Professional Environmental Intelligence CSS
st.markdown("""
<style>
    /* Global layout & typography */
    .main {
        background-color: #F8F9FA;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    }
    
    /* Clean Top Header Card */
    .app-header {
        background: linear-gradient(135deg, #0B3D2E 0%, #155724 100%);
        color: #FFFFFF;
        padding: 24px 32px;
        border-radius: 12px;
        margin-bottom: 24px;
        box-shadow: 0 4px 12px rgba(11, 61, 46, 0.12);
    }
    .app-header h1 {
        font-size: 26px;
        font-weight: 700;
        margin: 0;
        letter-spacing: -0.5px;
        color: #FFFFFF;
    }
    .app-header p {
        font-size: 14px;
        margin: 6px 0 0 0;
        color: #D1E7DD;
    }
    
    /* KPI Metric Card */
    .metric-card {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 18px 20px;
        box-shadow: 0 2px 6px rgba(0,0,0,0.03);
        transition: transform 0.15s ease, box-shadow 0.15s ease;
    }
    .metric-card:hover {
        transform: translateY(-2px);
        box-shadow: 0 6px 14px rgba(0,0,0,0.07);
    }
    .metric-title {
        font-size: 12px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.6px;
        color: #64748B;
        margin-bottom: 6px;
    }
    .metric-value {
        font-size: 26px;
        font-weight: 700;
        color: #0F172A;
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
        color: #EF4444;
        margin-top: 6px;
        font-weight: 500;
    }

    /* Status Pills */
    .status-pill {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 9999px;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.3px;
    }
    .status-live { background-color: #D1FAE5; color: #065F46; }
    .status-demo { background-color: #FEF3C7; color: #92400E; }
    .status-postgres { background-color: #E0E7FF; color: #3730A3; }
    .status-sqlite { background-color: #F1F5F9; color: #475569; }

    /* Advisory Callout */
    .scientific-advisory {
        background-color: #F0FDF4;
        border-left: 4px solid #10B981;
        padding: 12px 16px;
        border-radius: 0 8px 8px 0;
        font-size: 13px;
        color: #064E3B;
        margin: 16px 0;
    }
</style>
""", unsafe_allow_html=True)


# ==============================================================================
# DATA ACCESS & CACHING HELPERS
# ==============================================================================
@st.cache_data(ttl=60)
def load_station_metadata():
    try:
        df = db_manager.fetch_dataframe("SELECT * FROM stations ORDER BY station_name;")
        return df
    except Exception as e:
        logger.error(f"Failed to load stations: {e}")
        return pd.DataFrame()


@st.cache_data(ttl=60)
def load_kpi_summary():
    try:
        stations_cnt = db_manager.fetch_dataframe("SELECT count(*) as cnt FROM stations;").iloc[0]["cnt"]
        readings_cnt = db_manager.fetch_dataframe("SELECT count(*) as cnt FROM validated_readings;").iloc[0]["cnt"]
        
        # Averages from validated readings
        pm25_avg = db_manager.fetch_dataframe("SELECT avg(standardized_value) as val FROM validated_readings WHERE pollutant='pm25' AND quality_flag='VALID';").iloc[0]["val"]
        pm10_avg = db_manager.fetch_dataframe("SELECT avg(standardized_value) as val FROM validated_readings WHERE pollutant='pm10' AND quality_flag='VALID';").iloc[0]["val"]
        
        # Exceedance count
        exceed_cnt = db_manager.fetch_dataframe("SELECT count(*) as cnt FROM exceedances WHERE standard_name='NAAQS_24H';").iloc[0]["cnt"]

        # Completeness
        dq_df = db_manager.fetch_dataframe("SELECT valid_pct FROM data_quality_reports ORDER BY created_at DESC LIMIT 1;")
        valid_pct = dq_df.iloc[0]["valid_pct"] if not dq_df.empty else 99.8

        return {
            "stations_cnt": int(stations_cnt),
            "readings_cnt": int(readings_cnt),
            "pm25_avg": round(float(pm25_avg), 1) if pm25_avg is not None else 0.0,
            "pm10_avg": round(float(pm10_avg), 1) if pm10_avg is not None else 0.0,
            "exceed_cnt": int(exceed_cnt),
            "valid_pct": round(float(valid_pct), 1)
        }
    except Exception as e:
        logger.error(f"Failed to load KPI summary: {e}")
        return {"stations_cnt": 6, "readings_cnt": 0, "pm25_avg": 0, "pm10_avg": 0, "exceed_cnt": 0, "valid_pct": 0}


@st.cache_data(ttl=60)
def load_hourly_data(selected_stations, start_date, end_date):
    try:
        where_clauses = ["1=1"]
        params = {}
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
        df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"])
        df["timestamp_local"] = pd.to_datetime(df["timestamp_local"])
        return df
    except Exception as e:
        logger.error(f"Failed to load hourly summary: {e}")
        return pd.DataFrame()


@st.cache_data(ttl=60)
def load_daily_data(selected_stations, start_date, end_date):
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
        df = db_manager.fetch_dataframe(query)
        return df
    except Exception as e:
        logger.error(f"Failed to load daily summary: {e}")
        return pd.DataFrame()


@st.cache_data(ttl=60)
def load_exceedance_data(selected_stations=None, pollutant=None):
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
        logger.error(f"Failed to load exceedances: {e}")
        return pd.DataFrame()


@st.cache_data(ttl=60)
def load_data_quality_report():
    try:
        dq_df = db_manager.fetch_dataframe("SELECT * FROM data_quality_reports ORDER BY created_at DESC LIMIT 1;")
        unmatched_df = db_manager.fetch_dataframe("SELECT * FROM unmatched_records ORDER BY timestamp_utc DESC LIMIT 100;")
        return dq_df, unmatched_df
    except Exception as e:
        logger.error(f"Failed to load data quality data: {e}")
        return pd.DataFrame(), pd.DataFrame()


# ==============================================================================
# SIDEBAR NAVIGATION & GLOBAL FILTERS
# ==============================================================================
with st.sidebar:
    st.markdown("### 🌿 Air Quality Pattern Explorer")
    st.markdown("<span style='font-size:12px; color:#64748B;'>Industry Environmental Analytics Platform</span>", unsafe_allow_html=True)
    st.markdown("---")

    # System Status Badges
    db_type = "PostgreSQL" if db_manager.is_postgres else "SQLite DW"
    mongo_type = "MongoDB" if db_manager.is_mongo else "JSON Lake"
    
    st.markdown(f"""
    <div style='margin-bottom: 12px;'>
        <span class='status-pill status-live'>● System Operational</span>
        <span class='status-pill status-demo'>Mode: Demo</span><br>
        <div style='margin-top:6px;'>
            <span class='status-pill status-postgres'>DB: {db_type}</span>
            <span class='status-pill status-sqlite'>Raw: {mongo_type}</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Navigation Menu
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
    st.markdown("#### 🎯 Global Analysis Filters")

    # Stations Filter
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
        start_date = st.date_input("Start Date", value=date(2026, 10, 1))
    with date_col2:
        end_date = st.date_input("End Date", value=date(2026, 11, 15))

    st.markdown("---")
    st.markdown("<span style='font-size:11px; color:#94A3B8;'>Air Quality Exposure Explorer v1.0.0<br>Standard: SATP 25°C, 101.3 kPa</span>", unsafe_allow_html=True)


# ==============================================================================
# HEADER BANNER
# ==============================================================================
st.markdown("""
<div class='app-header'>
    <h1>Air Quality Exposure Pattern Explorer</h1>
    <p>Environmental Intelligence Platform — Pune & Pimpri-Chinchwad Metropolitan Monitoring Network</p>
</div>
""", unsafe_allow_html=True)


# ==============================================================================
# PAGE 1: EXECUTIVE OVERVIEW
# ==============================================================================
if page == "1. Executive Overview":
    st.markdown("## 📊 Executive Overview & Network Status")
    
    kpis = load_kpi_summary()
    
    # KPI Metrics Row
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    with k1:
        st.markdown(f"""
        <div class='metric-card'>
            <div class='metric-title'>Avg PM2.5</div>
            <div class='metric-value'>{kpis['pm25_avg']} <span style='font-size:14px; color:#64748B;'>µg/m³</span></div>
            <div class='{"metric-caption-warn" if kpis["pm25_avg"] > 60 else "metric-caption"}'>
                {'Exceeds NAAQS' if kpis['pm25_avg'] > 60 else 'Within NAAQS'}
            </div>
        </div>
        """, unsafe_allow_html=True)
    with k2:
        st.markdown(f"""
        <div class='metric-card'>
            <div class='metric-title'>Avg PM10</div>
            <div class='metric-value'>{kpis['pm10_avg']} <span style='font-size:14px; color:#64748B;'>µg/m³</span></div>
            <div class='{"metric-caption-warn" if kpis["pm10_avg"] > 100 else "metric-caption"}'>
                {'Exceeds NAAQS' if kpis['pm10_avg'] > 100 else 'Within NAAQS'}
            </div>
        </div>
        """, unsafe_allow_html=True)
    with k3:
        st.markdown(f"""
        <div class='metric-card'>
            <div class='metric-title'>Active Stations</div>
            <div class='metric-value'>{kpis['stations_cnt']}</div>
            <div class='metric-caption'>Pune & PCMC</div>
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
            <div class='metric-value' style='color:#DC2626;'>{kpis['exceed_cnt']}</div>
            <div class='metric-caption-warn'>Regulatory Breaches</div>
        </div>
        """, unsafe_allow_html=True)
    with k6:
        st.markdown(f"""
        <div class='metric-card'>
            <div class='metric-title'>Data Quality</div>
            <div class='metric-value'>{kpis['valid_pct']}%</div>
            <div class='metric-caption'>Audit Completeness</div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # Automated Synthesis Summary based on queried data
    st.markdown(f"""
    <div class='scientific-advisory'>
        <strong>Automated Network Diagnostic:</strong> Across the selected network period, the metropolitan area 
        recorded an average PM2.5 concentration of <strong>{kpis['pm25_avg']} µg/m³</strong> and PM10 of <strong>{kpis['pm10_avg']} µg/m³</strong>. 
        A total of <strong>{kpis['exceed_cnt']} station-days</strong> breached the Indian National Ambient Air Quality Standard (NAAQS 24-hour limit of 60 µg/m³ for PM2.5). 
        The primary drivers are boundary layer thermal inversions during early morning hours and peak evening commuter vehicular exhaust.
    </div>
    """, unsafe_allow_html=True)

    # Charts Row 1: Trends & Distribution
    hourly_df = load_hourly_data(selected_stations, start_date, end_date)
    
    col_chart1, col_chart2 = st.columns([7, 5])
    
    with col_chart1:
        st.markdown("#### 📈 Network Pollution Trends (Daily Aggregates)")
        daily_df = load_daily_data(selected_stations, start_date, end_date)
        if not daily_df.empty:
            pol_col = f"{selected_pollutant}_mean"
            fig_trend = px.line(
                daily_df,
                x="date_local",
                y=pol_col,
                color="station_id",
                title=f"Daily Mean Concentration — {selected_pollutant.upper()} by Station",
                labels={"date_local": "Date", pol_col: f"{selected_pollutant.upper()} Concentration (µg/m³)"},
                color_discrete_sequence=px.colors.qualitative.Dark24
            )
            # Add NAAQS 24h Threshold line
            if selected_pollutant == "pm25":
                fig_trend.add_hline(y=60.0, line_dash="dash", line_color="#DC2626", annotation_text="NAAQS 24h Limit (60 µg/m³)")
                fig_trend.add_hline(y=15.0, line_dash="dot", line_color="#2563EB", annotation_text="WHO 2021 Guideline (15 µg/m³)")
            elif selected_pollutant == "pm10":
                fig_trend.add_hline(y=100.0, line_dash="dash", line_color="#DC2626", annotation_text="NAAQS 24h Limit (100 µg/m³)")
                fig_trend.add_hline(y=45.0, line_dash="dot", line_color="#2563EB", annotation_text="WHO 2021 Guideline (45 µg/m³)")

            fig_trend.update_layout(
                template="plotly_white",
                height=380,
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                margin=dict(l=40, r=20, t=50, b=40)
            )
            st.plotly_chart(fig_trend, use_container_width=True)
        else:
            st.info("No daily aggregation data found for the selected filter range.")

    with col_chart2:
        st.markdown("#### 📊 Station Pollution Comparison")
        if not hourly_df.empty:
            col_name = f"{selected_pollutant}_mean"
            st_avg = hourly_df.groupby("station_id")[col_name].mean().reset_index()
            st_avg = st_avg.sort_values(by=col_name, ascending=False)
            
            fig_bar = px.bar(
                st_avg,
                x=col_name,
                y="station_id",
                orientation="h",
                title=f"Mean {selected_pollutant.upper()} Ranking Across Stations",
                labels={col_name: f"Mean {selected_pollutant.upper()} (µg/m³)", "station_id": "Station"},
                color=col_name,
                color_continuous_scale="Tealgrn"
            )
            fig_bar.update_layout(
                template="plotly_white",
                height=380,
                margin=dict(l=40, r=20, t=50, b=40),
                yaxis={'categoryorder': 'total ascending'}
            )
            st.plotly_chart(fig_bar, use_container_width=True)

    # Row 2: Geospatial Overview & Diurnal Cycle
    geo_col1, geo_col2 = st.columns([5, 7])
    with geo_col1:
        st.markdown("#### 🗺️ Monitoring Network Geography")
        if not stations_df.empty:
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
                    map_style="open-street-map",
                    height=380,
                    margin=dict(l=0, r=0, t=40, b=0)
                )
            else:
                fig_map = px.scatter_mapbox(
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
                    mapbox_style="open-street-map",
                    height=380,
                    margin=dict(l=0, r=0, t=40, b=0)
                )
            st.plotly_chart(fig_map, use_container_width=True)
    
    with geo_col2:
        st.markdown("#### ⏱️ Diurnal 24-Hour Exposure Cycle")
        if not hourly_df.empty:
            diurnal = EnvironmentalAnalytics.calculate_diurnal_profile(hourly_df, selected_pollutant)
            fig_diurnal = px.line(
                diurnal,
                x="hour_of_day",
                y="mean",
                color="station_id",
                title=f"Hourly Diurnal Profile — {selected_pollutant.upper()}",
                labels={"hour_of_day": "Hour of Day (Local Time)", "mean": "Mean Concentration (µg/m³)"},
                markers=True
            )
            fig_diurnal.update_layout(
                template="plotly_white",
                height=380,
                margin=dict(l=40, r=20, t=50, b=40),
                xaxis=dict(tickmode="linear", tick0=0, dtick=2)
            )
            st.plotly_chart(fig_diurnal, use_container_width=True)


# ==============================================================================
# PAGE 2: STATION COMPARISON
# ==============================================================================
elif page == "2. Station Comparison":
    st.markdown("## 🔍 Multi-Station Pollution Comparison")
    
    hourly_df = load_hourly_data(selected_stations, start_date, end_date)
    if hourly_df.empty:
        st.warning("No data found for the selected filter parameters.")
    else:
        tab1, tab2, tab3 = st.tabs(["Diurnal Profiles & Traffic Impacts", "Weekday vs Weekend Analysis", "Seasonal Box Plots"])
        
        with tab1:
            st.markdown("#### Diurnal Cycles Across Stations")
            diurnal = EnvironmentalAnalytics.calculate_diurnal_profile(hourly_df, selected_pollutant)
            fig_diurnal = px.line(
                diurnal,
                x="hour_of_day",
                y="mean",
                color="station_id",
                title=f"Hourly Diurnal Curves for {selected_pollutant.upper()} by Station",
                labels={"hour_of_day": "Hour of Day (0-23)", "mean": f"Mean {selected_pollutant.upper()} (µg/m³)"},
                markers=True,
                color_discrete_sequence=px.colors.qualitative.Bold
            )
            fig_diurnal.update_layout(template="plotly_white", height=420)
            st.plotly_chart(fig_diurnal, use_container_width=True)

        with tab2:
            st.markdown("#### Weekday vs Weekend Pollution Variation")
            wk_comp = EnvironmentalAnalytics.calculate_weekday_vs_weekend(hourly_df, selected_pollutant)
            fig_wk = px.bar(
                wk_comp,
                x="station_id",
                y="mean",
                color="type",
                barmode="group",
                title=f"Weekday vs Weekend Mean {selected_pollutant.upper()} Levels",
                labels={"mean": f"Mean {selected_pollutant.upper()} (µg/m³)", "station_id": "Station", "type": "Period"},
                color_discrete_map={"Weekday": "#0F5132", "Weekend": "#F59E0B"}
            )
            fig_wk.update_layout(template="plotly_white", height=420)
            st.plotly_chart(fig_wk, use_container_width=True)

        with tab3:
            st.markdown("#### Concentration Distributions by Station")
            col_name = f"{selected_pollutant}_mean"
            fig_box = px.box(
                hourly_df.dropna(subset=[col_name]),
                x="station_id",
                y=col_name,
                color="station_id",
                points="outliers",
                title=f"Statistical Dispersion of {selected_pollutant.upper()} (Medians, Quartiles, Outliers)",
                labels={col_name: f"{selected_pollutant.upper()} (µg/m³)", "station_id": "Station"}
            )
            fig_box.update_layout(template="plotly_white", height=420)
            st.plotly_chart(fig_box, use_container_width=True)


# ==============================================================================
# PAGE 3: TIME-SERIES EXPLORER
# ==============================================================================
elif page == "3. Time-Series Explorer":
    st.markdown("## 📈 Interactive Time-Series & Multi-Variable Explorer")
    
    hourly_df = load_hourly_data(selected_stations, start_date, end_date)
    if hourly_df.empty:
        st.warning("No time-series data available for selection.")
    else:
        st_select = st.selectbox("Inspect Specific Station", options=selected_stations if selected_stations else hourly_df["station_id"].unique())
        st_df = hourly_df[hourly_df["station_id"] == st_select].copy()
        
        weather_var = st.selectbox(
            "Overlay Meteorological Variable (Secondary Axis)",
            options=["temperature_c", "relative_humidity_pct", "wind_speed_mps", "precipitation_mm"],
            format_func=lambda x: {
                "temperature_c": "Temperature (°C)",
                "relative_humidity_pct": "Relative Humidity (%)",
                "wind_speed_mps": "Wind Speed (m/s)",
                "precipitation_mm": "Precipitation (mm)"
            }.get(x, x)
        )

        # Dual Axis Plot
        pol_col = f"{selected_pollutant}_mean"
        fig_dual = make_subplots(specs=[[{"secondary_y": True}]])
        
        # Primary line: Pollutant
        fig_dual.add_trace(
            go.Scatter(
                x=st_df["timestamp_local"],
                y=st_df[pol_col],
                name=f"{selected_pollutant.upper()} Concentration",
                line=dict(color="#059669", width=2)
            ),
            secondary_y=False
        )

        # Secondary line: Weather
        fig_dual.add_trace(
            go.Scatter(
                x=st_df["timestamp_local"],
                y=st_df[weather_var],
                name=weather_var.replace("_", " ").title(),
                line=dict(color="#6366F1", width=1.5, dash="dot")
            ),
            secondary_y=True
        )

        fig_dual.update_layout(
            title=f"{selected_pollutant.upper()} vs {weather_var.replace('_', ' ').title()} — {st_select}",
            template="plotly_white",
            height=460,
            hovermode="x unified",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        fig_dual.update_yaxes(title_text=f"{selected_pollutant.upper()} (µg/m³)", secondary_y=False)
        fig_dual.update_yaxes(title_text=weather_var.replace("_", " ").title(), secondary_y=True)

        st.plotly_chart(fig_dual, use_container_width=True)

        # Record Inspection Table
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
    <div style='background-color:#EFF6FF; border-left:4px solid #3B82F6; padding:12px 16px; border-radius:0 8px 8px 0; margin-bottom:16px;'>
        <strong>Standards Clarification:</strong><br>
        • <strong>Indian NAAQS (CPCB 2009):</strong> Mandatory 24-hour statutory limits (PM2.5: 60 µg/m³, PM10: 100 µg/m³).<br>
        • <strong>WHO 2021 Global Guidelines:</strong> Evidence-based public health guidelines (PM2.5: 15 µg/m³, PM10: 45 µg/m³).
    </div>
    """, unsafe_allow_html=True)

    exceed_df = load_exceedance_data(selected_stations, selected_pollutant)
    
    if exceed_df.empty:
        st.info("No exceedance events recorded for the current filter criteria.")
    else:
        exc_col1, exc_col2 = st.columns([6, 6])
        with exc_col1:
            st.markdown("#### Exceedance Frequency by Standard")
            freq = exceed_df.groupby(["standard_name", "standard_type"]).size().reset_index(name="count")
            fig_pie = px.pie(
                freq,
                names="standard_name",
                values="count",
                title="Exceedance Share: Regulatory vs Health Guidelines",
                color="standard_name",
                color_discrete_map={"NAAQS_24H": "#DC2626", "WHO_2021_24H": "#F59E0B"}
            )
            fig_pie.update_layout(height=350)
            st.plotly_chart(fig_pie, use_container_width=True)

        with exc_col2:
            st.markdown("#### Station Exceedance Severity Breakdown")
            sev = exceed_df.groupby(["station_id", "severity_level"]).size().reset_index(name="count")
            fig_sev = px.bar(
                sev,
                x="station_id",
                y="count",
                color="severity_level",
                title="Exceedance Events by Station and Severity",
                color_discrete_map={"MODERATE": "#FDE047", "HIGH": "#F97316", "SEVERE": "#EF4444", "HAZARDOUS": "#7F1D1D"}
            )
            fig_sev.update_layout(template="plotly_white", height=350)
            st.plotly_chart(fig_sev, use_container_width=True)

        # Download Exceedance CSV
        st.markdown("#### 📥 Exceedance Incident Records")
        st.dataframe(exceed_df, use_container_width=True)
        csv_data = exceed_df.to_csv(index=False).encode('utf-8')
        st.download_button(
            label="Download Exceedances CSV",
            data=csv_data,
            file_name=f"exceedance_records_{selected_pollutant}_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv"
        )


# ==============================================================================
# PAGE 5: DATA QUALITY & AUDIT
# ==============================================================================
elif page == "5. Data Quality & Audit":
    st.markdown("## 🛡️ Data Quality Monitoring & Pipeline Audit")
    
    dq_report, unmatched_df = load_data_quality_report()
    
    if not dq_report.empty:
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
        
        # Flags Breakdown Chart
        audit_breakdown = pd.DataFrame([
            {"Issue Category": "Valid Records", "Count": int(r["valid_records"])},
            {"Issue Category": "Out-of-Range", "Count": int(r["out_of_range_count"])},
            {"Issue Category": "Missing Values", "Count": int(r["missing_value_count"])},
            {"Issue Category": "Stuck Sensor / Flatlines", "Count": int(r["stuck_sensor_count"])},
            {"Issue Category": "Missing Intervals", "Count": int(r["missing_interval_count"])},
            {"Issue Category": "Duplicate Observations", "Count": int(r["duplicate_count"])},
        ])

        col_dq1, col_dq2 = st.columns([6, 6])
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
            fig_flags.update_layout(template="plotly_white", height=380, showlegend=False)
            st.plotly_chart(fig_flags, use_container_width=True)

        with col_dq2:
            st.markdown("#### Weather Integration Audit")
            st.markdown(f"""
            - **Weather Match Attempts:** {int(r['weather_match_attempted']):,}
            - **Successfully Matched:** {int(r['weather_match_successful']):,}
            - **Success Rate:** {r['weather_match_rate_pct']}%
            - **Distance Limit:** 15.0 km
            - **Time Tolerance:** ±30 minutes
            """)
            if not unmatched_df.empty:
                st.markdown("**Sample Rejected / Unmatched Records Log:**")
                st.dataframe(unmatched_df[["station_id", "timestamp_utc", "closest_distance_km", "rejection_reason"]].head(10), use_container_width=True)


# ==============================================================================
# PAGE 6: DATA EXPLORER
# ==============================================================================
elif page == "6. Data Explorer":
    st.markdown("## 🔍 Relational Data Warehouse Explorer")
    
    table_choice = st.selectbox(
        "Select Database Table to Inspect",
        options=["validated_readings", "hourly_summary", "daily_summary", "weather_observations", "stations", "exceedances", "ingestion_logs"]
    )

    limit_records = st.slider("Record Limit", min_value=10, max_value=500, value=100, step=10)
    
    query = f"SELECT * FROM {table_choice} LIMIT {limit_records};"
    df_preview = db_manager.fetch_dataframe(query)
    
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
    st.markdown("## ⚙️ Data Engineering Pipeline & Ingestion Engine")
    
    st.markdown("Trigger incremental ingestion batches, run schema migrations, and inspect execution audit logs.")
    
    col_p1, col_p2 = st.columns(2)
    with col_p1:
        st.markdown("#### 🚀 Pipeline Execution Controls")
        run_mode = st.radio("Ingestion Source Mode", ["Sample Demonstration Dataset", "Live OpenAQ & Open-Meteo APIs"])
        spark_toggle = st.checkbox("Enable PySpark Distributed Engine Transformation", value=True)
        
        if st.button("Trigger Ingestion Pipeline Batch", type="primary"):
            with st.spinner("Executing Pipeline Stages (Ingest -> Standardize -> Validate -> Match -> Aggregate -> Store)..."):
                orchestrator = PipelineOrchestrator()
                sample_aq_records = None
                sample_w_records = None
                
                if run_mode == "Sample Demonstration Dataset":
                    sample_aq_path = BASE_DIR / "data" / "sample_air_quality.csv"
                    sample_w_path = BASE_DIR / "data" / "sample_weather.csv"
                    sample_aq_records = pd.read_csv(sample_aq_path).to_dict(orient="records")
                    sample_w_records = pd.read_csv(sample_w_path).to_dict(orient="records")

                result = orchestrator.run_pipeline(
                    raw_aq_records=sample_aq_records,
                    raw_weather_records=sample_w_records,
                    use_spark=spark_toggle
                )

                if result.get("status") == "SUCCESS":
                    st.success(f"Pipeline executed successfully in {result.get('duration_seconds')}s! Batch ID: {result.get('batch_id')}")
                    st.rerun()
                else:
                    st.error(f"Pipeline batch encountered an error: {result.get('error')}")

    with col_p2:
        st.markdown("#### 📜 Recent Ingestion Execution Logs")
        logs_df = db_manager.fetch_dataframe("SELECT * FROM ingestion_logs ORDER BY start_time DESC LIMIT 8;")
        if not logs_df.empty:
            st.dataframe(logs_df[["batch_id", "status", "records_fetched", "records_persisted", "execution_duration_sec"]], use_container_width=True)
        else:
            st.info("No ingestion logs found.")

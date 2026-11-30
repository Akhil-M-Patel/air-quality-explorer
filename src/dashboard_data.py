"""Read-only queries used by the Streamlit dashboard.

Keeping SQL here lets ``app.py`` focus on the interface. All functions return
empty Pandas objects when PostgreSQL is offline, so the dashboard can still show
its connection state.
"""

from typing import Any, Dict, Iterable, Optional, Tuple

import pandas as pd


EMPTY_KPIS = {"pm25_avg": None, "pm10_avg": None, "stations_cnt": 0, "readings_cnt": 0, "exceed_cnt": 0}


def station_metadata(database: Any) -> pd.DataFrame:
    return _query(database, "SELECT * FROM stations ORDER BY station_name;")


def kpi_summary(
    database: Any, start_date: Any = None, end_date: Any = None, pollutant: Optional[str] = None
) -> Dict[str, Any]:
    date_clauses, params = _date_filters("timestamp_local", start_date, end_date)
    exceedance_clauses, exceedance_params = _date_filters("date_local", start_date, end_date)
    if pollutant:
        exceedance_clauses.append("pollutant = :exceedance_pollutant")
        exceedance_params["exceedance_pollutant"] = pollutant
    query = """
        WITH reading_stats AS (
            SELECT COUNT(DISTINCT CASE WHEN quality_flag = 'VALID' THEN station_id END) AS valid_stations,
                   COUNT(CASE WHEN quality_flag != 'MISSING_INTERVAL' THEN 1 END) AS readings_cnt,
                   AVG(CASE WHEN pollutant = 'pm25' AND quality_flag = 'VALID' THEN standardized_value END) AS pm25_avg,
                   AVG(CASE WHEN pollutant = 'pm10' AND quality_flag = 'VALID' THEN standardized_value END) AS pm10_avg
            FROM validated_readings WHERE {reading_filter}
        ), station_count AS (SELECT COUNT(*) AS total_stations FROM stations),
        exceedance_count AS (
            SELECT COUNT(*) AS exceed_cnt FROM exceedances
            WHERE standard_name = 'NAAQS_24H' AND {exceedance_filter}
        )
        SELECT r.pm25_avg, r.pm10_avg,
               COALESCE(NULLIF(r.valid_stations, 0), s.total_stations, 0) AS stations_cnt,
               COALESCE(r.readings_cnt, 0) AS readings_cnt,
               COALESCE(e.exceed_cnt, 0) AS exceed_cnt
        FROM reading_stats r CROSS JOIN station_count s CROSS JOIN exceedance_count e;
    """.format(reading_filter=" AND ".join(date_clauses), exceedance_filter=" AND ".join(exceedance_clauses))
    result = _query(database, query, {**params, **exceedance_params})
    if result.empty:
        return EMPTY_KPIS.copy()
    row = result.iloc[0]
    return {
        "pm25_avg": _rounded(row.get("pm25_avg")),
        "pm10_avg": _rounded(row.get("pm10_avg")),
        "stations_cnt": _integer(row.get("stations_cnt")),
        "readings_cnt": _integer(row.get("readings_cnt")),
        "exceed_cnt": _integer(row.get("exceed_cnt")),
    }


def pollutant_summary(database: Any, pollutant: str, start_date: Any = None, end_date: Any = None) -> Dict[str, Any]:
    """Return Dashboard KPI values for the selected pollutant."""
    date_clauses, params = _date_filters("timestamp_local", start_date, end_date)
    result = _query(
        database,
        """
        SELECT AVG(standardized_value) AS average_value,
               COUNT(*) AS readings_count,
               COUNT(DISTINCT station_id) AS stations_count
        FROM validated_readings
        WHERE pollutant = :pollutant AND quality_flag = 'VALID' AND {date_filter};
        """.format(date_filter=" AND ".join(date_clauses)),
        {"pollutant": pollutant, **params},
    )
    if result.empty:
        return {"average_value": None, "readings_count": 0, "stations_count": 0}
    row = result.iloc[0]
    return {
        "average_value": _rounded(row.get("average_value")),
        "readings_count": _integer(row.get("readings_count")),
        "stations_count": _integer(row.get("stations_count")),
    }


def quality_breakdown(database: Any, start_date: Any = None, end_date: Any = None) -> pd.DataFrame:
    date_clauses, params = _date_filters("timestamp_local", start_date, end_date)
    return _query(
        database,
        """SELECT quality_flag, COUNT(*) AS count FROM validated_readings
           WHERE quality_flag != 'MISSING_INTERVAL' AND {date_filter}
           GROUP BY quality_flag ORDER BY count DESC;""".format(date_filter=" AND ".join(date_clauses)),
        params,
    )


def newest_readings(database: Any, limit: int = 5, start_date: Any = None, end_date: Any = None) -> pd.DataFrame:
    date_clauses, params = _date_filters("r.timestamp_local", start_date, end_date)
    query = """
        SELECT r.reading_id, r.station_id, s.station_name, r.pollutant, r.standardized_value,
               r.standardized_unit, r.quality_flag, r.timestamp_local
        FROM validated_readings r LEFT JOIN stations s ON r.station_id = s.station_id
        WHERE r.quality_flag != 'MISSING_INTERVAL' AND {date_filter}
        ORDER BY r.timestamp_local DESC, r.reading_id DESC LIMIT :limit;
    """.format(date_filter=" AND ".join(date_clauses))
    return _query(database, query, {"limit": max(1, int(limit)), **params})


def hourly_data(
    database: Any, stations: Optional[Iterable[str]] = None, start_date: Any = None, end_date: Any = None
) -> pd.DataFrame:
    data = _summary_data(database, "hourly_summary", "timestamp_utc", stations, start_date, end_date)
    for column in ("timestamp_utc", "timestamp_local"):
        if column in data.columns:
            data[column] = pd.to_datetime(data[column])

    # Older summary rows can predate the weather-enrichment step.  Use the
    # timestamp-matched Open-Meteo record as a display fallback so the
    # time-series overlay remains useful without mutating warehouse data.
    if not data.empty and "timestamp_utc" in data.columns:
        weather = _query(
            database,
            """
            SELECT DISTINCT ON (timestamp_utc)
                   timestamp_utc, temperature_c, relative_humidity_pct,
                   wind_speed_mps, precipitation_mm
            FROM weather_observations
            ORDER BY timestamp_utc, weather_station_id;
            """,
        )
        if not weather.empty:
            weather["timestamp_utc"] = pd.to_datetime(weather["timestamp_utc"])
            data = data.merge(weather, on="timestamp_utc", how="left", suffixes=("", "_fallback"))
            for column in ("temperature_c", "relative_humidity_pct", "wind_speed_mps", "precipitation_mm"):
                fallback_column = f"{column}_fallback"
                if fallback_column in data.columns:
                    primary_values = pd.to_numeric(data[column], errors="coerce")
                    fallback_values = pd.to_numeric(data[fallback_column], errors="coerce")
                    data[column] = primary_values.fillna(fallback_values)
                    data = data.drop(columns=[fallback_column])
    return data


def daily_data(
    database: Any, stations: Optional[Iterable[str]] = None, start_date: Any = None, end_date: Any = None
) -> pd.DataFrame:
    return _summary_data(database, "daily_summary", "date_local", stations, start_date, end_date)


def exceedance_data(database: Any, stations: Optional[Iterable[str]] = None, pollutant: Optional[str] = None) -> pd.DataFrame:
    clauses, params = _filters(stations)
    if pollutant and pollutant != "All":
        clauses.append("pollutant = :pollutant")
        params["pollutant"] = pollutant.lower()
    query = f"SELECT * FROM exceedances WHERE {' AND '.join(clauses)} ORDER BY date_local DESC;"
    return _query(database, query, params)


def quality_report(database: Any) -> Tuple[pd.DataFrame, pd.DataFrame]:
    return (
        _query(database, "SELECT * FROM data_quality_reports ORDER BY created_at DESC LIMIT 1;"),
        _query(database, "SELECT * FROM unmatched_records ORDER BY timestamp_utc DESC LIMIT 100;"),
    )


def last_ingestion(database: Any) -> Optional[Dict[str, Any]]:
    logs = _query(database, "SELECT * FROM ingestion_logs ORDER BY start_time DESC LIMIT 1;")
    return logs.iloc[0].to_dict() if not logs.empty else None


def _summary_data(database: Any, table: str, order_by: str, stations: Optional[Iterable[str]], start_date: Any, end_date: Any) -> pd.DataFrame:
    clauses, params = _filters(stations)
    if start_date:
        clauses.append("date_local >= :start_date")
        params["start_date"] = start_date
    if end_date:
        clauses.append("date_local <= :end_date")
        params["end_date"] = end_date
    query = f"SELECT * FROM {table} WHERE {' AND '.join(clauses)} ORDER BY {order_by} ASC;"
    return _query(database, query, params)


def _filters(stations: Optional[Iterable[str]]) -> Tuple[list[str], Dict[str, Any]]:
    station_list = list(stations or [])
    if station_list:
        return ["station_id = ANY(:stations)"], {"stations": station_list}
    return ["1=1"], {}


def _date_filters(column: str, start_date: Any, end_date: Any) -> Tuple[list[str], Dict[str, Any]]:
    clauses, params = ["1=1"], {}
    if start_date:
        clauses.append(f"{column}::date >= :start_date")
        params["start_date"] = start_date
    if end_date:
        clauses.append(f"{column}::date <= :end_date")
        params["end_date"] = end_date
    return clauses, params


def _query(database: Any, query: str, params: Optional[Dict[str, Any]] = None) -> pd.DataFrame:
    if not getattr(database, "is_postgres_connected", False):
        return pd.DataFrame()
    try:
        return database.fetch_dataframe(query, params=params)
    except Exception:
        return pd.DataFrame()


def _rounded(value: Any) -> Optional[float]:
    return round(float(value), 1) if pd.notna(value) else None


def _integer(value: Any) -> int:
    return int(value) if pd.notna(value) else 0

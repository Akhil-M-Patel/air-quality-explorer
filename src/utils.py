import os
import sys
import math
import logging
from pathlib import Path
from typing import Dict, Any, Union, Tuple, Optional
from datetime import datetime
import yaml
import pandas as pd
import holidays

# Default paths
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "pipeline_config.yaml"
LOG_DIR = BASE_DIR / "logs"


def get_logger(name: str = "aq_explorer", log_level: Optional[str] = None) -> logging.Logger:
    """
    Configures and returns a structured logger writing to both console and rotating file.
    """
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    level_str = log_level or os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_str, logging.INFO)
    logger.setLevel(level)

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] [%(name)s:%(funcName)s:%(lineno)d] - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(LOG_DIR / "pipeline.log", encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except Exception:
        # Fallback if log dir cannot be created
        pass

    return logger


logger = get_logger("utils")

# Cached holiday calendars for performance
_HOLIDAYS_CACHE: Dict[Tuple[str, str], Any] = {}

def get_cached_holidays(country: str = "IN", subdiv: str = "MH"):
    key = (country, subdiv)
    if key not in _HOLIDAYS_CACHE:
        try:
            _HOLIDAYS_CACHE[key] = holidays.country_holidays(country, subdiv=subdiv)
        except Exception:
            _HOLIDAYS_CACHE[key] = {}
    return _HOLIDAYS_CACHE[key]


def load_config(config_file: Optional[Union[str, Path]] = None) -> Dict[str, Any]:
    """
    Loads YAML configuration containing thresholds, API settings, conversion
    factors, and matching rules.
    """
    target_path = Path(config_file) if config_file else CONFIG_PATH
    if not target_path.exists():
        logger.warning(f"Configuration file not found at {target_path}. Looking in fallback config...")
        alt_path = BASE_DIR / "config" / "thresholds.yaml"
        if alt_path.exists():
            target_path = alt_path
        else:
            raise FileNotFoundError(f"No configuration file found at {target_path}")

    with open(target_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    return config


def get_config(config_file: Optional[Union[str, Path]] = None) -> Dict[str, Any]:
    """
    Interface contract alias for load_config(), providing a single canonical source of truth.
    """
    return load_config(config_file)


def get_spark_session(app_name: str = "AirQualityExposureETL") -> Optional[Any]:
    try:
        if "PYSPARK_PYTHON" not in os.environ:
            os.environ["PYSPARK_PYTHON"] = sys.executable
        if "PYSPARK_DRIVER_PYTHON" not in os.environ:
            os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable

        from pyspark.sql import SparkSession

        master = os.getenv("SPARK_MASTER", "local[*]")
        memory = os.getenv("SPARK_DRIVER_MEMORY", "2g")

        spark = (
            SparkSession.builder
            .appName(app_name)
            .master(master)
            .config("spark.driver.memory", memory)
            .config("spark.sql.shuffle.partitions", "4")
            .config("spark.ui.enabled", "false")
            .getOrCreate()
        )
        spark.sparkContext.setLogLevel("WARN")
        logger.info(f"PySpark SparkSession '{app_name}' initialized successfully (master={master}, memory={memory}).")
        return spark
    except Exception as e:
        logger.warning(f"PySpark session unavailable or JVM socket unreached: {e}. Falling back to vectorized Pandas processing.")
        return None


def calculate_haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculates the great-circle distance between two points on Earth in kilometers
    using the Haversine formula.

    Formula:
        a = sin²(Δφ/2) + cos φ1 ⋅ cos φ2 ⋅ sin²(Δλ/2)
        c = 2 ⋅ atan2( √a, √(1−a) )
        d = R ⋅ c
    where R = 6371 km
    """
    R = 6371.0  # Earth's mean radius in kilometers

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (math.sin(delta_phi / 2.0) ** 2 +
         math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2)
    
    # Avoid numerical precision errors where a > 1.0
    a = min(1.0, max(0.0, a))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return R * c


def get_season_india(month: int) -> str:
    """
    Assigns Indian Meteorological Department (IMD) climatological seasons for Maharashtra/Pune:
    - Winter: Dec, Jan, Feb
    - Pre-Monsoon / Summer: Mar, Apr, May
    - Monsoon / Rainy: Jun, Jul, Aug, Sep
    - Post-Monsoon / Autumn: Oct, Nov
    """
    if month in (12, 1, 2):
        return "Winter"
    elif month in (3, 4, 5):
        return "Summer / Pre-Monsoon"
    elif month in (6, 7, 8, 9):
        return "Monsoon"
    else:
        return "Post-Monsoon"


def enrich_calendar_attributes(dt: Union[datetime, pd.Timestamp], country: str = "IN", subdiv: str = "MH") -> Dict[str, Any]:
    """
    Enriches a datetime with calendar variables:
    - date (YYYY-MM-DD)
    - hour (0-23)
    - day_of_week (e.g. Monday)
    - is_weekend (bool)
    - is_holiday (bool)
    - month (1-12)
    - season (Winter, Summer, Monsoon, Post-Monsoon)
    - holiday_name (Optional[str])
    """
    if isinstance(dt, pd.Timestamp):
        py_dt = dt.to_pydatetime()
    else:
        py_dt = dt

    # Holiday lookup using cached holidays
    try:
        india_holidays = get_cached_holidays(country, subdiv=subdiv)
        is_holiday = py_dt.date() in india_holidays
        holiday_name = india_holidays.get(py_dt.date()) if is_holiday else None
    except Exception:
        is_holiday = False
        holiday_name = None

    day_of_week = py_dt.strftime("%A")
    is_weekend = py_dt.weekday() in (5, 6)
    month = py_dt.month
    season = get_season_india(month)

    return {
        "date_local": py_dt.date(),
        "hour_of_day": py_dt.hour,
        "day_of_week": day_of_week,
        "is_weekend": is_weekend,
        "is_holiday": is_holiday,
        "holiday_name": holiday_name,
        "month": month,
        "season": season,
    }


def to_utc_datetime(dt_val: Any) -> Optional[datetime]:
    """
    Converts various date/timestamp formats into a timezone-naive UTC datetime object.
    """
    if dt_val is None or pd.isna(dt_val):
        return None
    try:
        ts = pd.to_datetime(dt_val, utc=True)
        return ts.tz_convert(None).to_pydatetime()
    except Exception as e:
        logger.debug(f"Failed to parse datetime '{dt_val}': {e}")
        return None

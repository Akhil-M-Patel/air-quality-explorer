from typing import Dict, Any, Optional, Tuple
import pandas as pd
import numpy as np

from src.utils import get_logger, load_config, enrich_calendar_attributes

logger = get_logger("aggregate")


class AggregatorEngine:
    """
    Executes hourly and daily statistical aggregations, enforces data completeness
    requirements (>=18 valid hours/day), and monitors pollutant exceedances against
    Indian NAAQS (regulatory) and WHO 2021 (health) standards.
    """

    def __init__(self, config_dict: Optional[Dict[str, Any]] = None):
        self.config = config_dict or load_config()
        self.comp_cfg = self.config.get("completeness", {})
        self.min_valid_hours = int(self.comp_cfg.get("min_valid_hours_for_daily_mean", 18))
        self.naaqs_cfg = self.config.get("naaqs_limits", {})
        self.who_cfg = self.config.get("who_guidelines", {})

    def compute_hourly_summary(self, validated_aq_df: pd.DataFrame, weather_df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        """
        Aggregates raw/validated readings into station-hour summaries.
        Pivots pollutants into columns (pm25_mean, pm10_mean, no2_mean, so2_mean, co_mean, o3_mean),
        derives calendar dimensions (is_weekend, is_holiday, season), and integrates weather.
        """
        if validated_aq_df.empty:
            return pd.DataFrame()

        df = validated_aq_df.copy()
        df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"])
        df["hour_ts"] = df["timestamp_utc"].dt.floor("1h")
        df["is_valid"] = df["quality_flag"] == "VALID"

        valid_df = df[df["is_valid"]].copy()

        # Unique group index (station_id, hour_ts)
        group_idx = df[["station_id", "hour_ts"]].drop_duplicates().sort_values(["station_id", "hour_ts"])
        if group_idx.empty:
            return pd.DataFrame()

        # Observation counts & completeness
        valid_counts = valid_df.groupby(["station_id", "hour_ts"])["standardized_value"].count().rename("valid_observation_count")
        total_counts = df.dropna(subset=["pollutant"]).groupby(["station_id", "hour_ts"]).size().rename("total_obs")

        base_summary = group_idx.set_index(["station_id", "hour_ts"])
        base_summary = base_summary.join(valid_counts).join(total_counts)
        base_summary["valid_observation_count"] = base_summary["valid_observation_count"].fillna(0).astype(int)
        base_summary["total_obs"] = base_summary["total_obs"].fillna(0).astype(int)

        tot_clipped = base_summary["total_obs"].clip(lower=1)
        base_summary["hourly_completeness_pct"] = (
            ((base_summary["valid_observation_count"] / tot_clipped) * 100.0)
            .clip(upper=100.0)
            .round(2)
        )
        base_summary = base_summary.drop(columns=["total_obs"])

        # Pollutant mean/min/max via pivot_table
        if not valid_df.empty:
            means = valid_df.pivot_table(
                index=["station_id", "hour_ts"],
                columns="pollutant",
                values="standardized_value",
                aggfunc="mean"
            ).round(2)
            means.columns = [f"{c}_mean" for c in means.columns]
            base_summary = base_summary.join(means)

            pm_df = valid_df[valid_df["pollutant"].isin(["pm25", "pm10"])]
            if not pm_df.empty:
                mins = pm_df.pivot_table(
                    index=["station_id", "hour_ts"],
                    columns="pollutant",
                    values="standardized_value",
                    aggfunc="min"
                ).round(2)
                mins.columns = [f"{c}_min" for c in mins.columns]
                base_summary = base_summary.join(mins)

                maxs = pm_df.pivot_table(
                    index=["station_id", "hour_ts"],
                    columns="pollutant",
                    values="standardized_value",
                    aggfunc="max"
                ).round(2)
                maxs.columns = [f"{c}_max" for c in maxs.columns]
                base_summary = base_summary.join(maxs)

        for pol in ["pm25", "pm10"]:
            for stat in ["mean", "min", "max"]:
                col = f"{pol}_{stat}"
                if col not in base_summary.columns:
                    base_summary[col] = None
        for pol in ["no2", "so2", "co", "o3"]:
            col = f"{pol}_mean"
            if col not in base_summary.columns:
                base_summary[col] = None

        weather_cols = [
            "temperature_c", "relative_humidity_pct", "wind_speed_mps",
            "wind_direction_deg", "precipitation_mm", "weather_matched", "weather_distance_km"
        ]
        present_w = [c for c in weather_cols if c in df.columns]
        if present_w:
            w_agg = df.groupby(["station_id", "hour_ts"])[present_w].first()
            base_summary = base_summary.join(w_agg)
        for w_col in weather_cols:
            if w_col not in base_summary.columns:
                base_summary[w_col] = None

        res_df = base_summary.reset_index()

        ts_utc = res_df["hour_ts"]
        ts_local = ts_utc + pd.Timedelta(hours=5, minutes=30)
        res_df["timestamp_utc"] = ts_utc
        res_df["timestamp_local"] = ts_local

        unique_local = ts_local.drop_duplicates()
        cal_map = {t: enrich_calendar_attributes(t) for t in unique_local}
        cal_df = pd.DataFrame([cal_map[t] for t in ts_local], index=res_df.index)

        for cal_col in ["date_local", "hour_of_day", "day_of_week", "is_weekend", "is_holiday", "season"]:
            res_df[cal_col] = cal_df[cal_col]

        res_df["hourly_summary_id"] = res_df["station_id"] + "_" + ts_utc.dt.strftime("%Y%m%d%H")

        ordered_cols = [
            "hourly_summary_id", "station_id", "timestamp_utc", "timestamp_local",
            "date_local", "hour_of_day", "day_of_week", "is_weekend", "is_holiday", "season",
            "valid_observation_count", "hourly_completeness_pct",
            "pm25_mean", "pm25_min", "pm25_max",
            "pm10_mean", "pm10_min", "pm10_max",
            "no2_mean", "so2_mean", "co_mean", "o3_mean",
            "temperature_c", "relative_humidity_pct", "wind_speed_mps", "wind_direction_deg",
            "precipitation_mm", "weather_matched", "weather_distance_km"
        ]
        return res_df[[c for c in ordered_cols if c in res_df.columns]]

    def compute_daily_summary(self, hourly_summary_df: pd.DataFrame) -> pd.DataFrame:
        """
        Aggregates hourly summary to daily summaries.
        Vectorized implementation enforcing EPA 18/24h completeness rule.
        """
        if hourly_summary_df.empty:
            return pd.DataFrame()

        df = hourly_summary_df.copy()
        if not pd.api.types.is_datetime64_any_dtype(df["date_local"]):
            df["date_local"] = pd.to_datetime(df["date_local"]).dt.date

        grp = df.groupby(["station_id", "date_local"])
        total_hours = grp.size().rename("total_hours")

        cal_cols = [c for c in ["day_of_week", "is_weekend", "is_holiday", "season"] if c in df.columns]
        daily_base = grp[cal_cols].first()
        daily_base["total_hours"] = total_hours

        for pol in ["pm25", "pm10"]:
            mean_col = f"{pol}_mean"
            min_col = f"{pol}_min"
            max_col = f"{pol}_max"

            if mean_col in df.columns:
                valid_hours = grp[mean_col].count()
                comp_pct = ((valid_hours / 24.0) * 100.0).round(2)
                is_valid_day = valid_hours >= self.min_valid_hours

                means = grp[mean_col].mean().round(2)
                mins = grp[min_col].min().round(2) if min_col in df.columns else pd.Series(np.nan, index=daily_base.index)
                maxs = grp[max_col].max().round(2) if max_col in df.columns else pd.Series(np.nan, index=daily_base.index)

                means = means.where(is_valid_day, None)
                mins = mins.where(is_valid_day, None)
                maxs = maxs.where(is_valid_day, None)

                daily_base[f"{pol}_valid_hours"] = valid_hours
                daily_base[f"{pol}_completeness_pct"] = comp_pct
                daily_base[f"{pol}_is_valid_day"] = is_valid_day
                daily_base[mean_col] = means
                daily_base[min_col] = mins
                daily_base[max_col] = maxs
            else:
                daily_base[f"{pol}_valid_hours"] = 0
                daily_base[f"{pol}_completeness_pct"] = 0.0
                daily_base[f"{pol}_is_valid_day"] = False
                daily_base[mean_col] = None
                daily_base[min_col] = None
                daily_base[max_col] = None

        for pol in ["no2", "so2", "co", "o3"]:
            mean_col = f"{pol}_mean"
            if mean_col in df.columns:
                valid_hours = grp[mean_col].count()
                is_valid = valid_hours >= self.min_valid_hours
                means = grp[mean_col].mean().round(2)
                daily_base[mean_col] = means.where(is_valid, None)
            else:
                daily_base[mean_col] = None

        if "temperature_c" in df.columns:
            daily_base["temp_avg_c"] = grp["temperature_c"].mean().round(2).where(grp["temperature_c"].count() > 0, None)
        else:
            daily_base["temp_avg_c"] = None

        if "relative_humidity_pct" in df.columns:
            daily_base["humidity_avg_pct"] = grp["relative_humidity_pct"].mean().round(2).where(grp["relative_humidity_pct"].count() > 0, None)
        else:
            daily_base["humidity_avg_pct"] = None

        if "wind_speed_mps" in df.columns:
            daily_base["wind_speed_avg_mps"] = grp["wind_speed_mps"].mean().round(2).where(grp["wind_speed_mps"].count() > 0, None)
        else:
            daily_base["wind_speed_avg_mps"] = None

        if "precipitation_mm" in df.columns:
            daily_base["precipitation_total_mm"] = grp["precipitation_mm"].sum().round(2)
        else:
            daily_base["precipitation_total_mm"] = 0.0

        daily_base["overall_completeness_pct"] = (
            ((daily_base["total_hours"] / 24.0) * 100.0)
            .clip(upper=100.0)
            .round(2)
        )
        daily_base = daily_base.drop(columns=["total_hours"])

        res_df = daily_base.reset_index()
        dt_strs = res_df["date_local"].apply(lambda d: d.strftime('%Y%m%d') if hasattr(d, 'strftime') else str(d).replace('-', ''))
        res_df["daily_summary_id"] = res_df["station_id"] + "_" + dt_strs

        ordered_cols = [
            "daily_summary_id", "station_id", "date_local",
            "day_of_week", "is_weekend", "is_holiday", "season",
            "pm25_valid_hours", "pm25_completeness_pct", "pm25_is_valid_day",
            "pm25_mean", "pm25_min", "pm25_max",
            "pm10_valid_hours", "pm10_completeness_pct", "pm10_is_valid_day",
            "pm10_mean", "pm10_min", "pm10_max",
            "no2_mean", "so2_mean", "co_mean", "o3_mean",
            "temp_avg_c", "humidity_avg_pct", "wind_speed_avg_mps", "precipitation_total_mm",
            "overall_completeness_pct"
        ]
        return res_df[[c for c in ordered_cols if c in res_df.columns]]

    def calculate_exceedances(self, daily_summary_df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """
        Evaluates daily mean concentrations against:
        1. Indian NAAQS (CPCB 2009) 24-hour limits:
           - PM2.5: 60.0 µg/m³
           - PM10: 100.0 µg/m³
           - NO2: 80.0 µg/m³
           - SO2: 80.0 µg/m³
        2. WHO 2021 Global Air Quality Guidelines:
           - PM2.5: 15.0 µg/m³
           - PM10: 45.0 µg/m³
           - NO2: 25.0 µg/m³
           - SO2: 40.0 µg/m³

        DOES NOT compare hourly values against 24h thresholds.
        Only evaluates days where daily completeness rule is met.
        """
        if daily_summary_df.empty:
            return pd.DataFrame(), {}

        thresholds = []
        for pollutant, limit_config in self.naaqs_cfg.items():
            if not isinstance(limit_config, dict) or limit_config.get("limit_24h") is None:
                continue
            thresholds.append({
                "pollutant": pollutant,
                "standard_name": "NAAQS_24H",
                "standard_type": "REGULATORY_LIMIT",
                "limit": float(limit_config["limit_24h"]),
                "unit": limit_config.get("unit", "µg/m³"),
            })

        for pollutant, guideline_config in self.who_cfg.items():
            if not isinstance(guideline_config, dict) or guideline_config.get("guideline_24h") is None:
                continue
            thresholds.append({
                "pollutant": pollutant,
                "standard_name": "WHO_2021_24H",
                "standard_type": "HEALTH_GUIDELINE",
                "limit": float(guideline_config["guideline_24h"]),
                "unit": guideline_config.get("unit", "µg/m³"),
            })

        exceedance_records = []
        for _, day_row in daily_summary_df.iterrows():
            daily_id = day_row["daily_summary_id"]
            station_id = day_row["station_id"]
            date_local = day_row["date_local"]

            for th in thresholds:
                pol = th["pollutant"]
                mean_col = f"{pol}_mean"
                is_valid_col = f"{pol}_is_valid_day" if f"{pol}_is_valid_day" in day_row else None

                # Only evaluate if daily completeness was met
                if is_valid_col and not day_row.get(is_valid_col, True):
                    continue

                observed_mean = day_row.get(mean_col)
                if observed_mean is None or pd.isna(observed_mean):
                    continue

                observed_val = float(observed_mean)
                threshold_val = float(th["limit"])

                if observed_val > threshold_val:
                    exceedance_amt = round(observed_val - threshold_val, 2)
                    ratio = round(observed_val / threshold_val, 2)

                    # Determine severity
                    if ratio < 1.5:
                        severity = "MODERATE"
                    elif ratio < 2.5:
                        severity = "HIGH"
                    elif ratio < 4.0:
                        severity = "SEVERE"
                    else:
                        severity = "HAZARDOUS"

                    exceed_id = f"{station_id}_{date_local.strftime('%Y%m%d') if hasattr(date_local, 'strftime') else str(date_local)}_{pol}_{th['standard_name']}"

                    exceedance_records.append({
                        "exceedance_id": exceed_id,
                        "daily_summary_id": daily_id,
                        "station_id": station_id,
                        "date_local": date_local,
                        "pollutant": pol,
                        "standard_name": th["standard_name"],
                        "standard_type": th["standard_type"],
                        "threshold_value": threshold_val,
                        "observed_mean": observed_val,
                        "exceedance_amount": exceedance_amt,
                        "ratio_to_threshold": ratio,
                        "unit": th["unit"],
                        "severity_level": severity
                    })

        exceedances_df = pd.DataFrame(exceedance_records)

        # Summary statistics
        total_eval_days = len(daily_summary_df)
        pm25_naaqs_exceed = len(exceedances_df[(exceedances_df["pollutant"] == "pm25") & (exceedances_df["standard_name"] == "NAAQS_24H")]) if not exceedances_df.empty else 0
        pm25_who_exceed = len(exceedances_df[(exceedances_df["pollutant"] == "pm25") & (exceedances_df["standard_name"] == "WHO_2021_24H")]) if not exceedances_df.empty else 0
        pm10_naaqs_exceed = len(exceedances_df[(exceedances_df["pollutant"] == "pm10") & (exceedances_df["standard_name"] == "NAAQS_24H")]) if not exceedances_df.empty else 0
        pm10_who_exceed = len(exceedances_df[(exceedances_df["pollutant"] == "pm10") & (exceedances_df["standard_name"] == "WHO_2021_24H")]) if not exceedances_df.empty else 0

        summary = {
            "total_evaluated_station_days": total_eval_days,
            "pm25_naaqs_exceedance_days": pm25_naaqs_exceed,
            "pm25_who_exceedance_days": pm25_who_exceed,
            "pm10_naaqs_exceedance_days": pm10_naaqs_exceed,
            "pm10_who_exceedance_days": pm10_who_exceed,
            "total_exceedance_records": len(exceedances_df)
        }

        return exceedances_df, summary

    def execute_spark_aggregation(self, spark_session, validated_aq_df: pd.DataFrame) -> pd.DataFrame:
        """
        Executes genuine distributed Spark aggregation over validated air quality measurements.
        Leverages PySpark DataFrames, Spark SQL groupBy, and pivots.
        Returns a fully enriched hourly summary DataFrame adhering to the schema contract of compute_hourly_summary.
        """
        if validated_aq_df.empty or spark_session is None:
            return self.compute_hourly_summary(validated_aq_df)

        from pyspark.sql import functions as F

        try:
            logger.info("Initializing genuine PySpark distributed aggregation transformation...")
            # Prepare clean pandas DataFrame for Spark conversion
            df_prep = validated_aq_df.copy()
            df_prep["timestamp_utc"] = pd.to_datetime(df_prep["timestamp_utc"])
            if "standardized_value" in df_prep.columns:
                df_prep["standardized_value"] = pd.to_numeric(df_prep["standardized_value"], errors="coerce")

            weather_cols = [
                "temperature_c", "relative_humidity_pct", "wind_speed_mps",
                "wind_direction_deg", "precipitation_mm", "weather_matched", "weather_distance_km"
            ]
            core_cols = ["station_id", "timestamp_utc", "pollutant", "standardized_value", "quality_flag"]
            for wc in weather_cols:
                if wc in df_prep.columns:
                    core_cols.append(wc)

            clean_spark_input = df_prep[[c for c in core_cols if c in df_prep.columns]]
            spark_df = spark_session.createDataFrame(clean_spark_input)

            # 1. Truncate timestamp to hour
            spark_df = spark_df.withColumn("hour_ts", F.date_trunc("hour", F.col("timestamp_utc")))

            # 2. Total observation count per station-hour
            total_counts = (
                spark_df.filter(F.col("pollutant").isNotNull())
                .groupBy("station_id", "hour_ts")
                .agg(F.count("*").alias("total_obs"))
            )

            # 3. Filter valid readings
            valid_spark = spark_df.filter(F.col("quality_flag") == "VALID")

            # 4. Valid observation count per station-hour
            valid_counts = (
                valid_spark
                .groupBy("station_id", "hour_ts")
                .agg(F.count("*").alias("valid_observation_count"))
            )

            # 5. GroupBy station_id, hour_ts, pollutant for statistics
            pol_agg = (
                valid_spark
                .groupBy("station_id", "hour_ts", "pollutant")
                .agg(
                    F.round(F.mean("standardized_value"), 2).alias("mean_val"),
                    F.round(F.min("standardized_value"), 2).alias("min_val"),
                    F.round(F.max("standardized_value"), 2).alias("max_val"),
                    F.count("standardized_value").alias("pollutant_obs_count")
                )
            )

            # 6. Pivot pollutants in PySpark
            pollutant_list = ["pm25", "pm10", "no2", "so2", "co", "o3"]
            pivoted_means = (
                pol_agg.groupBy("station_id", "hour_ts")
                .pivot("pollutant", pollutant_list)
                .agg(F.first("mean_val"))
            )
            for pol in pollutant_list:
                pivoted_means = pivoted_means.withColumnRenamed(pol, f"{pol}_mean")

            # Pivot mins & maxs for PM2.5 and PM10
            pm_agg = pol_agg.filter(F.col("pollutant").isin(["pm25", "pm10"]))
            pivoted_mins = (
                pm_agg.groupBy("station_id", "hour_ts")
                .pivot("pollutant", ["pm25", "pm10"])
                .agg(F.first("min_val"))
                .withColumnRenamed("pm25", "pm25_min")
                .withColumnRenamed("pm10", "pm10_min")
            )
            pivoted_maxs = (
                pm_agg.groupBy("station_id", "hour_ts")
                .pivot("pollutant", ["pm25", "pm10"])
                .agg(F.first("max_val"))
                .withColumnRenamed("pm25", "pm25_max")
                .withColumnRenamed("pm10", "pm10_max")
            )

            # 7. Weather aggregation in Spark if present
            present_w = [c for c in weather_cols if c in spark_df.columns]
            weather_agg = None
            if present_w:
                weather_agg = (
                    spark_df.groupBy("station_id", "hour_ts")
                    .agg(*[F.first(c, ignorenulls=True).alias(c) for c in present_w])
                )

            # 8. Distinct station-hour pairs join all Spark aggregations
            station_hours = spark_df.select("station_id", "hour_ts").distinct()
            joined_spark = (
                station_hours
                .join(valid_counts, on=["station_id", "hour_ts"], how="left")
                .join(total_counts, on=["station_id", "hour_ts"], how="left")
                .join(pivoted_means, on=["station_id", "hour_ts"], how="left")
                .join(pivoted_mins, on=["station_id", "hour_ts"], how="left")
                .join(pivoted_maxs, on=["station_id", "hour_ts"], how="left")
            )
            if weather_agg is not None:
                joined_spark = joined_spark.join(weather_agg, on=["station_id", "hour_ts"], how="left")

            logger.info("Executing PySpark distributed aggregation and collecting results...")
            spark_result_df = joined_spark.toPandas()

            if spark_result_df.empty:
                return pd.DataFrame()

            # 9. Enrich with temporal and calendar attributes matching compute_hourly_summary
            spark_result_df["valid_observation_count"] = spark_result_df["valid_observation_count"].fillna(0).astype(int)
            total_obs = spark_result_df["total_obs"].fillna(0).astype(int)
            tot_clipped = total_obs.clip(lower=1)
            spark_result_df["hourly_completeness_pct"] = (
                ((spark_result_df["valid_observation_count"] / tot_clipped) * 100.0)
                .clip(upper=100.0)
                .round(2)
            )
            spark_result_df = spark_result_df.drop(columns=["total_obs"], errors="ignore")

            # Ensure all pollutant columns exist
            for pol in ["pm25", "pm10"]:
                for stat in ["mean", "min", "max"]:
                    c = f"{pol}_{stat}"
                    if c not in spark_result_df.columns:
                        spark_result_df[c] = None
            for pol in ["no2", "so2", "co", "o3"]:
                c = f"{pol}_mean"
                if c not in spark_result_df.columns:
                    spark_result_df[c] = None

            for wc in weather_cols:
                if wc not in spark_result_df.columns:
                    spark_result_df[wc] = None

            # Calendar enrichment
            ts_utc = pd.to_datetime(spark_result_df["hour_ts"])
            ts_local = ts_utc + pd.Timedelta(hours=5, minutes=30)
            spark_result_df["timestamp_utc"] = ts_utc
            spark_result_df["timestamp_local"] = ts_local

            unique_local = ts_local.drop_duplicates()
            cal_map = {t: enrich_calendar_attributes(t) for t in unique_local}
            cal_df = pd.DataFrame([cal_map[t] for t in ts_local], index=spark_result_df.index)

            for cal_col in ["date_local", "hour_of_day", "day_of_week", "is_weekend", "is_holiday", "season"]:
                spark_result_df[cal_col] = cal_df[cal_col]

            spark_result_df["hourly_summary_id"] = (
                spark_result_df["station_id"] + "_" + ts_utc.dt.strftime("%Y%m%d%H")
            )

            ordered_cols = [
                "hourly_summary_id", "station_id", "timestamp_utc", "timestamp_local",
                "date_local", "hour_of_day", "day_of_week", "is_weekend", "is_holiday", "season",
                "valid_observation_count", "hourly_completeness_pct",
                "pm25_mean", "pm25_min", "pm25_max",
                "pm10_mean", "pm10_min", "pm10_max",
                "no2_mean", "so2_mean", "co_mean", "o3_mean",
                "temperature_c", "relative_humidity_pct", "wind_speed_mps", "wind_direction_deg",
                "precipitation_mm", "weather_matched", "weather_distance_km"
            ]

            res_final = spark_result_df[[c for c in ordered_cols if c in spark_result_df.columns]]
            logger.info(f"PySpark transformation produced {len(res_final)} enriched hourly summary records.")
            return res_final

        except Exception as e:
            logger.warning(f"PySpark transformation encountered error ({e}). Falling back to optimized vectorized execution.")
            return self.compute_hourly_summary(validated_aq_df)

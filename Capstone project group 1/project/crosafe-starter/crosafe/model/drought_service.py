"""National drought forecast service for CroSafe."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from threading import Lock
from time import monotonic

import httpx
import pandas as pd

from .drought_model import (
    load_drought_model,
    load_nasa_power_data,
    prepare_nasa_features,
    predict_drought,
)

PROJECT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_DIR / "data" / "Nasa_power"
REFERENCE_FILE = PROJECT_DIR / "CroSafe_Predictions.csv"

NASA_URL = "https://power.larc.nasa.gov/api/temporal/monthly/point"

PARAMETERS = (
    "RH2M,T2M,WS2M,T2M_MAX,T2M_MIN,PRECTOTCORR_SUM"
)

CACHE_SECONDS = 6 * 60 * 60

_cache = None
_cache_time = 0.0
_cache_lock = Lock()


def _fetch_site(site, start_year, end_year, cutoff):
    params = {
        "parameters": PARAMETERS,
        "community": "AG",
        "longitude": float(site.LON),
        "latitude": float(site.LAT),
        "start": str(start_year),
        "end": str(end_year),
        "format": "JSON",
    }

    response = httpx.get(
        NASA_URL,
        params=params,
        timeout=90
    )

    response.raise_for_status()

    parameters = response.json()["properties"]["parameter"]
    rows = []

    for date_key in sorted(parameters["T2M"]):
        if date_key > cutoff:
            continue

        row = {
            "YEAR": int(date_key[:4]),
            "MONTH_NUM": int(date_key[4:]),
            "LAT": float(site.LAT),
            "LON": float(site.LON),
            "DATE": pd.to_datetime(
                date_key,
                format="%Y%m"
            ),
        }

        for name, values in parameters.items():
            value = values.get(date_key, -999)

            row[name] = (
                None if value == -999 else float(value)
            )

        rows.append(row)

    return rows


def generate_national_forecast():
    """Fetch current NASA data and predict the national 3-month target."""

    if not REFERENCE_FILE.exists():
        raise FileNotFoundError(
            f"Reference data not found: {REFERENCE_FILE}"
        )

    historical = load_nasa_power_data(DATA_DIR)

    reference = pd.read_csv(REFERENCE_FILE)

    sites = (
        reference[["LAT", "LON"]]
        .drop_duplicates()
        .reset_index(drop=True)
    )

    if sites.empty:
        raise ValueError(
            "No reference locations found."
        )

    historical = historical.merge(
        sites,
        on=["LAT", "LON"],
        how="inner"
    )

    start_year = int(historical["YEAR"].max()) + 1

    today = date.today()
    end_year = today.year

    # Use only the last completed calendar month.
    if today.month == 1:
        cutoff_date = date(today.year - 1, 12, 1)
    else:
        cutoff_date = date(
            today.year,
            today.month - 1,
            1
        )

    cutoff = cutoff_date.strftime("%Y%m")

    if start_year > end_year:
        raise ValueError(
            "Historical data is already up to date."
        )

    rows = []
    errors = []

    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {
            executor.submit(
                _fetch_site,
                site,
                start_year,
                end_year,
                cutoff
            ): site
            for site in sites.itertuples(index=False)
        }

        for future in as_completed(futures):
            try:
                rows.extend(future.result())

            except Exception as error:
                site = futures[future]

                errors.append(
                    f"{site.LAT},{site.LON}: {error}"
                )

    if errors:
        raise RuntimeError(
            f"NASA POWER failed for {len(errors)} locations: "
            + "; ".join(errors[:3])
        )

    recent = pd.DataFrame(rows)

    if recent.empty:
        raise ValueError(
            "NASA POWER returned no completed monthly data."
        )
        if (
        recent[["LAT", "LON"]]
        .drop_duplicates()
        .shape[0] != len(sites)
    ):
        raise ValueError(
            "NASA data did not cover every reference location."
        )

    combined = pd.concat(
        [historical, recent],
        ignore_index=True
    )

    combined = (
        combined
        .sort_values(["LAT", "LON", "DATE"])
        .drop_duplicates(
            subset=["LAT", "LON", "DATE"],
            keep="last"
        )
        .reset_index(drop=True)
    )

    bundle = load_drought_model()

    prepared = prepare_nasa_features(
        combined,
        bundle=bundle
    )

    latest = (
        prepared
        .sort_values("DATE")
        .groupby(["LAT", "LON"])
        .tail(1)
        .copy()
    )

    if (
        latest[["LAT", "LON"]]
        .drop_duplicates()
        .shape[0] != len(sites)
    ):
        raise ValueError(
            "Not all locations have valid model features."
        )

    latest["PREDICTED_DROUGHT_CLASS"] = predict_drought(
        latest,
        bundle=bundle
    )

    latest["FORECAST_DATE"] = (
        latest["DATE"] + pd.DateOffset(months=3)
    )

    points = latest[
        [
            "LAT",
            "LON",
            "DATE",
            "FORECAST_DATE",
            "PREDICTED_DROUGHT_CLASS",
        ]
    ].sort_values(["LAT", "LON"])

    return {
        "source": "NASA POWER + CroSafe XGBoost",
        "status": "preliminary",

        "input_date": points["DATE"]
        .max()
        .strftime("%Y-%m-%d"),

        "forecast_date": points["FORECAST_DATE"]
        .max()
        .strftime("%Y-%m-%d"),

        "locations_count": len(points),

        "macro_f1": float(bundle.get("macro_f1", 0)),

        "predictions": [
            {
                "latitude": float(row.LAT),

                "longitude": float(row.LON),

                "input_date": row.DATE.strftime(
                    "%Y-%m-%d"
                ),

                "forecast_date": row.FORECAST_DATE.strftime(
                    "%Y-%m-%d"
                ),

                "drought_class": row.PREDICTED_DROUGHT_CLASS,
            }
            for row in points.itertuples(index=False)
        ],
    }


def generate_local_forecast():
    """Generate predictions using locally stored NASA data."""

    data = pd.read_csv(
        PROJECT_DIR / "CroSafe_NASA_2026_Complete.csv"
    )

    data = data.replace(
        -999,
        float("nan")
    )

    data["DATE"] = pd.to_datetime(
        data["DATE"]
    )

    bundle = load_drought_model()

    prepared = prepare_nasa_features(
        data,
        bundle=bundle
    )

    latest = (
        prepared
        .sort_values("DATE")
        .groupby(["LAT", "LON"])
        .tail(1)
        .copy()
    )

    latest["PREDICTED_DROUGHT_CLASS"] = predict_drought(
        latest,
        bundle=bundle
    )

    latest["FORECAST_DATE"] = (
        latest["DATE"] + pd.DateOffset(months=3)
    )

    return {
        "source": "Local NASA POWER + CroSafe XGBoost",

        "status": "preliminary - local data",

        "input_date": latest["DATE"]
        .max()
        .strftime("%Y-%m-%d"),

        "forecast_date": latest["FORECAST_DATE"]
        .max()
        .strftime("%Y-%m-%d"),

        "locations_count": len(latest),

        "macro_f1": float(bundle.get("macro_f1", 0)),

        "predictions": [
            {
                "latitude": float(row.LAT),

                "longitude": float(row.LON),

                "input_date": row.DATE.strftime(
                    "%Y-%m-%d"
                ),

                "forecast_date": row.FORECAST_DATE.strftime(
                    "%Y-%m-%d"
                ),

                "drought_class": row.PREDICTED_DROUGHT_CLASS,
            }

            for row in latest.itertuples(index=False)
        ],
    }


def get_national_forecast(force_refresh=False):
    """Return cached predictions or generate a new forecast."""

    global _cache, _cache_time

    with _cache_lock:
        if (
            not force_refresh
            and _cache is not None
            and monotonic() - _cache_time < CACHE_SECONDS
        ):
            return _cache

        if force_refresh:
            result = generate_national_forecast()
        else:
            result = generate_local_forecast()

        _cache = result
        _cache_time = monotonic()

        return result
        

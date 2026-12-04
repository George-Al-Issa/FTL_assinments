"""Reproduce the supplied crop-yield notebook and export a deployable XGBoost bundle.

The original upload contained only the notebook, not its FAOSTAT/NASA CSVs or a
serialized model. This script makes that training step repeatable once those two
source files are available.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from xgboost import XGBRegressor

CROPS = [
    "Wheat", "Barley", "Olives", "Tomatoes", "Potatoes", "Maize (corn)",
    "Grapes", "Cucumbers and gherkins", "Watermelons", "Other citrus fruit, n.e.c.",
]
CLIMATE = [
    "Rainfall", "Temperature_Mean", "Temperature_Max", "Temperature_Min",
    "Humidity", "Soil_Moisture", "Solar_Radiation",
]
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "crosafe" / "model" / "artifacts" / "Syria_Crop_Yield_XGBoost.joblib"


def load_nasa(path: Path) -> pd.DataFrame:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    header_end = next((i for i, line in enumerate(lines) if "END HEADER" in line.upper()), None)
    if header_end is None:
        raise ValueError("NASA END HEADER was not found")
    frame = pd.read_csv(path, skiprows=header_end + 1, encoding="utf-8-sig")
    required = ["YEAR", "PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN", "RH2M", "GWETROOT", "ALLSKY_SFC_SW_DWN"]
    missing = [name for name in required if name not in frame.columns]
    if missing:
        raise ValueError(f"NASA file missing columns: {missing}")
    return frame.groupby("YEAR").agg(
        Rainfall=("PRECTOTCORR", "sum"),
        Temperature_Mean=("T2M", "mean"),
        Temperature_Max=("T2M_MAX", "mean"),
        Temperature_Min=("T2M_MIN", "mean"),
        Humidity=("RH2M", "mean"),
        Soil_Moisture=("GWETROOT", "mean"),
        Solar_Radiation=("ALLSKY_SFC_SW_DWN", "mean"),
    ).reset_index().rename(columns={"YEAR": "Year"})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--faostat", type=Path, required=True)
    parser.add_argument("--nasa", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    faostat = pd.read_csv(args.faostat, encoding="utf-8-sig", engine="python", on_bad_lines="warn")
    nasa = load_nasa(args.nasa)

    yield_data = faostat[(faostat["Element"] == "Yield") & (faostat["Item"].isin(CROPS))][
        ["Item", "Year", "Unit", "Value"]
    ].dropna(subset=["Value"]).copy()
    yield_data["Yield_t_ha"] = yield_data["Value"] / 1000
    yield_data = yield_data.rename(columns={"Item": "Crop"})

    data = pd.merge(yield_data, nasa, on="Year", how="inner").replace([np.inf, -np.inf], np.nan)
    data = data.dropna(subset=["Yield_t_ha"] + CLIMATE).copy()
    data = pd.get_dummies(data, columns=["Crop"], prefix="Crop", dtype=int)

    crop_columns = [f"Crop_{crop}" for crop in CROPS]
    for column in crop_columns:
        if column not in data.columns:
            data[column] = 0
    features = crop_columns + CLIMATE

    years = sorted(data["Year"].unique())
    if len(years) < 2:
        raise ValueError("Not enough distinct years to perform the notebook's chronological split.")
    split_year = years[int(len(years) * 0.8)]
    train = data[data["Year"] < split_year].copy()
    test = data[data["Year"] >= split_year].copy()
    if train.empty or test.empty:
        raise ValueError("Chronological train/test split produced an empty partition.")

    model = XGBRegressor(
        n_estimators=100,
        max_depth=3,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        objective="reg:squarederror",
        random_state=42,
    )
    model.fit(train[features], train["Yield_t_ha"])
    predictions = model.predict(test[features])
    metrics = {
        "mae": float(mean_absolute_error(test["Yield_t_ha"], predictions)),
        "rmse": float(np.sqrt(mean_squared_error(test["Yield_t_ha"], predictions))),
        "r2": float(r2_score(test["Yield_t_ha"], predictions)),
    }

    bundle = {
        "model": model,
        "feature_columns": features,
        "crops": CROPS,
        "climate_features": CLIMATE,
        "metrics": metrics,
        "trained_years": [int(train["Year"].min()), int(train["Year"].max())],
        "test_years": [int(test["Year"].min()), int(test["Year"].max())],
        "source": "Reproduced from Syria_Crop_Yield_Prediction.ipynb",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, args.output)
    print(f"Saved crop-yield bundle to {args.output}")
    print(metrics)


if __name__ == "__main__":
    main()

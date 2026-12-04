"""Export the StandardScaler artifacts required by the supplied spatial LSTM.

Usage:
    python scripts/export_lstm_scalers.py /path/to/Syria_SPEI_Monthly_1980_Present.csv
"""
from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import pandas as pd
from sklearn.preprocessing import StandardScaler

FEATURES = ["tmp", "Precipitation", "Final_PET", "ALLSKY_SFC_SW_DWN", "WS2M", "vap"]
TARGETS = ["SPEI_3", "SPEI_12"]
SEQUENCE_LENGTH = 12
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "crosafe" / "model" / "artifacts" / "Syria_Spatial_LSTM_Scalers.joblib"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("csv", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    frame = pd.read_csv(args.csv)
    if "Precipitation" in frame and frame["Precipitation"].nunique(dropna=True) <= 1:
        raise SystemExit("Refusing constant-precipitation dataset: SPEI labels are not valid for deployment.")
    frame = frame.ffill().bfill()
    missing = [name for name in FEATURES + TARGETS if name not in frame.columns]
    if missing:
        raise SystemExit(f"Missing columns: {missing}")

    scaler_x = StandardScaler().fit(frame[FEATURES].values)
    scaler_y = StandardScaler().fit(frame[TARGETS].values)
    bundle = {
        "scaler_x": scaler_x,
        "scaler_y": scaler_y,
        "feature_cols": FEATURES,
        "target_cols": TARGETS,
        "seq_length": SEQUENCE_LENGTH,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, args.output)
    print(f"Saved matching LSTM scalers to {args.output}")


if __name__ == "__main__":
    main()

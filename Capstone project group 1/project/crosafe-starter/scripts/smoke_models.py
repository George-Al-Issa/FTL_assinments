"""Database-free smoke checks for the merged model runtimes."""
from datetime import date, timedelta
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crosafe.model.crop_yield import CropYieldUnavailable, load_crop_yield
from crosafe.model.firewatch_service import load_firewatch
from crosafe.model.spatial_lstm import load_spatial_lstm


def main() -> None:
    firewatch = load_firewatch()
    start = date(2026, 5, 1)
    rows = [
        {
            "cell": "smoke",
            "date": start + timedelta(days=index),
            "lat": 35.0,
            "lon": 38.0,
            "t2m_max": 30.0 + index * 0.05,
            "rh2m": 35.0,
            "ws2m": 3.0,
            "prectotcorr": 0.0,
            "dry_days": float(index + 1),
            "rh2m_3d": 35.0,
            "t2m_max_3d": 30.0 + index * 0.05,
            "rain_7d": 0.0,
        }
        for index in range(35)
    ]
    fire_result = firewatch.score(rows)[-1]
    assert fire_result["risk"] in {"Low", "Moderate", "High", "n/a"}
    print("FireWatch: OK", fire_result)

    lstm = load_spatial_lstm()
    lstm_result = lstm.predict_standardized([[0.0] * 6 for _ in range(12)])
    assert set(lstm_result["spei_scaled"]) == {"SPEI_3", "SPEI_12"}
    print("Spatial LSTM weights: OK", lstm_result)

    try:
        model = load_crop_yield()
    except CropYieldUnavailable as error:
        print("Crop yield: expected unavailable until trained bundle is exported:", error)
    else:
        print("Crop yield: OK", model.metadata)


if __name__ == "__main__":
    main()

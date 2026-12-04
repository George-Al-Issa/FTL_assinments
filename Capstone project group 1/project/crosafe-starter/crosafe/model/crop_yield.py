"""Runtime adapter for the crop-yield XGBoost notebook model."""

from __future__ import annotations

from functools import lru_cache
import os
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

MODEL_DIR = Path(__file__).resolve().parent
BUNDLE_PATH = MODEL_DIR / "artifacts" / "crop_yield_research.json"

CLIMATE_FEATURES = [
    "Rainfall",
    "Temperature_Mean",
    "Temperature_Max",
    "Temperature_Min",
    "Humidity",
    "Soil_Moisture",
    "Solar_Radiation",
]

CROPS = [
    "Wheat",
    "Barley",
    "Olives",
    "Tomatoes",
    "Potatoes",
    "Maize (corn)",
    "Grapes",
    "Cucumbers and gherkins",
    "Watermelons",
    "Other citrus fruit, n.e.c.",
]


class CropYieldUnavailable(RuntimeError):
    """Raised when the trained crop-yield artifact is missing or invalid."""


class CropYieldService:
    source = "Syria national crop yield research"

    def __init__(self, bundle_path: Path = BUNDLE_PATH):
        if not bundle_path.exists():
            raise CropYieldUnavailable(
                f"Crop-yield bundle not found: {bundle_path}. "
                "The uploaded notebook did not include a serialized trained model."
            )
        try:
            self.bundle = json.loads(bundle_path.read_text()) if bundle_path.suffix == ".json" else joblib.load(bundle_path)
            if "xgb_file" in self.bundle:
                from xgboost import XGBRegressor
                self.bundle["model"] = XGBRegressor()
                self.bundle["model"].load_model(bundle_path.parent / self.bundle["xgb_file"])
        except Exception as error:
            raise CropYieldUnavailable(f"Unable to load crop-yield bundle: {error}") from error

        required = {"feature_columns", "crops"}
        if not ("model" in self.bundle or "linear" in self.bundle):
            raise CropYieldUnavailable("Missing estimator")
        missing = required.difference(self.bundle)
        if missing:
            raise CropYieldUnavailable(f"Crop-yield bundle is missing keys: {sorted(missing)}")

    @property
    def metadata(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "ready": True,
            "feature_columns": list(self.bundle["feature_columns"]),
            "crops": list(self.bundle["crops"]),
            "metrics": self.bundle.get("metrics"),
            "trained_years": self.bundle.get("trained_years"),
            "test_years": self.bundle.get("test_years"),
            "validation_winner": self.bundle.get("validation_winner"),
            "validated_for_planning": False,
            "baseline_metrics": self.bundle.get("baseline_metrics"),
        }

    def predict(self, crop: str, climate: dict[str, float], area_ha: float = 1.0) -> dict[str, Any]:
        if crop not in self.bundle["crops"]:
            raise ValueError(f"Unsupported crop: {crop}")
        missing = [name for name in CLIMATE_FEATURES if name not in climate]
        if missing:
            raise ValueError(f"Missing climate features: {missing}")
        if area_ha <= 0:
            raise ValueError("area_ha must be greater than zero.")

        row = {name: 0.0 for name in self.bundle["feature_columns"]}
        crop_key = f"Crop_{crop}"
        if crop_key not in row:
            raise ValueError(f"Crop encoding is not present in the trained bundle: {crop_key}")
        row[crop_key] = 1.0
        for name in CLIMATE_FEATURES:
            row[name] = float(climate[name])

        frame = pd.DataFrame([row], columns=self.bundle["feature_columns"])
        if "linear" in self.bundle:
            linear = self.bundle["linear"]
            predicted = float(((frame.to_numpy()[0] - np.array(linear["mean"])) / np.array(linear["scale"])) @ np.array(linear["coef"]) + linear["intercept"])
        else:
            predicted = float(self.bundle["model"].predict(frame)[0])
        if self.bundle.get("log_target"):
            predicted = max(0.0, float(np.expm1(predicted)))
        if not np.isfinite(predicted):
            raise ValueError("Crop-yield model returned a non-finite value.")
        return {
            "tonnes_per_hectare": predicted,
            "projected_tonnes": predicted * float(area_ha),
            "historical_median_tonnes_per_hectare": self.bundle.get("crop_medians", {}).get(crop),
            "validated_for_planning": False,
            "warning": "National historical yield research estimate; not a validated field-level forecast.",
        }


@lru_cache(maxsize=1)
def load_crop_yield() -> CropYieldService:
    path = Path(os.getenv("CROSAFE_YIELD_BUNDLE", str(BUNDLE_PATH)))
    return CropYieldService(path)

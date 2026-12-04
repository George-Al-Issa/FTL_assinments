"""Runtime adapter for the FireWatch v3 wildfire-risk model."""

from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from .firewatch_lib import FireWatch, RAW_WEATHER

MODEL_DIR = Path(__file__).resolve().parent
BUNDLE_PATH = MODEL_DIR / "artifacts" / "firewatch_v3_bundle.joblib"
# Exact observed cells from the supplied rolling-origin evaluation file.
KNOWN_CELLS = {"34.5_36.250", "35.0_36.250", "35.5_35.625", "35.5_36.250", "35.5_36.875", "36.0_35.625", "36.0_36.250"}


class FireWatchUnavailable(RuntimeError):
    """Raised when the FireWatch bundle cannot be used."""


class FireWatchService:
    """Thin, deterministic wrapper around the exported FireWatch bundle.

    This wrapper deliberately accepts the same raw feature schema used during
    training. It does not silently substitute Open-Meteo wind or other weather
    variables whose definitions differ from the training data.
    """

    source = "FireWatch v3"
    variant = "weather"

    def __init__(self, bundle_path: Path = BUNDLE_PATH):
        if not bundle_path.exists():
            raise FireWatchUnavailable(f"FireWatch bundle not found: {bundle_path}")
        try:
            self._model = FireWatch.load(bundle_path)
        except Exception as error:  # model persistence failures should become API-safe errors
            raise FireWatchUnavailable(f"Unable to load FireWatch bundle: {error}") from error
        self.bundle_path = bundle_path

    @property
    def metadata(self) -> dict[str, Any]:
        bundle = self._model.bundle
        variant = bundle["variants"][self.variant]
        return {
            "source": self.source,
            "version": str(bundle.get("version", "unknown")),
            "created": bundle.get("created"),
            "sklearn": bundle.get("sklearn"),
            "season": list(bundle.get("season", ())),
            "trained_years": list(bundle.get("trained_years", ())),
            "variant": self.variant,
            "available_variants": ["weather", "loc"],
            "location_variant_cells": sorted(KNOWN_CELLS),
            "features": list(variant["features"]),
            "raw_weather": list(RAW_WEATHER),
            "notes": bundle.get("notes"),
        }

    def score(self, rows: Iterable[dict[str, Any]], variant: str = "weather") -> list[dict[str, Any]]:
        frame = pd.DataFrame(list(rows))
        if frame.empty:
            raise ValueError("At least one FireWatch weather row is required.")

        # Keep date handling in the original FireWatch library. Pydantic may
        # supply datetime.date objects, so normalize them to ISO strings first.
        if "date" in frame.columns:
            frame["date"] = frame["date"].astype(str)

        if variant not in {"weather", "loc"}:
            raise ValueError("Unsupported FireWatch variant")
        if variant == "loc":
            for row in frame.itertuples(index=False):
                if row.cell not in KNOWN_CELLS:
                    raise ValueError("Location variant requires a previously evaluated grid cell")
                lat, lon = map(float, row.cell.split("_"))
                if abs(row.lat-lat) > 1e-6 or abs(row.lon-lon) > 1e-6:
                    raise ValueError("Coordinates must match the selected FireWatch cell")
        dates = pd.to_datetime(frame["date"])
        checked = frame.assign(date=dates).sort_values(["cell", "date"])
        for _, group in checked.groupby(["cell", checked.date.dt.year]):
            if (group.date.diff().dropna() != pd.Timedelta(days=1)).any():
                raise ValueError("Daily weather history must be consecutive within each cell and year")
        result = self._model.score(frame, variant=variant)
        return [
            {
                "cell": str(row.cell),
                "date": row.date.date().isoformat(),
                "score": None if pd.isna(row.score) else float(row.score),
                "score_raw": None if pd.isna(row.score_raw) else float(row.score_raw),
                "risk": str(row.risk),
            }
            for row in result.itertuples(index=False)
        ]


@lru_cache(maxsize=1)
def load_firewatch() -> FireWatchService:
    path = Path(os.getenv("CROSAFE_FIREWATCH_BUNDLE", str(BUNDLE_PATH)))
    return FireWatchService(path)

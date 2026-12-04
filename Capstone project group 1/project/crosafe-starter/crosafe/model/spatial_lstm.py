"""Runtime adapter for the uploaded physics-informed spatial drought LSTM."""

from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
from typing import Any, Sequence

import joblib
import numpy as np
import torch
from torch import nn

MODEL_DIR = Path(__file__).resolve().parent
ARTIFACT_DIR = MODEL_DIR / "artifacts"
WEIGHTS_PATH = ARTIFACT_DIR / "Syria_Spatial_LSTM_Model.pt"
SCALERS_PATH = ARTIFACT_DIR / "Syria_Spatial_LSTM_Scalers.joblib"

FEATURES = ["tmp", "Precipitation", "Final_PET", "ALLSKY_SFC_SW_DWN", "WS2M", "vap"]
TARGETS = ["SPEI_3", "SPEI_12"]
SEQUENCE_LENGTH = 12


class SpatialLSTMUnavailable(RuntimeError):
    """Raised when a required LSTM artifact is unavailable."""


class PhysicsInformedLSTM(nn.Module):
    """Architecture reproduced exactly from the supplied training notebook."""

    def __init__(self, input_size: int = len(FEATURES), hidden_size: int = 64, num_layers: int = 2):
        super().__init__()
        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=0.2,
        )
        self.spei_head = nn.Sequential(
            nn.Linear(hidden_size, 32),
            nn.ReLU(),
            nn.Linear(32, 2),
        )
        self.physics_head = nn.Sequential(
            nn.Linear(hidden_size, 16),
            nn.ReLU(),
            nn.Linear(16, 1),
        )

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        lstm_out, _ = self.lstm(x)
        last_timestep = lstm_out[:, -1, :]
        return self.spei_head(last_timestep), self.physics_head(last_timestep)


class SpatialLSTMService:
    """Loads the provided state_dict and performs inference.

    The uploaded .pt file is only a state_dict. The notebook fitted StandardScaler
    objects for both X and y but did not serialize them. Therefore:

    * standardized-input inference is available immediately;
    * raw-feature -> physical SPEI inference becomes available when the matching
      scaler bundle is exported to ``Syria_Spatial_LSTM_Scalers.joblib``.
    """

    source = "Syria Physics-Informed LSTM"

    def __init__(self, weights_path: Path = WEIGHTS_PATH, scalers_path: Path = SCALERS_PATH):
        if not weights_path.exists():
            raise SpatialLSTMUnavailable(f"LSTM weights not found: {weights_path}")

        self.model = PhysicsInformedLSTM()
        try:
            state = torch.load(weights_path, map_location="cpu", weights_only=True)
            self.model.load_state_dict(state)
        except Exception as error:
            raise SpatialLSTMUnavailable(f"Unable to load LSTM weights: {error}") from error
        self.model.eval()

        self.weights_path = weights_path
        self.scalers_path = scalers_path
        self.scalers: dict[str, Any] | None = None
        if scalers_path.exists():
            try:
                loaded = joblib.load(scalers_path)
                self._validate_scalers(loaded)
                self.scalers = loaded
            except Exception as error:
                raise SpatialLSTMUnavailable(f"Invalid LSTM scaler bundle: {error}") from error

    @staticmethod
    def _validate_scalers(bundle: dict[str, Any]) -> None:
        required = {"scaler_x", "scaler_y", "feature_cols", "target_cols", "seq_length"}
        missing = required.difference(bundle)
        if missing:
            raise ValueError(f"Scaler bundle is missing keys: {sorted(missing)}")
        if list(bundle["feature_cols"]) != FEATURES:
            raise ValueError("Scaler feature order does not match the supplied notebook.")
        if list(bundle["target_cols"]) != TARGETS:
            raise ValueError("Scaler target order does not match the supplied notebook.")
        if int(bundle["seq_length"]) != SEQUENCE_LENGTH:
            raise ValueError("Scaler sequence length does not match the supplied notebook.")

    @property
    def raw_inference_ready(self) -> bool:
        return self.scalers is not None

    @property
    def metadata(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "weights_ready": True,
            "raw_inference_ready": self.raw_inference_ready,
            "features": FEATURES,
            "targets": TARGETS,
            "sequence_length": SEQUENCE_LENGTH,
            "scaler_artifact": SCALERS_PATH.name,
        }

    @staticmethod
    def _array(sequence: Sequence[Sequence[float]]) -> np.ndarray:
        values = np.asarray(sequence, dtype=np.float32)
        expected = (SEQUENCE_LENGTH, len(FEATURES))
        if values.shape != expected:
            raise ValueError(f"Expected standardized sequence shape {expected}, got {values.shape}.")
        if not np.isfinite(values).all():
            raise ValueError("LSTM sequence contains NaN or infinite values.")
        return values

    def predict_standardized(self, sequence: Sequence[Sequence[float]]) -> dict[str, Any]:
        values = self._array(sequence)
        tensor = torch.from_numpy(values).unsqueeze(0)
        with torch.no_grad():
            spei_scaled, water_balance = self.model(tensor)
        return {
            "spei_scaled": {
                "SPEI_3": float(spei_scaled[0, 0].item()),
                "SPEI_12": float(spei_scaled[0, 1].item()),
            },
            "water_balance_proxy": float(water_balance[0, 0].item()),
            "warning": (
                "SPEI outputs are still standardized because the supplied model package "
                "did not include the fitted target scaler."
            ),
        }

    def predict_raw(self, rows: Sequence[dict[str, float]]) -> dict[str, Any]:
        if self.scalers is None:
            raise SpatialLSTMUnavailable(
                "Raw LSTM inference requires Syria_Spatial_LSTM_Scalers.joblib. "
                "Export it from the original training dataset with scripts/export_lstm_scalers.py."
            )
        if len(rows) != SEQUENCE_LENGTH:
            raise ValueError(f"Exactly {SEQUENCE_LENGTH} monthly rows are required.")
        matrix = np.asarray([[row[name] for name in FEATURES] for row in rows], dtype=float)
        if not np.isfinite(matrix).all():
            raise ValueError("Raw LSTM features contain NaN or infinite values.")

        standardized = self.scalers["scaler_x"].transform(matrix).astype(np.float32)
        tensor = torch.from_numpy(standardized).unsqueeze(0)
        with torch.no_grad():
            spei_scaled, water_balance = self.model(tensor)
        spei = self.scalers["scaler_y"].inverse_transform(spei_scaled.numpy())[0]
        return {
            "spei": {"SPEI_3": float(spei[0]), "SPEI_12": float(spei[1])},
            "water_balance_proxy": float(water_balance[0, 0].item()),
        }


@lru_cache(maxsize=1)
def load_spatial_lstm() -> SpatialLSTMService:
    weights = Path(os.getenv("CROSAFE_LSTM_WEIGHTS", str(WEIGHTS_PATH)))
    scalers = Path(os.getenv("CROSAFE_LSTM_SCALERS", str(SCALERS_PATH)))
    return SpatialLSTMService(weights, scalers)

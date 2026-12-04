"""Administrative API for merged model runtimes and diagnostics."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .accounts import admin
from .model.crop_yield import CropYieldUnavailable, load_crop_yield
from .model.drought_model import load_drought_model
from .model.firewatch_service import FireWatchUnavailable, load_firewatch
from .model.spatial_lstm import FEATURES as LSTM_FEATURES, SpatialLSTMUnavailable, load_spatial_lstm

router = APIRouter(prefix="/v1/models", tags=["models"], dependencies=[Depends(admin)])
Finite = Annotated[float, Field(allow_inf_nan=False)]


class FireWeatherRow(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    cell: str = Field(min_length=1, max_length=80)
    date: date
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    t2m_max: Finite
    rh2m: float = Field(ge=0, le=100)
    ws2m: float = Field(ge=0, allow_inf_nan=False)
    prectotcorr: float = Field(ge=0, allow_inf_nan=False)
    dry_days: float = Field(ge=0, allow_inf_nan=False)
    rh2m_3d: float = Field(ge=0, le=100)
    t2m_max_3d: Finite
    rain_7d: float = Field(ge=0, allow_inf_nan=False)


class FireWatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    variant: Literal["weather", "loc"] = "weather"
    rows: list[FireWeatherRow] = Field(min_length=1, max_length=5000)


class StandardizedLSTMRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    sequence: list[list[Finite]] = Field(min_length=12, max_length=12)


class RawLSTMRow(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    tmp: Finite
    Precipitation: Finite
    Final_PET: Finite
    ALLSKY_SFC_SW_DWN: Finite
    WS2M: Finite
    vap: Finite


class RawLSTMRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rows: list[RawLSTMRow] = Field(min_length=12, max_length=12)


class YieldClimate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    Rainfall: Finite
    Temperature_Mean: Finite
    Temperature_Max: Finite
    Temperature_Min: Finite
    Humidity: Finite
    Soil_Moisture: Finite
    Solar_Radiation: Finite


class YieldRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    crop: Literal[
        "Wheat", "Barley", "Olives", "Tomatoes", "Potatoes", "Maize (corn)",
        "Grapes", "Cucumbers and gherkins", "Watermelons", "Other citrus fruit, n.e.c."
    ]
    area_ha: float = Field(default=1.0, gt=0)
    climate: YieldClimate


@router.get("/status")
def status():
    try:
        drought = load_drought_model()
        result = {
            "existing_drought_xgboost": {
                "ready": True,
                "integration": "Existing CroSafe national/nearest-grid drought model",
                "features": len(drought.get("features", [])),
                "macro_f1": drought.get("macro_f1"),
            }
        }
    except Exception as error:
        result = {
            "existing_drought_xgboost": {
                "ready": False,
                "reason": str(error),
            }
        }

    try:
        result["firewatch"] = {"ready": True, **load_firewatch().metadata}
    except FireWatchUnavailable as error:
        result["firewatch"] = {"ready": False, "reason": str(error)}

    try:
        lstm = load_spatial_lstm()
        result["spatial_lstm"] = {
            "ready": lstm.raw_inference_ready,
            "weights_ready": True,
            **lstm.metadata,
            "reason": None if lstm.raw_inference_ready else "Matching StandardScaler artifacts were not supplied.",
        }
    except SpatialLSTMUnavailable as error:
        result["spatial_lstm"] = {"ready": False, "weights_ready": False, "reason": str(error)}

    try:
        result["crop_yield"] = {"ready": True, **load_crop_yield().metadata}
    except CropYieldUnavailable as error:
        result["crop_yield"] = {"ready": False, "reason": str(error)}

    try:
        from .model.rainfall_research import load_rainfall_research
        result["rainfall_anomaly_research"] = {"ready": True, "research_only": True, **load_rainfall_research().bundle["metrics"]}
    except Exception as error:
        result["rainfall_anomaly_research"] = {"ready": False, "reason": str(error)}
    try:
        from .model.rainfall_sequence import load_rainfall_sequence
        load_rainfall_sequence()
        result["rainfall_sequence_research"] = {"ready": True, "research_only": True, "required_months": 14}
    except Exception as error:
        result["rainfall_sequence_research"] = {"ready": False, "reason": str(error)}
    try:
        from .model.drive_models import yield_bundle, spei_bundle
        result['drive_national_yield'] = {'ready': True, 'research_only': True, **yield_bundle()['report']}
        result['drive_spei'] = {'ready': True, 'research_only': True, **spei_bundle()[0]}
    except Exception as error:
        result['drive_models_error'] = str(error)
    return result


@router.post("/firewatch/predict")
def firewatch_predict(data: FireWatchRequest):
    try:
        return {
            "source": load_firewatch().source,
            "variant": data.variant,
            "predictions": load_firewatch().score([row.model_dump() for row in data.rows], data.variant),
        }
    except (FireWatchUnavailable, ValueError, KeyError) as error:
        raise HTTPException(422 if isinstance(error, ValueError) else 503, str(error)) from error


@router.post("/spatial-drought/predict-standardized")
def spatial_drought_standardized(data: StandardizedLSTMRequest):
    if any(len(row) != len(LSTM_FEATURES) for row in data.sequence):
        raise HTTPException(422, f"Each monthly row must contain {len(LSTM_FEATURES)} values in this order: {LSTM_FEATURES}")
    try:
        return {"source": load_spatial_lstm().source, **load_spatial_lstm().predict_standardized(data.sequence)}
    except (SpatialLSTMUnavailable, ValueError) as error:
        raise HTTPException(503 if isinstance(error, SpatialLSTMUnavailable) else 422, str(error)) from error


@router.post("/spatial-drought/predict")
def spatial_drought_raw(data: RawLSTMRequest):
    try:
        return {
            "source": load_spatial_lstm().source,
            **load_spatial_lstm().predict_raw([row.model_dump() for row in data.rows]),
        }
    except (SpatialLSTMUnavailable, ValueError, KeyError) as error:
        raise HTTPException(503 if isinstance(error, SpatialLSTMUnavailable) else 422, str(error)) from error


@router.post("/crop-yield/predict")
def crop_yield_predict(data: YieldRequest):
    try:
        return {
            "source": load_crop_yield().source,
            **load_crop_yield().predict(data.crop, data.climate.model_dump(), data.area_ha),
        }
    except CropYieldUnavailable as error:
        raise HTTPException(503, str(error)) from error
    except (ValueError, KeyError) as error:
        raise HTTPException(422, str(error)) from error


class RainfallResearchRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    month: int = Field(ge=1, le=12)
    rainfall_mm_oldest_to_latest: list[Annotated[float, Field(ge=0, allow_inf_nan=False)]] = Field(min_length=3, max_length=3)
    temperature_c: Finite
    humidity_pct: float = Field(ge=0, le=100)
    wind_m_s: float = Field(ge=0)


@router.post('/rainfall-anomaly/predict')
def rainfall_research_predict(data: RainfallResearchRequest):
    from .model.rainfall_research import load_rainfall_research
    try:
        return load_rainfall_research().predict(data.lat, data.lon, data.month, data.rainfall_mm_oldest_to_latest, data.temperature_c, data.humidity_pct, data.wind_m_s)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except (OSError, RuntimeError) as error:
        raise HTTPException(503, 'Research artifact unavailable') from error


class RainfallMonth(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    year: int = Field(ge=1900, le=9998)
    month: int = Field(ge=1, le=12)
    rainfall_mm: float = Field(ge=0)
    temperature_c: Finite
    humidity_pct: float = Field(ge=0, le=100)
    wind_m_s: float = Field(ge=0)


class RainfallSequenceRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    rows: list[RainfallMonth] = Field(min_length=14, max_length=14)


@router.post('/rainfall-sequence/predict')
def rainfall_sequence_predict(data: RainfallSequenceRequest):
    from .model.rainfall_sequence import load_rainfall_sequence
    try:
        return load_rainfall_sequence().predict(data.lat, data.lon, [row.model_dump() for row in data.rows])
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except (OSError, RuntimeError) as error:
        raise HTTPException(503, 'Research artifact unavailable') from error


class NationalYieldRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    crop: str = Field(min_length=1, max_length=100)
    year: int = Field(ge=2025, le=2100)
    previous_yields: list[Annotated[float, Field(gt=0, allow_inf_nan=False)]] | None = Field(default=None, min_length=5, max_length=5)


@router.post('/national-yield/predict')
def national_yield_predict(data: NationalYieldRequest):
    from .model.drive_models import predict_national_yield
    try:
        return predict_national_yield(data.crop, data.year, data.previous_yields)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except (OSError, RuntimeError) as error:
        raise HTTPException(503, 'National yield artifact unavailable') from error


class SPEIMonth(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    year: int = Field(ge=1900, le=2100)
    month: int = Field(ge=1, le=12)
    precip: float = Field(ge=0)
    pet: float = Field(ge=0)
    spei_03: Finite
    spei_12: Finite


class SPEIRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    rows: list[SPEIMonth] = Field(min_length=12, max_length=12)


@router.post('/verified-spei/predict')
def verified_spei_predict(data: SPEIRequest):
    from .model.drive_models import predict_spei
    try:
        return predict_spei(data.lat, data.lon, [row.model_dump() for row in data.rows])
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except (OSError, RuntimeError) as error:
        raise HTTPException(503, 'SPEI artifact unavailable') from error

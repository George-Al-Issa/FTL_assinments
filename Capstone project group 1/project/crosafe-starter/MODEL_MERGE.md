> **Superseded in part:** See [MODEL_IMPROVEMENT.md](MODEL_IMPROVEMENT.md) for the latest model status. The new uploaded SPEI CSV is invalid for raw drought training; do not generate legacy scalers from it.

# CroSafe model merge

The `crosafe-starter` application remains the base project. The three uploaded model projects are integrated behind a dedicated runtime/API layer without replacing working CroSafe behavior with incomplete research artifacts.

## Runtime layout

```text
crosafe/
  model/
    drought_model.py                 # existing CroSafe XGBoost drought model
    drought_service.py               # existing national drought service
    firewatch_lib.py                 # supplied FireWatch feature/inference library
    firewatch_service.py             # CroSafe adapter
    spatial_lstm.py                  # supplied LSTM architecture + weights adapter
    crop_yield.py                    # deployable yield-bundle adapter
    artifacts/
      firewatch_v3_bundle.joblib     # supplied trained FireWatch model
      Syria_Spatial_LSTM_Model.pt    # supplied LSTM state_dict
      # Syria_Spatial_LSTM_Scalers.joblib       <- generated when original training CSV is available
      # Syria_Crop_Yield_XGBoost.joblib          <- generated when source FAOSTAT/NASA CSVs are available
  model_api.py                       # admin model status/prediction endpoints
research_models/                     # original notebooks, not imported by the API
scripts/
  export_lstm_scalers.py
  train_crop_yield_model.py
```

## What is actually ready

### 1. FireWatch v3 — ready

The upload contains both `firewatch_lib.py` and `firewatch_v3_bundle.joblib`. CroSafe loads the exact exported bundle and pins `scikit-learn==1.6.1`, matching the version recorded inside the bundle.

Endpoint:

```http
POST /v1/models/firewatch/predict
```

The request must use the exact raw schema used during FireWatch training: `cell`, `date`, `lat`, `lon`, `t2m_max`, `rh2m`, `ws2m`, `prectotcorr`, `dry_days`, `rh2m_3d`, `t2m_max_3d`, and `rain_7d`.

CroSafe intentionally does **not** substitute Open-Meteo wind/weather fields automatically. The research notebook says the production feature definitions must match training and warns that forecast-weather use should be retrained/validated separately.

### 2. Physics-informed spatial LSTM — weights integrated, raw SPEI blocked until scalers are supplied

The uploaded `.pt` file is a PyTorch `state_dict` for the exact notebook architecture. The notebook standardizes both the six input variables and the two SPEI targets with `StandardScaler`, but those fitted scalers are not present in the upload.

Two endpoints are available:

```http
POST /v1/models/spatial-drought/predict-standardized
POST /v1/models/spatial-drought/predict
```

The standardized endpoint is useful for verification and returns the network's standardized SPEI outputs. The raw endpoint returns HTTP 503 until the matching scaler bundle exists.

If the original `Syria_SPEI_Monthly_1980_Present.csv` used to train the LSTM is available, export the matching scalers with:

```sh
python scripts/export_lstm_scalers.py /path/to/Syria_SPEI_Monthly_1980_Present.csv
```

This creates:

```text
crosafe/model/artifacts/Syria_Spatial_LSTM_Scalers.joblib
```

Restart the API and raw LSTM inference becomes available automatically.

### 3. Crop-yield XGBoost — training pipeline integrated, trained artifact missing from upload

The uploaded crop-yield project contains only the notebook. The notebook trains an `XGBRegressor` in memory but never serializes it, and its two source files are external Google Drive files:

- `FAOSTAT_Syria_10_Crops_Yield_Production_Area_2000_2024.csv`
- `NASA_POWER_Syria_Daily_Climate_Data_2000_2024.csv`

Therefore CroSafe does not invent a model artifact. The existing planning workflow continues to use `DemoYieldModel`, preserving current behavior.

Once the two original CSVs are available, reproduce the notebook and export a runtime bundle with:

```sh
python scripts/train_crop_yield_model.py \
  --faostat /path/to/FAOSTAT_Syria_10_Crops_Yield_Production_Area_2000_2024.csv \
  --nasa /path/to/NASA_POWER_Syria_Daily_Climate_Data_2000_2024.csv
```

This creates:

```text
crosafe/model/artifacts/Syria_Crop_Yield_XGBoost.joblib
```

The prediction endpoint then becomes available automatically:

```http
POST /v1/models/crop-yield/predict
```

Important: this notebook estimates a **national annual crop yield in tonnes/ha from annual climate aggregates**. It is not yet a field-local yield model. For that reason it is intentionally not wired into the existing field recommendation quota flow as if it were a calibrated local predictor.

## Model status

Admin users can inspect all merged model states with:

```http
GET /v1/models/status
```

It reports the existing CroSafe XGBoost drought model, FireWatch, the spatial LSTM, and crop-yield runtime availability separately.

## Why the existing CroSafe behavior is preserved

The base project already has a working XGBoost drought service and a demo yield adapter. Replacing either with an artifact that lacks its fitted preprocessing would make the application look operational while producing invalid predictions. The merge therefore follows these rules:

1. A supplied trained artifact is loaded exactly.
2. Training-only notebooks are retained under `research_models/`.
3. Missing preprocessing/model artifacts produce explicit status/503 responses.
4. Existing working CroSafe flows stay unchanged until a replacement model is actually deployable.

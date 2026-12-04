# CroSafe model improvement — 2026-12-04

## Read first

This version supersedes the older activation instructions in MODEL_MERGE.md. Existing dashboards, database schema, planning/demo yield model and operational 3-month drought classifier remain unchanged. The new models are ADMIN research APIs, not autonomous alerts or validated field predictions. There are no new environment secrets.

## Data audit and provenance

- Uploaded spatial CSV: 83,314 records, 154 grids, 541 months (Dec 1980–Dec 2025). Every `Precipitation` value is 20. The dependent water balance and SPEI labels cannot be trusted as observed drought. 5,698 radiation values and 154 wind/pressure values are missing. Original weights are preserved; raw inference remains disabled; scaler exporter refuses constant precipitation. Do NOT fit new scalers to arbitrary data and attach them to old weights.
- Uploaded FAOSTAT: 2001–2024, 9 crops with valid kg/ha yields; other citrus is missing, not zero. Daily NASA file is a single point (35.4608,35.9379), ends Jan 1 2024. Excluding incomplete 2024 yields 207 matched crop-year records (2001–2023).
- Additional actual training data: original project's NASA POWER monthly regional data, 2000–2025. 90 rainfall grids, 81 with complete overlapping climate variables. Monthly totals from `PRECTOTCORR_SUM`; regional domain is a rectangular grid, not a crop-area-weighted national average or field-specific climate estimate.
- FireWatch OOF predictions and reported metrics copied from supplied FireWatch archive; no raw training fire/weather table included.
- External acquisition was attempted against NASA POWER but DNS/network was unavailable. External sources below were identified, not downloaded or used in these trained artifacts.

## Model decisions

### Drought
- Old 3-month classifier remains as-is. Its original training target is not comparable to the new target. It is still preliminary.
- New `rainfall_sequence_research.pt`: independent one-layer 32-unit LSTM, 12 timesteps, 10 features, fixed 2000–2015 climatology and train-only scaling, Huber loss, 2016–2019 epoch selection, 2020–2025 test. Requires 14 consecutive monthly rows at one of the 81 grid locations to form 12 rolling input windows. No random temporal split or sequence cross-grid mixing.
- Matched comparison (same sequence eligible rows and periods): LSTM MAE .66066, XGBoost .80600, persistence .90119; RMSE 1.224, 1.347, 1.577 respectively. The separate tabular candidate deployed at `/rainfall-anomaly/predict` is trained through 2019; test MAE .79456. It is not the identical fitted comparator used in the matched benchmark.
- Target is next-month standardized trailing 3-month rainfall anomaly relative to a calendar-month/site climatology, NOT SPI, SPEI, soil moisture or drought category. Shared grid/test years do not establish spatial generalization; the dry-season variance can be small. Independent SPEI validation and spatial holdouts are required before promotion.

### Yield
- Compared pooled log-target Ridge, XGBoost and per-crop median on train through 2015, validation 2016–2019, refit learned candidate through 2019, test 2020–2023. Median won validation (MAE 3.114); Ridge was best learned candidate and beat median on holdout (2.297 vs 2.585 t/ha). Exported portable coefficients and historical median, both exposed via API. Pooled R² 0.945 is inflated by crop scale differences; only four test samples per crop. See per-crop errors in MODEL_BENCHMARKS.json. National annual yield is not a validated field-level estimate; known full-year climate at inference is a scenario, not an ex-ante forecast. Do not substitute current-day weather for annual features. Daily NASA units: rainfall mm/year, temperatures °C annual means of daily mean/max/min, relative humidity %, root wetness fraction, solar radiation MJ/m²/day averaged annually.
- Additional regional Ridge benchmark covers 2020–2024 (different test period, approximate regional average). It is not the exported default API model. The climate coverage still needs crop masks/area weighting and governorate or farm yields. Current demo planning crops lentil/chickpea are unsupported by the supplied yield dataset. Quota calculations unchanged.
- Old notebook reproduction script remains available for research; it is not the preferred training pipeline. The default runtime now reads `crop_yield_research.json` (or explicitly configured legacy bundle).

### FireWatch
- Preserved both trained estimators. Recalculated rolling-origin OOF scores, 13,307 rows 2016–2026: weather AUC .7733, AP .2300, Brier .08094; location-aware AUC .8588, AP .4274, Brier .06878. These are recalculations on supplied scores, not new independent observations; original pooled OOF calibration can be optimistic. No retraining claimed.
- Default weather variant unchanged. Optional `variant: "loc"` allowed only at the seven evaluated cell IDs and matching coordinates. Added daily continuity validation within each cell/year. May–October only; provide at least 30 prior consecutive daily rows when possible. Neither variant is established as nationwide wildfire forecasting.

## Run and reproduce

From the project directory (Python 3.11 recommended):

```sh
python -m pip install -r requirements.txt
python -m scripts.benchmark_models
python -m scripts.benchmark_spatial_sequence
python -m scripts.test_research_api
```

For Docker copy `.env.example` to `.env`, configure accounts, then `docker compose up --build`. No database reset or migration added. The container copies runtime artifacts with `crosafe/`; training input archives remain host-side under `data/training` (not in Docker image). Model binaries from prior upload are trusted project assets; never load arbitrary pickles.

New admin endpoints (HTTP Basic or existing admin session):
- `GET /v1/models/status`
- `POST /v1/models/crop-yield/predict` — existing crop/climate schema; returns Ridge candidate + median, no field validation.
- `POST /v1/models/rainfall-anomaly/predict` — lat/lon, month, three monthly rainfall totals oldest first, current monthly temperature/humidity/wind.
- `POST /v1/models/rainfall-sequence/predict` — lat/lon, 14 ordered consecutive monthly rows `{year,month,rainfall_mm,temperature_c,humidity_pct,wind_m_s}`. Uses exact training grid only.
- `POST /v1/models/firewatch/predict` — original schema plus optional `variant`.
- Legacy standardized SPEI endpoint preserved for diagnostics; raw SPEI disabled.

OpenAPI: `/docs`. See `scripts/test_research_api.py` for working payload examples and rejected invalid requests.

## Additional data acquisition priorities (not yet ingested)

1. CHIRPS v3 observed gridded rainfall from 1981: https://www.chc.ucsb.edu/data/chirps3 . Use observed precipitation, align grids and monthly units, verify missing/zero patterns.
2. Independent SPEI labels: https://spei.csic.es/ ; alternatively CHIRPS/AgERA5 monthly SPEI https://huggingface.co/datasets/CGIAR-CDH/spei-chirps-v3-agera5-monthly . Prefer documented climatology and an independent time/site holdout. Do not compute a reference transform across the test period during model fitting.
3. FAOSTAT https://www.fao.org/faostat/ and Syrian governorate crop statistics, including crop-specific harvested area, irrigation and field yields; match actual crop growing seasons rather than calendar years.
4. NASA FIRMS archive https://firms.modaps.eosdis.nasa.gov/download/ ; pair quality-controlled VIIRS/MODIS detections with weather, vegetation, land-cover and consistent sensor coverage, distinguish missing observations from no fire, keep temporal/spatial holdouts and calibrator holdout separate.

## Verification limitations

Database-free FastAPI router tests passed with actual admin/customer authentication checks and inference, plus invalid input checks. Full Docker/PostGIS app startup and dashboard browser tests were not performed (Docker unavailable; local Python lacks psycopg). Local Python 3.13 had sklearn 1.8.0, while original pickles were created with 1.6.1 (runtime requirement remains pinned to 1.6.1); they loaded and smoke-scored with compatibility warnings. New Ridge coefficients are plain JSON and LSTM state/scalers are saved as tensor weights/numeric lists, XGBoost is native UBJ and xgboost 3.1.3 pinned. Original XGBoost pickle emits a version warning; production should verify prediction parity or export native model with original version.

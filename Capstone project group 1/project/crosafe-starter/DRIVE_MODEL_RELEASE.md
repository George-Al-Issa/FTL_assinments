# CroSafe — Drive data model release

This is the updated project based on `crosafe-improved-models.zip`, not a claim of national production readiness. Existing application logic and frontend are preserved; the new endpoints are authenticated research services. No model was promoted to farmer advice, quotas, or automated warnings.

## Data audit

- `data/training/drive/syria_faostat_extended.csv`: 19,408 records, 1961–2024. The new history-only model supports ten original crops, converts kg/ha to t/ha, excludes nonpositive/missing yields, and requires five consecutive previous annual observations. It uses no future climate observations. The deployed Ridge coefficients are refitted on all available usable years through 2024; only use them for 2025 onward. The evaluation uses separate pre-2020 fits.
- `data/training/drive/batch_000.csv`: 5,400 rows, 10 requested cells, three with variable precipitation; only two valid cells lie inside the included Syrian boundary (35.775,36.275 and 35.775,36.775). Training excludes the offshore and non-Syrian points, and incomplete sequences. The supplied SPEI observations are from the notebook's acquisition source, not a national independent field validation. Inputs use grid-centre coordinates, not arbitrary fields.
- `status.json`: FAOSTAT acquisition completed; drought incomplete; fire consolidation failed on mixed numeric/string confidence. Raw fire files are listed in Drive but were not used to train: only four daily weather files were present, all at longitudes 32.25–33.75 on latitude 35.75, outside the intended Syrian land coverage. New paired fire/weather data are needed. Existing FireWatch artifacts retained.
- `syria_regional_crops.csv` (194,648,768 bytes): inspected; begins with a global geographic-unit GeoJSON FeatureCollection rather than regional crop yield/production observations. Not included in archive or used in training. Source files in Drive were not modified.

## Training and selection

Run `python -m scripts.train_drive_models` from the repository root with the pinned project dependencies. `DRIVE_MODEL_EVALUATION.json` contains exact scores. Yield training <=2014, validation 2015–2019, test 2020–2024. Selection uses mean absolute log error to balance crop scales. The validation-selected Ridge underperforms the last-year baseline on holdout; it is not approved for operational use. SPEI LSTM and XGBoost use same 12-month windows, target-date chronological splits <=2014, 2015–2019, 2020–2025 (two early months purged in later splits). Scaling is fitted only on training. SPEI endpoint selects methods by validation for each output; persistence is stronger on final holdout than either learned method on all four targets. No national or spatial holdout claims. Artifacts keep the trained candidates for research.

## APIs

All model endpoints require administrator HTTP Basic authentication. `POST /v1/models/national-yield/predict` accepts `{"crop":"Wheat","year":2025}` or explicit five previous national yields (newest first, t/ha). Returns Ridge estimate and both median and last-year baselines. `POST /v1/models/verified-spei/predict` accepts `lat`, `lon`, and 12 consecutive monthly `rows` in oldest-first order with `year`, `month`, `precip`, `pet`, `spei_03`, `spei_12`. Returns 1- and 3-month forecasts for SPEI-3 and SPEI-12, methods and persistence comparison. `/v1/models/status` reports model metadata. Older APIs remain unchanged.

## Verification

`python -m scripts.test_drive_models`, `python -m scripts.test_drive_api`, `python -m scripts.test_research_api` and `python -m compileall -q crosafe scripts` were executed locally. Docker/PostGIS and dashboard end-to-end testing were not performed; Docker unavailable. Legacy joblib models emit scikit-learn version mismatch warnings in the local environment; deployment requirements retain the prior pins. No external API end-to-end runtime tests. The training scripts are not invoked on application startup.

## Deployment

Copy `.env.example` to `.env`, set credentials, then `docker compose up --build` as in README.md. Existing quota logic and styling were not changed. This package is suitable as the latest research/integration release, not final nationally validated hazard and field-yield forecasts.

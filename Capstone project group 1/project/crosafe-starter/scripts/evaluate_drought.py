"""Replay historical forecasts against a three-month low-precipitation proxy."""
import argparse
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "crosafe"
SITE = ["LAT", "LON"]
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--infer", action="store_true", help="Run the packaged model instead of replaying saved outputs")
    args = parser.parse_args()
    files = sorted((DATA / "data/Nasa_power").glob("*.csv"))
    for path in files:
        raw = pd.read_csv(path, skiprows=9)
        if raw.PARAMETER.eq("PRECTOTCORR_SUM").all():
            break
    else:
        raise ValueError("Missing historical precipitation")
    monthly = raw.melt(id_vars=SITE + ["YEAR"], value_vars=MONTHS, var_name="month", value_name="rain")
    monthly["target"] = pd.to_datetime(dict(year=monthly.YEAR, month=monthly.month.map(
        {name: i for i, name in enumerate(MONTHS, 1)}), day=1)).dt.to_period("M")
    rain = monthly.set_index(SITE + ["target"], verify_integrity=True).rain.where(lambda r: r >= 0)
    window = monthly[SITE + ["target"]].copy()
    for lag in range(3):
        keys = window[SITE].assign(target=window.target - lag)
        window[f"p{lag}"] = rain.reindex(pd.MultiIndex.from_frame(keys)).to_numpy()
    window["rain_sum"] = window[["p0", "p1", "p2"]].sum(axis=1, min_count=3)
    window["month"] = window.target.dt.month
    reference = window[window.target.dt.year.between(2001, 2020)].groupby(SITE + ["month"]).rain_sum
    cutoff = reference.quantile(.20).where(reference.count() == 20).rename("threshold")
    forecasts = pd.read_csv(DATA / "CroSafe_Predictions.csv", parse_dates=["DATE"])
    forecasts = forecasts[forecasts.DATE.dt.year.between(2021, 2025)].copy()
    forecasts["target"] = forecasts.DATE.dt.to_period("M") + 3
    seed = forecasts.merge(window, on=SITE + ["target"], validate="one_to_one").join(cutoff, on=SITE + ["month"])
    seed = seed.dropna(subset=["rain_sum", "threshold"]).copy()
    if args.infer:
        from crosafe.predict import predict
        seed["prediction"] = predict(seed)["all_predictions"]
    else:
        seed["prediction"] = seed.PREDICTED_DROUGHT_CLASS
    assert seed.prediction.isin(["No Drought", "Moderate Drought", "Severe Drought", "Extreme Drought"]).all()
    seed["observed_dry_proxy"] = seed.rain_sum < seed.threshold
    predicted = seed.prediction != "No Drought"
    observed = seed.observed_dry_proxy
    tp, fp, fn, tn = (int(mask.sum()) for mask in
                      (predicted & observed, predicted & ~observed, ~predicted & observed, ~predicted & ~observed))
    out = ROOT / "examples/historical_drought_seed.csv"
    seed[SITE + ["DATE", "target", "rain_sum", "threshold", "prediction", "observed_dry_proxy"]].to_csv(out, index=False)
    print(f"Cases={len(seed)} sites={len(seed[SITE].drop_duplicates())} TP={tp} FP={fp} FN={fn} TN={tn}")
    print(f"Accuracy={(tp+tn)/len(seed):.3f} always-no-drought={1-observed.mean():.3f}")


if __name__ == "__main__":
    main()

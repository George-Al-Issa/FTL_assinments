"""
firewatch_lib.py  -  Syria FireWatch v3
Feature engineering + inference wrapper, shared by the notebook (training) and by any
bigger model that wants to use FireWatch as a sub-model.  Same code = same features.
"""
import numpy as np
import pandas as pd

SEASON = (5, 10)                       # May..October

# ---------------------------------------------------------------- feature names
RAW_WEATHER = ["t2m_max", "rh2m", "ws2m", "prectotcorr",
               "dry_days", "rh2m_3d", "t2m_max_3d", "rain_7d"]
NEW_WEATHER = ["vpd", "vpd_3d", "vpd_14d", "t2m_max_14d", "rh2m_14d",
               "rain_14d", "rain_30d", "ws2m_3d"]
ANOM_BASE   = ["t2m_max", "rh2m", "vpd"]
ANOM        = [c + "_anom" for c in ANOM_BASE]
SEASON_F    = ["season_sin", "season_cos"]
LOCATION    = ["lat", "lon"]
HISTORY     = ["hist_fire_7d", "hist_fire_30d", "hist_fire_region_7d"]   # optional, lagged

FEATURE_SETS = {
    "orig":    RAW_WEATHER + SEASON_F + LOCATION,                          # = v2 features
    "weather": RAW_WEATHER + NEW_WEATHER + ANOM + SEASON_F,                # no location
    "loc":     RAW_WEATHER + NEW_WEATHER + ANOM + SEASON_F + LOCATION,
}

# Domain knowledge for the boosted trees: +1 = risk may only go UP as the input goes up.
MONOTONIC = {
    "t2m_max": 1, "t2m_max_3d": 1, "t2m_max_14d": 1, "t2m_max_anom": 1,
    "vpd": 1, "vpd_3d": 1, "vpd_14d": 1, "vpd_anom": 1,
    "rh2m": -1, "rh2m_3d": -1, "rh2m_14d": -1, "rh2m_anom": -1,
    "prectotcorr": -1, "rain_7d": -1, "rain_14d": -1, "rain_30d": -1,
    "dry_days": 1, "ws2m": 1, "ws2m_3d": 1,
}


def monotonic_vector(features, use=True):
    return [MONOTONIC.get(f, 0) if use else 0 for f in features]


# ---------------------------------------------------------------- dates
def parse_dates(df):
    df = df.copy()
    try:
        df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
    except ValueError:                                   # file re-saved by Excel: 20-01-12
        df["date"] = pd.to_datetime(df["date"], format="%d-%m-%y")
    return df


# ---------------------------------------------------------------- weather features
def vpd_kpa(t_c, rh):
    """Vapour-pressure deficit (kPa). Proxy: daily max T with daily mean RH."""
    es = 0.6108 * np.exp(17.27 * t_c / (t_c + 237.3))
    return es * (1.0 - np.clip(rh, 0, 100) / 100.0)


def add_weather_features(df):
    """Adds VPD, longer rolling windows and the season clock.
    Windows are computed inside each (cell, year) so they never cross the Oct->May gap.
    Early in a season the window is shorter (min_periods=1; rain sums are rescaled)."""
    df = df.sort_values(["cell", "date"]).reset_index(drop=True).copy()
    df["year"] = df["date"].dt.year
    df["vpd"] = vpd_kpa(df["t2m_max"], df["rh2m"])
    grp = df.groupby(["cell", "year"], sort=False)

    def rmean(col, w):
        return grp[col].transform(lambda s: s.rolling(w, min_periods=1).mean())

    df["vpd_3d"] = rmean("vpd", 3)
    df["vpd_14d"] = rmean("vpd", 14)
    df["t2m_max_14d"] = rmean("t2m_max", 14)
    df["rh2m_14d"] = rmean("rh2m", 14)
    df["ws2m_3d"] = rmean("ws2m", 3)
    df["rain_14d"] = rmean("prectotcorr", 14) * 14
    df["rain_30d"] = rmean("prectotcorr", 30) * 30
    doy = df["date"].dt.dayofyear
    df["season_sin"] = np.sin(2 * np.pi * doy / 365)
    df["season_cos"] = np.cos(2 * np.pi * doy / 365)
    return df


def add_fire_history(df, target):
    """OPTIONAL lagged fire-history features (fires on days t-7..t-1, never day t itself)."""
    df = df.sort_values(["cell", "date"]).reset_index(drop=True).copy()
    df["year"] = df["date"].dt.year
    df["_lag"] = df.groupby(["cell", "year"], sort=False)[target].shift(1).fillna(0)
    g = df.groupby(["cell", "year"], sort=False)["_lag"]
    df["hist_fire_7d"] = g.transform(lambda s: s.rolling(7, min_periods=1).sum())
    df["hist_fire_30d"] = g.transform(lambda s: s.rolling(30, min_periods=1).sum())
    df["hist_fire_region_7d"] = df.groupby("date")["hist_fire_7d"].transform("mean")
    return df.drop(columns="_lag")


# ---------------------------------------------------------------- climatology (cell x day-of-year)
def _doy(df):
    return df["date"].dt.dayofyear.clip(upper=365)


def _doy_table(df, col, half_window):
    """Mean of `col` per (day-of-year, cell), smoothed with a circular +-half_window window."""
    d = pd.DataFrame({"doy": _doy(df).values, "cell": df["cell"].values, "v": df[col].values})
    m = d.groupby(["doy", "cell"])["v"].mean().unstack("cell").reindex(range(1, 366))
    ext = pd.concat([m.iloc[-half_window:], m, m.iloc[:half_window]])
    sm = ext.rolling(2 * half_window + 1, center=True, min_periods=1).mean()
    sm = sm.iloc[half_window:-half_window]
    sm.index = range(1, 366)
    return sm.interpolate(limit_direction="both")


def _lookup(table, df, default=np.nan):
    doy = _doy(df).values
    cells = df["cell"].values
    out = np.full(len(df), default, dtype=float)
    for c in np.unique(cells):
        if c in table.columns:
            m = cells == c
            out[m] = table[c].reindex(doy[m]).values
    return out


def fit_climatology(df_train, half_window=7):
    """What is 'normal' weather for each cell and day of year (uses weather only, no fire labels)."""
    return {c: _doy_table(df_train, c, half_window) for c in ANOM_BASE}


def add_anomalies(df, clim):
    df = df.copy()
    for c, table in clim.items():
        df[c + "_anom"] = df[c].values - _lookup(table, df)
    return df


def fit_fire_climatology(df_train, target, half_window=10):
    """Baseline: historical fire rate for each cell and day of year."""
    return _doy_table(df_train, target, half_window), float(df_train[target].mean())


def score_fire_climatology(df, fitted):
    table, prior = fitted
    out = _lookup(table, df, default=prior)
    return np.where(np.isnan(out), prior, out)


# ---------------------------------------------------------------- risk levels
def choose_thresholds(y, p, min_recall=0.80):
    """High = best-F1 cut-off; Moderate = highest cut-off that still catches >= min_recall."""
    from sklearn.metrics import precision_recall_curve
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec[:-1] * rec[:-1] / (prec[:-1] + rec[:-1] + 1e-9)
    high = float(thr[np.argmax(f1)])
    ok = thr[rec[:-1] >= min_recall]
    mod = float(ok.max()) if len(ok) else high / 2
    if mod >= high:
        mod = high / 2
    return mod, high


def to_level(score, moderate, high):
    s = np.asarray(score, dtype=float)
    return np.where(s >= high, "High", np.where(s >= moderate, "Moderate", "Low"))


# ---------------------------------------------------------------- inference wrapper
class FireWatch:
    """Load the saved bundle and score raw daily weather tables.

        fw = FireWatch.load("export/firewatch_v3_bundle.joblib")
        out = fw.score(raw_df, variant="weather")     # columns: cell, date, score, score_raw, risk

    raw_df needs: cell, date, lat, lon + the 8 RAW_WEATHER columns, one row per cell per day,
    consecutive days, ideally with >= 30 days of history before the days you care about.
    Days outside May-Oct get NaN / 'n/a' (the model never saw them).
    """

    def __init__(self, bundle):
        self.bundle = bundle

    @classmethod
    def load(cls, path):
        import joblib
        return cls(joblib.load(path))

    def prepare(self, raw):
        df = parse_dates(raw) if not np.issubdtype(raw["date"].dtype, np.datetime64) else raw.copy()
        missing = [c for c in ["cell", "date", "lat", "lon"] + RAW_WEATHER if c not in df.columns]
        if missing:
            raise ValueError(f"missing columns: {missing}")
        if df.duplicated(["cell", "date"]).any():
            raise ValueError("duplicate (cell, date) rows")
        df = add_weather_features(df)
        return add_anomalies(df, self.bundle["climatology"])

    def score(self, raw, variant="weather"):
        v = self.bundle["variants"][variant]
        df = self.prepare(raw)
        p_raw = v["model"].predict_proba(df[v["features"]])[:, 1]
        p = v["calibrator"].predict(p_raw)
        in_season = df["date"].dt.month.between(*self.bundle["season"]).values
        out = pd.DataFrame({"cell": df["cell"], "date": df["date"],
                            "score": np.where(in_season, p, np.nan),
                            "score_raw": np.where(in_season, p_raw, np.nan)})
        lvl = to_level(p, v["moderate_threshold"], v["high_threshold"])
        out["risk"] = np.where(in_season, lvl, "n/a")
        return out

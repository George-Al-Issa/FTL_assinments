"""Experimental rainfall anomaly forecast; deliberately not an SPEI forecast."""
from functools import lru_cache
from pathlib import Path
import json
import math
import pandas as pd
from xgboost import XGBRegressor

ART = Path(__file__).parent / 'artifacts'


class RainfallResearch:
    def __init__(self):
        self.bundle = json.loads((ART / 'rainfall_anomaly_research.json').read_text())
        self.model = XGBRegressor()
        self.model.load_model(ART / 'rainfall_anomaly_research.ubj')
        self.climatology = {(r['LAT'], r['LON'], r['MONTH_NUM']): r for r in self.bundle['climatology']}
        self.valid_grids = {tuple(grid) for grid in self.bundle['valid_grids']}

    def predict(self, lat, lon, month, rainfall, temperature, humidity, wind):
        if (lat, lon) not in self.valid_grids:
            raise ValueError('Location not in the training grid')
        ref = self.climatology.get((lat, lon, month))
        if ref is None or ref['std'] <= 0:
            raise ValueError('No valid climatology for this exact grid location and month')
        total = sum(rainfall)
        anomaly = (total - ref['mean']) / ref['std']
        row = [lat, lon, math.sin(2*math.pi*month/12), math.cos(2*math.pi*month/12), anomaly, total, rainfall[1], rainfall[2], temperature, humidity, wind]
        value = float(self.model.predict(pd.DataFrame([row], columns=self.bundle['features']))[0])
        return {'next_month_rainfall_anomaly': value, 'persistence_baseline': anomaly, 'research_only': True, 'target': self.bundle['metrics']['target']}


@lru_cache(maxsize=1)
def load_rainfall_research():
    return RainfallResearch()

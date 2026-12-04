"""12-month LSTM trained on observed regional rainfall anomalies."""
from functools import lru_cache
from pathlib import Path
import math
import numpy as np
import torch
from torch import nn
from .rainfall_research import load_rainfall_research

ART = Path(__file__).parent / 'artifacts'


class RainfallSequenceNetwork(nn.Module):
    def __init__(self, input_size=10, hidden_size=32):
        super().__init__()
        self.lstm = nn.LSTM(input_size, hidden_size, batch_first=True)
        self.head = nn.Linear(hidden_size, 1)

    def forward(self, sequence):
        return self.head(self.lstm(sequence)[0][:, -1]).squeeze(-1)


class RainfallSequenceResearch:
    def __init__(self):
        self.bundle = torch.load(ART / 'rainfall_sequence_research.pt', map_location='cpu', weights_only=True)
        self.model = RainfallSequenceNetwork(len(self.bundle['features']), self.bundle['hidden_size'])
        self.model.load_state_dict(self.bundle['state_dict'])
        self.model.eval()
        research = load_rainfall_research()
        self.climatology = research.climatology
        self.valid_grids = research.valid_grids

    def predict(self, lat, lon, rows):
        # Two extra months are needed to construct a three-month rolling total
        # for each of the twelve actual input timesteps.
        if (lat, lon) not in self.valid_grids:
            raise ValueError('Location not in the training grid')
        if len(rows) != 14:
            raise ValueError('Exactly 14 consecutive monthly observations are required')
        periods = [r['year'] * 12 + r['month'] for r in rows]
        if any(b-a != 1 for a,b in zip(periods, periods[1:])):
            raise ValueError('Observations must be consecutive and oldest first')
        matrix = []
        for i in range(2, 14):
            r = rows[i]; month = r['month']
            ref = self.climatology.get((lat,lon,month))
            if not ref or ref['std'] <= 0:
                raise ValueError('Unknown grid or invalid historical climatology')
            rain = sum(v['rainfall_mm'] for v in rows[i-2:i+1])
            anomaly = (rain-ref['mean'])/ref['std']
            matrix.append([lat,lon,math.sin(2*math.pi*month/12),math.cos(2*math.pi*month/12),anomaly,rain,r['rainfall_mm'],r['temperature_c'],r['humidity_pct'],r['wind_m_s']])
        x = (np.array(matrix)-np.array(self.bundle['mean']))/np.array(self.bundle['scale'])
        if not np.isfinite(x).all():
            raise ValueError('Invalid climate sequence')
        with torch.inference_mode():
            pred = float(self.model(torch.tensor(x, dtype=torch.float32).unsqueeze(0)).item())
        if not math.isfinite(pred):
            raise ValueError('Non-finite model output')
        return {'next_month_rainfall_anomaly':pred,'persistence_baseline':matrix[-1][4], 'target':'standardized 3-month rainfall anomaly, not SPEI', 'research_only':True}


@lru_cache(maxsize=1)
def load_rainfall_sequence():
    return RainfallSequenceResearch()

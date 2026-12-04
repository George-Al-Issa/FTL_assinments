"""Restricted inference for models trained from recovered Drive datasets."""
from functools import lru_cache
from pathlib import Path
import json
import math
import numpy as np
import torch
from torch import nn

ART = Path(__file__).parent / 'artifacts'
SPEI_COLUMNS = ['precip','pet','spei_03','spei_12','sin','cos']
YIELD_CROPS = ['Wheat','Barley','Olives','Tomatoes','Potatoes','Maize (corn)','Grapes','Cucumbers and gherkins','Watermelons','Other citrus fruit, n.e.c.']


class SPEINetwork(nn.Module):
    def __init__(self):
        super().__init__()
        self.lstm=nn.LSTM(6,16,batch_first=True)
        self.head=nn.Linear(16,4)

    def forward(self,x):
        return self.head(self.lstm(x)[0][:,-1])


@lru_cache(maxsize=1)
def yield_bundle():
    return json.loads((ART/'drive_yield.json').read_text())


@lru_cache(maxsize=1)
def yield_tree():
    from xgboost import XGBRegressor
    model=XGBRegressor();model.load_model(ART/'drive_yield.ubj');return model


def predict_national_yield(crop, year, previous_yields):
    b=yield_bundle()
    if year < 2025:raise ValueError('This deployment artifact was fitted through 2024; forecast year must be 2025 or later')
    if crop not in b['history']:raise ValueError('Unsupported crop')
    if previous_yields is None:
        try:previous_yields=[b['history'][crop][str(year-i)] for i in range(1,6)]
        except KeyError as e:raise ValueError('Five consecutive preceding years are required') from e
    x=np.asarray(previous_yields,dtype=float)
    if x.shape!=(5,) or not np.isfinite(x).all() or (x<=0).any():raise ValueError('Five positive finite yields, newest first, in tonnes per hectare are required')
    baseline=float(np.median(x)); method=b['winner']; features=np.r_[np.log(x/baseline),year-2000]
    if method=='median5':p=baseline
    elif method=='last_year':p=float(x[0])
    elif method=='ridge':
        m=b['linear'];p=baseline*float(np.exp(((features-np.array(m['mean']))/np.array(m['scale']))@np.array(m['coef'])+m['intercept']))
    else:p=baseline*float(np.exp(yield_tree().predict(features[None,:])[0]))
    if not math.isfinite(p):raise ValueError('Non-finite result')
    return {'crop':crop,'year':year,'tonnes_per_hectare':p,'method':method,'baseline_median':baseline,'baseline_last_year':float(x[0]),'scope':'national historical one-year-ahead estimate','validated_for_planning':False}


@lru_cache(maxsize=1)
def spei_bundle():
    from xgboost import XGBRegressor
    report=json.loads((ART/'drive_spei.json').read_text());b=torch.load(ART/'drive_spei.pt',map_location='cpu',weights_only=True)
    net=SPEINetwork();net.load_state_dict(b['state_dict']);net.eval();trees=[]
    for i in range(4):
        m=XGBRegressor();m.load_model(ART/f'drive_spei_{i}.ubj');trees.append(m)
    return report,b,net,trees


def predict_spei(lat,lon,rows):
    report,b,net,trees=spei_bundle()
    if [lat,lon] not in report['cells']:raise ValueError('Only the two validated Syrian grid cells are supported')
    if len(rows)!=12:raise ValueError('Twelve consecutive months required')
    periods=[r['year']*12+r['month'] for r in rows]
    if any(v-u!=1 for u,v in zip(periods,periods[1:])):raise ValueError('Months must be consecutive and oldest first')
    x=np.array([[r['precip'],r['pet'],r['spei_03'],r['spei_12'],math.sin(2*math.pi*r['month']/12),math.cos(2*math.pi*r['month']/12)] for r in rows],dtype=np.float32)
    if not np.isfinite(x).all() or (x[:,:2]<0).any():raise ValueError('Invalid climate inputs')
    with torch.inference_mode():p=net(torch.tensor((x-np.array(b['mean']))/np.array(b['scale']),dtype=torch.float32)[None,:,:]).numpy()[0]
    q=[m.predict(x.reshape(1,-1))[0] for m in trees];pers=np.tile(x[-1,2:4],2)
    candidates={'lstm':p,'xgboost':q,'persistence':pers,'climatology':np.zeros(4)}
    names=['spei03_1m','spei12_1m','spei03_3m','spei12_3m']
    predictions={n:float(candidates[report['winners'][n]][i]) for i,n in enumerate(names)}
    if not all(math.isfinite(v) for v in predictions.values()):raise ValueError('Non-finite model output')
    return {'predictions':predictions,'methods':report['winners'],'persistence_baseline':dict(zip(names,map(float,pers))),'research_only':True,'scope':'two sampled Syrian cells; not national hazard prediction'}

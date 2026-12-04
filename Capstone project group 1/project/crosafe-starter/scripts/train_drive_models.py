"""Reproducible, time-ordered benchmarks using recovered Drive observations."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error, mean_squared_error
from xgboost import XGBRegressor
import torch
from crosafe.model.drive_models import SPEINetwork, SPEI_COLUMNS, YIELD_CROPS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/training/drive'
ART = ROOT / 'crosafe/model/artifacts'
# Verified against the project's Syria ADM1 boundary; other valid land cell is outside Syria.
CELLS = [(35.775, 36.275), (35.775, 36.775)]


def scores(y, p):
    return {'mae': float(mean_absolute_error(y, p)), 'rmse': float(np.sqrt(mean_squared_error(y, p)))}


def tree():
    return XGBRegressor(n_estimators=100, max_depth=2, learning_rate=.05, n_jobs=2, random_state=42)


def yield_training():
    f = pd.read_csv(DATA / 'syria_faostat_extended.csv')
    f = f[(f.Element == 'Yield') & (f.Unit == 'kg/ha') & f.Item.isin(YIELD_CROPS)].dropna(subset=['Value'])
    f = f[f.Value > 0].copy()
    f['yield'] = f.Value / 1000
    rows = []
    histories = {}
    for crop, g in f.groupby('Item'):
        g = g.sort_values('Year')
        if g.Year.duplicated().any():
            raise ValueError(f'Duplicate year for {crop}')
        history = dict(zip(g.Year, g['yield']))
        histories[crop] = {str(k): float(v) for k,v in history.items()}
        for year, target in history.items():
            if all(year-i in history for i in range(1,6)):
                lag = [history[year-i] for i in range(1,6)]
                rows.append([crop,year,target,*lag])
    d = pd.DataFrame(rows, columns=['crop','year','target',*['lag'+str(i) for i in range(1,6)]])
    # Model relative yield to trailing median, balancing crop scales.
    lagcols = ['lag'+str(i) for i in range(1,6)]
    x = d[lagcols].to_numpy(); base = np.median(x,axis=1)
    features = np.column_stack([np.log(x/base[:,None]), d.year.to_numpy()-2000])
    y = np.log(d.target.to_numpy()/base)
    tr = d.year<=2014; va = d.year.between(2015,2019); te = d.year>=2020
    candidates = {'median5':None,'last_year':None,'ridge':make_pipeline(StandardScaler(),Ridge(alpha=10)), 'xgboost':tree()}
    def run(name, model, fit, test):
        if name=='median5': return base[test]
        if name=='last_year': return x[test,0]
        model.fit(features[fit],y[fit]); return base[test]*np.exp(model.predict(features[test]))
    def evaluate(mask,p):
        return {**scores(d.target[mask],p),'mean_absolute_log_error':float(np.mean(np.abs(np.log(p/d.target[mask].to_numpy()))))}
    val = {name:evaluate(va,run(name,m,tr,va)) for name,m in candidates.items()}
    winner=min(val,key=lambda k:val[k]['mean_absolute_log_error'])
    test={name:evaluate(te,run(name,m,tr|va,te)) for name,m in candidates.items()}
    report={'source':'FAOSTAT national historical yields','winner':winner,'validation':val,'test':test,'train_rows':int(tr.sum()),'validation_rows':int(va.sum()),'test_rows':int(te.sum()),'crops':sorted(histories),'scope':'national one-year-ahead, observed annual yield history; not a field forecast'}
    bundle={'winner':winner,'history':histories,'report':report}
    m=candidates[winner]
    if m is not None:
        m.fit(features,y)
        if winner=='ridge':
            scaler,reg=m.steps[0][1],m.steps[1][1]
            bundle['linear']={'mean':scaler.mean_.tolist(),'scale':scaler.scale_.tolist(),'coef':reg.coef_.tolist(),'intercept':float(reg.intercept_)}
        else: m.save_model(ART/'drive_yield.ubj')
    (ART/'drive_yield.json').write_text(json.dumps(bundle,indent=2))
    return report


def spei_training():
    d=pd.read_csv(DATA/'batch_000.csv',parse_dates=['time'])
    seq=[]; target=[]; dates=[]
    for lat,lon in CELLS:
        g=d[(d.lat==lat)&(d.lon==lon)].sort_values('time').set_index('time').asfreq('MS')
        g['sin']=np.sin(2*np.pi*g.index.month/12);g['cos']=np.cos(2*np.pi*g.index.month/12)
        a=g[SPEI_COLUMNS].to_numpy(); t=g[['spei_03','spei_12']].to_numpy()
        for i in range(11,len(g)-3):
            xx=a[i-11:i+1]; yy=t[[i+1,i+3]].reshape(-1)
            if np.isfinite(xx).all() and np.isfinite(yy).all():
                seq.append(xx);target.append(yy);dates.append(g.index[i+3])
    x=np.asarray(seq,dtype=np.float32); y=np.asarray(target,dtype=np.float32); years=pd.DatetimeIndex(dates).year
    tr=years<=2014;va=(years>=2015)&(years<=2019);te=years>=2020
    # Purge two boundary origins so no target in a later split leaks into an earlier one.
    months=pd.DatetimeIndex(dates).month
    va &= ~((years==2015)&(months<=2));te &= ~((years==2020)&(months<=2))
    torch.manual_seed(42); torch.set_num_threads(2)
    mean=x[tr].mean(axis=(0,1)); scale=x[tr].std(axis=(0,1));scale[scale==0]=1
    z=torch.tensor((x-mean)/scale); labels=torch.tensor(y)
    net=SPEINetwork(); opt=torch.optim.Adam(net.parameters(),lr=.005,weight_decay=.001)
    best=float('inf'); state=None
    for epoch in range(100):
        net.train()
        for idx in torch.randperm(int(tr.sum())).split(64):
            actual=np.flatnonzero(tr)[idx.numpy()];opt.zero_grad(); loss=torch.nn.functional.mse_loss(net(z[actual]),labels[actual]);loss.backward();opt.step()
        net.eval()
        with torch.no_grad(): loss=float(torch.nn.functional.l1_loss(net(z[va]),labels[va]))
        if loss<best: best=loss;state={k:v.detach().clone() for k,v in net.state_dict().items()}
    net.load_state_dict(state);net.eval()
    with torch.no_grad(): p=net(z).numpy()
    flat=x.reshape(len(x),-1); models=[tree() for _ in range(4)]
    for j,m in enumerate(models):m.fit(flat[tr],y[tr,j])
    q=np.column_stack([m.predict(flat) for m in models]); persistence=np.tile(x[:,-1,2:4],(1,2))
    preds={'lstm':p,'xgboost':q,'persistence':persistence,'climatology':np.zeros_like(y)}
    names=['spei03_1m','spei12_1m','spei03_3m','spei12_3m']
    def evaluate(mask):return {k:{name:scores(y[mask,j],v[mask,j]) for j,name in enumerate(names)} for k,v in preds.items()}
    val=evaluate(va);test=evaluate(te)
    winners={name:min(val,key=lambda k:val[k][name]['mae']) for name in names}
    report={'validation':val,'test':test,'winners':winners,'cells':CELLS,'train_rows':int(tr.sum()),'validation_rows':int(va.sum()),'test_rows':int(te.sum()),'scope':'two in-country cells only; research, not national alerts','features':SPEI_COLUMNS}
    torch.save({'state_dict':state,'mean':mean.tolist(),'scale':scale.tolist()},ART/'drive_spei.pt')
    for j,m in enumerate(models):m.save_model(ART/f'drive_spei_{j}.ubj')
    (ART/'drive_spei.json').write_text(json.dumps(report,indent=2))
    return report


if __name__=='__main__':
    report={'yield':yield_training(),'spei':spei_training()}
    (ROOT/'DRIVE_MODEL_EVALUATION.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))

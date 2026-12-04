"""Chronological benchmarks. Never train on the constant-rainfall SPEI labels."""
from pathlib import Path
import json
import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from xgboost import XGBRegressor
from crosafe.model.drought_model import load_nasa_power_data
from scripts.train_crop_yield_model import CROPS, CLIMATE

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / 'crosafe/model/artifacts'
DATA = ROOT / 'data/training'


def metrics(y, p):
    return {'mae': float(mean_absolute_error(y,p)), 'rmse': float(np.sqrt(mean_squared_error(y,p))), 'r2': float(r2_score(y,p))}


def xgb():
    return XGBRegressor(n_estimators=150,max_depth=2,learning_rate=.04,subsample=.85,colsample_bytree=.85,n_jobs=2,random_state=42)


def yield_benchmark(regional):
    # Original seven-feature interface, with complete daily years only.
    raw = pd.read_csv(next(DATA.glob('NASA*')), skiprows=15).replace(-999,np.nan)
    raw = raw.dropna()
    count = raw.groupby('YEAR').DOY.nunique()
    full = count[count >= 365].index
    raw = raw[raw.YEAR.isin(full)]
    from scripts.train_crop_yield_model import load_nasa
    climate = load_nasa(next(DATA.glob('NASA*')))
    climate = climate[climate.Year.isin(full)]
    f = pd.read_csv(next(DATA.glob('FAO*')))
    f = f[(f.Element=='Yield') & (f.Unit=='kg/ha') & f.Item.isin(CROPS)].dropna(subset=['Value']).copy()
    f['target'] = f.Value/1000
    data = f.merge(climate,on='Year').sort_values(['Item','Year'])
    crops = sorted(data.Item.unique())
    cols = [f'Crop_{c}' for c in crops]+CLIMATE
    for c in crops: data[f'Crop_{c}'] = (data.Item==c).astype(int)
    # Fixed validation then untouched final test; compare on log scale to balance crop scales.
    train=data[data.Year<=2015]; val=data[data.Year.between(2016,2019)]; test=data[data.Year>=2020]
    models={'ridge':make_pipeline(StandardScaler(),Ridge(alpha=10)), 'xgboost':xgb()}
    def fit(model,d): model.fit(d[cols],np.log1p(d.target)); return model
    def pred(model,d): return np.maximum(0,np.expm1(model.predict(d[cols])))
    def baseline(a,b): return b.Item.map(a.groupby('Item').target.median()).to_numpy()
    scores={k:metrics(val.target,pred(fit(m,train),val)) for k,m in models.items()}
    scores['median']=metrics(val.target,baseline(train,val))
    chosen=min(models,key=lambda k:scores[k]['mae'])
    validation_winner=min(scores,key=lambda k:scores[k]['mae'])
    dev=data[data.Year<=2019]; model=fit(models[chosen],dev)
    final=metrics(test.target,pred(model,test)); base=metrics(test.target,baseline(dev,test))
    bundle={'model':model,'feature_columns':cols,'crops':crops,'climate_features':CLIMATE,'metrics':final,'trained_years':[int(dev.Year.min()),int(dev.Year.max())],'test_years':[int(test.Year.min()),int(test.Year.max())],'log_target':True,'source':'single-site climate / national yield research estimate','validated_for_planning':False,'baseline_metrics':base,'validation_winner':validation_winner,'crop_medians':dev.groupby('Item').target.median().to_dict()}
    # Export portable numerical coefficients, avoiding cross-version sklearn pickle.
    if chosen == 'ridge':
        scaler, estimator = model.steps[0][1], model.steps[1][1]
        bundle.pop('model')
        bundle['linear'] = {'coef':estimator.coef_.tolist(),'intercept':float(estimator.intercept_),'mean':scaler.mean_.tolist(),'scale':scaler.scale_.tolist()}
        (ART/'crop_yield_research.json').write_text(json.dumps(bundle,indent=2))
    else:
        model.save_model(ART/'crop_yield_research.ubj')
        bundle.pop('model'); bundle['xgb_file']='crop_yield_research.ubj'
        (ART/'crop_yield_research.json').write_text(json.dumps(bundle,indent=2))
    # Additional regional data: complete overlapping sites, aggregated annual rainfall and climate.
    r=regional.dropna(subset=['T2M','RH2M','WS2M','T2M_MAX','T2M_MIN']).copy()
    annual=r.groupby(['YEAR','LAT','LON']).agg(rain=('PRECTOTCORR_SUM','sum'),temp=('T2M','mean'),humidity=('RH2M','mean'),wind=('WS2M','mean'),hot=('T2M_MAX','mean'),cold=('T2M_MIN','mean')).reset_index().groupby('YEAR').mean(numeric_only=True).reset_index().rename(columns={'YEAR':'Year'})
    d=f.merge(annual,on='Year'); rc=['rain','temp','humidity','wind','hot','cold']
    for c in crops:d[f'Crop_{c}']=(d.Item==c).astype(int)
    features=[f'Crop_{c}' for c in crops]+rc
    a=d[d.Year<=2019]; b=d[d.Year>=2020]; m=make_pipeline(StandardScaler(),Ridge(alpha=10));m.fit(a[features],np.log1p(a.target));p=np.maximum(0,np.expm1(m.predict(b[features])))
    per_crop = {}
    evaluated = test.assign(prediction=pred(model,test), baseline=baseline(dev,test))
    for crop, group in evaluated.groupby('Item'):
        per_crop[crop] = {'mae':float(mean_absolute_error(group.target,group.prediction)), 'median_mae':float(mean_absolute_error(group.target,group.baseline)), 'n':len(group)}
    return {'per_crop_test':per_crop,'rows':len(data),'crops':crops,'validation':scores,'selected_candidate':chosen,'validation_winner':validation_winner,'test':final,'test_median':base,'regional_ridge_test':metrics(b.target,p),'regional_test_years':[2020,2024], 'regional_sites':int(r[['LAT','LON']].drop_duplicates().shape[0]),'warning':'Different test year coverage; national targets, no field validation.'}


def drought_benchmark(regional):
    d=regional.sort_values(['LAT','LON','DATE']).copy(); g=d.groupby(['LAT','LON'])
    d['rain3']=g.PRECTOTCORR_SUM.transform(lambda s:s.rolling(3,min_periods=3).sum())
    # Fixed historical climatology, not SPEI; no future information in normalization.
    ref=d[d.YEAR<=2015].groupby(['LAT','LON','MONTH_NUM']).rain3.agg(['mean','std']).reset_index()
    d=d.merge(ref,on=['LAT','LON','MONTH_NUM']).sort_values(['LAT','LON','DATE']);d['anomaly']=(d.rain3-d['mean'])/d['std'].replace(0,np.nan)
    g=d.groupby(['LAT','LON']);d['target']=g.anomaly.shift(-1);d['target_date']=g.DATE.shift(-1)
    d['rain_lag']=g.PRECTOTCORR_SUM.shift(1)
    d['sin']=np.sin(2*np.pi*d.MONTH_NUM/12);d['cos']=np.cos(2*np.pi*d.MONTH_NUM/12)
    cols=['LAT','LON','sin','cos','anomaly','rain3','rain_lag','PRECTOTCORR_SUM','T2M','RH2M','WS2M']
    d=d.dropna(subset=cols+['target']); a=d[d.target_date.dt.year<=2019]; b=d[d.target_date.dt.year>=2020]
    model=xgb();model.fit(a[cols],a.target);p=model.predict(b[cols]);out={'xgboost':metrics(b.target,p),'persistence':metrics(b.target,b.anomaly),'climatology':metrics(b.target,np.zeros(len(b))),'train_rows':len(a),'test_rows':len(b),'target':'next-month standardized 3-month rainfall anomaly (not SPI or SPEI)','test_years':[2020,2025]}
    model.save_model(ART/'rainfall_anomaly_research.ubj')
    (ART/'rainfall_anomaly_research.json').write_text(json.dumps({'features':cols,'climatology':ref.to_dict(orient='records'),'valid_grids':a[['LAT','LON']].drop_duplicates().values.tolist(),'metrics':out},indent=2))
    return out


def main():
    regional=load_nasa_power_data(ROOT/'crosafe/data/Nasa_power')
    report={'yield':yield_benchmark(regional),'drought':drought_benchmark(regional)}
    (ROOT/'MODEL_BENCHMARKS.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))

if __name__=='__main__':main()

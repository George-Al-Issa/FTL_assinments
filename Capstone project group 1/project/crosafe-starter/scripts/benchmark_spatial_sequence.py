"""Train an independent LSTM on observed rainfall anomalies, NOT the invalid SPEI labels."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset
from sklearn.preprocessing import StandardScaler
from scripts.benchmark_models import ROOT, ART, metrics, xgb
from crosafe.model.drought_model import load_nasa_power_data


def main():
    torch.manual_seed(42)
    torch.set_num_threads(2)
    d=load_nasa_power_data(ROOT/'crosafe/data/Nasa_power').sort_values(['LAT','LON','DATE'])
    d['rain3']=d.groupby(['LAT','LON']).PRECTOTCORR_SUM.transform(lambda s:s.rolling(3).sum())
    ref=d[d.YEAR<=2015].groupby(['LAT','LON','MONTH_NUM']).rain3.agg(['mean','std']).reset_index()
    d=d.merge(ref,on=['LAT','LON','MONTH_NUM']).sort_values(['LAT','LON','DATE'])
    d['anomaly']=(d.rain3-d['mean'])/d['std'].replace(0,np.nan)
    d['sin']=np.sin(2*np.pi*d.MONTH_NUM/12);d['cos']=np.cos(2*np.pi*d.MONTH_NUM/12)
    cols=['LAT','LON','sin','cos','anomaly','rain3','PRECTOTCORR_SUM','T2M','RH2M','WS2M']
    x,y,years=[],[],[]
    for _,g in d.groupby(['LAT','LON']):
        g=g.sort_values('DATE');v=g[cols].to_numpy();target=g.anomaly.to_numpy();yr=g.YEAR.to_numpy()
        for i in range(12,len(g)):
            if np.isfinite(v[i-12:i]).all() and np.isfinite(target[i]):
                x.append(v[i-12:i]);y.append(target[i]);years.append(yr[i])
    x=np.array(x,dtype=np.float32);y=np.array(y,dtype=np.float32);years=np.array(years)
    train=years<=2015;val=(years>=2016)&(years<=2019);test=years>=2020
    scaler=StandardScaler().fit(x[train].reshape(-1,len(cols)))
    z=scaler.transform(x.reshape(-1,len(cols))).reshape(x.shape).astype(np.float32)
    class Network(nn.Module):
        def __init__(self):
            super().__init__();self.lstm=nn.LSTM(len(cols),32,batch_first=True);self.head=nn.Linear(32,1)
        def forward(self,v):return self.head(self.lstm(v)[0][:,-1]).squeeze(-1)
    net=Network();opt=torch.optim.AdamW(net.parameters(),lr=.002);loss=nn.SmoothL1Loss();loader=DataLoader(TensorDataset(torch.from_numpy(z[train]),torch.from_numpy(y[train])),batch_size=256,shuffle=True)
    best=float('inf');state=None;epoch_best=0
    for epoch in range(20):
        net.train()
        for a,b in loader:
            opt.zero_grad();l=loss(net(a),b);l.backward();opt.step()
        net.eval()
        with torch.no_grad():p=net(torch.from_numpy(z[val])).numpy()
        score=float(np.mean(np.abs(y[val]-p)))
        if score<best:best=score;state={k:v.detach().clone() for k,v in net.state_dict().items()};epoch_best=epoch+1
    net.load_state_dict(state);net.eval()
    with torch.no_grad():p=net(torch.from_numpy(z[test])).numpy()
    # Same fit/test years and identical test rows for the tabular comparator.
    a=x[:,-1,:];a=np.column_stack([a,x[:,-2,6]])
    model=xgb();model.fit(a[train],y[train]);xp=model.predict(a[test]);xv=model.predict(a[val]);
    report={'target':'next-month standardized 3-month rainfall anomaly, not SPEI','train_years':[2001,2015],'validation_years':[2016,2019],'test_years':[2020,2025],'test_rows':int(test.sum()),'best_epoch':epoch_best,'validation_mae':{'lstm':best,'xgboost':float(np.mean(np.abs(y[val]-xv))),'persistence':float(np.mean(np.abs(y[val]-x[val,-1,4])))},'test':{'lstm':metrics(y[test],p),'xgboost':metrics(y[test],xp),'persistence':metrics(y[test],x[test,-1,4])}}
    torch.save({'state_dict':state,'features':cols,'mean':scaler.mean_.tolist(),'scale':scaler.scale_.tolist(),'sequence_length':12,'hidden_size':32},ART/'rainfall_sequence_research.pt')
    (ROOT/'SEQUENCE_BENCHMARK.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))

if __name__=='__main__':main()

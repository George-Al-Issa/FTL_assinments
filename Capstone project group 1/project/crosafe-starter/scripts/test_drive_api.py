"""HTTP smoke tests for the two added research endpoints."""
from fastapi import FastAPI
from fastapi.testclient import TestClient
from crosafe.accounts import Account
from crosafe.model_api import router
from pathlib import Path
import pandas as pd


def main():
    app=FastAPI();app.include_router(router)
    app.state.accounts={'admin-test':Account('admin-test','admin','test-only'),'farmer-test':Account('farmer-test','customer','test-only')}
    client=TestClient(app);auth=('admin-test','test-only')
    payload={'crop':'Wheat','year':2025}
    path='/v1/models/national-yield/predict'
    assert client.post(path,json=payload).status_code==401
    assert client.post(path,json=payload,auth=('farmer-test','test-only')).status_code==403
    r=client.post(path,json=payload,auth=auth);assert r.status_code==200,r.text
    assert not r.json()['validated_for_planning']
    assert client.post(path,json={**payload,'year':2024},auth=auth).status_code==422
    d=pd.read_csv(Path(__file__).resolve().parents[1]/'data/training/drive/batch_000.csv',parse_dates=['time'])
    g=d[(d.lat==35.775)&(d.lon==36.275)].dropna().sort_values('time').tail(12)
    rows=[dict(year=r.time.year,month=r.time.month,precip=r.precip,pet=r.pet,spei_03=r.spei_03,spei_12=r.spei_12) for r in g.itertuples()]
    path='/v1/models/verified-spei/predict';payload={'lat':35.775,'lon':36.275,'rows':rows}
    r=client.post(path,json=payload,auth=auth);assert r.status_code==200,r.text
    assert r.json()['research_only']
    assert client.post(path,json={**payload,'lat':0},auth=auth).status_code==422
    print('New HTTP endpoints: authentication, inference, and validation passed')

if __name__=='__main__':main()

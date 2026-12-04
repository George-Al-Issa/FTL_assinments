"""Database-free HTTP smoke tests with actual HTTP Basic role enforcement."""
from datetime import date, timedelta
from fastapi.testclient import TestClient
from fastapi import FastAPI
from crosafe.model_api import router
app = FastAPI()
app.include_router(router)
from crosafe.accounts import Account
from crosafe.model.crop_yield import CLIMATE_FEATURES
from crosafe.model.drought_model import load_nasa_power_data
from scripts.benchmark_models import ROOT


def main():
    app.state.accounts = {'test-admin': Account('test-admin','admin','test-only'), 'test-customer': Account('test-customer','customer','test-only')}
    client=TestClient(app)
    auth=('test-admin','test-only')
    assert client.get('/v1/models/status').status_code==401
    assert client.get('/v1/models/status',auth=('test-customer','test-only')).status_code==403
    response=client.get('/v1/models/status',auth=auth);assert response.status_code==200,response.text
    state=response.json();print('status', {k:v.get('ready') for k,v in state.items()})
    for key in ['crop_yield','rainfall_sequence_research','rainfall_anomaly_research','firewatch','existing_drought_xgboost']:
        assert state[key]['ready'],state[key]
    assert not state['spatial_lstm']['ready']
    def post(path,data,expected=200):
        r=client.post('/v1/models/'+path,json=data,auth=auth);assert r.status_code==expected,r.text
        print(path,r.status_code);return r.json()
    climate=dict(zip(CLIMATE_FEATURES,[400,17,25,10,60,.5,15]))
    y=post('crop-yield/predict',{'crop':'Wheat','area_ha':2,'climate':climate});assert y['projected_tonnes']==2*y['tonnes_per_hectare'] and not y['validated_for_planning']
    post('crop-yield/predict',{'crop':'Other citrus fruit, n.e.c.','climate':climate},422)
    post('rainfall-anomaly/predict',{'lat':33,'lon':36.25,'month':3,'rainfall_mm_oldest_to_latest':[30,40,50],'temperature_c':15,'humidity_pct':60,'wind_m_s':3})
    history=load_nasa_power_data(ROOT/'crosafe/data/Nasa_power');history=history[(history.LAT==33)&(history.LON==36.25)].sort_values('DATE').tail(14)
    rows=[dict(year=int(r.YEAR),month=int(r.MONTH_NUM),rainfall_mm=r.PRECTOTCORR_SUM,temperature_c=r.T2M,humidity_pct=r.RH2M,wind_m_s=r.WS2M) for r in history.itertuples()]
    post('rainfall-sequence/predict',{'lat':33,'lon':36.25,'rows':rows});rows[1]['month']=rows[0]['month'];post('rainfall-sequence/predict',{'lat':33,'lon':36.25,'rows':rows},422)
    weather=[{'cell':'35.0_36.250','date':str(date(2025,5,1)+timedelta(days=i)), 'lat':35,'lon':36.25,'t2m_max':30,'rh2m':35,'ws2m':3,'prectotcorr':0,'dry_days':i+1,'rh2m_3d':35,'t2m_max_3d':30,'rain_7d':0} for i in range(35)]
    post('firewatch/predict',{'rows':weather});post('firewatch/predict',{'variant':'loc','rows':weather});weather[0]['cell']='unknown';post('firewatch/predict',{'variant':'loc','rows':weather},422)
    post('spatial-drought/predict-standardized',{'sequence':[[0]*6]*12})
    print('All HTTP model tests passed')

if __name__=='__main__':main()

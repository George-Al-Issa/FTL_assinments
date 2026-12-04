"""Exercise actual exported artifacts; no database required."""
import math
from pathlib import Path
import pandas as pd
from crosafe.model.drive_models import predict_national_yield, predict_spei

ROOT=Path(__file__).resolve().parents[1]

def main():
    for crop in ['Wheat','Barley','Tomatoes']:
        result=predict_national_yield(crop,2025,None)
        assert math.isfinite(result['tonnes_per_hectare']) and not result['validated_for_planning']
        print(result)
    d=pd.read_csv(ROOT/'data/training/drive/batch_000.csv',parse_dates=['time'])
    for lat,lon in [(35.775,36.275),(35.775,36.775)]:
        g=d[(d.lat==lat)&(d.lon==lon)].dropna().sort_values('time').tail(12)
        rows=[dict(year=r.time.year,month=r.time.month,precip=r.precip,pet=r.pet,spei_03=r.spei_03,spei_12=r.spei_12) for r in g.itertuples()]
        result=predict_spei(lat,lon,rows)
        assert all(math.isfinite(v) for v in result['predictions'].values())
        print(result)
        try:predict_spei(0,0,rows)
        except ValueError:pass
        else:raise AssertionError('Invalid grid accepted')
    print('Drive artifact inference checks passed')

if __name__=='__main__':main()

import json, os
from pathlib import Path
import joblib
import pandas as pd
import requests
from fastapi import HTTPException
from datetime import datetime, timezone
from sqlalchemy import func, select
from dotenv import load_dotenv
from .database import SessionLocal
from .models import MandiRecord
from .price_features import request_features

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data'
ART=ROOT/'ml'/'artifacts'
load_dotenv(ROOT/'.env')

def market_frame():
    path=DATA/'processed'/'market_prices.csv'
    if not path.exists():
        raise HTTPException(503,'Market history has not been imported and processed yet.')
    return pd.read_csv(path,parse_dates=['arrival_date'])

def live_market_frame(limit=100):
    """Return verified live data when available, otherwise the last persisted real feed."""
    key=os.getenv('DATA_GOV_API_KEY')
    url=os.getenv('LIVE_MARKET_API_URL','https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070')
    last_error=None
    try:
        if not key: raise RuntimeError('DATA_GOV_API_KEY is not configured.')
        with requests.Session() as session:
          response=session.get(
            url,
            params={'api-key':key,'format':'json','limit':min(max(int(limit),1),100)},
            headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'},
            timeout=min(2.5,max(0.5,float(os.getenv('LIVE_MARKET_TIMEOUT_SEC','2.5')))),
          )
          response.raise_for_status()
          records=response.json().get('records',[])
        frame=_normalize_mandi_records(records)
        if not frame.empty:
            sync_timestamp=save_mandi_records(frame)
            frame.attrs['source']='live'
            frame.attrs['sync_timestamp']=sync_timestamp
            return frame
        last_error='The live AGMARKNET request returned no records.'
    except (requests.RequestException,ValueError,RuntimeError,TypeError,AttributeError) as exc:
        last_error=type(exc).__name__
    frame,cached_at=read_cached_mandi_records()
    if not frame.empty:
        frame.attrs['source']='cached_real'
        frame.attrs['sync_timestamp']=cached_at
        return frame
    raise HTTPException(503,f'No verified mandi records are cached and the live data.gov.in feed could not be read: {last_error}')

def _normalize_mandi_records(records):
    if not records: return pd.DataFrame(columns=['commodity','variety','state','district','market','arrival_date','min_price','max_price','modal_price'])
    frame=pd.DataFrame(records).rename(columns=lambda c:c.strip().lower().replace(' ','_'))
    required={'commodity','state','district','market','arrival_date','min_price','max_price','modal_price'}
    if not required.issubset(frame.columns): raise ValueError('The data.gov.in response does not contain expected AGMARKNET fields.')
    if 'variety' not in frame: frame['variety']=None
    if 'lat' not in frame and 'latitude' in frame: frame['lat']=frame['latitude']
    if 'lon' not in frame and 'longitude' in frame: frame['lon']=frame['longitude']
    for col in ('min_price','max_price','modal_price'): frame[col]=pd.to_numeric(frame[col],errors='coerce')
    for col in ('lat','lon'):
        if col not in frame: frame[col]=None
        frame[col]=pd.to_numeric(frame[col],errors='coerce')
    invalid_coords=frame['lat'].notna()&((frame['lat'] < -90)|(frame['lat'] > 90)) | frame['lon'].notna()&((frame['lon'] < -180)|(frame['lon'] > 180))
    frame.loc[invalid_coords,['lat','lon']]=None
    frame=frame.dropna(subset=['commodity','state','district','market','arrival_date','modal_price'])
    for col in ('commodity','state','district','market','arrival_date'):
        frame[col]=frame[col].fillna('').astype(str).str.strip()
    # AGMARKNET/database imports can mix ISO and DD/MM/YYYY strings in the same
    # batch. Pandas' single-format inference silently drops the later format.
    frame['arrival_date']=pd.to_datetime(frame['arrival_date'],errors='coerce',format='mixed',dayfirst=True).dt.strftime('%Y-%m-%d')
    frame=frame.dropna(subset=['arrival_date'])
    frame=frame[(frame['modal_price']>0)&(frame['modal_price']<1_000_000)]
    frame=frame.drop_duplicates(subset=['commodity','variety','state','district','market','arrival_date'],keep='last')
    frame['variety']=frame['variety'].fillna('').astype(str).str.strip()
    return frame

def save_mandi_records(frame, coordinates=None, touch_updated_at=True):
    db=SessionLocal(); now=datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        coordinate_rows=db.execute(select(MandiRecord.state,MandiRecord.district,MandiRecord.lat,MandiRecord.lon).where(MandiRecord.lat.is_not(None),MandiRecord.lon.is_not(None))).all()
        district_coordinates={}
        for state_name,district_name,latitude,longitude in coordinate_rows:
            district_coordinates.setdefault((str(state_name).casefold(),str(district_name).casefold()),(float(latitude),float(longitude)))
        for row in frame.to_dict('records'):
            variety = row.get('variety') or ''
            coord=(coordinates or {}).get(', '.join((str(row.get('market','')),str(row.get('district','')),str(row.get('state','')))))
            existing=db.scalar(select(MandiRecord).where(MandiRecord.commodity==row['commodity'],MandiRecord.variety==variety,MandiRecord.state==row['state'],MandiRecord.district==row['district'],MandiRecord.market==row['market'],MandiRecord.arrival_date==row['arrival_date']))
            supplied_lat=row.get('lat'); supplied_lon=row.get('lon')
            supplied=(float(supplied_lat),float(supplied_lon)) if pd.notna(supplied_lat) and pd.notna(supplied_lon) else None
            district_point=district_coordinates.get((str(row['state']).casefold(),str(row['district']).casefold()))
            resolved=coord or supplied or ((existing.lat,existing.lon) if existing and existing.lat is not None and existing.lon is not None else None) or district_point
            values=dict(commodity=row['commodity'],variety=variety,state=row['state'],district=row['district'],market=row['market'],min_price=None if pd.isna(row.get('min_price')) else float(row['min_price']),max_price=None if pd.isna(row.get('max_price')) else float(row['max_price']),modal_price=float(row['modal_price']),arrival_date=row['arrival_date'],lat=resolved[0] if resolved else None,lon=resolved[1] if resolved else None)
            if touch_updated_at: values['updated_at']=now
            if existing:
                for key,value in values.items(): setattr(existing,key,value)
            else: db.add(MandiRecord(**values))
        db.commit()
        return now.isoformat()
    except Exception:
        db.rollback(); raise
    finally: db.close()

def read_cached_mandi_records(states=None):
    db=SessionLocal()
    try:
        statement=select(MandiRecord)
        if states:
            statement=statement.where(func.lower(MandiRecord.state).in_([str(state).casefold() for state in states]))
        rows=db.scalars(statement.order_by(MandiRecord.arrival_date.desc())).all()
        if not rows: return pd.DataFrame(columns=['commodity','variety','state','district','market','min_price','max_price','modal_price','arrival_date','lat','lon']),None
        latest=max(row.updated_at for row in rows)
        return pd.DataFrame([{'commodity':r.commodity,'variety':r.variety,'state':r.state,'district':r.district,'market':r.market,'min_price':r.min_price,'max_price':r.max_price,'modal_price':r.modal_price,'arrival_date':r.arrival_date,'lat':r.lat,'lon':r.lon} for r in rows]),latest.replace(tzinfo=timezone.utc).isoformat()
    finally: db.close()

def cached_market_frame(states=None):
    frame,sync_timestamp=read_cached_mandi_records(states)
    frame.attrs['source']='cached_real' if not frame.empty else None
    frame.attrs['sync_timestamp']=sync_timestamp
    return frame

def predict_price(payload):
    path=ART/'price_model.joblib'; meta=ART/'price_metrics.json'
    if not path.exists(): raise HTTPException(503,'Price model is not trained yet.')
    model=joblib.load(path); frame=market_frame(); date=pd.Timestamp(payload.prediction_date)
    row=request_features(frame,payload,date)
    if row is None: raise HTTPException(422,'There is not enough prior verified price history for this crop and market.')
    try: value=float(model.predict(pd.DataFrame([row]))[0])
    except Exception as exc: raise HTTPException(422,'The model cannot process these prediction inputs.') from exc
    ref=frame[(frame.commodity.str.casefold()==payload.commodity.casefold()) & (frame.state.str.casefold()==payload.state.casefold()) & (pd.to_datetime(frame.arrival_date,errors='coerce')<=date)]
    reference=float(ref.sort_values('arrival_date').modal_price.iloc[-1]) if len(ref) else None
    metrics=json.loads(meta.read_text(encoding='utf-8')) if meta.exists() else {}
    mae=metrics.get('mae')
    interval=[round(max(0,value-float(mae)),2),round(value+float(mae),2)] if isinstance(mae,(int,float)) and mae>=0 else None
    return {'predicted_price':round(value,2),'prediction_date':payload.prediction_date,'commodity':payload.commodity,'state':payload.state,'district':payload.district,'market':payload.market,'unit':'₹/quintal','reference_price':reference,'range':interval,'metrics':metrics,'evaluation_status':'evaluated' if metrics else 'metrics_unavailable','disclaimer':'Forecast based on imported historical records; not a live quote or guarantee.'}

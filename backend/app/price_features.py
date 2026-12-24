"""Leakage-safe historical feature preparation for mandi price forecasts."""

from __future__ import annotations

import pandas as pd

GROUP_COLUMNS = ['commodity', 'state', 'district', 'market', 'variety']
MODEL_FEATURES = GROUP_COLUMNS + ['year', 'month', 'dayofyear', 'modal_lag_1', 'modal_mean_3', 'min_lag_1', 'max_lag_1']


def prepare_training_frame(frame: pd.DataFrame) -> pd.DataFrame:
    data=frame.copy()
    for name in GROUP_COLUMNS:
        if name not in data: data[name]='Unknown'
        data[name]=data[name].fillna('Unknown').astype(str).str.strip().replace('', 'Unknown')
    data['arrival_date']=pd.to_datetime(data['arrival_date'],errors='coerce',format='mixed',dayfirst=True)
    for name in ('modal_price','min_price','max_price'):
        if name not in data: data[name]=pd.NA
        data[name]=pd.to_numeric(data[name],errors='coerce')
    data=data.dropna(subset=['arrival_date','modal_price'])
    data=data[(data.modal_price>0)&(data.modal_price<1_000_000)]
    data=data.sort_values(['arrival_date',*GROUP_COLUMNS]).drop_duplicates(['arrival_date',*GROUP_COLUMNS],keep='last')
    grouped=data.groupby(GROUP_COLUMNS,sort=False,dropna=False)
    data['modal_lag_1']=grouped['modal_price'].shift(1)
    data['modal_mean_3']=grouped['modal_price'].transform(lambda series: series.shift(1).rolling(3,min_periods=1).mean())
    data['min_lag_1']=grouped['min_price'].shift(1)
    data['max_lag_1']=grouped['max_price'].shift(1)
    data['year']=data.arrival_date.dt.year;data['month']=data.arrival_date.dt.month;data['dayofyear']=data.arrival_date.dt.dayofyear
    return data


def request_features(frame: pd.DataFrame, payload, prediction_date: pd.Timestamp) -> dict | None:
    data=frame.copy()
    if data.empty: return None
    for field in GROUP_COLUMNS:
        value=getattr(payload,field,None) or 'Unknown'
        if field not in {'commodity','state'} and not getattr(payload,field,None): continue
        matched=data[field].fillna('Unknown').astype(str).str.strip().str.casefold()==str(value).strip().casefold()
        data=data[matched]
    data=data[pd.to_datetime(data['arrival_date'],errors='coerce',format='mixed',dayfirst=True)<=prediction_date]
    if data.empty: return None
    data=data.sort_values('arrival_date')
    modal=pd.to_numeric(data.modal_price,errors='coerce').dropna()
    mins=pd.to_numeric(data.min_price,errors='coerce').dropna() if 'min_price' in data else pd.Series(dtype=float)
    maxs=pd.to_numeric(data.max_price,errors='coerce').dropna() if 'max_price' in data else pd.Series(dtype=float)
    if modal.empty: return None
    return {'commodity':payload.commodity,'state':payload.state,'district':payload.district or 'Unknown','market':payload.market or 'Unknown','variety':payload.variety or 'Unknown','year':prediction_date.year,'month':prediction_date.month,'dayofyear':prediction_date.dayofyear,'modal_lag_1':float(modal.iloc[-1]),'modal_mean_3':float(modal.tail(3).mean()),'min_lag_1':float(mins.iloc[-1]) if not mins.empty else float(modal.iloc[-1]),'max_lag_1':float(maxs.iloc[-1]) if not maxs.empty else float(modal.iloc[-1])}

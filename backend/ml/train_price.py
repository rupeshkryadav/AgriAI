import json
from pathlib import Path
import pandas as pd, joblib
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.price_features import MODEL_FEATURES, prepare_training_frame
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.ensemble import RandomForestRegressor
from sklearn.dummy import DummyRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
ROOT=Path(__file__).resolve().parents[1]; source=ROOT/'data'/'processed'/'market_prices.csv'
if not source.is_file(): raise SystemExit(f'Official historical data not found at {source}. No model was trained.')
df=prepare_training_frame(pd.read_csv(source))
df=df.dropna(subset=['modal_lag_1','modal_mean_3']).sort_values('arrival_date')
if df['arrival_date'].nunique()<3: raise SystemExit('Need at least three distinct dates with prior market history to evaluate chronologically.')
dates=sorted(df.arrival_date.unique());cutoff=dates[max(1,min(len(dates)-1,int(len(dates)*.8)))]
tr=df[df.arrival_date<cutoff];te=df[df.arrival_date>=cutoff]
if len(tr)<2 or len(te)<2: raise SystemExit('Need at least two training and two held-out observations across the chronological split.')
features=MODEL_FEATURES
cat=['commodity','state','district','market','variety'];numeric=[name for name in features if name not in cat]
pre=ColumnTransformer([('cats',OneHotEncoder(handle_unknown='ignore'),cat),('numeric',SimpleImputer(strategy='median'),numeric)])
baseline=Pipeline([('pre',pre),('model',DummyRegressor(strategy='median'))]);baseline.fit(tr[features],tr.modal_price)
model=Pipeline([('pre',pre),('model',RandomForestRegressor(n_estimators=200,min_samples_leaf=2,n_jobs=-1,random_state=42))]); model.fit(tr[features],tr.modal_price);pred=model.predict(te[features])
base_pred=baseline.predict(te[features])
metrics={'mae':round(float(mean_absolute_error(te.modal_price,pred)),2),'rmse':round(float(mean_squared_error(te.modal_price,pred)**.5),2),'r2':round(float(r2_score(te.modal_price,pred)),4) if len(te)>1 else None,'baseline_mae':round(float(mean_absolute_error(te.modal_price,base_pred)),2),'baseline_rmse':round(float(mean_squared_error(te.modal_price,base_pred)**.5),2),'model':'RandomForestRegressor','test_rows':len(te),'split':'chronological by distinct arrival date; approximately 80/20','training_start':tr.arrival_date.min().strftime('%Y-%m-%d'),'training_end':tr.arrival_date.max().strftime('%Y-%m-%d'),'test_start':te.arrival_date.min().strftime('%Y-%m-%d'),'test_end':te.arrival_date.max().strftime('%Y-%m-%d'),'features':features}
art=ROOT/'ml'/'artifacts';art.mkdir(exist_ok=True);joblib.dump(model,art/'price_model.joblib');(art/'price_metrics.json').write_text(json.dumps(metrics,indent=2));print(metrics)

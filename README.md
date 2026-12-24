# FarmerConnect — Smart Farmer Advisory & Market Intelligence

FarmerConnect is a mobile-responsive React + FastAPI platform for Indian farmers. The field interface centers on a mandi finder, farmer connections and community needs, and a multilingual AI Crop Doctor with leaf-photo screening, browser voice input, and spoken responses. The backend also retains the existing authenticated price forecasts, market history, and post/comment APIs.

The team plan and intended API integrations are in [docs/mvp-roadmap.md](docs/mvp-roadmap.md); a transparent production checklist is in [docs/production-readiness.md](docs/production-readiness.md); branch and ownership guidance is in [CONTRIBUTING.md](CONTRIBUTING.md).

## Data and model behavior

The mandi finder uses only India OGD / AGMARKNET records. It resolves market and district coordinates through OpenStreetMap Nominatim and stores resolved coordinates in SQLite; no sample market prices or seed community records are included. Configure `DATA_GOV_API_KEY` and `GEMINI_API_KEY` in `backend/.env`. The AI Doctor sends photos to Gemini Vision and adds a local Random Forest leaf-classification result as a secondary clue when trained weights are present. A random forest regressor is reserved for numeric mandi-price forecasting; it is served only after enough real historical observations can be evaluated chronologically. Gemini uses `gemini-3.8-flash` by default and retries `gemini-3.6-flash` for transient model overload.

## Setup (PowerShell)

```powershell
if (!(Test-Path backend/.env)) { Copy-Item .env.example backend/.env }
python setup.py
cd backend
python -m uvicorn app.main:app --reload
```

Database tables initialize automatically at startup. For PostgreSQL, set `DATABASE_URL=postgresql+psycopg://user:password@host/dbname` and install `psycopg`.

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

`setup.py` installs API dependencies and attempts optional MobileNetV3 training. The API itself does not require PyTorch; the uploaded PlantVillage archive can train the local Random Forest classifier with the command below. If no local classifier exists, Gemini Vision remains available when configured.

## Leaf disease classifier training

From `backend`:

```powershell
python ml/train_disease.py --archive C:/path/to/archive.zip
```

The command reads the canonical `PlantVillage/<class>/<image>` tree, ignores duplicate nested copies, writes the model and class mapping under `ml/artifacts`, and records held-out metrics and a confusion matrix in `ml/artifacts/disease_metrics.json`. The current classifier score is not a calibrated probability and PlantVillage validation does not establish field-photo performance.

## Mandi price forecast training

From `backend`, download available data.gov.in records, merge them with the persisted mandi database, then train only if the imported real history supports a chronological holdout:

```powershell
python ml/download_data.py
python ml/prepare_market_prices.py
python ml/train_price.py
```

The price model is a `RandomForestRegressor`, because mandi price is a continuous value. The training script compares it with a median baseline and records MAE, RMSE and R². If there are too few distinct dates or lagged observations, training stops without creating a prediction model; AGMARKNET image labels are never treated as price data.

Detailed provenance, actual-schema inspection behavior, licenses, and locations: [docs/dataset_sources.md](docs/dataset_sources.md). Run tests with `pytest`; build client with `npm run build`.

## API

FastAPI interactive documentation is available at `http://localhost:8000/docs`. Key routes include `/api/ai-doctor`, `/api/ai-doctor/chat`, `/api/market` (mandi board with optional `lat` / `lon`), `/api/community/farmers`, `/api/community/requirements`, `/api/community/posts`, and existing `/api/auth/*`, `/api/predictions`, and `/api/posts` routes.

## Limitations and next steps

Live market availability depends on the data.gov.in service and its API key; the app reports upstream errors rather than inventing prices. GPS requires browser permission and a secure context; district fallback uses live districts or a district/state entered by the farmer. OpenStreetMap coordinate lookup is cached in SQLite and subject to its service availability. Gemini diagnosis is advisory and should be confirmed with local extension guidance.

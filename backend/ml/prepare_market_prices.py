"""Merge persisted real mandi rows and raw AGMARKNET records for training."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services import _normalize_mandi_records, read_cached_mandi_records

RAW = ROOT / "data" / "raw" / "agmarknet.json"
OUTPUT = ROOT / "data" / "processed" / "market_prices.csv"
METADATA = ROOT / "data" / "processed" / "market_prices_import.json"
COLUMNS = ["commodity", "variety", "state", "district", "market", "arrival_date", "min_price", "max_price", "modal_price"]


def prepare() -> pd.DataFrame:
    sources: dict[str, int] = {}
    frames = []
    cached, _ = read_cached_mandi_records()
    if not cached.empty:
        frame = _normalize_mandi_records(cached.to_dict("records"))
        if not frame.empty:
            frames.append(frame[COLUMNS])
            sources["configured_database"] = len(frame)

    if RAW.is_file():
        try:
            payload = json.loads(RAW.read_text(encoding="utf-8"))
            records = payload.get("records") if isinstance(payload, dict) else None
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"Could not read {RAW.name} ({type(exc).__name__}); processed output was not replaced.") from None
        if not isinstance(records, list):
            raise SystemExit("Raw AGMARKNET file has no records array; processed output was not replaced.")
        frame = _normalize_mandi_records(records)
        if not frame.empty:
            frames.append(frame[COLUMNS])
            sources["raw_agmarknet_file"] = len(frame)

    if not frames:
        raise SystemExit("No real AGMARKNET records were found in the configured database or raw download. No CSV was created.")
    data = pd.concat(frames, ignore_index=True)
    data["arrival_date"] = pd.to_datetime(data["arrival_date"], errors="coerce", format="mixed", dayfirst=True)
    data = data.dropna(subset=["arrival_date", "modal_price"])
    data = data.drop_duplicates(["commodity", "variety", "state", "district", "market", "arrival_date"], keep="last")
    data = data.sort_values(["arrival_date", "state", "district", "market", "commodity"]).reset_index(drop=True)
    if data.empty:
        raise SystemExit("All available rows failed validation. No CSV was created.")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".csv.tmp")
    data.to_csv(temporary, index=False, date_format="%Y-%m-%d")
    temporary.replace(OUTPUT)
    metadata = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "sources_before_deduplication": sources,
        "rows_after_validation_and_deduplication": int(len(data)),
        "distinct_arrival_dates": int(data.arrival_date.nunique()),
        "date_start": data.arrival_date.min().strftime("%Y-%m-%d"),
        "date_end": data.arrival_date.max().strftime("%Y-%m-%d"),
        "distinct_commodities": int(data.commodity.nunique()),
        "provenance_note": "Rows originate from the configured mandi_records database and/or the saved data.gov.in AGMARKNET response; this pipeline does not synthesize records.",
    }
    METADATA.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))
    print(f"Prepared real mandi records at {OUTPUT}")
    return data


if __name__ == "__main__":
    prepare()

"""Download and append official data.gov.in AGMARKNET records.

Credentials are read from the process environment or backend/.env and are never
printed. The API is paginated where supported; errors are reported without
including request URLs, which contain the credential.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
OUT = ROOT / "data" / "raw" / "agmarknet.json"
URL = os.getenv("AGMARKNET_HISTORICAL_API_URL", "https://api.data.gov.in/resource/6141ea17-a69d-4713-b600-0a43c8fd9a6c")


def download() -> int:
    key = (os.getenv("DATA_GOV_API_KEY") or "").strip()
    if not key:
        raise SystemExit("Set DATA_GOV_API_KEY in backend/.env or the environment. No price data was created.")
    page_size = min(max(int(os.getenv("AGMARKNET_PAGE_SIZE", "5000")), 1), 10000)
    max_records = max(int(os.getenv("AGMARKNET_MAX_RECORDS", "100000")), page_size)
    collected = []
    offset = 0
    try:
        with requests.Session() as session:
            while offset < max_records:
                response = session.get(
                    URL,
                    params={"api-key": key, "format": "json", "limit": min(page_size, max_records - offset), "offset": offset},
                    timeout=45,
                )
                if not response.ok:
                    raise SystemExit(f"AGMARKNET request failed with HTTP {response.status_code}; credentials and API quota were not printed.")
                payload = response.json()
                records = payload.get("records") if isinstance(payload, dict) else None
                if not isinstance(records, list):
                    raise SystemExit("AGMARKNET returned an unexpected response shape; no output was replaced.")
                collected.extend(records)
                print(f"Fetched {len(collected)} records")
                if len(records) < min(page_size, max_records - offset):
                    break
                offset += len(records)
                time.sleep(0.15)
    except (requests.RequestException, ValueError) as exc:
        # Do not print str(exc): requests errors can contain the API key in the URL.
        raise SystemExit(f"AGMARKNET download failed ({type(exc).__name__}); existing output was left untouched.") from None

    if not collected:
        raise SystemExit("AGMARKNET returned no records; existing output was left untouched.")
    if OUT.is_file():
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8"))
            previous_records = previous.get("records") if isinstance(previous, dict) else None
            if not isinstance(previous_records, list):
                raise ValueError("records array is missing")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise SystemExit(f"Existing {OUT.name} is unreadable ({type(exc).__name__}); it was left untouched.") from None
    else:
        previous_records = []
    combined = []
    positions = {}
    identity_fields = ("commodity", "variety", "state", "district", "market", "arrival_date")
    for record in [*previous_records, *collected]:
        if not isinstance(record, dict):
            continue
        if all(field in record for field in identity_fields):
            identity = tuple(str(record.get(field, "")).strip().casefold() for field in identity_fields)
        else:
            identity = json.dumps(record, sort_keys=True, ensure_ascii=False)
        if identity in positions:
            combined[positions[identity]] = record
        else:
            positions[identity] = len(combined)
            combined.append(record)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps({"records": combined}, ensure_ascii=False), encoding="utf-8")
    temporary.replace(OUT)
    print(f"Stored {len(combined)} unique official records to {OUT} ({len(collected)} fetched this run)")
    return len(combined)


if __name__ == "__main__":
    download()

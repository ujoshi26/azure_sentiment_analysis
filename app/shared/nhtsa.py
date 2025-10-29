import os, json, datetime as dt, logging, requests
from azure.eventhub import EventHubProducerClient, EventData
import azure.functions as func


BASE = "https://api.nhtsa.gov/complaints/complaintsByVehicle"


def fetch(make, model, year):
url = f"{BASE}?make={make}&model={model}&modelYear={year}"
r = requests.get(url, timeout=30)
r.raise_for_status()
# API may return Results or results depending on capitalization
data = r.json()
return data.get("results") or data.get("Results") or []


TARGETS = [("TESLA", "MODEL 3", 2023), ("TESLA", "MODEL Y", 2023)]


def main(timer: func.TimerRequest):
    logging.info("Ingest NHTSA start")
    eh_conn = os.environ["EH_CONN"]
    eh_name = os.environ["EH_NAME"]


    prod = EventHubProducerClient.from_connection_string(eh_conn, eventhub_name=eh_name)
    docs = []
    for make, model, year in TARGETS:
        for item in fetch(make, model, year):
        docs.append({
        "id": f"nhtsa-{item.get('odiNumber')}-{year}",
        "source": "nhtsa",
        "ingestedAt": dt.datetime.utcnow().isoformat() + "Z",
        "make": make,
        "model": model,
        "year": year,
        "content": (item.get("summary") or item.get("Summary") or "").strip(),
        "raw": item
        })
    # send in batches
    with prod:
        batch = []
        for d in docs:
            batch.append(EventData(json.dumps(d)))
            if len(batch) >= 100:
                prod.send_batch(batch); batch = []
        if batch:
            prod.send_batch(batch)
    logging.info("Ingest NHTSA done: %d docs", len(docs))
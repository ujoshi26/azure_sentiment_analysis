import os, json, logging
from typing import List
import azure.functions as func
from azure.ai.textanalytics import TextAnalyticsClient, AzureKeyCredential
from azure.storage.blob import BlobServiceClient
import requests

# KV references supply these env vars
LANG_ENDPOINT = os.environ["LANG_ENDPOINT"]
LANG_KEY      = os.environ["LANG_KEY"]
SEARCH_ENDPOINT = os.environ["SEARCH_ENDPOINT"]
SEARCH_KEY      = os.environ["SEARCH_KEY"]
ST_CONN         = os.environ["AzureWebJobsStorage"]  # write curated JSON snapshots

client = TextAnalyticsClient(LANG_ENDPOINT, AzureKeyCredential(LANG_KEY))
blob = BlobServiceClient.from_connection_string(ST_CONN)

INDEX = "tesla-feedback"

def analyze(texts: List[str]):
    resp = client.analyze_sentiment(texts, show_opinion_mining=True)
    out = []
    for r in resp:
        aspects = []
        for s in r.sentences:
            for mo in s.mined_opinions:
                aspects.append({
                    "text": mo.aspect.text,
                    "sentiment": mo.aspect.sentiment,
                    "opinions": [{"text": op.text, "sentiment": op.sentiment} for op in mo.opinions]
                })
        out.append({
            "sentiment": r.sentiment,
            "confidence": {
                "pos": r.confidence_scores.positive,
                "neu": r.confidence_scores.neutral,
                "neg": r.confidence_scores.negative,
            },
            "aspects": aspects
        })
    return out

def upsert_search(docs):
    # Upload to Azure AI Search (data-plane REST)
    url = f"{SEARCH_ENDPOINT}/indexes/{INDEX}/docs/index?api-version=2024-07-01"
    payload = {"value": [{"@search.action": "mergeOrUpload", **d} for d in docs]}
    r = requests.post(url, headers={"Content-Type":"application/json","api-key":SEARCH_KEY}, data=json.dumps(payload))
    r.raise_for_status()


def main(events: func.EventHubEvent):
    # events is a list when cardinality=many
    try:
        batch = events if isinstance(events, list) else [events]
        texts = []
        docs = []
        for ev in batch:
            d = json.loads(ev.get_body().decode("utf-8"))
            docs.append(d)
            texts.append(d.get("content", ""))
        enrich = analyze(texts)
        for i, e in enumerate(enrich):
            docs[i]["sentiment"] = e["sentiment"]
            docs[i]["sentimentScore"] = e["confidence"]["pos"] - e["confidence"]["neg"]
            docs[i]["aspects"] = [a["text"] for a in e["aspects"]]
        # write curated snapshot
        container = blob.get_container_client("curated")
        for d in docs:
            name = f"{d['source']}/{d['id']}.json"
            container.upload_blob(name, json.dumps(d).encode("utf-8"), overwrite=True)
        # index to search
        upsert_search(docs)
    except Exception as ex:
        logging.exception("Enrichment failed: %s", ex)
        raise
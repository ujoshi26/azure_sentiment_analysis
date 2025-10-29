# function_app/shared/state.py
from __future__ import annotations
import os, json, datetime as dt, logging
from typing import Optional
from azure.storage.blob import BlobServiceClient, ContainerClient, BlobClient

_CONTAINER = os.getenv("STATE_CONTAINER", "raw")
_PREFIX    = os.getenv("STATE_PREFIX", "state")
_LOOKBACK_DAYS = int(os.getenv("DEFAULT_LOOKBACK_DAYS", "7"))  # initial backfill window

def _bsc() -> BlobServiceClient:
    # Uses Function's AzureWebJobsStorage (wired to your Storage account)
    return BlobServiceClient.from_connection_string(os.environ["AzureWebJobsStorage"])

def _container() -> ContainerClient:
    cli = _bsc().get_container_client(_CONTAINER)
    try:
        cli.create_container()
    except Exception:
        pass
    return cli

def _blob(source: str) -> BlobClient:
    name = f"{_PREFIX}/{source}.json"
    return _container().get_blob_client(name)

def _default_since() -> str:
    t = dt.datetime.utcnow() - dt.timedelta(days=_LOOKBACK_DAYS)
    return t.replace(microsecond=0).isoformat() + "Z"

def load_state(source: str) -> str:
    """Return last 'since' ISO cursor for a source; default to recent lookback."""
    bc = _blob(source)
    try:
        data = json.loads(bc.download_blob().readall().decode("utf-8"))
        since = data.get("since")
        if since: return since
    except Exception:
        logging.info("state: no prior state for %s; using default lookback", source)
    return _default_since()

def save_state(source: str, since_iso: str) -> None:
    data = {"since": since_iso, "updatedAt": dt.datetime.utcnow().isoformat() + "Z"}
    bc = _blob(source)
    bc.upload_blob(json.dumps(data).encode("utf-8"), overwrite=True)
    logging.info("state: saved %s -> %s", source, since_iso)

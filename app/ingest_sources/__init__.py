# function_app/ingest_sources/__init__.py
"""
Timer-driven orchestrator that ingests multiple public sources, normalizes them,
and publishes to Event Hubs. Cursors are persisted to ADLS (raw/state/*.json).

Env (Key Vault references recommended):
  AzureWebJobsStorage     -> Storage connection string (Functions default)
  EH_CONN                 -> Event Hubs SAS (producer)
  EH_NAME                 -> Event Hub name (e.g., tesla-feedback)

  # Reddit
  REDDIT_CLIENT_ID
  REDDIT_CLIENT_SECRET
  REDDIT_USER_AGENT       -> e.g., "tesla-sentiment/1.0 by <you>"

  # X / Twitter
  X_BEARER_TOKEN
  X_QUERY                 -> optional override of default query

Optional toggles:
  ENABLE_REDDIT=1         -> default 1
  ENABLE_X=1              -> default 1
  DEFAULT_LOOKBACK_DAYS   -> default 7
"""

from __future__ import annotations
import os, logging
import azure.functions as func

from shared.state import load_state, save_state
from shared.publisher import publish_to_event_hub

# Sources
from shared.reddit import fetch_reddit
from shared.x_twitter import fetch_x_recent

def _enabled(var: str, default: bool = True) -> bool:
    v = os.getenv(var)
    if v is None: return default
    return v.strip() not in ("0", "false", "False", "FALSE", "")

def _int(val: str, default: int) -> int:
    try: return int(os.getenv(val, default))
    except Exception: return default

def run_reddit() -> int:
    if not _enabled("ENABLE_REDDIT", True):
        logging.info("reddit: disabled via ENABLE_REDDIT")
        return 0
    since = load_state("reddit")
    docs, cursor = fetch_reddit(
        since_iso=since,
        subreddits=tuple(os.getenv("REDDIT_SUBS", "TeslaMotors").split(",")),
        include_comments=False,
        include_author=False,
    )
    if docs:
        publish_to_event_hub(docs)
        save_state("reddit", cursor)
    return len(docs)

def run_x() -> int:
    if not _enabled("ENABLE_X", True):
        logging.info("x_twitter: disabled via ENABLE_X")
        return 0
    since = load_state("x")
    query = os.getenv("X_QUERY")  # Optional override
    docs, cursor = fetch_x_recent(since_iso=since, query=query)
    if docs:
        publish_to_event_hub(docs)
        save_state("x", cursor)
    return len(docs)

def main(timer: func.TimerRequest) -> None:
    logging.info("ingest_sources: timer triggered")
    total = 0
    # Each source is isolated so a failure doesn’t block others.
    for name, fn in (("reddit", run_reddit), ("x", run_x)):
        try:
            emitted = fn()
            total += emitted
            logging.info("ingest_sources: %s emitted %d docs", name, emitted)
        except Exception as ex:
            logging.exception("ingest_sources: %s failed: %s", name, ex)

    logging.info("ingest_sources: done, total emitted=%d", total)

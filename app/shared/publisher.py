# function_app/shared/publisher.py
#Event hub batching helper (Size aware)
from __future__ import annotations
import os, json, logging
from typing import Iterable
from azure.eventhub import EventHubProducerClient, EventData

_EH_CONN = os.environ["EH_CONN"]
_EH_NAME = os.environ["EH_NAME"]

def publish_to_event_hub(docs: Iterable[dict], partition_key: str | None = None) -> int:
    """Send docs to Event Hubs using auto-sized batches. Returns count published."""
    producer = EventHubProducerClient.from_connection_string(conn_str=_EH_CONN, eventhub_name=_EH_NAME)
    total = 0
    with producer:
        batch = producer.create_batch(partition_key=partition_key)
        for d in docs:
            ed = EventData(json.dumps(d, ensure_ascii=False))
            try:
                batch.add(ed)
            except ValueError:
                # current batch full → send and start a new one
                producer.send_batch(batch)
                batch = producer.create_batch(partition_key=partition_key)
                batch.add(ed)
            total += 1
        if len(batch) > 0:
            producer.send_batch(batch)
    logging.info("publisher: sent %d docs", total)
    return total

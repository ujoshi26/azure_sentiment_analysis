"""
X (Twitter) source → unified docs via v2 Recent Search.

Env required:
  X_BEARER_TOKEN   (App Bearer token)

Usage:
  from shared.x_twitter import fetch_x_recent
  docs, new_cursor = fetch_x_recent(since_iso, query=None)
"""
from __future__ import annotations

import os, time, logging, datetime as dt, re
from typing import List, Tuple, Optional, Dict
import requests

API = "https://api.x.com/2/tweets/search/recent"  # alias; some SDKs still use api.twitter.com
# Fallback if the above host isn't available for your plan:
API_FALLBACK = "https://api.twitter.com/2/tweets/search/recent"

MODEL_RE = re.compile(r"\b(model\s*(3|y|s|x))\b", re.I)

def _utc_iso(ts: float) -> str:
    return dt.datetime.utcfromtimestamp(ts).replace(microsecond=0).isoformat() + "Z"

def _model_guess(text: str) -> Optional[str]:
    if not text: return None
    m = MODEL_RE.search(text)
    if not m: return None
    t = m.group(1).upper().replace(" ", "")
    return {"MODEL3":"MODEL 3","MODELY":"MODEL Y","MODELS":"MODEL S","MODELX":"MODEL X"}.get(t, "MODEL " + t[-1])

def _headers() -> Dict[str, str]:
    return {"Authorization": f"Bearer {os.environ['X_BEARER_TOKEN']}"}

def _get(url: str, params: Dict[str, str]) -> requests.Response:
    # try main host, then fallback
    r = requests.get(url, headers=_headers(), params=params, timeout=30)
    if r.status_code in (404, 410):  # some plans only support api.twitter.com
        r = requests.get(API_FALLBACK, headers=_headers(), params=params, timeout=30)
    return r

def fetch_x_recent(
    since_iso: str,
    query: Optional[str] = None,
    max_pages: int = 5,
    max_results: int = 100,
    include_author: bool = False,
) -> Tuple[List[dict], str]:
    """
    Pull recent tweets newer than `since_iso` (UTC ISO). Returns (docs, new_cursor_iso).
    Default query targets Tesla-related chatter in English, excluding retweets.
    """
    if query is None:
        query = '(Tesla OR "Model 3" OR "Model Y" OR "Supercharger" OR "Tesla service") lang:en -is:retweet'

    since_dt = dt.datetime.fromisoformat(since_iso.replace("Z", "+00:00"))
    now_iso = _utc_iso(time.time())

    params = {
        "query": query,
        "max_results": str(max(10, min(max_results, 100))),
        "tweet.fields": "created_at,lang,public_metrics,possibly_sensitive,author_id",
        "expansions": "author_id",
        "user.fields": "username,name",
    }

    out: List[dict] = []
    newest_dt = since_dt
    users_cache: Dict[str, dict] = {}

    pages = 0
    next_token = None

    while pages < max_pages:
        if next_token:
            params["next_token"] = next_token
        elif "next_token" in params:
            params.pop("next_token")

        resp = _get(API, params)
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("retry-after", "15"))
            logging.warning("x_twitter: rate limited, sleeping %ss", retry_after)
            time.sleep(retry_after)
            continue
        resp.raise_for_status()
        data = resp.json()

        # users map for author names (optional)
        includes = data.get("includes", {})
        for u in includes.get("users", []):
            users_cache[u["id"]] = u

        tweets = data.get("data", [])
        if not tweets:
            break

        for tw in tweets:
            if tw.get("lang") != "en":
                continue
            created = tw.get("created_at")
            if not created:
                continue
            created_dt = dt.datetime.fromisoformat(created.replace("Z", "+00:00"))
            if created_dt <= since_dt:
                # Allow next page, but this item is too old
                continue

            newest_dt = max(newest_dt, created_dt)
            author_name = None
            if include_author:
                u = users_cache.get(tw.get("author_id"))
                author_name = u.get("username") if u else None

            text = (tw.get("text") or "").strip()
            out.append({
                "id": f"x-{tw['id']}",
                "source": "x",
                "ingestedAt": now_iso,
                "content": text,
                "title": None,
                "url": f"https://twitter.com/i/web/status/{tw['id']}",
                "author": author_name,
                "createdAt": created,
                "make": "TESLA",
                "model": _model_guess(text),
                "year": None,
                "meta": {
                    "public_metrics": tw.get("public_metrics", {}),
                    "possibly_sensitive": tw.get("possibly_sensitive", False),
                },
            })

        next_token = data.get("meta", {}).get("next_token")
        pages += 1
        if not next_token:
            break

    out.sort(key=lambda d: d["createdAt"])
    new_cursor = newest_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z") if newest_dt > since_dt else since_iso
    logging.info("x_twitter: emitted=%d since=%s -> cursor=%s (pages=%d)", len(out), since_iso, new_cursor, pages)
    return out, new_cursor

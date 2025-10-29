"""
Reddit source (posts + optional comments) → unified docs.

Env required:
  REDDIT_CLIENT_ID
  REDDIT_CLIENT_SECRET
  REDDIT_USER_AGENT   (e.g., "tesla-sentiment/1.0 by <yourname>")

Usage:
  from shared.reddit import fetch_reddit
  docs, new_cursor = fetch_reddit(since_iso, subreddits=("TeslaMotors",), include_comments=False)
"""
from __future__ import annotations

import os, time, re, logging, datetime as dt
from typing import Iterable, List, Tuple, Optional

try:
    import praw  # pip install praw
except ImportError as e:
    raise RuntimeError("Missing dependency 'praw'. Add it to requirements.txt") from e


MODEL_RE = re.compile(r"\b(model\s*(3|y|s|x))\b", re.I)

def _utc_iso(ts: float) -> str:
    return dt.datetime.utcfromtimestamp(ts).replace(microsecond=0).isoformat() + "Z"

def _model_guess(text: str) -> Optional[str]:
    if not text:
        return None
    m = MODEL_RE.search(text)
    if not m:
        return None
    t = m.group(1).upper().replace(" ", "")
    return {"MODEL3": "MODEL 3", "MODELY": "MODEL Y", "MODELS": "MODEL S", "MODELX": "MODEL X"}.get(t, "MODEL " + t[-1])

def _client():
    return praw.Reddit(
        client_id=os.environ["REDDIT_CLIENT_ID"],
        client_secret=os.environ["REDDIT_CLIENT_SECRET"],
        user_agent=os.environ.get("REDDIT_USER_AGENT", "tesla-sentiment/1.0"),
    )

def fetch_reddit(
    since_iso: str,
    subreddits: Iterable[str] = ("TeslaMotors",),
    limit_per_sub: int = 250,
    include_comments: bool = False,
    include_author: bool = False,
    keywords: Optional[Iterable[str]] = None,
) -> Tuple[List[dict], str]:
    """
    Pull new posts (and optionally comments) since `since_iso` (UTC ISO-8601).
    Returns (docs, new_cursor_iso).
    """
    since_epoch = dt.datetime.fromisoformat(since_iso.replace("Z", "+00:00")).timestamp()
    now_iso = _utc_iso(time.time())

    reddit = _client()
    out: List[dict] = []
    newest = since_epoch

    kw = [k.lower() for k in (keywords or [])]

    for name in subreddits:
        sub = reddit.subreddit(name)
        for s in sub.new(limit=limit_per_sub):
            if s.created_utc <= since_epoch:
                # list is reverse-chronological; once older, break for speed
                break
            text = (s.selftext or "").strip()
            title = (s.title or "").strip()
            blob = (title + "\n" + text).lower()
            if kw and not any(k in blob for k in kw):
                continue

            newest = max(newest, s.created_utc)
            doc = {
                "id": f"reddit-t3-{s.id}",
                "source": "reddit",
                "ingestedAt": now_iso,
                "content": text or title,
                "title": title or None,
                "url": f"https://www.reddit.com{s.permalink}",
                "author": (getattr(s.author, "name", None) if include_author else None),
                "createdAt": _utc_iso(s.created_utc),
                "make": "TESLA",
                "model": _model_guess(title + " " + text),
                "year": None,
                "meta": {
                    "subreddit": name,
                    "score": s.score,
                    "num_comments": s.num_comments,
                },
            }
            out.append(doc)

            if include_comments and s.num_comments:
                s.comments.replace_more(limit=0)
                for c in s.comments[:50]:  # cap to avoid huge payloads
                    if getattr(c, "created_utc", 0) <= since_epoch:
                        continue
                    ctext = (c.body or "").strip()
                    if not ctext:
                        continue
                    out.append({
                        "id": f"reddit-t1-{c.id}",
                        "source": "reddit",
                        "ingestedAt": now_iso,
                        "content": ctext,
                        "title": None,
                        "url": f"https://www.reddit.com{s.permalink}{c.id}/",
                        "author": (getattr(c.author, "name", None) if include_author else None),
                        "createdAt": _utc_iso(c.created_utc),
                        "make": "TESLA",
                        "model": _model_guess(ctext),
                        "year": None,
                        "meta": {"subreddit": name, "parent": f"t3_{s.id}"},
                    })

    out.sort(key=lambda d: d["createdAt"])
    new_cursor = _utc_iso(newest) if newest > since_epoch else since_iso
    logging.info("reddit: emitted=%d since=%s -> cursor=%s", len(out), since_iso, new_cursor)
    return out, new_cursor

"""Web search through free sources, tried in order until one answers.

1. Tavily with TAVILY_API_KEY (1,000 free searches a month), or its keyless mode when no key is set.
2. Exa with EXA_API_KEY (monthly free credit).
3. Firecrawl with FIRECRAWL_API_KEY (1,000 free credits a month).
4. DuckDuckGo instant answers, which only know well-known subjects.

A source that reports a limit rests for a while. Results are kept for a few hours, because every
account shares the same free allowance.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from typing import Any, Callable

_CACHE_SEC = 6 * 3600
_CACHE_MAX = 500
_REST_SEC = 120.0
_LIMIT_CODES = {401, 402, 403, 429, 432, 433}

_lock = threading.Lock()
_cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
_resting: dict[str, float] = {}


class SearchLimit(RuntimeError):
    """The source refused because of a limit or its key."""


def _request(url: str, *, body: dict[str, Any] | None = None, headers: dict[str, str] | None = None, timeout: int = 15) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers={
            "User-Agent": "narna-agent/0.2 (+https://narna.org)",
            **({"Content-Type": "application/json"} if body is not None else {}),
            **(headers or {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read(1_000_000).decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if exc.code in _LIMIT_CODES:
            raise SearchLimit(f"HTTP {exc.code}") from exc
        raise
    return data if isinstance(data, dict) else {}


def _hit(title: Any, url: Any, snippet: Any) -> dict[str, str]:
    return {"title": str(title or url or "")[:160], "url": str(url or ""), "snippet": " ".join(str(snippet or "").split())[:500]}


def _tavily(query: str) -> list[dict[str, str]]:
    key = (os.environ.get("TAVILY_API_KEY") or "").strip()
    headers = {"X-Client-Source": "narna"}
    headers.update({"Authorization": f"Bearer {key}"} if key else {"X-Tavily-Access-Mode": "keyless"})
    data = _request(
        "https://api.tavily.com/search",
        body={"query": query, "max_results": 5, "search_depth": "basic"},
        headers=headers,
    )
    return [_hit(row.get("title"), row.get("url"), row.get("content")) for row in data.get("results") or [] if isinstance(row, dict)]


def _exa(query: str) -> list[dict[str, str]]:
    key = (os.environ.get("EXA_API_KEY") or "").strip()
    if not key:
        return []
    data = _request(
        "https://api.exa.ai/search",
        body={"query": query, "type": "auto", "numResults": 5, "contents": {"highlights": True}},
        headers={"x-api-key": key},
    )
    return [
        _hit(row.get("title"), row.get("url"), " ".join(str(item) for item in row.get("highlights") or []))
        for row in data.get("results") or []
        if isinstance(row, dict)
    ]


def _firecrawl(query: str) -> list[dict[str, str]]:
    key = (os.environ.get("FIRECRAWL_API_KEY") or "").strip()
    if not key:
        return []
    data = _request(
        "https://api.firecrawl.dev/v2/search",
        body={"query": query, "limit": 5},
        headers={"Authorization": f"Bearer {key}"},
        timeout=25,
    )
    found = data.get("data")
    rows = found.get("web") if isinstance(found, dict) else found
    return [_hit(row.get("title"), row.get("url"), row.get("description")) for row in rows or [] if isinstance(row, dict)]


def _duckduckgo(query: str) -> list[dict[str, str]]:
    data = _request(
        "https://api.duckduckgo.com/?"
        + urllib.parse.urlencode({"q": query, "format": "json", "no_html": 1, "skip_disambig": 1})
    )
    hits = []
    if str(data.get("AbstractText") or "").strip():
        hits.append(_hit(data.get("Heading") or query, data.get("AbstractURL"), data["AbstractText"]))
    for topic in (data.get("RelatedTopics") or [])[:5]:
        if isinstance(topic, dict) and topic.get("Text"):
            hits.append(_hit(str(topic["Text"])[:80], topic.get("FirstURL"), topic["Text"]))
    return hits


def _sources() -> list[tuple[str, Callable[[str], list[dict[str, str]]]]]:
    return [("tavily", _tavily), ("exa", _exa), ("firecrawl", _firecrawl), ("duckduckgo", _duckduckgo)]


def search(query: str) -> dict[str, Any]:
    text = " ".join(str(query or "").split())[:400]
    if not text:
        return {"ok": False, "error": "query required"}
    cache_key = text.lower()
    now = time.time()
    limited: list[str] = []
    with _lock:
        saved = _cache.get(cache_key)
        if saved and now - saved[0] < _CACHE_SEC:
            _cache.move_to_end(cache_key)
            return saved[1]
    for name, run in _sources():
        if _resting.get(name, 0.0) > now:
            limited.append(name)
            continue
        try:
            hits = [row for row in run(text) if row["url"]]
        except SearchLimit:
            _resting[name] = now + _REST_SEC
            limited.append(name)
            continue
        except Exception:  # noqa: BLE001 - the next source may still answer
            continue
        if hits:
            found = {"ok": True, "query": text, "hits": hits, "source": name}
            with _lock:
                _cache[cache_key] = (now, found)
                while len(_cache) > _CACHE_MAX:
                    _cache.popitem(last=False)
            return found
    return {
        "ok": False,
        "code": "no_results",
        "query": text,
        "hits": [],
        "limited": limited,
        "error": (
            "The search service has no result for this. Do not search again with other words. "
            "Say that no live source was found, then help with what you know and mark it as not verified today."
        ),
    }

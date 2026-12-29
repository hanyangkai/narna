"""Which messages need the larger model, and reuse of answers that repeat word for word."""

from __future__ import annotations

import hashlib
import re
import threading
import time
from collections import OrderedDict
from typing import Any

from ..textutil import first_phrase

COMPARE = ["so sanh", "khac nhau", "khac gi", "nen chon", "nen lay", "nen mua", "phu hop", "loai nao tot", "tu van ky"]
LONG_MESSAGE = 200

CACHE_SECONDS = 6 * 3600
CACHE_ITEMS = 2000
CACHEABLE_INTENTS = {"greeting", "price", "faq"}


def is_hard(text: str, order_draft: dict[str, Any] | None = None) -> bool:
    """Orders, comparisons, long messages and several questions at once go to the larger model."""
    from ..orders import has_order_intent

    return bool(order_draft) or has_order_intent(text) or len(text) > LONG_MESSAGE or text.count("?") > 1 \
        or first_phrase(text, COMPARE) is not None


class ReplyCache:
    """Checked replies to an opening question, kept until the shop's knowledge changes."""

    def __init__(self) -> None:
        self._rows: OrderedDict[str, tuple[float, str, str]] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def key(shop_id: int, system_prompt: str, text: str) -> str | None:
        question = re.sub(r"\s+", " ", text).strip(" .!?,").casefold()
        if not question or len(question) > LONG_MESSAGE or re.search(r"\d(?:[\s.\-]?\d){7,}", question):
            return None  # long or personal messages are never kept
        return hashlib.sha256(f"{shop_id}\0{system_prompt}\0{question}".encode()).hexdigest()

    def get(self, key: str | None) -> tuple[str, str] | None:
        if key is None:
            return None
        with self._lock:
            row = self._rows.get(key)
            if row is None or row[0] < time.monotonic():
                self._rows.pop(key, None)
                return None
            self._rows.move_to_end(key)
            return row[1], row[2]

    def put(self, key: str | None, reply: str, intent: str) -> None:
        if key is None or intent not in CACHEABLE_INTENTS:
            return
        with self._lock:
            self._rows[key] = (time.monotonic() + CACHE_SECONDS, reply, intent)
            self._rows.move_to_end(key)
            while len(self._rows) > CACHE_ITEMS:
                self._rows.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._rows.clear()


reply_cache = ReplyCache()

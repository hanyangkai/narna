"""Read a product link without fetching it (marketplaces block server-side scraping)."""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

HOSTS = {
    "shopee": ("shopee.vn", "shope.ee"),
    "tiktok_shop": ("tiktok.com",),
    "lazada": ("lazada.vn",),
}
MAX_URL = 2000


def clean_url(raw: str) -> str:
    """Return an https URL, or raise ValueError."""
    url = (raw or "").strip()
    if len(url) > MAX_URL or re.search(r"\s", url):
        raise ValueError("url")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or "." not in parts.hostname or parts.username:
        raise ValueError("url")
    return url


def marketplace_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    for key, domains in HOSTS.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            return key
    return "other"


def marketplace_from_name(name: str) -> str:
    n = (name or "").lower().replace(" ", "").replace("_", "")
    if "tiktok" in n:
        return "tiktok_shop"
    return next((k for k in ("shopee", "lazada") if k in n), "other")


def name_from_url(url: str) -> str:
    """Shopee puts the product name in the path. Lazada's path drops the accents, so it is not used."""
    m = re.match(r"^/(.+)-i\.\d+\.\d+$", unquote(urlsplit(url).path))
    if marketplace_of(url) != "shopee" or m is None:
        return ""
    return re.sub(r"[-_\s]+", " ", m.group(1)).strip()[:255]

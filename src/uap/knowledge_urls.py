"""Fetch a public URL into knowledge text. Private addresses are rejected."""

from __future__ import annotations

import ipaddress
import socket
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in {"script", "style", "noscript", "template"}:
            self._hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "template"} and self._hidden:
            self._hidden -= 1

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text and not self._hidden:
            self.parts.append(text)


def _public_host(hostname: str) -> None:
    infos = socket.getaddrinfo(hostname, None)
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved or address.is_multicast:
            raise ValueError("URL host is not a public address")


class _PublicRedirects(HTTPRedirectHandler):
    """A public page must not send the reader on to a private address."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        target = urlparse(newurl)
        if target.scheme not in {"http", "https"} or not target.hostname:
            raise ValueError("url must be http or https")
        _public_host(target.hostname)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url_text(url: str) -> dict[str, Any]:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("url must be http or https")
    _public_host(parsed.hostname)
    request = Request(parsed.geturl(), headers={"User-Agent": "NARNA-knowledge/1"})
    with build_opener(_PublicRedirects()).open(request, timeout=12) as response:
        raw = response.read(400_000)
        content_type = str(response.headers.get("Content-Type") or "")
    text = raw.decode("utf-8", errors="replace")
    if "html" in content_type or text.lstrip().startswith("<"):
        parser = _Text()
        parser.feed(text)
        text = "\n".join(parser.parts)
    cleaned = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if len(cleaned) < 8:
        raise ValueError("URL contained no usable text")
    return {"url": parsed.geturl(), "text": cleaned[:50000], "title": parsed.hostname}

"""A small local proxy that lets a browser reach public addresses only.

Checking a page's host before opening it is not enough: the page can redirect, load, or connect to an address inside
the server's own network, and its DNS answer can change after the check. Here the name is resolved once, checked, and
that same address is the one connected to, for every request the browser makes.
"""

from __future__ import annotations

import ipaddress
import os
import select
import socket
import socketserver
import threading
import urllib.request
from typing import Any
from urllib.parse import urlsplit

PORTS = {80, 443, 8080, 8443}


def hosted() -> bool:
    """True on the shared service, where other people's data and internal services are in reach."""
    return bool((os.environ.get("UAP_TENANT_ROOT") or "").strip())


def public_addresses(host: str, port: int) -> list[str]:
    """The addresses of a host, or ValueError when any of them is not on the public internet."""
    found = []
    for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        address = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        address = getattr(address, "ipv4_mapped", None) or address
        if not address.is_global or address.is_multicast:
            raise ValueError("not a public address")
        found.append(str(address))
    if not found:
        raise ValueError("no address")
    return list(dict.fromkeys(found))


def _connect(host: str, port: int) -> socket.socket:
    if port not in PORTS:
        raise ValueError("port not allowed")
    error: OSError | None = None
    for address in public_addresses(host, port):
        try:
            return socket.create_connection((address, port), timeout=10)
        except OSError as exc:
            error = exc
    raise error or OSError("no connection")


class _Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        client: socket.socket = self.request
        client.settimeout(20)
        head = b""
        try:
            while b"\r\n\r\n" not in head:
                chunk = client.recv(8192)
                if not chunk or len(head) > 65536:
                    return
                head += chunk
            head, rest = head.split(b"\r\n\r\n", 1)
            lines = head.decode("latin-1").split("\r\n")
            method, target, version = lines[0].split(" ", 2)
            url = urlsplit(f"//{target}" if method == "CONNECT" else target)
            port = url.port or (443 if method == "CONNECT" else 80)
            if not url.hostname or (method != "CONNECT" and url.scheme not in {"http", "ws"}):
                raise ValueError("bad target")
            upstream = _connect(url.hostname, port)
        except (OSError, ValueError):
            try:
                client.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            except OSError:
                pass
            return
        with upstream:
            try:
                if method == "CONNECT":
                    client.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
                    if rest:
                        upstream.sendall(rest)
                else:
                    path = (url.path or "/") + (f"?{url.query}" if url.query else "")
                    # One request for each connection, so a later request cannot ride on this address check.
                    kept = [line for line in lines[1:] if line.split(":", 1)[0].lower() not in {"connection", "proxy-connection"}]
                    upstream.sendall("\r\n".join([f"{method} {path} {version}", *kept, "Connection: close", "", ""]).encode("latin-1") + rest)
                self._relay(client, upstream)
            except OSError:
                return

    @staticmethod
    def _relay(client: socket.socket, upstream: socket.socket) -> None:
        pair = {client: upstream, upstream: client}
        while True:
            ready, _, _ = select.select(list(pair), [], [], 60)
            if not ready:
                return
            for source in ready:
                data = source.recv(65536)
                if not data:
                    return
                pair[source].sendall(data)


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


_lock = threading.Lock()
_server: _Server | None = None


def proxy_url() -> str:
    """The proxy's address. Starts it on first use."""
    global _server
    with _lock:
        if _server is None:
            _server = _Server(("127.0.0.1", 0), _Handler)
            threading.Thread(target=_server.serve_forever, name="narna-public-proxy", daemon=True).start()
        return f"http://127.0.0.1:{_server.server_address[1]}"


def proxy_args() -> list[str]:
    """Chromium arguments that send everything through the proxy, local addresses included."""
    return [
        f"--proxy-server={proxy_url()}",
        "--proxy-bypass-list=<-loopback>",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        "--disable-quic",
    ]


class _AlwaysProxy(urllib.request.ProxyHandler):
    """The standard handler goes around the proxy for hosts in no_proxy, which often lists the internal ones."""

    def proxy_open(self, req: Any, proxy: str, type: str) -> None:  # noqa: A002 - the name urllib uses
        req.set_proxy(urlsplit(proxy).netloc, "http")


def open_url(request: Any, timeout: float) -> Any:
    """urlopen for an address that a person or a model chose. On the shared service it reaches public addresses only."""
    if not hosted():
        return urllib.request.urlopen(request, timeout=timeout)
    proxy = proxy_url()
    return urllib.request.build_opener(_AlwaysProxy({"http": proxy, "https": proxy})).open(request, timeout=timeout)

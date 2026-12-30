"""A burst of requests must not freeze the server: on 2026-12-30, 60 at once stopped it for more than 90 seconds."""

from __future__ import annotations

import asyncio

import anyio.to_thread
import httpx

from app.database import SessionLocal, engine
from app.main import app


def test_there_is_a_database_connection_for_every_request_thread():
    async def threads() -> float:
        return anyio.to_thread.current_default_thread_limiter().total_tokens

    held = []
    try:
        for _ in range(int(asyncio.run(threads()))):
            held.append(engine.connect())
    finally:
        for connection in held:
            connection.close()


def test_other_requests_are_answered_while_a_save_waits_for_the_database(client, monkeypatch):
    import threading

    from app.shop.commerce import access

    waiting, go_on = threading.Event(), threading.Event()

    def busy():
        waiting.set()
        go_on.wait(5)
        return SessionLocal()

    monkeypatch.setattr(access, "SessionLocal", busy)

    async def both() -> tuple[int, bool]:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            save = asyncio.create_task(http.post("/v1/shop/shops", json={}))
            while not waiting.is_set():
                await asyncio.sleep(0.01)
            health = await http.get("/v1/health")
            answered_first = not save.done()
            go_on.set()
            await save
            return health.status_code, answered_first

    assert asyncio.run(both()) == (200, True)

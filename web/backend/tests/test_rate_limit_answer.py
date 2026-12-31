"""Too many requests must read as "wait a moment" in the browser, not as "Failed to fetch"."""

from __future__ import annotations

from app import main
from app.rate_limit import InMemoryRateLimiter


def test_the_browser_may_read_the_answer_that_says_wait(client, monkeypatch):
    monkeypatch.setattr(main, "limiter", InMemoryRateLimiter(limit_per_min=1))
    headers = {"Authorization": "Bearer someone", "Origin": "https://narna.org"}
    client.get("/v1/auth/me", headers=headers)
    out = client.get("/v1/auth/me", headers=headers)
    assert out.status_code == 429 and out.json()["error"] == "rate_limited"
    assert out.headers["access-control-allow-origin"] and "Retry-After" in out.headers["access-control-expose-headers"]

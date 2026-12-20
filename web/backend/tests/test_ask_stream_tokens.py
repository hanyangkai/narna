"""SSE Ask stream emits token events for mock provider."""

from __future__ import annotations


def test_ask_stream_emits_token_and_result(client):
    with client.stream(
        "POST",
        "/v1/agent/ask/stream",
        json={"message": "Write a short checklist", "mode": "cheap"},
        headers={"X-Narna-Device": "stream-test-device"},
    ) as response:
        assert response.status_code == 200
        assert "text/event-stream" in (response.headers.get("content-type") or "")
        body = "".join(response.iter_text())
    assert "event: status" in body
    assert "event: token" in body
    assert "event: result" in body
    assert "event: done" in body

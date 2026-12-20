"""SSE Ask stream emits token events for mock provider."""

from __future__ import annotations


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def test_ask_stream_emits_token_and_result(client):
    with client.stream(
        "POST",
        "/v1/agent/ask/stream",
        json={"message": "Write a short checklist", "mode": "cheap"},
        headers=_account(client, "stream-test-device"),
    ) as response:
        assert response.status_code == 200
        assert "text/event-stream" in (response.headers.get("content-type") or "")
        body = "".join(response.iter_text())
    assert "event: status" in body
    assert "event: token" in body
    assert "event: result" in body
    assert "event: done" in body

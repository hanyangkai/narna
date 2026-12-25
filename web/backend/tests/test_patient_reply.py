"""A slow answer keeps the connection alive. A quick one keeps its own status code."""

from __future__ import annotations

import time

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import patient_reply as module


@pytest.fixture()
def reply(monkeypatch):
    monkeypatch.setattr(module, "QUICK_SECONDS", 0.05)
    monkeypatch.setattr(module, "BEAT_SECONDS", 0.05)

    def _call(work):
        app = FastAPI()
        app.post("/x")(lambda: module.patient_reply(work, lambda exc: HTTPException(502, f"busy: {exc}")))
        return TestClient(app).post("/x")

    return _call


def _slow(value):
    time.sleep(0.25)
    if isinstance(value, Exception):
        raise value
    return value


def test_quick_results_and_errors_are_plain_replies(reply):
    good = reply(lambda: {"answer": "Xong"})
    assert (good.status_code, good.text) == (200, '{"answer":"Xong"}')

    def _limit():
        raise HTTPException(429, "limit")

    assert reply(_limit).status_code == 429
    assert reply(lambda: 1 / 0).status_code == 502


def test_a_slow_result_sends_blanks_then_the_same_json(reply):
    out = reply(lambda: _slow({"answer": "Hợp đồng"}))
    assert out.status_code == 200
    assert out.text.startswith("  ")
    assert out.json() == {"answer": "Hợp đồng"}
    assert out.headers["content-type"].startswith("application/json")


def test_a_slow_error_says_so_in_the_body(reply):
    for error, status, text in ((HTTPException(429, {"message": "limit"}), 429, "limit"), (RuntimeError("x"), 502, "busy: x")):
        body = reply(lambda error=error: _slow(error)).json()
        assert body["ok"] is False
        assert (body["status"], body["error"], body["answer"]) == (status, text, text)


def test_a_slow_ask_is_still_counted_and_saved(client, monkeypatch):
    monkeypatch.setattr(module, "QUICK_SECONDS", 0.0)
    signup = client.post("/v1/auth/signup", json={"email": "patient@example.com", "password": "password12"})
    headers = {"Authorization": f"Bearer {signup.json()['apiKey']}"}
    out = client.post("/v1/agent/ask", json={"message": "xin chào"}, headers=headers)
    assert out.status_code == 200
    assert out.text.startswith(" ")
    body = out.json()
    assert body["answer"]
    assert body["agentTurnsInPeriod"] == 1
    sessions = client.get("/v1/agent/sessions", headers=headers).json()["sessions"]
    assert any(row["sessionId"] == body["sessionId"] for row in sessions)

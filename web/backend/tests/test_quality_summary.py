import json
import os

from app.quality_api import RESULTS_PATH


def test_quality_summary_hidden_without_token(client, monkeypatch):
    monkeypatch.delenv("NARNA_QUALITY_TOKEN", raising=False)
    response = client.get("/v1/quality/summary")
    assert response.status_code == 404


def test_quality_summary_reads_audit_results(client, monkeypatch):
    monkeypatch.setenv("NARNA_QUALITY_TOKEN", "audit-token")
    denied = client.get("/v1/quality/summary", headers={"X-Narna-Quality-Token": "wrong"})
    assert denied.status_code == 404
    response = client.get("/v1/quality/summary", headers={"X-Narna-Quality-Token": "audit-token"})
    assert response.status_code == 200
    payload = response.json()
    stored = json.loads(RESULTS_PATH.read_text())
    assert payload["totals"]["features"] == stored["totals"]["features"]
    assert payload["totals"]["VERIFIED"] == stored["totals"]["VERIFIED"]
    assert payload["features"][0]["id"] == stored["features"][0]["id"]
    assert os.environ["NARNA_QUALITY_TOKEN"] == "audit-token"

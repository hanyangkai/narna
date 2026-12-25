"""Pull a small provider snapshot when a connector token is stored."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .oauth_connectors import OAuthTokenStore

_ENDPOINTS = {
    "github": ("https://api.github.com/user", "login"),
    "gmail": ("https://gmail.googleapis.com/gmail/v1/users/me/profile", "emailAddress"),
    "drive": ("https://www.googleapis.com/drive/v3/about?fields=user", "user"),
    "calendar": ("https://www.googleapis.com/calendar/v3/users/me/calendarList?maxResults=5", "items"),
    "slack-oauth": ("https://slack.com/api/auth.test", "team"),
    "notion": ("https://api.notion.com/v1/users/me", "name"),
    "linear": ("https://api.linear.app/graphql", "data"),
    "teams": ("https://graph.microsoft.com/v1.0/me", "displayName"),
    "hubspot": ("https://api.hubapi.com/crm/v3/objects/contacts?limit=5", "results"),
    "sheets": ("", "properties"),
    "docs": ("", "title"),
    "salesforce": ("", "sobjects"),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ConnectorSyncStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "connector-sync"
        self.root.mkdir(parents=True, exist_ok=True)

    def get(self, connector_id: str) -> dict[str, Any] | None:
        path = self.root / f"{connector_id}.json"
        if not path.exists():
            return None
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        return row if isinstance(row, dict) else None

    def list_snapshots(self) -> list[dict[str, Any]]:
        rows = []
        for path in self.root.glob("*.json"):
            row = self.get(path.stem)
            if row:
                rows.append(row)
        return rows

    def save(self, row: dict[str, Any]) -> dict[str, Any]:
        path = self.root / f"{row['connectorId']}.json"
        write_text_atomic(path, json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return row


def _campaign_metrics(payload: Any) -> dict[str, float]:
    if not isinstance(payload, dict):
        return {}
    metrics: dict[str, float] = {}
    for key in ("roas", "ctr", "conversionRate", "spend", "revenue"):
        value = payload.get(key)
        if isinstance(value, (int, float)):
            metrics[key] = float(value)
    nested = payload.get("metrics") if isinstance(payload.get("metrics"), dict) else {}
    for key in ("roas", "ctr", "conversionRate", "spend", "revenue"):
        value = nested.get(key)
        if isinstance(value, (int, float)):
            metrics[key] = float(value)
    return metrics


def _ingest_snapshot(workspace: str | Path, row: dict[str, Any]) -> None:
    if row.get("status") != "synced":
        return
    summary = str(row.get("summary") or "").strip()
    if not summary:
        return
    try:
        from .knowledge_docs import KnowledgeDocStore

        KnowledgeDocStore(workspace).ingest(
            title=f"Connector {row.get('connectorId')}",
            text=summary,
            visibility="tenant",
            source=f"connector:{row.get('connectorId')}",
        )
    except Exception:
        return


def campaign_alerts(workspace: str | Path) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    for row in ConnectorSyncStore(workspace).list_snapshots():
        metrics = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
        connector = str(row.get("connectorId") or "connector")
        roas = metrics.get("roas")
        conversion = metrics.get("conversionRate")
        if isinstance(roas, (int, float)) and float(roas) < 1:
            alerts.append({"kind": "campaign", "text": f"{connector}: ROAS {roas} dưới ngưỡng 1"})
        if isinstance(conversion, (int, float)) and float(conversion) < 0.02:
            alerts.append({"kind": "campaign", "text": f"{connector}: tỷ lệ chuyển đổi {conversion} dưới 2%"})
    return alerts


def sync_connector(workspace: str | Path, connector_id: str) -> dict[str, Any]:
    token = OAuthTokenStore(workspace).token(connector_id)
    if not token:
        raise PermissionError("connector is not connected")
    endpoint = _ENDPOINTS.get(connector_id)
    if not endpoint:
        raise ValueError("this connector has no sync endpoint")
    url, label_key = endpoint
    override = (os.environ.get("UAP_CONNECTOR_API_BASE") or "").strip().rstrip("/")
    if override:
        url = override + "/" + connector_id
    elif connector_id in {"sheets", "docs", "salesforce"}:
        from .connector_settings import ConnectorSettingsStore

        settings = ConnectorSettingsStore(workspace).get(connector_id)
        if connector_id == "sheets":
            sheet_id = str(settings.get("spreadsheetId") or "").strip()
            if not sheet_id:
                raise ValueError("spreadsheet id is required")
            url = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}?fields=properties.title,sheets.properties.title"
        elif connector_id == "docs":
            doc_id = str(settings.get("documentId") or "").strip()
            if not doc_id:
                raise ValueError("document id is required")
            url = f"https://docs.googleapis.com/v1/documents/{doc_id}?fields=title"
        else:
            instance = str(settings.get("instanceUrl") or "").strip().rstrip("/")
            if not instance:
                raise ValueError("salesforce instance url is required")
            url = instance + "/services/data/v59.0/sobjects"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    data = None
    if connector_id == "linear" and not override:
        data = json.dumps({"query": "{ viewer { name } }"}).encode("utf-8")
        headers["Content-Type"] = "application/json"
    payload: Any = None
    last_error = ""
    for attempt in range(2):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            last_error = exc.read().decode("utf-8", errors="replace")[:240] or str(exc)
            if exc.code == 429 and attempt == 0:
                time.sleep(0.2)
                continue
            row = {
                "connectorId": connector_id,
                "status": "error",
                "detail": last_error,
                "syncedAt": _now(),
                "summary": None,
            }
            return ConnectorSyncStore(workspace).save(row)
        except Exception as exc:
            row = {
                "connectorId": connector_id,
                "status": "error",
                "detail": str(exc)[:240],
                "syncedAt": _now(),
                "summary": None,
            }
            return ConnectorSyncStore(workspace).save(row)
    if payload is None:
        row = {
            "connectorId": connector_id,
            "status": "error",
            "detail": last_error or "sync failed",
            "syncedAt": _now(),
            "summary": None,
        }
        return ConnectorSyncStore(workspace).save(row)
    metrics = _campaign_metrics(payload)
    label = payload.get(label_key) if isinstance(payload, dict) else None
    if isinstance(label, dict):
        label = label.get("displayName") or label.get("emailAddress") or label.get("name") or label.get("title")
    if isinstance(label, list):
        label = f"{len(label)} mục"
    row = {
        "connectorId": connector_id,
        "status": "synced",
        "detail": "Đã đọc dữ liệu từ nhà cung cấp",
        "syncedAt": _now(),
        "summary": str(label or "đã đồng bộ")[:200],
        "metrics": metrics,
    }
    saved = ConnectorSyncStore(workspace).save(row)
    _ingest_snapshot(workspace, saved)
    return saved

"""Integration marketplace: a connector is ready only when credentials exist."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def _has(*names: str) -> bool:
    return any((os.environ.get(name) or "").strip() for name in names)


def _config_value(workspace: Path, *keys: str) -> bool:
    path = workspace / "config.json"
    if not path.exists():
        alt = workspace / ".uap" / "narna-config.json"
        path = alt if alt.exists() else path
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    if not isinstance(data, dict):
        return False
    for key in keys:
        if str(data.get(key) or "").strip():
            return True
    return False


CATALOG = [
    {"id": "gemini", "name": "Google Gemini", "kind": "model"},
    {"id": "openrouter", "name": "OpenRouter", "kind": "model"},
    {"id": "openai", "name": "OpenAI", "kind": "model"},
    {"id": "anthropic", "name": "Anthropic", "kind": "model"},
    {"id": "ollama", "name": "Ollama", "kind": "model"},
    {"id": "telegram", "name": "Telegram", "kind": "channel"},
    {"id": "discord", "name": "Discord", "kind": "channel"},
    {"id": "slack", "name": "Slack", "kind": "channel"},
    {"id": "whatsapp", "name": "WhatsApp", "kind": "channel"},
    {"id": "email", "name": "Email", "kind": "channel"},
    {"id": "mcp", "name": "MCP", "kind": "protocol"},
    {"id": "gmail", "name": "Gmail", "kind": "oauth"},
    {"id": "drive", "name": "Google Drive", "kind": "oauth"},
    {"id": "calendar", "name": "Google Calendar", "kind": "oauth"},
    {"id": "github", "name": "GitHub", "kind": "oauth"},
    {"id": "notion", "name": "Notion", "kind": "oauth"},
    {"id": "slack-oauth", "name": "Slack OAuth", "kind": "oauth"},
    {"id": "sheets", "name": "Google Sheets", "kind": "oauth"},
    {"id": "docs", "name": "Google Docs", "kind": "oauth"},
    {"id": "teams", "name": "Microsoft Teams", "kind": "oauth"},
    {"id": "linear", "name": "Linear", "kind": "oauth"},
    {"id": "hubspot", "name": "HubSpot", "kind": "oauth"},
    {"id": "salesforce", "name": "Salesforce", "kind": "oauth"},
    {"id": "webhook", "name": "Webhook", "kind": "webhook"},
]


def marketplace_status(
    workspace: str | Path,
    *,
    org_llm: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ws = Path(workspace)
    org_llm = org_llm or {}
    provider = str(org_llm.get("provider") or "").lower()
    org_key = bool(str(org_llm.get("apiKey") or "").strip())

    ready = {
        "gemini": _has("NANA_GEMINI_API_KEY", "GEMINI_API_KEY", "UAP_GEMINI_API_KEY")
        or (provider == "gemini" and org_key)
        or _config_value(ws, "apiKey")
        and str(_read_provider(ws)) == "gemini",
        "openrouter": _has(
            "NANA_OPENROUTER_API_KEY", "UAP_OPENROUTER_API_KEY", "OPENROUTER_API_KEY"
        )
        or (provider == "openrouter" and org_key)
        or (_config_value(ws, "apiKey") and str(_read_provider(ws) or "openrouter") == "openrouter"),
        "openai": _has("UAP_OPENAI_API_KEY", "OPENAI_API_KEY")
        or (provider == "openai" and org_key)
        or (_config_value(ws, "apiKey") and str(_read_provider(ws)) == "openai"),
        "anthropic": _has("UAP_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY")
        or (provider == "anthropic" and org_key)
        or (_config_value(ws, "apiKey") and str(_read_provider(ws)) == "anthropic"),
        "ollama": bool((os.environ.get("UAP_OLLAMA_BASE_URL") or "").strip())
        or provider == "ollama"
        or str(_read_provider(ws)) == "ollama",
        "telegram": _has("TELEGRAM_BOT_TOKEN", "UAP_TELEGRAM_BOT_TOKEN")
        or _config_value(ws, "telegramBotToken"),
        "discord": _has("DISCORD_BOT_TOKEN", "UAP_DISCORD_BOT_TOKEN")
        or _config_value(ws, "discordBotToken"),
        "slack": _has("SLACK_BOT_TOKEN", "UAP_SLACK_BOT_TOKEN")
        or _config_value(ws, "slackBotToken"),
        "whatsapp": _has("WHATSAPP_TOKEN", "UAP_WHATSAPP_TOKEN", "NANA_WHATSAPP_TOKEN"),
        "email": _has("UAP_SMTP_PASSWORD", "SMTP_PASSWORD", "UAP_EMAIL_API_KEY"),
        "mcp": True,
        "gmail": _has("GMAIL_REFRESH_TOKEN", "UAP_GMAIL_REFRESH_TOKEN"),
        "drive": _has("GOOGLE_DRIVE_REFRESH_TOKEN", "UAP_DRIVE_REFRESH_TOKEN"),
        "calendar": _has("GOOGLE_CALENDAR_REFRESH_TOKEN"),
        "github": _has("GITHUB_TOKEN", "UAP_GITHUB_TOKEN"),
        "notion": _has("NOTION_TOKEN", "UAP_NOTION_TOKEN"),
        "slack-oauth": _has("SLACK_BOT_TOKEN", "UAP_SLACK_BOT_TOKEN"),
        "sheets": False,
        "docs": False,
        "teams": False,
        "linear": False,
        "hubspot": False,
        "salesforce": False,
        "webhook": _has("UAP_WEBHOOK_SECRET"),
    }
    from .oauth_connectors import OAuthTokenStore

    tokens = OAuthTokenStore(ws)
    for connector_id in ("gmail", "drive", "calendar", "github", "notion", "slack-oauth", "sheets", "docs", "teams", "linear", "hubspot", "salesforce"):
        ready[connector_id] = bool(ready.get(connector_id)) or tokens.ready(connector_id)
    connectors = []
    for item in CATALOG:
        is_ready = bool(ready.get(item["id"]))
        connectors.append(
            {
                **item,
                "ready": is_ready,
                "status": "ready" if is_ready else "needs_credentials",
            }
        )
    visible = [row for row in connectors if row["ready"] or row["id"] == "mcp"]
    return {
        "ok": True,
        "connectors": connectors,
        "ready": visible,
        "readyCount": len(visible),
    }


def _read_provider(workspace: Path) -> str:
    for path in (workspace / "config.json", workspace / ".uap" / "narna-config.json"):
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict):
            return str(data.get("provider") or "")
    return ""

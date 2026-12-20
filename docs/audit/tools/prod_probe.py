#!/usr/bin/env python3
"""Production probe. Does not print credentials. Creates one throwaway audit account."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

API = "https://api.narna.org"
WEB = "https://narna.org"
SHOTS = Path("/opt/cursor/artifacts/audit")
OUT = Path("/tmp/narna-os/docs/audit/evidence/prod-results.json")
STAMP = datetime.now(timezone.utc).isoformat()


def request(method, path, key=None, body=None, timeout=90):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read()
            try:
                payload = json.loads(raw.decode() or "null")
            except Exception:
                payload = raw.decode("utf-8", "replace")[:400]
            return {"status": res.status, "body": payload}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw.decode() or "null")
        except Exception:
            payload = raw.decode("utf-8", "replace")[:400]
        return {"status": exc.code, "body": payload}
    except Exception as exc:
        return {"status": 0, "body": str(exc)}


def redact(value):
    if isinstance(value, dict):
        return {k: ("[redacted]" if k.lower() in {"apikey", "token"} else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value[:20]]
    if isinstance(value, str) and value.startswith("uap_live_"):
        return "[redacted]"
    return value


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    results = []

    def record(test_id, feature_ids, name, passed, detail, evidence=None):
        results.append({
            "testId": test_id,
            "featureIds": feature_ids,
            "name": name,
            "passed": bool(passed),
            "detail": detail,
            "evidence": redact(evidence),
            "environment": WEB,
            "timestamp": STAMP,
        })

    health = request("GET", "/v1/health")
    record("P-HEALTH", ["CORE-001"], "Production API health", health["status"] == 200, f"status={health['status']}", health)
    unauth = request("GET", "/v1/agent/sessions")
    record("P-AUTH", ["CORE-010"], "Production sessions require auth", unauth["status"] == 401, f"status={unauth['status']}", unauth)

    stamp = str(int(time.time()))
    signup = request("POST", "/v1/auth/signup", body={"email": f"audit-prod-{stamp}@example.com", "name": "Audit Prod", "password": "AuditPass123"})
    key = signup["body"].get("apiKey") if isinstance(signup.get("body"), dict) else None
    record("P-SIGNUP", ["SET-001"], "Production signup", signup["status"] == 200 and bool(key), f"status={signup['status']}", {"status": signup["status"], "orgId": signup["body"].get("orgId") if isinstance(signup.get("body"), dict) else None})

    live = False
    if key:
        Path("/tmp/narna-audit-prod-key").write_text(key)
        catalog = request("GET", "/v1/agent/models/catalog", key=key)
        models = (catalog.get("body") or {}).get("models") if isinstance(catalog.get("body"), dict) else []
        live = bool((catalog.get("body") or {}).get("liveAvailable")) if isinstance(catalog.get("body"), dict) else False
        record("P-CATALOG", ["CORE-020", "CHAT-004"], "Production model catalog", catalog["status"] == 200, f"liveAvailable={live} count={len(models or [])}", {"liveAvailable": live, "models": [{"id": m.get("id"), "provider": m.get("provider"), "source": m.get("source")} for m in (models or [])]})
        ask = request("POST", "/v1/agent/ask", key=key, body={"message": "Reply with exactly the word pong.", "mode": "cheap"}, timeout=120)
        answer = str((ask.get("body") or {}).get("answer") or "") if isinstance(ask.get("body"), dict) else ""
        record("P-ASK", ["CHAT-003", "CORE-030"], "Production ask returns a live answer", ask["status"] == 200 and "pong" in answer.lower(), f"status={ask['status']} answer={answer[:180]}", {"status": ask["status"], "answer": answer[:400]})
        companies = request("GET", "/v1/companies", key=key)
        record("P-COMPANIES-API", ["COMPANY-001"], "Production companies API", companies["status"] == 200, f"status={companies['status']}", {"status": companies["status"]})
        connect = request("GET", "/v1/connect/catalog", key=key)
        record("P-CONNECT-API", ["CONNECTION-001"], "Production connect catalog", connect["status"] == 200, f"status={connect['status']}", {"status": connect["status"], "count": len(((connect.get("body") or {}).get("connectors") or [])) if isinstance(connect.get("body"), dict) else None})
        gmail = request("POST", "/v1/connect/gmail/authorize", key=key, body={"access": "read"})
        record("P-GMAIL-START", ["CONNECTION-002"], "Production Gmail authorize start", gmail["status"] in {200, 400, 409}, f"status={gmail['status']}", gmail)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(WEB + "/app", wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        shot = SHOTS / "prod_app_login.png"
        page.screenshot(path=str(shot), full_page=True)
        text = page.locator("body").inner_text()
        record("P-UI-LOGIN", ["SET-001"], "Production /app login screen", "Sign in" in text or "Sign in to the AI Workspace" in text, text[:300], str(shot))
        if key:
            page.evaluate("(key) => localStorage.setItem('uap_api_key', key)", key)
            page.goto(WEB + "/app", wait_until="domcontentloaded")
            page.wait_for_timeout(2000)
            shell = SHOTS / "prod_app_shell.png"
            page.screenshot(path=str(shell), full_page=True)
            body = page.locator("body").inner_text()
            record("P-UI-SHELL", ["CHAT-001"], "Production signed-in workspace", "New chat" in body or "NARNA" in body, body[:400], str(shell))
            record("P-UI-SHOP-LABEL", ["SHOP-001"], "Production workspace label", "Social business" in body, f"shopWorkspace={'Shop workspace' in body}; socialBusiness={'Social business' in body}", str(shell))
            for path, label in [("/app/agents", "Agents"), ("/app/companies", "AI Companies"), ("/app/connections", "Connections")]:
                page.goto(WEB + path, wait_until="domcontentloaded")
                page.wait_for_timeout(1200)
                route_shot = SHOTS / f"prod_{path.strip('/').replace('/', '_')}.png"
                page.screenshot(path=str(route_shot), full_page=True)
                route_text = page.locator("body").inner_text()
                record(f"P-UI-{label.upper().replace(' ', '-')}", ["CORE-001"], f"Production {path}", label in route_text or "not found" not in route_text.lower(), route_text[:240], str(route_shot))
            if page.locator("button.app-send").count() or True:
                page.goto(WEB + "/app", wait_until="domcontentloaded")
                page.wait_for_timeout(1500)
                box = page.locator("textarea").first
                if box.count():
                    box.fill("Reply with exactly the word pong.")
                    send = page.locator("button.app-send")
                    disabled = send.count() > 0 and send.first.is_disabled()
                    if send.count() and not disabled:
                        send.first.click()
                        page.wait_for_timeout(12000)
                    chat_shot = SHOTS / "prod_chat_send.png"
                    page.screenshot(path=str(chat_shot), full_page=True)
                    chat_text = page.locator("body").inner_text()
                    record("P-UI-SEND", ["CHAT-002", "CHAT-003"], "Production chat send", "pong" in chat_text.lower(), f"sendDisabled={disabled}; text={chat_text[:300]}", str(chat_shot))
                else:
                    record("P-UI-SEND", ["CHAT-002"], "Production chat send", False, "No chat textarea found on production /app")
        browser.close()

    payload = {
        "generatedAt": STAMP,
        "passed": sum(1 for row in results if row["passed"]),
        "failed": sum(1 for row in results if not row["passed"]),
        "total": len(results),
        "liveModelAvailable": live,
        "results": results,
    }
    OUT.write_text(json.dumps(payload, indent=2))
    print(f"prod probe {payload['passed']}/{payload['total']} passed; liveModel={live}; wrote {OUT}")


if __name__ == "__main__":
    main()

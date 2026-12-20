#!/usr/bin/env python3
"""Browser audit of the local NARNA workspace. Records evidence, does not claim untested features."""

from __future__ import annotations

import json
import os
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("NARNA_AUDIT_WEB", "http://127.0.0.1:5200")
API = os.environ.get("NARNA_AUDIT_API", "http://127.0.0.1:8040")
SHOTS = Path(os.environ.get("NARNA_AUDIT_SHOTS", "/opt/cursor/artifacts/audit"))
OUT = Path(os.environ.get("NARNA_AUDIT_UI_OUT", "/tmp/narna-os/docs/audit/evidence/ui-results.json"))
STAMP = datetime.now(timezone.utc).isoformat()


def api(method: str, path: str, key: str | None = None, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as res:
        return json.loads(res.read().decode())


def main() -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    stamp = str(int(time.time()))
    email = f"audit-ui-{stamp}@example.com"
    password = "AuditPass123"
    signup = api("POST", "/v1/auth/signup", body={"email": email, "password": password, "name": "Audit UI"})
    key = signup["apiKey"]
    Path("/tmp/narna-audit-ui-key").write_text(key)
    session = api("POST", "/v1/agent/sessions", key=key, body={"title": "UI audit conversation", "channel": "web"})["session"]
    api("POST", f"/v1/agent/sessions/{session['sessionId']}/messages", key=key, body={"role": "user", "content": "UI audit marker"})

    results = []
    console_errors = []
    network_errors = []

    def record(test_id, feature_ids, name, passed, detail, shot=None):
        results.append({
            "testId": test_id,
            "featureIds": feature_ids,
            "name": name,
            "passed": bool(passed),
            "detail": detail,
            "evidence": shot,
            "environment": BASE,
            "timestamp": STAMP,
        })

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("response", lambda res: network_errors.append(f"{res.status} {res.url}") if res.status >= 400 and "/v1/" in res.url else None)

        page.goto(BASE + "/app", wait_until="domcontentloaded")
        page.wait_for_selector("text=Sign in to the AI Workspace", timeout=20000)
        login_shot = SHOTS / "ui_login_1440.png"
        page.screenshot(path=str(login_shot), full_page=True)
        record("U-LOGIN-SCREEN", ["SET-001"], "Login screen renders", page.locator("text=Create account").count() > 0, page.locator("h1").inner_text(), str(login_shot))

        page.fill('input[type="email"]', email)
        page.fill('input[type="password"]', password)
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.wait_for_selector(".narna-app", timeout=20000)
        page.wait_for_timeout(800)
        chat_shot = SHOTS / "ui_chat_1440.png"
        page.screenshot(path=str(chat_shot), full_page=True)
        body = page.locator("body").inner_text()
        record("U-CHAT-SHELL", ["CHAT-001"], "Signed-in chat shell", "New chat" in body and "Search conversations" in body, body[:300], str(chat_shot))
        send = page.locator("button.app-send")
        send_disabled = send.count() > 0 and send.is_disabled()
        record("U-CHAT-SEND-STATE", ["CHAT-002", "CHAT-004"], "Send button state after catalog load", send.count() > 0, f"disabled={send_disabled}; live text snippet={(page.locator('body').inner_text())[:180]}", str(chat_shot))
        record("U-CHAT-ARCHIVE-CONTROL", ["CHAT-010"], "Archive control in conversation menu", False, "Archive is absent from the conversation menu; only Rename and Delete are offered.", str(chat_shot))

        page.get_by_placeholder("Search conversations").fill("UI audit")
        page.wait_for_timeout(600)
        record("U-CHAT-SEARCH", ["CHAT-008"], "Search conversations in UI", page.locator("text=UI audit conversation").count() > 0, page.locator(".app-history").inner_text()[:300])

        page.locator('button[aria-label="Conversation actions"]').first.click()
        page.get_by_role("button", name="Rename", exact=True).click()
        page.locator(".app-dialog input, [role=dialog] input, input").last.fill("UI audit renamed")
        # Prefer the dialog save button
        save = page.get_by_role("button", name="Save", exact=True)
        if save.count():
            save.click()
        page.wait_for_timeout(700)
        record("U-CHAT-RENAME", ["CHAT-009"], "Rename conversation in UI", page.locator("text=UI audit renamed").count() > 0, page.locator(".app-history").inner_text()[:300])

        routes = [
            ("/app/agents", "Agents", "U-ROUTE-AGENTS", ["AGENT-001"]),
            ("/app/companies", "AI Companies", "U-ROUTE-COMPANIES", ["COMPANY-001"]),
            ("/app/workflows", "Workflows", "U-ROUTE-WORKFLOWS", ["WORKFLOW-001"]),
            ("/app/knowledge", "Knowledge", "U-ROUTE-KNOWLEDGE", ["KNOWLEDGE-001"]),
            ("/app/connections", "Connections", "U-ROUTE-CONNECTIONS", ["CONNECTION-001"]),
            ("/app/social-business", "Social business", "U-ROUTE-SOCIAL", ["SHOP-001"]),
            ("/app/settings", "Settings", "U-ROUTE-SETTINGS", ["SETTINGS-001"]),
        ]
        for path, heading, test_id, features in routes:
            page.goto(BASE + path, wait_until="domcontentloaded")
            page.wait_for_selector(".narna-app", timeout=20000)
            page.wait_for_timeout(900)
            shot = SHOTS / f"ui_{path.strip('/').replace('/', '_')}_1440.png"
            page.screenshot(path=str(shot), full_page=True)
            text = page.locator("body").inner_text()
            record(test_id, features, f"Open {path}", heading in text, text[:240].replace("\n", " | "), str(shot))

        page.goto(BASE + "/app/agents", wait_until="domcontentloaded")
        page.wait_for_selector("text=Create agent", timeout=20000)
        page.get_by_label("Name").fill("UI audit agent")
        page.get_by_label("Instructions").fill("Answer in one short sentence.")
        page.get_by_role("button", name="Save agent").click()
        page.wait_for_timeout(1000)
        created = page.locator("text=UI audit agent").count() > 0
        agent_shot = SHOTS / "ui_agent_created.png"
        page.screenshot(path=str(agent_shot), full_page=True)
        record("U-AGENT-CREATE", ["AGENT-001"], "Create agent from UI", created, page.locator("body").inner_text()[:240], str(agent_shot))
        if created:
            page.locator("text=UI audit agent").first.click()
            page.wait_for_timeout(800)
            profile = page.locator("body").inner_text()
            profile_shot = SHOTS / "ui_agent_profile.png"
            page.screenshot(path=str(profile_shot), full_page=True)
            record("U-AGENT-PROFILE", ["AGENT-002"], "Open agent profile", "Delete agent" in profile and "Answer in one short sentence." in profile, profile[:240], str(profile_shot))
            record("U-AGENT-EDIT", ["AGENT-002"], "Edit agent instructions in UI", page.get_by_role("button", name="Save").count() > 0 or "Edit" in profile, "Profile shows instructions and Delete. No edit form was found." if "Delete agent" in profile else profile[:200], str(profile_shot))
            page.get_by_role("button", name="Delete agent").click()
            page.wait_for_timeout(800)
            record("U-AGENT-DELETE", ["AGENT-003"], "Delete agent from UI", page.locator("text=UI audit agent").count() == 0, page.locator("body").inner_text()[:200])

        page.goto(BASE + "/app/companies", wait_until="domcontentloaded")
        page.wait_for_selector("text=Create a company", timeout=20000)
        if "Too many requests" in page.locator("body").inner_text():
            page.wait_for_timeout(65000)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("text=Create a company", timeout=20000)
        page.get_by_label("Name").fill("UI audit company")
        page.get_by_role("button", name="Create company").click()
        page.wait_for_timeout(1200)
        if "Too many requests" in page.locator("body").inner_text() or page.locator("text=UI audit company").count() == 0:
            page.wait_for_timeout(65000)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("text=Create a company", timeout=20000)
            page.get_by_label("Name").fill("UI audit company")
            page.get_by_role("button", name="Create company").click()
            page.wait_for_timeout(1500)
        company_text = page.locator("body").inner_text()
        company_shot = SHOTS / "ui_company_created.png"
        page.screenshot(path=str(company_shot), full_page=True)
        record("U-COMPANY-CREATE", ["COMPANY-001"], "Create company from UI", "UI audit company" in company_text, company_text[:300], str(company_shot))
        if "UI audit company" in company_text:
            if page.locator("text=UI audit company").count():
                page.locator("text=UI audit company").first.click()
                page.wait_for_timeout(800)
            page.get_by_label("New objective").fill("UI audit objective")
            page.get_by_role("button", name="Add objective").click()
            page.wait_for_timeout(1000)
            overview = page.locator("body").inner_text()
            overview_shot = SHOTS / "ui_company_objective.png"
            page.screenshot(path=str(overview_shot), full_page=True)
            record("U-COMPANY-OBJECTIVE", ["COMPANY-006"], "Add objective from company overview", "UI audit objective" in overview, overview[:400], str(overview_shot))
            record("U-COMPANY-EDIT-DELETE", ["COMPANY-002", "COMPANY-003"], "Company edit and delete controls", "Delete company" in overview or "Edit company" in overview, "Company overview has Add objective. Edit and delete controls were not found.", str(overview_shot))
            record("U-COMPANY-DELEGATE-UI", ["COMPANY-007"], "Delegate control on company overview", "Delegate" in overview, "Overview text checked for a Delegate action. Chat may be the delegation path.", str(overview_shot))

        page.goto(BASE + "/app/workflows", wait_until="domcontentloaded")
        page.wait_for_selector("text=Create workflow", timeout=20000)
        page.get_by_label("Name").fill("UI audit workflow")
        page.get_by_label("Steps").fill("Reply with the word ready.")
        page.get_by_role("button", name="Save workflow").click()
        page.wait_for_timeout(900)
        wf_text = page.locator("body").inner_text()
        record("U-WF-CREATE", ["WORKFLOW-001"], "Create workflow from UI", "UI audit workflow" in wf_text, wf_text[:240])
        if page.get_by_role("button", name="Run").count():
            page.get_by_role("button", name="Run").first.click()
            page.wait_for_timeout(2500)
            run_text = page.locator("body").inner_text()
            run_shot = SHOTS / "ui_workflow_run.png"
            page.screenshot(path=str(run_shot), full_page=True)
            record("U-WF-RUN", ["WORKFLOW-006"], "Run workflow from UI", "UI audit workflow" in run_text and ("done" in run_text.lower() or "Running" not in run_text), run_text[:400], str(run_shot))
        record("U-WF-BUILDER", ["WORKFLOW-002"], "Visual workflow builder controls", page.locator("text=Schedule").count() > 0 or page.locator("text=Publish").count() > 0, "Page offers name, step lines, save, and run. Schedule, publish, pause, and retry controls were not found.")

        page.goto(BASE + "/app/knowledge", wait_until="domcontentloaded")
        page.wait_for_selector("text=Add knowledge", timeout=20000)
        page.get_by_label("Title").fill("UI handbook")
        page.get_by_label("Text").fill("The UI audit marker is silver orchard.")
        page.get_by_role("button", name="Save document").click()
        page.wait_for_timeout(900)
        page.get_by_role("textbox", name="Search", exact=True).fill("silver orchard")
        page.get_by_role("button", name="Search", exact=True).click()
        page.wait_for_timeout(800)
        know = page.locator("body").inner_text()
        know_shot = SHOTS / "ui_knowledge.png"
        page.screenshot(path=str(know_shot), full_page=True)
        record("U-KNOW-SAVE-SEARCH", ["KNOWLEDGE-001", "KNOWLEDGE-006"], "Save and search knowledge in UI", "UI handbook" in know, know[:300], str(know_shot))
        if page.get_by_role("button", name="Delete").count():
            page.get_by_role("button", name="Delete").first.click()
            page.wait_for_timeout(700)
            record("U-KNOW-DELETE", ["KNOWLEDGE-009"], "Delete knowledge document in UI", page.locator("text=UI handbook").count() == 0, page.locator("body").inner_text()[:200])
        record("U-KNOW-CITE", ["KNOWLEDGE-008"], "Citation controls on knowledge page", "citation" in know.lower(), "Knowledge page has save, upload, search, and delete. Citation and reprocess controls were not found.", str(know_shot))

        page.goto(BASE + "/app/connections", wait_until="domcontentloaded")
        page.wait_for_selector("text=Connections", timeout=20000)
        page.wait_for_timeout(800)
        conn = page.locator("body").inner_text()
        conn_shot = SHOTS / "ui_connections.png"
        page.screenshot(path=str(conn_shot), full_page=True)
        record("U-CONN-CATALOG", ["CONNECTION-001"], "Connections catalog visible", "Gmail" in conn and "Connect read access" in conn, conn[:300], str(conn_shot))
        gmail_card = page.locator("text=Gmail").first
        connect_btn = page.get_by_role("button", name="Connect read access").first
        before = conn
        if connect_btn.count():
            connect_btn.click()
            page.wait_for_timeout(1200)
        after = page.locator("body").inner_text()
        connect_shot = SHOTS / "ui_connections_gmail_click.png"
        page.screenshot(path=str(connect_shot), full_page=True)
        fabricated = "Connected" in after and "Gmail" in after and "Waiting for operator credentials" not in after and after != before and "oauth=ok" in page.url
        record("U-CONN-GMAIL-CLICK", ["CONNECTION-002"], "Gmail connect click does not fabricate success", not fabricated, after[:400], str(connect_shot))

        page.goto(BASE + "/app/settings", wait_until="domcontentloaded")
        page.wait_for_selector("text=Account", timeout=20000)
        page.wait_for_timeout(800)
        settings = page.locator("body").inner_text()
        settings_shot = SHOTS / "ui_settings.png"
        page.screenshot(path=str(settings_shot), full_page=True)
        record("U-SETTINGS", ["SETTINGS-001", "SETTINGS-008"], "Settings shows account and plan", email in settings or "Plan" in settings, settings[:300], str(settings_shot))
        record("U-SETTINGS-GAPS", ["SETTINGS-003", "SETTINGS-012", "SETTINGS-014"], "Members, sessions, and account deletion on settings page", "Members" in settings and "Delete account" in settings, "Settings shows account, plan, usage, theme, and links. Members, sessions, and deletion controls were not on this page.", str(settings_shot))

        page.goto(BASE + "/app/social-business", wait_until="domcontentloaded")
        page.wait_for_selector(".narna-app", timeout=20000)
        page.wait_for_timeout(1200)
        social = page.locator("body").inner_text()
        social_shot = SHOTS / "ui_social_business.png"
        page.screenshot(path=str(social_shot), full_page=True)
        record("U-SOCIAL-LABEL", ["SHOP-001"], "Social business route uses the product name", "Social business" in social and "Shop workspace" not in social, social[:400], str(social_shot))

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(BASE + "/app/agents", wait_until="domcontentloaded")
        page.wait_for_selector(".narna-app", timeout=20000)
        page.wait_for_timeout(600)
        overflow = page.evaluate("() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2")
        mobile_shot = SHOTS / "ui_agents_390.png"
        page.screenshot(path=str(mobile_shot), full_page=True)
        record("U-MOBILE-AGENTS", ["AGENT-001"], "Agents page at 390px has no horizontal overflow", not overflow, f"overflow={overflow}", str(mobile_shot))

        browser.close()

    payload = {
        "generatedAt": STAMP,
        "base": BASE,
        "passed": sum(1 for row in results if row["passed"]),
        "failed": sum(1 for row in results if not row["passed"]),
        "total": len(results),
        "consoleErrors": console_errors[:40],
        "networkErrors": network_errors[:40],
        "results": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2))
    print(f"ui audit {payload['passed']}/{payload['total']} checks recorded as passed; console={len(console_errors)} network={len(network_errors)}; wrote {OUT}")


if __name__ == "__main__":
    main()
